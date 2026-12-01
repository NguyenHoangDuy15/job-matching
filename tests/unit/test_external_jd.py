"""S5-D06: lỗi tìm thấy khi thử 10 JD dán từ trang ngoài kho (TopDev, Glints, 123job…)."""

import pytest

from ranking.single import clean_jd_text, prepare_jd, years_range_from_jd
from retrieval.text import Analyzer
from skillkit.levels.pipeline import SkillLabeler
from skillkit.sections import split_text


@pytest.fixture(scope="module")
def kit():
    lab = SkillLabeler.default()
    return lab, lab.taxonomy, Analyzer()


HTML_EMOJI = """<div><h2>🚀 QA Automation Engineer</h2>
<p>🔥 <b>JOB DESCRIPTION</b> 🔥</p>
<ul><li>➤ Build automated tests for web and API platforms</li>
<li>➤ Work in an Agile team with offshore partners</li></ul>
<p>⭐ <b>KEY REQUIREMENTS</b> ⭐</p>
<ul><li>✔️ 3+ years of experience in automation testing</li>
<li>✔️ Hands-on with Playwright / Selenium / Cypress</li>
<li>✔️ API testing with Postman</li></ul>
<p>💎 <b>NICE TO HAVE</b></p>
<ul><li>⚡ Performance testing (JMeter)</li></ul></div>"""

EN_HEADINGS = """Mobile Developer (Flutter)
Job Description
- Design and develop mobile applications with server-side components
- Write unit tests, join code reviews and maintain apps after release
Job Requirement
- At least 2 years as a mobile developer
- Strong Flutter (Dart), REST API and state management (Bloc)
- Experience with Git
Desirable Qualifications
- Firebase and push notifications
- Published an app on App Store or Google Play
"""


def test_headings_wrapped_in_emoji_from_html_paste(kit):
    cols = split_text(clean_jd_text(HTML_EMOJI)).columns()
    assert "Playwright" in (cols["requirements"] or "")
    assert "JMeter" in (cols["preferred"] or "")
    lv = {s: lvl for s, _n, lvl in prepare_jd(HTML_EMOJI, *kit).skills}
    assert lv.get("playwright") == lv.get("selenium") == lv.get("postman") == "required"
    assert lv.get("jmeter") == "preferred"


def test_job_requirement_singular_and_desirable_qualifications(kit):
    cols = split_text(clean_jd_text(EN_HEADINGS)).columns()
    assert "Flutter" in (cols["requirements"] or "")
    assert "Firebase" in (cols["preferred"] or "")
    jd = prepare_jd(EN_HEADINGS, *kit)
    lv = {s: lvl for s, _n, lvl in jd.skills}
    assert lv.get("flutter") == lv.get("git") == "required"
    assert lv.get("firebase") == "preferred"
    assert jd.years_exp_min == 2  # "at least 2 years as a mobile developer"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("At least 2 years as a mobile developer", 2),
        ("3+ năm ở vị trí tương đương", 3),
        ("Minimum of 4 years as an engineer", 4),
        ("Có 2 năm làm việc tại Hà Nội", None),  # không phải yêu cầu kinh nghiệm
        ("Năm 2024 as a reference", None),
    ],
)
def test_years_as_role(text, want):
    assert years_range_from_jd(text)[0] == want


def test_plain_content_line_still_not_heading():
    """Bỏ ký hiệu cuối tiêu đề không làm dòng nội dung thành tiêu đề."""
    cols = split_text(
        "Kỹ sư dữ liệu\nYêu cầu ứng viên\n- Requirements gathering with business users ✅\n"
        "- Python, SQL\n"
    ).columns()
    assert "Python" in (cols["requirements"] or "")
