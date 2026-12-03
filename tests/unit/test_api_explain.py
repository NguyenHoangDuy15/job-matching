"""S7-D02: POST /explain — quyền, 2 tầng cache (RAM + app.explanations), giới hạn lượt gọi Gemini,
bản cho HR, 3 kiểu gap đã lưu. Supabase + Gemini giả (không mạng)."""

from __future__ import annotations

import httpx
import pytest

from api import explain as explain_api
from api.main import app
from explain.evidence import items_from_stored, table_from_stored
from explain.explainer import load_explain_config, template
from explain.guard import Guard
from explain.store import MemoryExplainDB
from skillkit.levels.pipeline import SKILLS_YAML
from skillkit.matcher import SkillMatcher
from skillkit.taxonomy import load_taxonomy
from tests.unit import test_api_match as _m
from tests.unit.test_api_cv import token

make_client = _m.make_client
TAX = load_taxonomy(SKILLS_YAML)
GUARD = Guard(SkillMatcher(TAX), TAX, load_explain_config())

TOPN_GAP = {
    "matched": [
        {"skill_id": "python", "skill": "Python", "level": "required", "via": None,
         "relation": "exact", "evidence": "strong"},
        {"skill_id": "sql", "skill": "SQL", "level": "required", "via": None,
         "relation": "exact", "evidence": "listed"},
    ],
    "missing": [{"skill_id": "spark", "skill": "Apache Spark", "level": "required"}],
}  # fmt: skip
CV_TEXT = "Nguyễn Văn A, a@b.com — dùng Python 5 năm ở công ty X"
HR_GAP = {
    "strong": [{"skill_id": "python", "name": "Python", "level": "required", "cv_skill": "python",
                "relation": "exact", "evidence_level": "strong", "evidence": CV_TEXT}],
    "weak": [{"skill_id": "postgresql", "name": "PostgreSQL", "level": "preferred",
              "cv_skill": "mysql", "relation": "sibling", "evidence_level": "strong",
              "evidence": CV_TEXT}],
    "missing": [{"skill_id": "spark", "name": "Apache Spark", "level": "required"}],
}  # fmt: skip


def inp(gap=TOPN_GAP, audience="seeker", **kw):
    return {"kind": "seeker_topn" if audience == "seeker" else "hr_rank", "audience": audience,
            "gap": gap, "score": 82.5, "cv_years": 5, "cv_hash": "aa" * 32, "jd_hash": "bb" * 32,
            "job_title": "Data Engineer", "years_exp_min": 3, "seniority": "unknown",
            **kw}  # fmt: skip


SEEKER_OUT = {
    "fit": "Bạn có 5 năm kinh nghiệm, đủ mức 3 năm tin yêu cầu, và CV có bằng chứng dùng Python.",
    "improve": "SQL mới chỉ được liệt kê, nên ghi rõ vào Kinh nghiệm; Apache Spark là kỹ năng "
    "bắt buộc mà CV chưa thể hiện.",
    "mentions": [{"skill_id": "python", "claim": "has"}, {"skill_id": "sql", "claim": "partial"},
                 {"skill_id": "spark", "claim": "missing"}],
}  # fmt: skip
HR_OUT = {
    "fit": "Ứng viên có 5 năm kinh nghiệm, đủ mức 3 năm tin yêu cầu, và CV có bằng chứng dùng "
    "Python.",
    "improve": "Apache Spark là kỹ năng bắt buộc mà CV chưa thể hiện, nên hỏi thêm khi phỏng vấn.",
    "mentions": [{"skill_id": "python", "claim": "has"}, {"skill_id": "spark", "claim": "missing"}],
}  # fmt: skip


class Supa(_m.FakeSupabase):
    def __init__(self, payload=None, error=None):
        super().__init__()
        self.payload, self.error, self.rpcs = payload, error, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "get_explain_input":
            self.rpcs.append(request.content)
            assert request.headers["authorization"].startswith("Bearer ")  # JWT người gọi
            if self.error:
                return httpx.Response(self.error[0], json={"code": self.error[1], "message": "x"})
            return httpx.Response(200, json=self.payload)
        return super().handler(request)


class Gemini:
    def __init__(self, outputs):
        self.outputs, self.prompts = list(outputs), []

    def generate_json(self, model, prompt, schema, gen, timeout):
        self.prompts.append(prompt)
        return self.outputs.pop(0), {"input": 100, "output": 20}


@pytest.fixture
def setup(make_client):
    def _make(payload=None, outputs=(), error=None, client=True):
        supa = Supa(payload if payload is not None else inp(), error)
        c, _ = make_client(fake=supa)
        gem = Gemini(outputs) if client else None
        db = MemoryExplainDB()
        app.state.explain_parts = (TAX, GUARD, gem, db)
        explain_api.lru.clear()
        for lim in (explain_api.user_limiter, explain_api.server_limiter,
                    explain_api.request_limiter):  # fmt: skip
            lim._hits.clear()
        return c, supa, gem, db

    yield _make
    if hasattr(app.state, "explain_parts"):
        delattr(app.state, "explain_parts")


def post(c, role="seeker", request_id=77, rank=1):
    return c.post("/explain", json={"request_id": request_id, "rank": rank},
                  headers={"Authorization": f"Bearer {token(user_role=role)}"})  # fmt: skip


def test_first_call_llm_then_memory_then_db_cache(setup):
    c, supa, gem, db = setup(outputs=[SEEKER_OUT])
    r = post(c)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["source"] == "llm" and b["cached"] is False and b["audience"] == "seeker"
    assert (
        b["text"].startswith("Bạn có 5 năm")
        and b["prompt_version"] == load_explain_config()["prompt_version"]
    )
    assert "total;dur=" in r.headers["server-timing"]
    assert len(db.rows) == 1 and [u[4] for u in db.usage_rows] == [False]
    r2 = post(c)  # lần 2: RAM, không gọi Supabase / Gemini
    assert r2.json()["cache"] == "memory" and r2.json()["text"] == b["text"]
    assert len(supa.rpcs) == 1 and len(gem.prompts) == 1
    assert "lru;dur=" in r2.headers["server-timing"]
    explain_api.lru.clear()  # server khởi động lại / instance khác: cache DB
    r3 = post(c).json()
    assert r3["source"] == "cache" and r3["cache"] == "db" and len(gem.prompts) == 1
    assert len(supa.rpcs) == 2 and [u[4] for u in db.usage_rows] == [False, True]
    assert all(isinstance(ms, int) and ms >= 0 for ms in db.latencies)  # EN-05: latency_ms (0048)


def test_memory_cache_is_per_user(setup):
    c, supa, gem, _ = setup(outputs=[SEEKER_OUT])
    post(c)
    other = c.post("/explain", json={"request_id": 77, "rank": 1},
                   headers={"Authorization": f"Bearer {token(sub='someone-else')}"})  # fmt: skip
    assert other.json()["cache"] == "db"  # người khác vẫn phải qua RPC kiểm quyền
    assert len(supa.rpcs) == 2


def test_hr_audience_and_no_cv_text_sent(setup):
    wrong = {**HR_OUT, "fit": "Bạn có 5 năm kinh nghiệm và CV có bằng chứng dùng Python."}
    c, _, gem, _ = setup(payload=inp(HR_GAP, "hr"), outputs=[wrong, HR_OUT])
    b = post(c, role="hr").json()
    assert b["audience"] == "hr" and b["source"] == "llm" and b["text"].startswith("Ứng viên")
    assert "NHÀ TUYỂN DỤNG" in gem.prompts[0] and "wrong_audience" in gem.prompts[1]
    assert all(CV_TEXT not in p and "a@b.com" not in p for p in gem.prompts)
    assert CV_TEXT not in str(b)


@pytest.mark.parametrize(("error", "status", "code"), [
    ((400, "P0002"), 404, "not_found"),
    ((403, "42501"), 403, "forbidden"),
    ((500, "XX000"), 502, "supabase_error"),
])  # fmt: skip
def test_rpc_errors(setup, error, status, code):
    c, _, gem, _ = setup(error=error)
    r = post(c)
    assert r.status_code == status and r.json()["error"] == code
    assert gem.prompts == []


def test_old_result_without_gap_is_409(setup):
    c, *_ = setup(payload=inp(gap=None))
    assert post(c).status_code == 409


def test_busy_falls_back_to_template_not_memoized(setup):
    c, _, gem, _ = setup(outputs=[SEEKER_OUT])
    for _ in range(explain_api.SERVER_LLM_PER_MIN):  # cả server hết lượt
        explain_api.server_limiter.check("gemini", explain_api.SERVER_LLM_PER_MIN)
    b = post(c).json()
    assert b["source"] == "template" and b["reason"] == "busy" and gem.prompts == []
    explain_api.server_limiter._hits.clear()
    assert post(c).json()["source"] == "llm"  # câu mẫu không nhớ: lần sau có câu LLM


def test_no_key_or_no_skills_gives_template(setup):
    c, *_ = setup(client=False)
    assert post(c).json()["reason"] == "no_key"
    c, _, gem, _ = setup(payload=inp(gap={"matched": [], "missing": []}), outputs=[SEEKER_OUT])
    b = post(c).json()
    assert b["source"] == "template" and b["reason"] == "no_skills" and gem.prompts == []


def test_validation_and_auth(setup):
    c, *_ = setup()
    assert c.post("/explain", json={"request_id": 1, "rank": 1}).status_code == 401
    r = c.post("/explain", json={"request_id": 0, "rank": 1},
               headers={"Authorization": f"Bearer {token()}"})  # fmt: skip
    assert r.status_code == 422


# ---- 3 kiểu gap đã lưu → bảng ------------------------------------------------------------------
def test_topn_gap_groups_and_via_slug():
    gap = {"matched": [*TOPN_GAP["matched"],
                       {"skill_id": "postgresql", "skill": "PostgreSQL", "level": "preferred",
                        "via": "MySQL", "relation": "sibling", "evidence": "strong"}],
           "missing": TOPN_GAP["missing"]}  # fmt: skip
    t = table_from_stored(gap, job_title="x", score=80, cv_years=2, required_years=1, tax=TAX)
    g = {r.id: (r.group, r.via_id) for r in t.rows}
    assert g == {"python": ("strong", None), "sql": ("weak", None),
                 "postgresql": ("weak", "mysql"), "spark": ("missing", None)}  # fmt: skip


def test_hr_gap_drops_cv_text_and_keeps_via():
    items = items_from_stored(HR_GAP, TAX)
    assert all("cv_snippet" not in it and it.get("evidence") != CV_TEXT for it in items)
    t = table_from_stored(HR_GAP, job_title="x", score=80, cv_years=5, required_years=3, tax=TAX)
    assert t.row("postgresql").via == "MySQL" and CV_TEXT not in str(t.as_prompt_dict())


def test_single_jd_items_pass_through_without_cv_snippet():
    gap = {"items": [{"skill_id": "python", "skill": "Python", "level": "required",
                      "group": "strong", "cv_snippet": {"text": CV_TEXT}}]}  # fmt: skip
    assert "cv_snippet" not in items_from_stored(gap, TAX)[0]


@pytest.mark.parametrize("gap", [TOPN_GAP, HR_GAP, {"matched": [], "missing": []}])
def test_hr_template_passes_guard(gap):
    t = table_from_stored(gap, job_title="x", score=70, cv_years=1, required_years=3, tax=TAX)
    out = template(t, "hr")
    r = GUARD.check(out, t, "hr")
    assert r.ok, (out, r.violations)
    assert "bạn" not in (out["fit"] + out["improve"]).casefold().split()


def test_bypass_memory_still_checks_permission(setup):
    c, supa, gem, _ = setup(outputs=[SEEKER_OUT])
    post(c)
    r = c.post("/explain", json={"request_id": 77, "rank": 1, "bypass_memory": True},
               headers={"Authorization": f"Bearer {token()}"})  # fmt: skip
    assert r.json()["cache"] == "db" and len(supa.rpcs) == 2 and len(gem.prompts) == 1
