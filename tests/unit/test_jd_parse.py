"""S5-D03: POST /jd/parse cho HR. AC #519 "Trả kết quả ≤ 10 giây"."""

import io
import time

import pytest

from ranking.jd_parse import parse_jd
from ranking.single import JdError, years_range_from_jd
from retrieval.text import Analyzer
from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
from skillkit.taxonomy import load_taxonomy
from tests.unit import test_api_match as _m
from tests.unit.test_api_cv import token

make_client = _m.make_client  # fixture dùng chung

JD = """Backend Developer (Java)
Cấp bậc: Trưởng nhóm
Mô tả công việc
- Phát triển dịch vụ thanh toán bằng Java, Spring Boot, triển khai trên Kubernetes
- Xây dựng hệ thống xử lý sự kiện với Kafka
Yêu cầu ứng viên
- Từ 3–5 năm kinh nghiệm phát triển backend với Java
- Thành thạo SQL, PostgreSQL; có kinh nghiệm Docker
Ưu tiên
- Biết AWS, Redis là lợi thế
"""


@pytest.fixture(scope="module")
def kit():
    return SkillLabeler.default(), load_taxonomy(SKILLS_YAML), Analyzer()


def _hr(**kw):
    return {"Authorization": f"Bearer {token(user_role='hr', org_id='org-a', **kw)}"}


# ---- parse_jd -------------------------------------------------------------------------
def test_parse_skills_years_seniority(kit):
    r = parse_jd(JD, *kit)
    lv = {s["skill_id"]: s["level"] for s in r["skills"]}
    assert lv["java"] == lv["docker"] == lv["sql"] == "required"
    assert lv["aws"] == lv["redis"] == "preferred"
    assert r["counts"] == {"required": 4, "preferred": 2}
    assert [s["level"] for s in r["skills"]] == sorted(
        (s["level"] for s in r["skills"]), key=lambda x: x != "required"
    )  # bắt buộc trước
    assert {"kafka", "spring_boot"} <= {m["skill_id"] for m in r["mentioned"]}
    assert (r["years_exp_min"], r["years_exp_max"]) == (3, 5)
    assert "3–5 năm" in r["years_evidence"]
    # Tiêu đề không nói cấp bậc → dòng "Cấp bậc: Trưởng nhóm" trong JD
    assert (r["seniority"], r["seniority_method"]) == ("lead", "jd_level")
    assert r["job_family"]["name"] == "Backend"
    assert r["warnings"] == []


def test_evidence_highlights_skill(kit):
    r = parse_jd(JD, *kit)
    for s in r["skills"]:
        ev = s["evidence"]
        a, b = ev["highlight"]
        assert ev["text"][a:b].lower() in {s["name"].lower(), s["skill_id"].replace("_", " ")}


def test_seniority_title_wins_then_years(kit):
    r = parse_jd(JD.replace("Backend Developer (Java)", "Senior Backend Developer"), *kit)
    assert (r["seniority"], r["seniority_method"]) == ("senior", "title")
    no_line = JD.replace("Cấp bậc: Trưởng nhóm\n", "")
    r = parse_jd(no_line, *kit)
    assert r["seniority_method"] == "years" and r["seniority"] is not None


def test_warnings_no_skills_no_years(kit):
    text = (
        "Nhân viên hành chính\nMô tả công việc\n" + "- Hỗ trợ công việc văn phòng hằng ngày.\n" * 8
    )
    r = parse_jd(text, *kit)
    codes = {w["code"] for w in r["warnings"]}
    assert {"no_skills", "no_years"} <= codes
    assert all(w["message_vi"] for w in r["warnings"])


def test_too_short(kit):
    with pytest.raises(JdError) as e:
        parse_jd("Java dev", *kit)
    assert e.value.code == "jd_too_short"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Từ 2–4 năm kinh nghiệm Java", (2, 4)),
        ("Kinh nghiệm: 3 đến 5 năm", (3, 5)),
        ("3+ years of experience", (3, None)),
        ("Không yêu cầu kinh nghiệm", (0, None)),
        ("Mô tả không có số năm", (None, None)),
    ],
)
def test_years_range(text, want):
    assert years_range_from_jd(text)[:2] == want


def test_years_hr_takes_binding_requirement():
    text = "Ít nhất 5 năm kinh nghiệm thiết kế, trong đó tối thiểu 3 năm kinh nghiệm quản lý nhóm"
    assert years_range_from_jd(text, pick="max")[0] == 5
    assert years_range_from_jd(text)[0] == 3  # chấm điểm (X) giữ cách S5-D01


def test_speed_long_jd(kit):
    """AC ≤ 10 giây: phần xử lý (bộ gắn kỹ năng đã nạp) với JD dài gần tối đa < 1 giây."""
    long_jd = JD + ("- Tham gia review code, viết unit test với JUnit, tài liệu kỹ thuật.\n" * 250)
    assert len(long_jd) < 20_000
    t = time.perf_counter()
    parse_jd(long_jd, *kit)
    assert time.perf_counter() - t < 1.0


# ---- API ------------------------------------------------------------------------------
def test_api_hr_ok(make_client):
    client, _ = make_client()
    r = client.post("/jd/parse", json={"jd_text": JD}, headers=_hr())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "text" and body["counts"]["required"] == 4
    assert body["seniority"] == "lead" and body["years_exp_min"] == 3
    assert "parse;dur=" in r.headers["server-timing"]
    assert body["latency_ms"] < 10_000


@pytest.mark.parametrize(
    ("claims", "status"),
    [({"user_role": "seeker"}, 403), ({"user_role": "hr", "account_status": "pending_hr"}, 403),
     ({"user_role": "admin"}, 200)],
)  # fmt: skip
def test_api_roles(make_client, claims, status):
    client, _ = make_client()
    h = {"Authorization": f"Bearer {token(**claims)}"}
    r = client.post("/jd/parse", json={"jd_text": JD}, headers=h)
    assert r.status_code == status, r.text
    if status == 403:
        assert r.json()["error"] == "forbidden"


def test_api_no_token(make_client):
    client, _ = make_client()
    assert client.post("/jd/parse", json={"jd_text": JD}).status_code == 401


def test_api_errors(make_client):
    client, _ = make_client()
    r = client.post("/jd/parse", json={}, headers=_hr())
    assert r.status_code == 400 and r.json()["error"] == "bad_input"
    r = client.post("/jd/parse", json={"jd_text": "ngắn quá"}, headers=_hr())
    assert r.status_code == 422 and r.json()["error"] == "jd_too_short"
    assert r.json()["message_vi"]


def test_api_works_without_matcher(make_client):
    """/jd/parse không cần kho tin (MATCHER_DATABASE_URL): HR vẫn dùng được khi kho đang nạp."""
    client, _ = make_client(ready=False)
    assert client.post("/jd/parse", json={"jd_text": JD}, headers=_hr()).status_code == 200


def test_api_file_docx(make_client):
    from docx import Document

    doc = Document()
    for line in JD.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    client, _ = make_client()
    files = {"file": ("JD.docx", buf.getvalue(), "application/octet-stream")}
    r = client.post("/jd/parse", headers=_hr(), files=files)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "file" and body["filename"] == "JD.docx"
    assert body["counts"]["required"] >= 3
    assert "file;dur=" in r.headers["server-timing"]


def test_api_file_too_large(make_client):
    client, _ = make_client()
    big = b"%PDF-1.4\n" + b"0" * (5 * 1024 * 1024 + 10)
    r = client.post("/jd/parse", headers=_hr(), files={"file": ("jd.pdf", big, "application/pdf")})
    assert r.status_code == 413 and r.json()["error"] == "file_too_large"
