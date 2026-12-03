"""scripts/uat_repro.py: đoạn dán vào issue không lộ dữ liệu cá nhân."""

from datetime import UTC, datetime

from scripts.uat_repro import TZ, anon, parse_time, to_markdown

UID = "6f1c2d3e-0000-4000-8000-123456789abc"
CV_TEXT = "Nguyễn Văn A, 0901234567, nguyenvana@example.com, 5 năm Android tại Công ty X"


def bundle(**rerun):
    b = {
        "request": {"id": 48, "kind": "seeker_topn", "requester_id": UID, "cv_id": "c-1",
                    "job_id": None, "top_n": 10, "filters": {"provinces": [1]},
                    "weights": {"K": 0.25}, "engine_version": "ranker-v1.2", "corpus_size": 1435,
                    "latency_ms": 900, "created_at": datetime(2026, 12, 22, 2, 42, tzinfo=UTC)},
        "cv": {"target_title": "Lập trình viên Mobile", "years_exp": 5.0, "parse_status": "parsed",
               "profile_confirmed": True, "hr_cv": False,
               "sections": {"experience": CV_TEXT},
               "skills": [{"skill_id": "kotlin", "name": "Kotlin", "evidence_level": "strong",
                           "evidence": CV_TEXT}]},
        "results": [{"rank": 1, "job_id": 7, "title": "Android Dev", "company": "ACME",
                     "job_status": "closed", "score": 87.0, "K": 0.9, "M": 0.5, "E": 0.8,
                     "X": 1.0, "gap": {"matched": [1], "missing": []}, "explanation": "x"}],
        "feedback": [{"id": 1, "rank": 1, "kind": "explanation_wrong", "created_at": "",
                      "comment": "email tôi là nguyenvana@example.com", "explanation": "x",
                      "meta": {}}],
    }  # fmt: skip
    if rerun:
        b["rerun"] = rerun
    return b


def test_markdown_has_no_personal_data():
    md = to_markdown(bundle())
    for leak in (UID, "nguyenvana@example.com", "0901234567", "Nguyễn Văn A", "Công ty X"):
        assert leak not in md
    assert anon(UID) in md
    assert "có ghi chú (xem gói local)" in md
    assert "[closed]" in md
    assert "09:42" in md  # giờ Việt Nam


def test_markdown_rerun_table_and_skip():
    md = to_markdown(bundle(engine_version="ranker-v1.2", corpus_size=1400, vectors="đã lưu",
                            notes=[], new_in_top=[], rows=[{"rank_before": 1, "job_id": 7,
                            "rank_now": None, "score_now": None,
                            "why_missing": "tin đã đóng / không còn trong kho"}]))  # fmt: skip
    assert "tin đã đóng" in md
    assert "Chấm lại mới hỗ trợ" in to_markdown(bundle(skipped="Chấm lại mới hỗ trợ Top N"))


def test_anon_is_stable_and_short():
    assert anon(UID) == anon(UID) and anon(UID).startswith("u-") and len(anon(UID)) == 8
    assert anon(None) == "—"


def test_parse_time_defaults_to_vietnam():
    assert parse_time("2026-12-22 09:00", datetime.now(TZ)).utcoffset().total_seconds() == 7 * 3600
