"""S5-D02: nhóm nghề của tin (config/job_families.yaml)."""

import pytest

from ingestion.job_family import from_skills, infer_job_family


@pytest.mark.parametrize(
    ("title", "family", "method"),
    [
        ("Manual Tester Lead", 7, "title"),
        ("Embedded Software Test Engineer N3", 7, "title"),
        ("Cloud DevOps Engineer", 6, "title"),
        ("Kĩ Sư Hệ Thống Mạng", 6, "title"),
        ("Senior IT Infrastructure", 6, "title"),
        ("MIDDLE FULLSTACK DEVELOPER (Dự Án AI/LLM/AI Agent)", 3, "title"),
        ("Data Engineer (Big Data Streaming)", 5, "title"),
        ("AI Engineer (AI Agent/ LLM)", 5, "title"),
        ("Senior iOS Engineer Fluent in English", 4, "title"),
        ("Frontend Engineer ReactJS", 2, "title"),
        ("Backend Developer (NodeJs/TypeScript) - AI Agent", 1, "title"),
        (".NET Developer .NET Core/ C#, Oracle", 1, "title"),
        ("Chuyên Viên Bảo Vệ Dữ Liệu & Kiểm Soát Truy Cập Dữ Liệu", 8, "other"),
        ("Business Analyst (Phân Tích Nghiệp Vụ)", 8, "other"),
        ("Nhân Viên Kinh Doanh", 8, "other"),
    ],
)
def test_title_rules(title, family, method):
    assert infer_job_family(title) == (family, method)


def test_generic_title_uses_required_skills():
    assert infer_job_family("Software Engineer", ["java", "spring_boot", "postgresql"]) == (
        1,
        "skills",
    )
    assert infer_job_family("Lập Trình Viên", ["react", "typescript"]) == (2, "skills")
    assert infer_job_family("Technical Lead", ["kubernetes", "terraform"]) == (6, "skills")
    assert infer_job_family("Developer", []) == (8, "other")  # không có kỹ năng để xét


def test_frontend_backend_tie_is_fullstack():
    assert from_skills(["react", "java"]) == "fullstack"
    assert from_skills([]) is None
