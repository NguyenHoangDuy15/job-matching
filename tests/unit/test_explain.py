"""S7-D01 (US-30): giải thích có kiểm duyệt. AC #569 "0 kỹ năng bịa trên 30 mẫu" — ở đây kiểm từng
lớp của Guard, câu mẫu luôn đạt, luồng gọi lại / cache / rơi về câu mẫu. Gemini giả, không mạng."""

from __future__ import annotations

import json

import httpx
import pytest

from explain.evidence import Row, build_table, trim
from explain.explainer import Explainer, load_explain_config, polish, template
from explain.guard import Guard
from explain.prompt import build_prompt, response_schema
from skillkit.levels.pipeline import SKILLS_YAML
from skillkit.llm.gateway import GeminiClient, LlmError, MemoryStore, load_llm_config
from skillkit.matcher import SkillMatcher
from skillkit.taxonomy import load_taxonomy

TAX = load_taxonomy(SKILLS_YAML)
CFG = load_explain_config()
GUARD = Guard(SkillMatcher(TAX), TAX, CFG)


def item(sid, name, level, group, via=None, via_skill=None, ev=None, jd=None, share=None):
    return {
        "skill_id": sid,
        "skill": name,
        "level": level,
        "group": group,
        "via": via,
        "via_skill": via_skill,
        "evidence": ev,
        "jd_snippet": {"text": jd} if jd else None,
        "cv_snippet": {"text": "CV: email a@b.com, 0912345678"},
        "market_share": {"share": share, "family": "Backend", "family_id": 1}
        if share is not None
        else None,
    }


GAP = {
    "items": [
        item("kafka", "Kafka", "preferred", "missing", jd="Ưu tiên Kafka, Docker"),
        item("java", "Java", "required", "strong", ev="strong", jd="Thành thạo Java", share=0.6),
        item("spring_boot", "Spring Boot", "required", "weak", ev="listed"),
        item(
            "postgresql",
            "PostgreSQL",
            "preferred",
            "weak",
            via="mysql",
            via_skill="MySQL",
            ev="strong",
        ),
    ]
}
TABLE = build_table(GAP, job_title="Java Backend", score=82.4, cv_years=2.5, required_years=2)
GOOD = {
    "fit": "Bạn có 2,5 năm kinh nghiệm, đủ mức 2 năm tin yêu cầu, và CV có bằng chứng dùng Java.",
    "improve": "Spring Boot mới chỉ được liệt kê, nên ghi rõ vào Kinh nghiệm; Kafka là kỹ năng "
    "ưu tiên mà CV chưa thể hiện.",
    "mentions": [
        {"skill_id": "java", "claim": "has"},
        {"skill_id": "spring_boot", "claim": "partial"},
        {"skill_id": "kafka", "claim": "missing"},
    ],
}


def codes(out, table=TABLE):
    return {v.code for v in GUARD.check(out, table).violations}


# ---- bảng bằng chứng + prompt ----------------------------------------------------------------
def test_table_order_numbers_and_no_cv_text():
    assert [r.id for r in TABLE.rows] == ["java", "spring_boot", "postgresql", "kafka"]
    assert TABLE.score == 82 and TABLE.row("postgresql").via_id == "mysql"
    assert {
        "2.5",
        "2",
        "60",
    } <= TABLE.numbers() and "82" not in TABLE.numbers()  # S7-D06: không nhắc điểm
    assert TABLE.as_prompt_dict()["muc_do_phu_hop"] == "cao" and "82" not in build_prompt(
        TABLE, 420
    )
    prompt = build_prompt(TABLE, 420)
    assert "a@b.com" not in prompt and "0912345678" not in prompt  # không gửi đoạn trích CV
    assert "Thành thạo Java" in prompt  # đoạn trích JD công khai: có
    assert TABLE.digest("v1") == TABLE.digest("v1") != TABLE.digest("v2")


def test_schema_enum_is_exactly_the_table():
    sid = response_schema(TABLE)["properties"]["mentions"]["items"]["properties"]["skill_id"]
    assert sid["enum"] == sorted(TABLE.ids())


def test_trim_caps_each_group_required_first():
    rows = [
        Row(f"s{i}", f"S{i}", "preferred" if i < 3 else "required", "missing") for i in range(6)
    ]
    t = trim(TABLE.__class__("x", 50, None, None, tuple(rows)), {"missing": 2})
    assert [r.id for r in t.rows] == ["s3", "s4"] and t.dropped == 4


# ---- Guard -----------------------------------------------------------------------------------
def test_clean_output_passes():
    r = GUARD.check(GOOD, TABLE)
    assert r.ok, r.violations
    assert set(r.detected) == {"java", "spring_boot", "kafka"}


@pytest.mark.parametrize(
    ("out", "code"),
    [
        (
            {**GOOD, "fit": GOOD["fit"][:-1] + " và Docker."},
            "fabricated_skill",
        ),  # có trong trich_jd
        ({**GOOD, "mentions": [{"skill_id": "docker", "claim": "has"}]}, "unknown_mention"),
        ({**GOOD, "mentions": [{"skill_id": "kafka", "claim": "has"}]}, "claim_mismatch"),
        ({**GOOD, "mentions": [{"skill_id": "spring_boot", "claim": "has"}]}, "claim_mismatch"),
        ({**GOOD, "fit": "CV có bằng chứng dùng Java và Kafka."}, "missing_in_fit"),
    ],
)
def test_fabrication_is_caught(out, code):
    r = GUARD.check(out, TABLE)
    assert code in {v.code for v in r.fabricated}


def test_via_skill_may_be_named():
    out = {
        **GOOD,
        "fit": "CV có bằng chứng dùng Java; PostgreSQL được tính qua MySQL.",
        "mentions": GOOD["mentions"] + [{"skill_id": "postgresql", "claim": "partial"}],
    }
    assert GUARD.check(out, TABLE).ok


@pytest.mark.parametrize(
    ("patch", "code"),
    [
        ({"fit": "Bạn thành thạo Java."}, "banned_phrase"),
        ({"improve": "Bạn không biết Kafka."}, "banned_phrase"),
        ({"fit": "Bạn có 5 năm làm Java."}, "number_not_in_table"),
        ({"improve": "Kafka là kỹ năng bắt buộc mà CV chưa thể hiện."}, "level_mismatch"),
        ({"improve": "Nên ghi rõ spring_boot vào Kinh nghiệm."}, "slug_in_text"),
        ({"fit": "CV có Java. " * 4}, "too_many_sentences"),
        ({"fit": "Java " * 120}, "too_long"),
        ({"improve": "Liên hệ a@b.com để bổ sung Kafka."}, "pii"),
        ({"fit": ""}, "schema"),
    ],
)
def test_form_rules(patch, code):
    assert code in codes({**GOOD, **patch})


def test_too_many_skills_in_one_part():
    t = build_table(
        {
            "items": [
                item(s, n, "required", "missing")
                for s, n in [
                    ("docker", "Docker"),
                    ("kafka", "Kafka"),
                    ("redis", "Redis"),
                    ("aws", "AWS"),
                    ("git", "Git"),
                ]
            ]
        },
        job_title="x",
        score=50,
        cv_years=None,
        required_years=None,
    )
    out = {
        "fit": "Điểm dựa trên nội dung CV.",
        "improve": "Docker, Kafka, Redis, AWS và Git là kỹ năng bắt buộc mà CV chưa thể hiện.",
        "mentions": [],
    }
    assert "too_many_skills" in codes(out, t)


def test_years_claim_direction():
    short = build_table(GAP, job_title="x", score=60, cv_years=1.5, required_years=3)
    bad = {**GOOD, "fit": "Bạn có 1,5 năm kinh nghiệm, đáp ứng mức 3 năm tin yêu cầu."}
    ok = {**GOOD, "fit": "Bạn có 1,5 năm kinh nghiệm, chưa đủ mức 3 năm tin yêu cầu."}
    near = {**GOOD, "fit": "Bạn có 1,5 năm kinh nghiệm, gần đạt mức 3 năm tin yêu cầu."}
    assert "years_claim" in codes(bad, short)
    assert "years_claim" not in codes(ok, short) | codes(near, short)
    assert "years_claim" in codes({**GOOD, "fit": "Bạn chưa đủ mức 2 năm tin yêu cầu."})


def test_unknown_tech_term_is_warning_only():
    r = GUARD.check({**GOOD, "fit": GOOD["fit"][:-1] + " cùng Zorblex."}, TABLE)
    assert r.ok and any(w.code == "unknown_term" for w in r.warnings)


def test_polish_fixes_form_only():
    out = polish({**GOOD, "fit": "Bạn có 2.5 năm, mức 2.0 năm; dùng java và spring_boot."}, TABLE)
    assert out["fit"] == "Bạn có 2,5 năm, mức 2 năm; dùng Java và Spring Boot."


@pytest.mark.parametrize(
    "gap",
    [
        GAP,
        {"items": []},
        {"items": [item("kafka", "Kafka", "required", "missing")]},
        {"items": [item("spring_boot", "Spring Boot", "required", "weak", ev="listed")]},
        {
            "items": [
                item(
                    "java",
                    "Java",
                    "required",
                    "strong",
                    via="spring_boot",
                    via_skill="Spring Boot",
                    ev="strong",
                )
            ]
            * 1
            + [
                item(s, s.title(), "required", "strong", ev="strong")
                for s in ("git", "redis", "aws")
            ]
        },
    ],
)
@pytest.mark.parametrize("years", [(None, None), (1, 3), (4, 2)])
def test_template_always_passes_guard(gap, years):
    t = build_table(gap, job_title="x", score=70, cv_years=years[0], required_years=years[1])
    r = GUARD.check(template(t), t)
    assert r.ok, (template(t), r.violations)


# ---- Explainer -------------------------------------------------------------------------------
class FakeClient:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.prompts = []

    def generate_json(self, model, prompt, schema, gen, timeout):
        self.prompts.append(prompt)
        o = self.outputs.pop(0)
        if isinstance(o, Exception):
            raise o
        return o, {"input": 100, "output": 20}


def make(outputs, cfg=None):
    client = FakeClient(outputs)
    store = MemoryStore()
    ex = Explainer(
        client, store, GUARD, {**CFG, "max_per_group": None, **(cfg or {})}, load_llm_config()
    )
    return ex, client, store


def test_llm_ok_then_cache_hit():
    ex, client, store = make([GOOD])
    e = ex.explain(TABLE)
    assert e.source == "llm" and e.text.startswith("Bạn có 2,5 năm") and len(client.prompts) == 1
    e2 = ex.explain(TABLE)
    assert e2.source == "cache" and len(client.prompts) == 1
    assert [r[4] for r in store.rows] == [False, True]  # ops.llm_usage: gọi, trúng cache


def test_rejected_then_retry_with_feedback():
    bad = {**GOOD, "fit": "Bạn có kinh nghiệm Java và Docker."}
    ex, client, _ = make([bad, GOOD])
    e = ex.explain(TABLE)
    assert e.source == "llm" and [a["status"] for a in e.attempts] == ["rejected", "ok"]
    assert e.attempts[0]["fabricated"] and "fabricated_skill" in client.prompts[1]


def test_still_bad_or_errors_fall_back_to_template_never_cached():
    bad = {**GOOD, "mentions": [{"skill_id": "kafka", "claim": "has"}]}
    ex, _, store = make([bad, bad])
    e = ex.explain(TABLE)
    assert (
        e.source == "template"
        and GUARD.check({"fit": e.fit, "improve": e.improve, "mentions": e.mentions}, TABLE).ok
    )
    assert store.cache == {}
    ex, client, _ = make([LlmError("http_503"), GOOD])  # quá tải tạm thời: thử lại
    assert ex.explain(TABLE).source == "llm" and len(client.prompts) == 2
    ex, client, _ = make([LlmError("timeout")])
    assert ex.explain(TABLE).source == "template" and len(client.prompts) == 1


def test_no_retry_when_budget_spent():
    ticks = iter([0.0, 0.0, 3.0, 3.0, 3.0, 3.0])
    ex, client, _ = make([{**GOOD, "fit": "Java và Docker."}, GOOD])
    ex.clock = lambda: next(ticks)
    e = ex.explain(TABLE)
    assert e.source == "template" and len(client.prompts) == 1
    assert e.attempts[-1]["status"] == "no_time"


def test_no_key_means_template():
    ex = Explainer(None, MemoryStore(), GUARD, CFG, load_llm_config())
    assert ex.explain(TABLE).source == "template"


def test_explainer_checks_against_trimmed_table():
    ex, client, _ = make([GOOD, GOOD], {"max_per_group": {"strong": 1, "weak": 1, "missing": 0}})
    e = ex.explain(TABLE)  # Kafka bị cắt khỏi bảng gửi LLM → câu nhắc Kafka không được hiện
    assert e.source == "template" and "Kafka" not in e.text
    assert '"kafka"' not in client.prompts[0].split("BẢNG BẰNG CHỨNG:")[1]


# ---- gateway: object JSON + purpose -----------------------------------------------------------
def test_gateway_generate_json_returns_object():
    body = {
        "candidates": [{"content": {"parts": [{"text": json.dumps(GOOD)}]}}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
    }
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    c = GeminiClient("k", load_llm_config().endpoint, http)
    out, u = c.generate_json("m", "p", {}, {}, 1)
    assert out == GOOD and u == {"input": 10, "output": 5}
    assert c.generate("m", "p", {}, {}, 1)[0] == []  # Tầng 3 vẫn chỉ nhận mảng


# ---- S7-D06: luật lời khuyên ----------------------------------------------------------------
VIA_GAP = {"items": [
    item("java", "Java", "required", "strong", ev="strong"),
    item("hibernate", "Hibernate", "required", "weak", via="java", via_skill="Java", ev="strong"),
    item("kafka", "Kafka", "required", "missing"),
]}  # fmt: skip


@pytest.mark.parametrize(("improve", "code", "ok"), [
    ("Nên bổ sung Kafka vào CV.", "unconditional_add", False),
    ("Kafka là kỹ năng bắt buộc CV chưa thể hiện, bổ sung nếu bạn đã dùng thật.", None, True),
    ("Kafka là kỹ năng bắt buộc mà CV chưa thể hiện.", None, True),
    ("Nên ghi rõ Hibernate vào Kinh nghiệm.", "via_as_owned", False),
    ("Nếu đã dùng Hibernate, hãy ghi rõ vào Kinh nghiệm.", None, True),
])  # fmt: skip
def test_advice_rules(improve, code, ok):
    t = build_table(VIA_GAP, job_title="x", score=60, cv_years=None, required_years=None)
    out = {"fit": "CV có bằng chứng dùng Java.", "improve": improve, "mentions": []}
    r = GUARD.check(out, t)
    assert (code in {v.code for v in r.violations}) if code else r.ok, r.violations
    if ok:
        assert r.ok


def test_hr_may_suggest_without_if():
    t = build_table(VIA_GAP, job_title="x", score=60, cv_years=None, required_years=None)
    out = {
        "fit": "CV có bằng chứng dùng Java.",
        "improve": "Nên hỏi thêm về Kafka khi phỏng vấn, vì CV chưa thể hiện.",
        "mentions": [],
    }
    assert GUARD.check(out, t, "hr").ok


@pytest.mark.parametrize(
    "phrase",
    [
        "Bạn đạt 60 điểm phù hợp.",
        "React là kỹ năng bắt buộc chưa rõ.",
        "CV có Java cho vị trí bắt buộc.",
    ],
)
def test_new_banned_phrases(phrase):
    t = build_table(VIA_GAP, job_title="x", score=60, cv_years=None, required_years=None)
    r = GUARD.check(
        {"fit": phrase, "improve": "Kafka là kỹ năng mà CV chưa thể hiện.", "mentions": []}, t
    )
    assert not r.ok


def test_strong_skill_allowed_in_improve_for_results_or_as_via():
    t = build_table(VIA_GAP, job_title="x", score=60, cv_years=None, required_years=None)
    base = {"fit": "CV có bằng chứng dùng Java.", "mentions": []}
    ok1 = {**base, "improve": "Có thể ghi thêm kết quả cụ thể khi dùng Java (quy mô, con số)."}
    ok2 = {**base, "improve": "Nếu đã dùng Hibernate (tính qua Java), hãy ghi rõ vào Dự án."}
    bad = {**base, "improve": "Nên bổ sung Java vào CV."}
    assert GUARD.check(ok1, t).ok and GUARD.check(ok2, t).ok
    # Java trong TABLE không phải điểm tựa "khớp qua" của kỹ năng nào → khuyên bổ sung là sai
    assert "strong_in_improve" in {v.code for v in GUARD.check(bad, TABLE).violations}


def test_missing_skill_said_listed_is_caught():
    t = build_table(VIA_GAP, job_title="x", score=60, cv_years=None, required_years=None)
    bad = {
        "fit": "CV có bằng chứng dùng Java.",
        "mentions": [],
        "improve": "Kafka mới chỉ được liệt kê, nên ghi rõ vào Kinh nghiệm nếu đã dùng.",
    }
    assert "missing_as_listed" in {v.code for v in GUARD.check(bad, t).violations}


# ---- S8: nói quá ở "fit" (explain-v8) --------------------------------------------------------
MISSING_REQ_GAP = {
    "items": [
        item("java", "Java", "required", "strong", ev="strong"),
        item("docker", "Docker", "required", "missing", jd="Yêu cầu Docker"),
    ]
}


@pytest.mark.parametrize(("fit", "overclaim"), [
    ("CV có bằng chứng dùng Java, đúng các kỹ năng bắt buộc của vị trí.", True),
    ("CV có bằng chứng dùng Java, đúng kỹ năng bắt buộc của vị trí.", True),
    ("CV có bằng chứng dùng Java, đáp ứng các kỹ năng bắt buộc.", True),
    ("CV có bằng chứng dùng Java, đáp ứng đúng yêu cầu của vị trí.", True),
    ("Bạn có kinh nghiệm dùng Java đúng như yêu cầu bắt buộc của tin.", True),
    ("CV có đầy đủ kỹ năng tin cần, gồm Java.", True),
    ("CV có bằng chứng dùng Java, là kỹ năng bắt buộc của tin.", False),
    ("Bạn có 3 năm kinh nghiệm, đáp ứng mức 2 năm tin yêu cầu, CV có bằng chứng dùng Java.", False),
    ("Bạn có 3 năm kinh nghiệm, đáp ứng yêu cầu 2 năm, và CV có bằng chứng dùng Java.", False),
])  # fmt: skip
def test_overclaim_when_required_skill_missing(fit, overclaim):
    t = build_table(MISSING_REQ_GAP, job_title="x", score=60, cv_years=3, required_years=2)
    out = {"fit": fit, "improve": "Docker là kỹ năng bắt buộc mà CV chưa thể hiện.",
           "mentions": [{"skill_id": "java", "claim": "has"},
                        {"skill_id": "docker", "claim": "missing"}]}  # fmt: skip
    assert ("overclaim" in codes(out, t)) is overclaim


def test_overclaim_allowed_when_nothing_required_missing():
    """Bảng không thiếu kỹ năng bắt buộc nào (Kafka thiếu chỉ là ưu tiên): câu đó đúng sự thật."""
    out = dict(GOOD, fit="CV có bằng chứng dùng Java, đúng các kỹ năng bắt buộc của vị trí.")
    assert "overclaim" not in codes(out)


def test_example_in_prompt_does_not_teach_overclaim():
    from explain.guard import _OVERCLAIM
    from explain.prompt import EXAMPLE_OUT, EXAMPLE_OUT_HR

    assert not _OVERCLAIM.search(EXAMPLE_OUT["fit"])
    assert not _OVERCLAIM.search(EXAMPLE_OUT_HR["fit"])


# ---- S8: ca HR điểm thấp (explain-v9) --------------------------------------------------------
def test_trim_prefers_hard_skills_over_soft_skills():
    """Kỹ năng mềm có % thị trường cao không được chiếm hết chỗ của kỹ năng chuyên môn."""
    rows = [
        Row("communication", "Giao tiếp", "required", "missing", market_pct=60),
        Row("english", "Tiếng Anh", "required", "missing", market_pct=55),
        Row("scala", "Scala", "required", "missing", market_pct=3),
        Row("csharp", "C#", "required", "missing", market_pct=12),
    ]
    t = trim(TABLE.__class__("x", 50, None, None, tuple(rows)), {"missing": 2})
    assert [r.id for r in t.rows] == ["csharp", "scala"]


ALL_MISSING_GAP = {
    "items": [
        item("communication", "Giao tiếp", "required", "missing"),
        item("english", "Tiếng Anh", "required", "missing"),
    ]
}


@pytest.mark.parametrize(("fit", "bad"), [
    ("Ứng viên có 4,5 năm kinh nghiệm, đủ mức 2 năm tin yêu cầu.", True),
    ("Ứng viên có 4,5 năm, nhưng CV chưa thể hiện kỹ năng bắt buộc nào của tin.", False),
    ("Ứng viên chưa hợp lắm vì phần lớn kỹ năng bắt buộc CV chưa thể hiện.", False),
])  # fmt: skip
def test_no_match_must_be_stated(fit, bad):
    t = build_table(ALL_MISSING_GAP, job_title="PM", score=67, cv_years=4.5, required_years=2)
    out = {"fit": fit, "improve": "Giao tiếp là kỹ năng bắt buộc mà CV chưa thể hiện.",
           "mentions": [{"skill_id": "communication", "claim": "missing"}]}  # fmt: skip
    assert ("no_match_unstated" in codes(out, t)) is bad


@pytest.mark.parametrize(("fit", "flag"), [
    ("CV có bằng chứng dùng Java, nhưng CV chưa thể hiện Kafka.", False),
    ("CV có bằng chứng dùng Java. Kafka là kỹ năng ưu tiên mà CV chưa thể hiện.", False),
    ("CV có bằng chứng dùng Java và Kafka.", True),                       # nhận vơ: vẫn chặn
    ("CV chưa thể hiện rõ Kafka.", True),                                 # tên nhóm khác: vẫn chặn
    ("CV chưa thể hiện Spring Boot nhưng có bằng chứng dùng Kafka.", True),  # "có" chen giữa
])  # fmt: skip
def test_missing_skill_named_negatively_in_fit(fit, flag):
    out = dict(GOOD, fit=fit)
    assert ("missing_in_fit" in codes(out)) is flag


# ---- S8: kỹ năng nhập nhằng có trong bảng (ca r03-2570, Guard 89/90) -------------------------
RUST_GAP = {
    "items": [
        item("rust", "Rust", "required", "missing", jd="Yêu cầu Rust"),
        item("java", "Java", "required", "strong", ev="strong", jd="Java"),
    ]
}
RUST_TABLE = build_table(
    RUST_GAP, job_title="Systems Engineer", score=60, cv_years=None, required_years=None
)


@pytest.mark.parametrize("fit, flag", [
    ("CV thể hiện tốt Rust.", True),                       # không có từ ngữ cảnh: trước đây lọt
    ("CV có bằng chứng dùng Java nhưng chưa thể hiện Rust.", False),
    ("CV có bằng chứng dùng Java.", False),
])  # fmt: skip
def test_ambiguous_skill_in_table_is_detected_without_context(fit, flag):
    out = {"fit": fit, "improve": "Nên ghi rõ kết quả dự án Java.", "mentions": []}
    assert ("missing_in_fit" in codes(out, RUST_TABLE)) is flag


def test_find_known_keeps_forms_and_ignores_skills_outside_known():
    m = SkillMatcher(TAX)
    assert "rust" not in m.skills("CV thể hiện tốt Rust.")
    assert [x.skill_id for x in m.find_known("CV thể hiện tốt Rust.", {"rust"})] == ["rust"]
    assert m.find_known("CV thể hiện tốt Rust.", {"java"}) == m.find("CV thể hiện tốt Rust.")
    assert not m.find_known("lớp gỉ rust trên thép", {"rust"})  # sai dạng chữ (forms: Rust)


@pytest.mark.parametrize("table", [TABLE, RUST_TABLE])
def test_last_resort_fallback_passes_guard(table, monkeypatch):
    """Câu mẫu hỏng (không xảy ra, có test riêng) → câu an toàn cuối cùng cũng phải qua Guard:
    trước S8 nó viết "Điểm phù hợp…", đúng cụm bị cấm."""
    import explain.explainer as mod

    monkeypatch.setattr(mod, "template", lambda t, a: {"fit": "x", "improve": "", "mentions": []})
    e = Explainer(None, MemoryStore(), GUARD, CFG, load_llm_config()).explain(table)
    assert e.source == "template"
    assert GUARD.check({"fit": e.fit, "improve": e.improve, "mentions": []}, table).ok
