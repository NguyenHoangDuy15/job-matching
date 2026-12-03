"""S7-D08: báo cáo đánh giá v2 và 3 hình phải khớp docs/eval/v2_numbers.json (không gõ số tay)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import eval_report_v2 as r  # noqa: E402


def test_report_and_figures_match_numbers():
    assert r.check() == [], "chạy `uv run python scripts/eval_report_v2.py render`"


def test_changed_number_is_detected(tmp_path, monkeypatch):
    n = json.loads(r.NUMBERS.read_text(encoding="utf-8"))
    n["f1"]["gop"]["f1"] = 0.5
    fake = tmp_path / "v2_numbers.json"
    fake.write_text(json.dumps(n), encoding="utf-8")
    monkeypatch.setattr(r, "NUMBERS", fake)
    assert "docs/eval/bao_cao_danh_gia_v2.md" in r.check()
    assert "docs/eval/img/v2_f1.svg" in r.check()


def test_numbers_have_no_personal_data():
    text = r.NUMBERS.read_text(encoding="utf-8")
    assert "@" not in text
    assert "cv_hash" not in text and "user_id" not in text


def test_derived_rates():
    n = json.loads(r.NUMBERS.read_text(encoding="utf-8"))
    d = r.derive(n)
    assert d["match_503"] <= d["match_total"]
    assert 0 < d["per_expl"] < 0.01
    assert d["t3_month_cap"] == d["t3_per_call"] * n["tier3_max_calls"] * 30
