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


# ---- update_families: câu SQL thật (bug '{}' trong str.format, phát hiện 07/12/2026) ----------
class _Conn:
    """Kết nối giả: ghi lại câu SQL + tham số, trả các dòng (id, tiêu đề, nhóm cũ, kỹ năng)."""

    def __init__(self, rows):
        self.rows, self.sql, self.params, self.updates = rows, None, None, []

    def execute(self, sql, params=None):
        self.sql, self.params = sql, params
        return self

    def fetchall(self):
        return self.rows

    def cursor(self):
        conn = self

        class _Cur:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def executemany(self, sql, seq):
                conn.updates += list(seq)

        return _Cur()


def test_update_families_builds_valid_sql_and_writes_changes():
    from ingestion.job_family import OTHER, load_rules, update_families

    ids = load_rules().ids
    conn = _Conn([
        (1, "Backend Developer (Java)", OTHER, ["java"]),            # đổi: Khác → Backend
        (2, "Mobile Developer", ids["mobile"], ["kotlin"]),          # giữ nguyên
        (3, "Chuyên viên phần mềm", OTHER, ["java", "spring_boot"]),  # tiêu đề chung → kỹ năng
    ])  # fmt: skip
    n = update_families(conn, [1, 2, 3])
    assert "'{}'" in conn.sql and "{where}" not in conn.sql  # mảng rỗng Postgres, đã điền where
    assert "j.id = any(%(ids)s) or j.job_family_id is null" in conn.sql
    assert conn.params == {"ids": [1, 2, 3]}
    assert n == len(conn.updates) and (ids["backend"], 1) in conn.updates
    assert all(jid != 2 for _, jid in conn.updates)


def test_update_families_missing_only():
    from ingestion.job_family import update_families

    conn = _Conn([])
    assert update_families(conn) == 0
    assert "j.job_family_id is null" in conn.sql and "any(" not in conn.sql
