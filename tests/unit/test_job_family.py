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
        # S6-H04: tiêu đề thật từng rơi vào "Khác" vì luật thiếu từ khóa
        ("Software Development Engineer in Test SDET", 7, "title"),
        ("Kỹ Sư Auto Test", 7, "title"),
        ("IT Support (IT Helpdesk)", 6, "title"),
        ("Trưởng Phòng Vận Hành Hệ Thống Và Quản Trị CNTT", 6, "title"),
        ("Senior Application Operations Engineer SysOps", 6, "title"),
        ("Network Administration Officer - Itd, H. O", 6, "title"),
        ("Database Administrator English, MS SQL, Oracle", 5, "title"),
        ("Chuyên Viên Quản Trị Dữ Liệu (Data Governance)", 5, "title"),
        ("Data Science Intern On-site", 5, "title"),
        ("AI Automation Engineer", 5, "title"),
        ("Business Intelligence Lead", 5, "title"),
        ("New Product Development EngineerFullstack English", 3, "title"),
        # Vẫn là "Khác": việc ngoài lập trình
        ("Senior UI UX Designer", 8, "other"),
        ("Cyber Security Engineer AppSec/PenTest", 8, "other"),
        ("Senior Hardware Electronic Engineer", 8, "other"),
        ("Product Owner", 8, "other"),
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
    # S6-H04: "Software Development Engineer" là tiêu đề chung chung → kỹ năng bỏ phiếu
    sde = infer_job_family("Mid/Senior Software Development Engineer", ["java", "spring_boot"])
    assert sde == (1, "skills")
    # Lập trình máy CNC: tiêu đề chung chung nhưng không có kỹ năng phần mềm → vẫn "Khác"
    assert infer_job_family("Kỹ Sư Lập Trình CNC", []) == (8, "other")


def test_frontend_backend_tie_is_fullstack():
    assert from_skills(["react", "java"]) == "fullstack"
    assert from_skills([]) is None
