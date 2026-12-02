"""Kiểm thử chấm & xếp hạng ứng viên theo lô cho HR (S6-T04, US-25)."""

from __future__ import annotations

from ranking.hr_rank import rank_hr_candidates
from skillkit.levels.pipeline import SKILLS_YAML
from skillkit.taxonomy import load_taxonomy


def _sample_job() -> dict:
    return {
        "id": 3,
        "title": "Backend Python Developer",
        "description": "Xây dựng dịch vụ backend Python, SQL và Docker.",
        "requirements": "Ít nhất 3 năm kinh nghiệm Python và SQL.",
        "preferred": "Biết Docker là lợi thế.",
        "years_exp_min": 3.0,
        "seniority": "middle",
        "skills": [
            {"slug": "python", "name": "Python", "level": "required"},
            {"slug": "sql", "name": "SQL", "level": "required"},
            {"slug": "docker", "name": "Docker", "level": "preferred"},
        ],
    }


def test_rank_hr_candidates_scores_orders_and_builds_three_group_gap():
    tax = load_taxonomy(SKILLS_YAML)
    candidates = [
        {
            "cv_id": "c0000000-0000-0000-0000-000000000001",
            "years_exp": 1.0,
            "text_redacted": "Thực tập SQL cơ bản",
            "skills": [
                {"slug": "sql", "name": "SQL", "evidence_level": "listed", "evidence": None},
            ],
            "chunks": [],
        },
        {
            "cv_id": "c0000000-0000-0000-0000-000000000002",
            "years_exp": 4.0,
            "text_redacted": "4 năm phát triển backend Python, SQL và Docker cho hệ thống lớn",
            "skills": [
                {
                    "slug": "python",
                    "name": "Python",
                    "evidence_level": "strong",
                    "evidence": "4 năm Python backend",
                },
                {
                    "slug": "sql",
                    "name": "SQL",
                    "evidence_level": "strong",
                    "evidence": "Tối ưu truy vấn SQL",
                },
                {"slug": "docker", "name": "Docker", "evidence_level": "listed", "evidence": None},
            ],
            "chunks": [],
        },
    ]

    ranked, cfg = rank_hr_candidates(_sample_job(), candidates, tax)
    assert len(ranked) == 2
    assert ranked[0].rank == 1
    assert ranked[0].cv_id == "c0000000-0000-0000-0000-000000000002"
    assert ranked[0].score_h > ranked[1].score_h
    assert ranked[0].e is None  # không có embedding → E là None, H tự chia lại trọng số
    assert ranked[0].x == 1.0
    assert len(ranked[0].gap["strong"]) == 2
    assert len(ranked[0].gap["weak"]) == 1
    assert len(ranked[0].gap["missing"]) == 0
    assert len(ranked[1].gap["missing"]) == 2  # thiếu Python + Docker
    assert cfg.version


def test_rank_hr_candidates_deterministic_tie_break_on_equal_scores():
    tax = load_taxonomy(SKILLS_YAML)
    same = {
        "years_exp": 3.0,
        "text_redacted": "Backend Python SQL",
        "skills": [
            {"slug": "python", "name": "Python", "evidence_level": "strong", "evidence": "Python"},
            {"slug": "sql", "name": "SQL", "evidence_level": "strong", "evidence": "SQL"},
        ],
        "chunks": [],
    }
    candidates = [
        {"cv_id": "c0000000-0000-0000-0000-00000000000b", **same},
        {"cv_id": "c0000000-0000-0000-0000-00000000000a", **same},
    ]
    r1, _ = rank_hr_candidates(_sample_job(), candidates, tax)
    r2, _ = rank_hr_candidates(_sample_job(), list(reversed(candidates)), tax)
    assert [c.cv_id for c in r1] == [
        "c0000000-0000-0000-0000-00000000000a",
        "c0000000-0000-0000-0000-00000000000b",
    ]
    assert [c.cv_id for c in r2] == [c.cv_id for c in r1]
