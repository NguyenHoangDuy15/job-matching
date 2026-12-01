"""S5-D02: bảng kỹ năng 3 nhóm (ranking.gap). AC US-21: 3 nhóm, đoạn trích song song, % trong
nhóm nghề, bắt buộc thiếu lên đầu, không nói "không biết"."""

import json
import re

import pytest

import ranking.gap as gap_module
import ranking.single as single_module
from ranking.components import MatchDetail, SkillMatchRow
from ranking.gap import MarketIndex, build_gap, cv_section_of, group_of, snippet
from skillkit.levels.pipeline import SKILLS_YAML
from skillkit.taxonomy import load_taxonomy

TAX = load_taxonomy(SKILLS_YAML)


def _row(slug, level, cv_skill, relation, evidence, credit):
    return SkillMatchRow(slug, level, 2.0 if level == "required" else 1.0, cv_skill, relation,
                         1.0, evidence, credit)  # fmt: skip


MATCH = MatchDetail(0.6, [
    _row("java", "required", "java", "exact", "strong", 1.0),
    _row("docker", "required", "docker", "exact", "listed", 0.7),
    _row("kafka", "required", None, None, None, 0.0),
    _row("aws", "preferred", None, None, None, 0.0),
    _row("hibernate", "preferred", "spring", "sibling", "strong", 0.3),
])  # fmt: skip
JD_EV = {"java": "Tối thiểu 3 năm kinh nghiệm Java 8+ trong môi trường ngân hàng",
         "docker": "Đóng gói và triển khai dịch vụ bằng Docker",
         "kafka": "Xây dựng hệ thống xử lý sự kiện với Kafka hoặc RabbitMQ",
         "aws": "Ưu tiên có kinh nghiệm triển khai trên AWS"}  # fmt: skip
CV_SKILLS = [
    {"skill_id": "java", "evidence_level": "strong",
     "evidence": "Phát triển API thanh toán bằng Java 17 cho 2 triệu giao dịch/ngày"},
    {"skill_id": "docker", "evidence_level": "listed",
     "evidence": "Kỹ năng: Java, Spring, Docker, Git"},
    {"skill_id": "spring", "evidence_level": "strong",
     "evidence": "Dùng Spring Data JPA cho lớp truy cập dữ liệu"},
]  # fmt: skip
CV_SECTIONS = {"experience": ["Phát triển API thanh toán bằng Java 17 cho 2 triệu giao dịch/ngày"],
               "projects": ["Dùng Spring Data JPA cho lớp truy cập dữ liệu"],
               "skills": ["Kỹ năng: Java, Spring, Docker, Git"]}  # fmt: skip
MARKET = MarketIndex([
    ("2026-11-30", 0, "java", 1700, 500, 0.29), ("2026-11-30", 0, "kafka", 1700, 200, 0.12),
    ("2026-11-30", 0, "aws", 1700, 300, 0.18), ("2026-11-30", 1, "java", 140, 85, 0.61),
    ("2026-11-30", 1, "kafka", 140, 43, 0.31), ("2026-11-30", 1, "aws", 140, 53, 0.38),
    ("2026-11-30", 4, "java", 12, 6, 0.5),
])  # fmt: skip
NAMES = {"java": "Java", "docker": "Docker", "kafka": "Kafka", "aws": "AWS",
         "hibernate": "Hibernate", "spring": "Spring"}  # fmt: skip


def _gap(family=1):
    return build_gap(MATCH, jd_evidence=JD_EV, cv_skills=CV_SKILLS, cv_sections=CV_SECTIONS,
                     family_id=family, market=MARKET, tax=TAX, names=NAMES)  # fmt: skip


def test_three_groups_and_order_required_missing_first():
    g = _gap()
    order = [(it["skill_id"], it["group"]) for it in g["items"]]
    assert order == [("kafka", "missing"), ("aws", "missing"), ("docker", "weak"),
                     ("hibernate", "weak"), ("java", "strong")]  # fmt: skip
    assert g["counts"] == {"missing": 2, "weak": 2, "strong": 1}


def test_parallel_snippets_highlight_skill_and_cv_section():
    items = {it["skill_id"]: it for it in _gap()["items"]}
    java = items["java"]
    for side in ("jd_snippet", "cv_snippet"):
        s, e = java[side]["highlight"]
        assert java[side]["text"][s:e].lower().startswith("java")  # alias dài nhất: "Java 17"
    assert java["cv_section"] == "experience" and java["cv_section_vi"] == "Kinh nghiệm"
    assert items["docker"]["cv_section_vi"] == "Kỹ năng" and items["docker"]["evidence"] == "listed"
    assert items["kafka"]["cv_snippet"] is None and items["kafka"]["jd_snippet"]["text"]
    hib = items["hibernate"]  # khớp qua kỹ năng anh em: đoạn trích CV của Spring
    assert hib["via"] == "spring" and hib["via_skill"] == "Spring"
    assert "Spring" in hib["cv_snippet"]["text"] and hib["cv_section"] == "projects"


def test_market_share_in_family_with_fallback():
    items = {it["skill_id"]: it for it in _gap(family=1)["items"]}
    assert items["kafka"]["market_share"]["share"] == 0.31
    assert items["kafka"]["market_share"]["family"] == "Backend"
    assert items["docker"]["market_share"]["share"] == 0.0  # nhóm có tin, chưa ai yêu cầu
    mobile = {it["skill_id"]: it for it in _gap(family=4)["items"]}  # 12 tin < 20
    assert mobile["java"]["market_share"]["family_fallback"] is True
    assert mobile["java"]["market_share"]["share"] == 0.29
    none = {it["skill_id"]: it for it in _gap(family=None)["items"]}  # JD dán không rõ nhóm
    assert none["kafka"]["market_share"]["family"] == "mọi nhóm nghề"
    assert MarketIndex().lookup(1, "java") is None  # DB chưa chạy 0025


def test_flat_groups_for_web_s5_h03():
    """Web S5-H03 (lib/skill-gap.ts) đọc gap.missing / weak / strong, snippet là chuỗi,
    market_share là số 0–1, market_family = tên nhóm nghề (null = mọi nhóm nghề)."""
    g = _gap(family=1)
    assert [r["skill_id"] for r in g["missing"]] == ["kafka", "aws"]
    assert [r["skill_id"] for r in g["weak"]] == ["docker", "hibernate"]
    kafka, java = g["missing"][0], g["strong"][0]
    assert set(kafka) == {"skill_id", "skill", "level", "jd_snippet", "cv_snippet", "cv_section",
                          "market_share", "market_family"}  # fmt: skip
    assert kafka["market_share"] == 0.31 and kafka["market_family"] == "Backend"
    assert kafka["jd_snippet"].startswith("Xây dựng") and kafka["cv_snippet"] is None
    assert java["cv_section"] == "experience" and "Java 17" in java["cv_snippet"]
    assert java["relation"] == "exact" and java["evidence"] == "strong"
    assert g["weak"][1]["via"] == "Spring"  # tên kỹ năng CV, web hiện "qua Spring"
    mobile = _gap(family=4)  # 12 tin < 20: số của mọi nhóm nghề
    assert mobile["strong"][0]["market_family"] is None
    json.dumps(g, ensure_ascii=False)  # lưu được vào app.match_results.gap


def test_actions_per_group():
    items = {it["skill_id"]: it for it in _gap()["items"]}
    assert "Thêm vào Hồ sơ CV" in items["kafka"]["action"]
    assert "Kinh nghiệm/Dự án" in items["docker"]["action"]
    assert "liên quan" in items["hibernate"]["action"]
    assert items["java"]["action"] is None


def test_never_says_user_does_not_know():
    """AC US-21: chỉ "CV chưa thể hiện", không bao giờ "bạn không biết" / "không biết"."""
    texts = [
        json.dumps(x, ensure_ascii=False)
        for x in (_gap(), gap_module.ACTIONS, single_module.WARNINGS_VI)
    ]
    for t in texts:
        assert not re.search(r"không biết|khong biet|don't know|do not know", t, re.IGNORECASE)


@pytest.mark.parametrize(
    ("relation", "evidence", "credit", "group"),
    [("exact", "strong", 1, "strong"), ("child", "strong", 1, "strong"),
     ("exact", "listed", 0.7, "weak"), ("exact", "user_added", 0.7, "weak"),
     ("parent_only", "strong", 0.5, "weak"), ("sibling", "strong", 0.3, "weak"),
     (None, None, 0, "missing")],
)  # fmt: skip
def test_group_rules(relation, evidence, credit, group):
    assert group_of(relation, evidence, credit) == group


def test_snippet_cut_and_no_match():
    long = "a " * 200 + "Kinh nghiệm với Kafka cho hệ thống lớn " + "b " * 200
    s = snippet(long, ["Kafka"])
    assert s["text"].startswith("…") and s["text"].endswith("…") and len(s["text"]) <= 162
    assert s["text"][slice(*s["highlight"])] == "Kafka"
    assert snippet("Không nhắc tên", ["Kafka"])["highlight"] is None
    assert snippet(None, ["x"]) is None
    assert snippet("Biết C# và .NET", ["C#"])["highlight"] is not None


def test_cv_section_of_missing():
    assert cv_section_of(None, CV_SECTIONS) is None
    assert cv_section_of("câu không có trong CV", CV_SECTIONS) is None
