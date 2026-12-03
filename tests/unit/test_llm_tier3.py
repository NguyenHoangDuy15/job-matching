"""S5-D04: Tầng 3 LLM Gateway. AC #524 "JD lạ vẫn ra ≥ 3 kỹ năng hợp lệ". Gemini giả (httpx
MockTransport), không gọi mạng."""

import json

import httpx
import pytest

from ranking.jd_parse import parse_jd
from retrieval.text import Analyzer
from skillkit.levels.cascade import JobSkill
from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
from skillkit.llm.gateway import (
    GeminiClient,
    MemoryStore,
    Profile,
    Tier3,
    UsageWriter,
    build_prompt,
    load_llm_config,
    response_schema,
    validate,
)
from skillkit.taxonomy import load_taxonomy

TAX = load_taxonomy(SKILLS_YAML)
CFG = load_llm_config()

# JD dùng cách gọi lạ: từ điển (Tầng 1) không bắt được kỹ năng nào
ODD_JD = """Kỹ sư hệ thống phân tán
Mô tả công việc
- Viết dịch vụ phụ trợ bằng ngôn ngữ của Google, quen goroutine và channel.
- Các dịch vụ gọi nhau qua Protocol Buffers trên HTTP/2.
Yêu cầu ứng viên
- Có kinh nghiệm cơ sở dữ liệu quan hệ mã nguồn mở hình con voi, tối ưu index.
- Tư duy hệ thống, chủ động trong công việc.
Ưu tiên
- Từng mô tả hạ tầng bằng HCL của HashiCorp là lợi thế.
"""
GOOD = [
    {"skill_id": "golang", "level": "required", "evidence": "quen goroutine và channel"},
    {"skill_id": "grpc", "level": "required", "evidence": "Protocol Buffers trên HTTP/2"},
    {"skill_id": "postgresql", "level": "required", "evidence": "hình con voi"},
    {"skill_id": "terraform", "level": "preferred", "evidence": "HCL của HashiCorp là lợi thế"},
]


class FakeGemini:
    def __init__(self, items=None, status=200, usage=None):
        self.items = GOOD if items is None else items
        self.status = status
        self.calls: list[dict] = []
        self.usage = usage or {"promptTokenCount": 3000, "candidatesTokenCount": 120}

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append({"url": str(request.url), "body": body,
                           "key": request.headers.get("x-goog-api-key")})  # fmt: skip
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "busy"}})
        text = json.dumps(self.items, ensure_ascii=False)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}],
                                         "usageMetadata": self.usage})  # fmt: skip


def _tier3(fake, models=("gemini-3.5-flash-lite",), store=None, max_calls=None):
    client = GeminiClient("test-key", CFG.endpoint, httpx.Client(transport=httpx.MockTransport(
        fake.handler)))  # fmt: skip
    return Tier3(client, store or MemoryStore(), TAX, Profile(tuple(models), 5, max_calls), CFG)


def _row(slug, level="required"):
    return JobSkill("j", slug, level, 0.9, "rule_section", "REQ", "x", 1)


@pytest.fixture(scope="module")
def labeler():
    return SkillLabeler.default()


# ---- Hậu kiểm ----------------------------------------------------------------------------
def test_validate_drops_unknown_fabricated_duplicate():
    slugs = ("golang", "grpc", "postgresql", "terraform", "java")
    items = GOOD + [
        {"skill_id": "rust_lang_x", "level": "required", "evidence": "goroutine"},  # slug lạ
        {"skill_id": "java", "level": "required", "evidence": "5 năm Java Spring"},  # bịa
        {"skill_id": "golang", "level": "required", "evidence": "goroutine"},  # trùng
        {"skill_id": "terraform", "level": "must", "evidence": "HCL"},  # mức lạ
    ]
    out = validate(items, ODD_JD, slugs, {"postgresql"}, "j", 0.6, 15)
    assert [r.skill_id for r in out] == ["golang", "grpc", "terraform"]  # postgresql: Tầng 1 đã có
    go = out[0]
    assert (go.source, go.extractor, go.level, go.section) == ("llm", "llm", "required", "REQ")
    assert (
        go.evidence == "- Viết dịch vụ phụ trợ bằng ngôn ngữ của Google, quen goroutine và channel."
    )
    assert out[2].section == "PREF"


def test_schema_and_prompt_catalog():
    from skillkit.llm.gateway import _catalog

    slugs, catalog = _catalog(TAX)
    assert "golang" in slugs and "postgresql" in slugs
    assert not any(x.startswith("group_") for x in slugs)
    schema = response_schema(slugs)  # 381 slug > ENUM_MAX: Gemini từ chối enum lớn → chuỗi
    assert "enum" not in schema["items"]["properties"]["skill_id"]
    assert schema["items"]["properties"]["level"]["enum"] == ["required", "preferred"]
    small = response_schema(("golang", "grpc"))  # danh sách nhỏ: enum
    assert small["items"]["properties"]["skill_id"]["enum"] == ["golang", "grpc"]
    prompt = build_prompt(ODD_JD, catalog, 15)
    assert "NGUYÊN VĂN" in prompt and "golang: Go" in prompt and ODD_JD in prompt


def test_llm_upgrades_mentioned_but_keeps_required(labeler):
    import dataclasses

    mentioned = JobSkill("j", "postgresql", "mentioned", 0.6, "rule_desc", "DESC", "x", 1)
    kept = JobSkill("j", "grpc", "preferred", 0.9, "rule_section", "PREF", "x", 1)
    t = _tier3(FakeGemini())
    added, _ = t.extract("j", ODD_JD, [mentioned, kept])
    assert {r.skill_id for r in added} == {"golang", "postgresql", "terraform"}  # grpc giữ
    lab = dataclasses.replace(labeler, tier3=_tier3(FakeGemini()))
    rows, info = lab._funnel("j", ODD_JD, [mentioned, kept])
    by = {r.skill_id: r for r in rows}
    assert by["postgresql"].level == "required" and by["postgresql"].source == "llm"
    assert by["grpc"].source == "rule_section" and info["upgraded"] == 1
    assert len(rows) == len(by)  # không trùng dòng


# ---- Phễu ---------------------------------------------------------------------------------
def test_not_called_when_tier12_has_enough():
    fake = FakeGemini()
    added, info = _tier3(fake).extract("j", ODD_JD, [_row("golang"), _row("grpc"), _row("sql")])
    assert added == [] and info["status"] == "not_needed" and fake.calls == []


def test_called_when_few_skills_adds_valid_and_logs_cost():
    fake, store = FakeGemini(), MemoryStore()
    t = _tier3(fake, store=store)
    added, info = t.extract("j", ODD_JD, [_row("postgresql")])
    assert {r.skill_id for r in added} == {"golang", "grpc", "terraform"}
    assert info["status"] == "called" and info["model"] == "gemini-3.5-flash-lite"
    call = fake.calls[0]
    assert call["key"] == "test-key" and "gemini-3.5-flash-lite:generateContent" in call["url"]
    gen = call["body"]["generationConfig"]
    assert gen["responseMimeType"] == "application/json" and gen["temperature"] == 0
    model, tin, tout, cost, hit = store.rows[0]
    assert (tin, tout, hit) == (3000, 120, False)
    assert cost == pytest.approx((3000 * 0.30 + 120 * 2.50) / 1e6)


def test_cache_hit_does_not_call_again():
    fake, store = FakeGemini(), MemoryStore()
    _tier3(fake, store=store).extract("j", ODD_JD, [])
    added, info = _tier3(fake, store=store).extract("j2", ODD_JD, [])
    assert info["status"] == "cache" and len(added) == 4 and len(fake.calls) == 1
    assert store.rows[-1][-1] is True and store.rows[-1][3] == 0.0  # ghi lượt trúng cache, 0 USD


def test_error_falls_back_to_next_model_then_tier12():
    busy = FakeGemini(status=503)
    added, info = _tier3(busy, models=("a", "b")).extract("j", ODD_JD, [])
    assert added == [] and info["status"] == "unavailable"
    assert info["errors"] == ["a:http_503", "b:http_503"] and len(busy.calls) == 2


def test_budget_limits_calls_per_run():
    fake = FakeGemini()
    t = _tier3(fake, max_calls=1)
    t.extract("j1", ODD_JD, [])
    _, info = t.extract("j2", ODD_JD + "\n- Thêm một dòng", [])
    assert info["status"] == "over_budget" and len(fake.calls) == 1


def test_timeout_is_unavailable_not_exception():
    def slow(request):
        raise httpx.ReadTimeout("chậm")

    client = GeminiClient("k", CFG.endpoint, httpx.Client(transport=httpx.MockTransport(slow)))
    t = Tier3(client, MemoryStore(), TAX, Profile(("m",), 0.1), CFG)
    added, info = t.extract("j", ODD_JD, [])
    assert added == [] and info["errors"] == ["m:timeout"]


# ---- AC: JD lạ vẫn ra ≥ 3 kỹ năng hợp lệ (qua phễu đầy đủ của /jd/parse) ----------------------
def test_ac_odd_jd_gets_three_valid_skills(labeler):
    import dataclasses

    base = parse_jd(ODD_JD, labeler, TAX, Analyzer())
    n_base = len(base["skills"])
    fake = FakeGemini()
    with_llm = dataclasses.replace(labeler, tier3=_tier3(fake))
    r = parse_jd(ODD_JD, with_llm, TAX, Analyzer())
    assert n_base < CFG.min_skills  # JD lạ thật: từ điển (Tầng 1) bắt < 3 kỹ năng
    assert len(r["skills"]) >= 3
    assert all(s["skill_id"] in TAX._by_id for s in r["skills"])
    llm_rows = [s for s in r["skills"] if s["extractor"] == "llm"]
    assert llm_rows and r["llm"]["status"] == "called"
    assert any(w["code"] == "llm_added" for w in r["warnings"])


def test_parse_without_key_reports_off(labeler):
    r = parse_jd(ODD_JD, labeler, TAX, Analyzer())
    assert r["llm"]["status"] == "off"


def test_from_env_without_key_is_none(monkeypatch):
    from skillkit.llm.gateway import from_env

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert from_env(TAX) is None


# ---- EN-05: latency_ms (migration 0048) ------------------------------------------------------
def test_latency_recorded_for_call_and_cache_hit():
    fake, store = FakeGemini(), MemoryStore()
    _tier3(fake, store=store).extract("j", ODD_JD, [])
    _tier3(fake, store=store).extract("j2", ODD_JD, [])
    assert [r[-1] for r in store.rows] == [False, True]
    assert all(isinstance(ms, int) and ms >= 0 for ms in store.latencies)


class _UndefinedColumn(Exception):
    pass


_UndefinedColumn.__name__ = "UndefinedColumn"


class _FakeDb(UsageWriter):
    """_run như PgStore / ExplainDB: lỗi cột latency_ms → False (UsageWriter ghi lại kiểu cũ)."""

    def __init__(self, has_column: bool):
        self.has_column, self.sql = has_column, []

    def _run(self, sql, params, fetch=False):
        try:
            if "latency_ms" in sql and not self.has_column:
                raise _UndefinedColumn('column "latency_ms" of relation "llm_usage" does not exist')
            self.sql.append((sql, params))
        except Exception as e:  # noqa: BLE001
            if self._missing_latency(e):
                return False
        return None


def test_usage_writer_with_and_without_latency_column():
    new = _FakeDb(has_column=True)
    new._write_usage("explain", "m", 10, 2, 0.1, False, 850)
    assert "latency_ms" in new.sql[0][0] and new.sql[0][1][-1] == 850

    old = _FakeDb(has_column=False)  # DB chưa chạy 0048: không mất dòng chi phí
    old._write_usage("explain", "m", 10, 2, 0.1, False, 850)
    old._write_usage("explain", "m", 5, 1, 0.05, True, 3)
    assert len(old.sql) == 2 and all("latency_ms" not in q for q, _ in old.sql)
    assert old.sql[0][1] == ("explain", "m", 10, 2, 0.1, False)
    assert old._latency_col is False and _FakeDb._latency_col is True  # chỉ instance đó
