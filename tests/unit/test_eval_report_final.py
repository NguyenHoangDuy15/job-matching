"""S8-D01: báo cáo đánh giá cuối và 4 hình phải khớp docs/eval/final_numbers.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import eval_report_final as r  # noqa: E402


def numbers() -> dict:
    return json.loads(r.NUMBERS.read_text(encoding="utf-8"))


def test_report_and_figures_match_numbers():
    assert r.check() == [], "chạy `uv run python scripts/eval_report_final.py render`"


def test_changed_number_is_detected(tmp_path, monkeypatch):
    n = numbers()
    n["ndcg"]["test"]["hybrid"]["p"] = 0.1
    fake = tmp_path / "final_numbers.json"
    fake.write_text(json.dumps(n), encoding="utf-8")
    monkeypatch.setattr(r, "NUMBERS", fake)
    assert "docs/eval/bao_cao_danh_gia_cuoi.md" in r.check()
    assert "docs/eval/img/final_p10.svg" in r.check()


def test_numbers_have_no_personal_data():
    text = r.NUMBERS.read_text(encoding="utf-8")
    assert "@" not in text
    assert "cv_hash" not in text and "user_id" not in text and "requester" not in text


def test_verdict_follows_numbers():
    n = numbers()
    n["f1"]["gop"]["f1"] = 0.79
    doc = r.render_doc(n)
    assert "| ≥ 0,80 (US-10) | **Chưa đạt** |" in doc


def test_uat_and_k6_sections(tmp_path):
    n = numbers()
    n["uat"] = r.collect_uat(ROOT / "docs" / "eval" / "uat_summary.example.json")
    n["uat"]["bugs"]["cao"] = {"found": 3, "open": 1}
    k6 = tmp_path / "k6.json"
    k6.write_text(json.dumps({"metrics": {
        "http_req_duration": {"med": 410.2, "p(95)": 2450.7, "max": 5100},
        "http_req_failed": {"value": 0.004}, "vus_max": {"value": 20},
        "http_reqs": {"count": 1830}}}), encoding="utf-8")  # fmt: skip
    n["k6"] = r.collect_k6(k6)
    doc = r.render_doc(n)
    assert "| UAT: người tham gia | **8** người tìm việc + **2** HR" in doc
    assert "| UAT: lỗi mức cao còn mở (matching/AI) | **1** | 0 (S8-D03) | **Chưa đạt** |" in doc
    assert "p95 Top N, 20 người đồng thời (k6) | **2,5 s**, lỗi 0,4%" in doc
    assert "chờ buổi UAT" not in doc
    assert "Top N · 20 người · k6" in r.render_svgs(n)["final_latency.svg"]


def test_uat_missing_field_rejected(tmp_path):
    bad = tmp_path / "uat.json"
    bad.write_text(json.dumps({"seekers": 8}), encoding="utf-8")
    try:
        r.collect_uat(bad)
    except ValueError as e:
        assert "hr" in str(e)
    else:
        raise AssertionError("thiếu trường phải báo lỗi")
