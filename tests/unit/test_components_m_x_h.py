"""S4-D03: M (bắt buộc ×2, ưu tiên ×1), X, gộp H và chia lại trọng số khi thiếu thành phần."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from cvparser.profile import build_profile
from cvparser.redact import redact
from cvparser.sections import split_sections
from ranking.components import combine, load_ranker_config, m_score, x_score
from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
from skillkit.taxonomy import load_taxonomy


@pytest.fixture(scope="module")
def tax():
    return load_taxonomy(SKILLS_YAML)


# Ví dụ tính tay trong proposal dùng trọng số ranker-v1.1: test CÔNG THỨC (M, X, chia lại trọng
# số) cố định trên bộ này; trọng số đang dùng kiểm ở test_config_weights_v12.
V11 = {"K": 0.25, "M": 0.35, "E": 0.30, "X": 0.10}


@pytest.fixture(scope="module")
def cfg():
    import dataclasses

    return dataclasses.replace(load_ranker_config(), weights=dict(V11))


# Ví dụ tính tay trong proposal (tab "Kế hoạch thực thi", mục F5): CV Data Engineer 2 năm,
# JD Data Engineer (Middle) yêu cầu 3 năm.
PROPOSAL_JD = [
    ("python", "required"),
    ("sql", "required"),
    ("airflow", "required"),
    ("spark", "required"),
    ("kafka", "preferred"),
    ("aws", "preferred"),
]
PROPOSAL_CV = {"python": "strong", "sql": "strong", "airflow": "listed", "aws": "listed"}


def test_proposal_example_m_is_0_61(tax, cfg):
    """Σ r·b = 2 + 2 + 1,4 + 0 + 0 + 0,7 = 6,1; Σ r = 10 → M = 0,61."""
    m = m_score(PROPOSAL_JD, PROPOSAL_CV, tax, cfg)
    assert m.score == pytest.approx(0.61)
    assert [r.skill_id for r in m.missing] == ["spark", "kafka"]  # bắt buộc trước
    assert {r.skill_id for r in m.matched} == {"python", "sql", "airflow", "aws"}


def test_proposal_example_x_is_2_of_3():
    assert x_score(2, 3) == pytest.approx(2 / 3)


def test_proposal_example_h(tax, cfg):
    """K = 0,90 (BM25 cao hơn 90% tin), E = 0,57 theo ví dụ, M = 0,61, X = 0,67:
    H = 100 × (0,25·0,90 + 0,35·0,61 + 0,30·0,57 + 0,10·0,667) = 67,6."""
    m = m_score(PROPOSAL_JD, PROPOSAL_CV, tax, cfg).score
    h = combine({"K": 0.90, "M": m, "E": 0.57, "X": x_score(2, 3)}, cfg)
    assert h.h == 67.6
    assert h.missing == [] and sum(h.weights_used.values()) == pytest.approx(1.0)


# Ví dụ 78,9 điểm (Done của S4-D03): cùng JD Data Engineer (Middle, 3 năm) với ví dụ proposal, CV
# mạnh hơn. JD và CV là văn bản thật, chạy qua bộ gắn nhãn kỹ năng JD và bộ đọc hồ sơ CV.
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "ranking"
EXAMPLE_JD_YEARS = 3  # years_exp_min của tin (trường có cấu trúc từ nguồn)
EXAMPLE_K, EXAMPLE_E = 0.83, 0.59  # phân vị toàn kho, phụ thuộc kho tin nên cho sẵn như proposal


def _example_inputs():
    jd_text = (FIX / "jd_data_engineer_middle.txt").read_text(encoding="utf-8")
    labeler = SkillLabeler.default(with_model=False)
    jd = [(s.skill_id, s.level) for s in labeler.label_text("jd", jd_text)]
    red = redact((FIX / "cv_data_engineer_78_9.txt").read_text(encoding="utf-8"))
    profile = build_profile(red.text, split_sections(red.text), as_of=date(2026, 11, 17))
    return jd, profile


def test_example_78_9_extracted_inputs():
    """JD ra đúng bộ kỹ năng của ví dụ proposal; CV 5 năm, bằng chứng đúng như thiết kế."""
    jd, profile = _example_inputs()
    assert dict(jd) == {**dict(PROPOSAL_JD), "data_warehouse": "mentioned"}
    cv = {s.skill_id: s.evidence_level for s in profile.skills}
    assert {k: cv.get(k) for k in ("python", "sql", "airflow", "pyspark", "aws_s3", "kafka")} == {
        "python": "strong",
        "sql": "strong",
        "airflow": "strong",
        "pyspark": "strong",
        "aws_s3": "listed",
        "kafka": None,
    }
    assert profile.years_exp == 5.0


def test_example_78_9(tax, cfg):
    """M: Python, SQL, Airflow đúng kỹ năng (strong) 2+2+2; Spark qua kỹ năng con PySpark (strong)
    2; Kafka không có 0; AWS qua kỹ năng con S3 (listed) 0,7 → M = 8,7 / 10 = 0,87.
    X = min(1, 5 / 3) = 1. H = 100 × (0,25·0,83 + 0,35·0,87 + 0,30·0,59 + 0,10·1) = 78,9."""
    jd, profile = _example_inputs()
    cv = {s.skill_id: s.evidence_level for s in profile.skills}
    m = m_score(jd, cv, tax, cfg)
    assert m.score == pytest.approx(0.87)
    by_id = {r.skill_id: r for r in m.rows}
    assert (by_id["spark"].cv_skill, by_id["spark"].relation) == ("pyspark", "child")
    assert (by_id["aws"].cv_skill, by_id["aws"].credit) == ("aws_s3", pytest.approx(0.7))
    assert [r.skill_id for r in m.missing] == ["kafka"]
    x = x_score(profile.years_exp, EXAMPLE_JD_YEARS)
    assert x == 1.0
    h = combine({"K": EXAMPLE_K, "M": m.score, "E": EXAMPLE_E, "X": x}, cfg)
    assert h.h == 78.9 and h.missing == []


def test_required_counts_twice_preferred(tax, cfg):
    req = m_score([("python", "required"), ("aws", "preferred")], {"python": "strong"}, tax, cfg)
    pref = m_score([("python", "required"), ("aws", "preferred")], {"aws": "strong"}, tax, cfg)
    assert req.score == pytest.approx(2 / 3) and pref.score == pytest.approx(1 / 3)


def test_mentioned_skills_ignored_and_no_skills_gives_none(tax, cfg):
    assert m_score([("python", "mentioned")], {"python": "strong"}, tax, cfg) is None
    assert m_score([], {"python": "strong"}, tax, cfg) is None


def test_evidence_weights(tax, cfg):
    jd = [("python", "required")]
    assert m_score(jd, {"python": "strong"}, tax, cfg).score == 1.0
    assert m_score(jd, {"python": "listed"}, tax, cfg).score == pytest.approx(0.7)
    assert m_score(jd, {"python": "user_added"}, tax, cfg).score == pytest.approx(0.7)
    assert m_score(jd, {}, tax, cfg).score == 0.0  # CV không có kỹ năng: M = 0, không None


def test_tree_child_parent_sibling(tax, cfg):
    # JD Java, CV Spring Boot (con) → đủ điểm
    child = m_score([("java", "required")], {"spring_boot": "strong"}, tax, cfg)
    assert child.score == 1.0 and child.rows[0].relation == "child"
    # JD Spring Boot, CV chỉ có Java (cha) → 0,5
    parent = m_score([("spring_boot", "required")], {"java": "strong"}, tax, cfg)
    assert parent.score == pytest.approx(0.5) and parent.rows[0].relation == "parent_only"
    # JD Spring Boot, CV Hibernate (anh em cùng cha Java cấp 2) → 0,3
    sib = m_score([("spring_boot", "required")], {"hibernate": "strong"}, tax, cfg)
    assert sib.score == pytest.approx(0.3) and sib.rows[0].relation == "sibling"
    # JD Python, CV Java: cùng nhóm cấp 1 "lập trình" nhưng KHÔNG tính
    assert m_score([("python", "required")], {"java": "strong"}, tax, cfg).score == 0.0


def test_best_relation_wins(tax, cfg):
    """CV có cả kỹ năng đúng (listed) và kỹ năng cha (strong): lấy điểm cao nhất."""
    m = m_score(
        [("spring_boot", "required")], {"spring_boot": "listed", "java": "strong"}, tax, cfg
    )
    assert m.score == pytest.approx(0.7) and m.rows[0].relation == "exact"


def test_adding_a_required_skill_never_lowers_m(tax, cfg):
    """Tính chất: CV thêm một kỹ năng JD yêu cầu thì M không giảm."""
    before = m_score(PROPOSAL_JD, PROPOSAL_CV, tax, cfg).score
    after = m_score(PROPOSAL_JD, {**PROPOSAL_CV, "spark": "listed"}, tax, cfg).score
    assert after > before


def test_duplicate_jd_skill_counted_once(tax, cfg):
    m = m_score([("python", "required"), ("python", "required")], {"python": "strong"}, tax, cfg)
    assert m.score == 1.0 and len(m.rows) == 1


@pytest.mark.parametrize(
    ("cv", "jd", "expected"),
    [(2, 3, 2 / 3), (5, 3, 1.0), (0, 2, 0.0), (2, None, None), (2, 0, None), (None, 3, None)],
)
def test_x_score(cv, jd, expected):
    got = x_score(cv, jd)
    assert got == (pytest.approx(expected) if expected is not None else None)


@pytest.mark.parametrize(
    ("cv", "jd", "seniority", "expected"),
    [
        (4, 3, "lead", 4 / 6),  # S4-D06: tin Lead ghi 3 năm, sàn cấp lead 6 năm
        (4, 4, "manager", 4 / 8),  # CTO / Manager: sàn 8 năm
        (4, 7, "lead", 4 / 7),  # tin ghi cao hơn sàn: giữ số năm tin ghi
        (4, None, "lead", 4 / 6),  # tin Lead không ghi số năm: vẫn có X theo sàn
        (4, 3, "senior", 1.0),  # cấp khác: không đổi
        (4, None, "unknown", None),
        (4, 3, None, 1.0),
    ],
)
def test_x_score_seniority_floor(cfg, cv, jd, seniority, expected):
    got = x_score(cv, jd, seniority, cfg)
    assert got == (pytest.approx(expected) if expected is not None else None)


def test_redistribute_when_x_missing(cfg):
    """JD không ghi số năm: X bỏ, 0,90 trọng số còn lại chia lại thành tổng 1."""
    h = combine({"K": 0.9, "M": 0.61, "E": 0.57, "X": None}, cfg)
    assert h.missing == ["X"]
    assert h.weights_used == pytest.approx({"K": 0.25 / 0.9, "M": 0.35 / 0.9, "E": 0.30 / 0.9})
    assert h.h == pytest.approx(100 * (0.25 * 0.9 + 0.35 * 0.61 + 0.30 * 0.57) / 0.9, abs=0.05)


def test_redistribute_when_m_missing(cfg):
    h = combine({"K": 0.5, "M": None, "E": 0.5, "X": 1.0}, cfg)
    assert h.missing == ["M"] and h.h == pytest.approx(100 * (0.125 + 0.15 + 0.1) / 0.65, abs=0.05)


def test_all_missing_gives_none(cfg):
    assert combine({"K": None, "M": None, "E": None, "X": None}, cfg).h is None


def test_h_bounds_and_perfect_match(cfg):
    assert combine({"K": 1, "M": 1, "E": 1, "X": 1}, cfg).h == 100.0
    assert combine({"K": 0, "M": 0, "E": 0, "X": 0}, cfg).h == 0.0


def test_weights_sum_to_one(cfg):
    assert sum(cfg.weights.values()) == pytest.approx(1.0)


def test_config_weights_v13():
    """S6-D05: trọng số chọn bằng grid search trên nửa dev EN-06 (reports/en06_weights.md);
    v1.3 (S8) giữ trọng số, thêm sàn kỹ năng."""
    real = load_ranker_config()
    assert real.version == "ranker-v1.3"
    assert (real.m_floor, real.m_penalty) == (0.2, 10.0)
    assert real.weights == {"K": 0.25, "M": 0.0, "E": 0.65, "X": 0.10}
    assert sum(real.weights.values()) == pytest.approx(1.0)


def test_skill_floor_penalty():
    """v1.3: M xác định và < 0,2 → H trừ 10 điểm; M = None (JD không có kỹ năng) không bị trừ."""
    real = load_ranker_config()
    base = {"K": 0.99, "E": 0.99, "X": 1.0}
    ok = combine({**base, "M": 0.2}, real)
    low = combine({**base, "M": 0.08}, real)
    none = combine({**base, "M": None}, real)
    assert ok.penalty == 0 and none.penalty == 0 and ok.h == none.h
    assert low.penalty == 10 and low.h == pytest.approx(ok.h - 10, abs=0.05)
    assert combine({"K": 0.0, "M": 0.0, "E": 0.0, "X": 0.05}, real).h == 0.0  # không âm


def test_skill_floor_off_is_v12():
    real = load_ranker_config()
    off = replace(real, m_penalty=0.0)
    assert combine({"K": 0.9, "M": 0.0, "E": 0.9, "X": 1.0}, off).penalty == 0


def test_zero_weight_component_shown_but_not_scored():
    """v1.2: M vẫn tính và trả về (hiển thị kỹ năng khớp / thiếu) nhưng không cộng vào H."""
    real = load_ranker_config()
    h = combine({"K": 0.5, "M": 1.0, "E": 0.5, "X": 1.0}, real)
    assert h.components["M"] == 1.0 and "M" not in h.weights_used
    assert h.h == pytest.approx(100 * (0.25 * 0.5 + 0.65 * 0.5 + 0.10 * 1.0), abs=0.05)


def test_fallback_when_only_zero_weight_components():
    """Thiếu K, E, X: vẫn xếp được theo M (chia đều cho thành phần còn lại), không trả None."""
    real = load_ranker_config()
    h = combine({"K": None, "M": 0.8, "E": None, "X": None}, real)
    assert h.h == 80.0 and h.weights_used == {"M": 1.0}
