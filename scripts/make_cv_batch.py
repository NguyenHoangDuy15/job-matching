"""S6-D06 (US-24): sinh lô 50 CV ẨN DANH để kiểm thử worker đọc lô CV của HR.

    uv run python scripts/make_cv_batch.py        # → data/qa/cv_batch_50/ + manifest.json
    uv run python scripts/make_cv_batch.py --zip  # thêm cv_batch_50.zip (HR tải 1 file ZIP)

Không có CV thật nào: họ tên ghép ngẫu nhiên theo seed, email @example.com, SĐT 0912 000 3xx, ngày
sinh, địa chỉ, link LinkedIn đều giả. Manifest ghi lại PII giả của từng file để kiểm "văn bản đã
che không còn PII", kỹ năng chính để kiểm bắt kỹ năng, và mã lỗi mong đợi của file lỗi cố ý.

Lô gồm 47 CV tốt rải 8 nhóm nghề × 5 cấp (thực tập → trưởng nhóm), 4 định dạng (PDF 1 cột, PDF 2
cột, DOCX tiêu đề, DOCX bố cục 2 cột), và 3 file lỗi cố ý: PDF chỉ có ảnh (scan), PDF có mật khẩu,
file hỏng. Thư mục data/ không lên git.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import unicodedata
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "qa" / "cv_batch_50"
SEED = 559  # issue S6-D06
N_GOOD = 47

FAMILIES = {
    "backend": ("Lập trình viên Backend", ["Java", "Spring Boot", "PostgreSQL", "Docker", "Redis"],
                ["Xây dựng REST API bằng Java Spring Boot cho hệ thống thanh toán",
                 "Tối ưu truy vấn PostgreSQL, thêm cache Redis giảm 40% thời gian phản hồi",
                 "Đóng gói dịch vụ bằng Docker, viết unit test JUnit"]),
    "frontend": ("Lập trình viên Frontend", ["ReactJS", "TypeScript", "HTML/CSS", "Redux", "Git"],
                 ["Phát triển giao diện quản trị bằng ReactJS và TypeScript",
                  "Quản lý trạng thái bằng Redux, tối ưu tải trang",
                  "Phối hợp với designer chuyển thiết kế Figma thành giao diện responsive"]),
    "fullstack": ("Full-Stack Developer", ["Node.js", "ReactJS", "MongoDB", "Docker", "AWS"],
                  ["Xây dựng ứng dụng đặt lịch bằng Node.js (Express) và ReactJS",
                   "Thiết kế dữ liệu MongoDB, triển khai trên AWS EC2",
                   "Thiết lập CI/CD bằng GitHub Actions"]),
    "mobile": ("Lập trình viên Mobile", ["Flutter", "Dart", "Firebase", "Kotlin", "REST API"],
               ["Phát triển ứng dụng thương mại điện tử bằng Flutter cho Android và iOS",
                "Tích hợp Firebase Authentication và thông báo đẩy",
                "Viết module thanh toán native bằng Kotlin"]),
    "data_ai": ("Data Engineer", ["Python", "SQL", "Apache Airflow", "Spark", "Power BI"],
                ["Xây dựng pipeline ETL bằng Python và Apache Airflow",
                 "Xử lý dữ liệu lớn bằng Spark, lưu kho dữ liệu PostgreSQL",
                 "Làm báo cáo doanh thu bằng Power BI cho ban giám đốc"]),
    "devops": ("DevOps Engineer", ["Docker", "Kubernetes", "Terraform", "AWS", "Jenkins"],
               ["Vận hành cụm Kubernetes cho 30 dịch vụ",
                "Viết hạ tầng bằng Terraform trên AWS",
                "Xây dựng pipeline CI/CD bằng Jenkins, giám sát bằng Prometheus"]),
    "qa": ("QA Automation Engineer", ["Selenium", "Postman", "Java", "JMeter", "Jira"],
           ["Viết kịch bản kiểm thử tự động bằng Selenium và Java",
            "Kiểm thử API bằng Postman, kiểm thử hiệu năng bằng JMeter",
            "Quản lý lỗi và test case trên Jira"]),
    "other": ("Chuyên viên Phân tích nghiệp vụ", ["SQL", "Jira", "Figma", "Excel", "UML"],
              ["Thu thập yêu cầu, viết tài liệu đặc tả nghiệp vụ cho hệ thống ngân hàng số",
               "Vẽ luồng nghiệp vụ bằng UML, làm prototype bằng Figma",
               "Truy vấn SQL kiểm tra số liệu, quản lý backlog trên Jira"]),
}  # fmt: skip
LEVELS = (("intern", "Thực tập sinh", 0), ("junior", "Junior", 1), ("middle", "", 3),
          ("senior", "Senior", 6), ("lead", "Trưởng nhóm", 9))  # fmt: skip
FORMATS = ("pdf_1col", "pdf_2col", "docx_headings", "docx_layout")
HO = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương"]
DEM = ["Văn", "Thị", "Minh", "Quốc", "Thu", "Ngọc", "Hữu", "Đức", "Thanh", "Gia"]
TEN = [
    "An",
    "Bình",
    "Châu",
    "Dũng",
    "Giang",
    "Hà",
    "Hải",
    "Khánh",
    "Linh",
    "Long",
    "Mai",
    "Nam",
    "Phúc",
    "Quân",
    "Sơn",
    "Trang",
    "Tú",
    "Vy",
    "Yến",
    "Thảo",
    "Kiên",
    "Lâm",
    "Nhi",
    "Toàn",
]
COMPANIES = [
    "Công ty Cổ phần Công nghệ Sao Mai",
    "Công ty TNHH Phần mềm Biển Xanh",
    "Công ty Cổ phần Giải pháp Số Hưng Long",
    "Công ty TNHH Dịch vụ CNTT Ánh Dương",
]
SCHOOLS = ["Đại học Bách khoa Hà Nội", "Đại học Công nghệ Thông tin – ĐHQG TP.HCM",
           "Học viện Công nghệ Bưu chính Viễn thông", "Đại học Đà Nẵng"]  # fmt: skip


def _ascii(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("Đ", "D").replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def persona(i: int, rng: random.Random) -> dict:
    fam = list(FAMILIES)[i % len(FAMILIES)]
    lvl_key, lvl_vi, years = LEVELS[(i // len(FAMILIES)) % len(LEVELS)]
    title, skills, bullets = FAMILIES[fam]
    name = f"{rng.choice(HO)} {rng.choice(DEM)} {rng.choice(TEN)}"
    first = name.split()[-1]
    slug = _ascii(first + name.split()[0])
    pii = {
        "name": name,
        "email": f"{slug}.{i:02d}@example.com",
        "phone": f"0912 000 3{i:02d}",
        "dob": f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/"
        f"{2004 - years - rng.randint(0, 2)}",
        "address": f"Số {rng.randint(2, 98)} ngõ {rng.randint(10, 300)} phường Dịch Vọng, "
        "quận Cầu Giấy",
        "linkedin": f"linkedin.com/in/{slug}-{i:02d}",
    }
    full_title = f"{lvl_vi} {title}".strip()
    contact = [
        f"Email: {pii['email']}",
        f"Điện thoại: {pii['phone']}",
        f"Ngày sinh: {pii['dob']}",
        f"Địa chỉ: {pii['address']}",
        pii["linkedin"],
    ]
    sections = [
        (
            "MỤC TIÊU NGHỀ NGHIỆP",
            [f"Tìm vị trí {full_title} để đóng góp vào sản phẩm phục vụ nhiều người dùng."],
        )
    ]
    if years:
        start = 2026 - years
        exp = [
            f"{rng.choice(COMPANIES)} | 01/{start} – nay",
            full_title,
            *[f"- {b}" for b in bullets],
        ]
        sections.append(("KINH NGHIỆM LÀM VIỆC", exp))
    else:
        sections.append(("DỰ ÁN", ["Đồ án tốt nghiệp | 02/2026 – 06/2026",
                                   *[f"- {b}" for b in bullets[:2]]]))  # fmt: skip
    sections.append(("HỌC VẤN", [f"{rng.choice(SCHOOLS)} | Công nghệ thông tin | "
                                 f"{2022 - years} – {2026 - years}"]))  # fmt: skip
    skill_line = ", ".join(skills)
    return {
        "family": fam, "level": lvl_key, "years": years, "name": name, "title": full_title,
        "contact": contact, "pii": pii, "skills": skills,
        "sections": [*sections, ("KỸ NĂNG", [skill_line])],
        # PDF 2 cột / DOCX bố cục: liên hệ và kỹ năng ở cột trái
        "left": [("LIÊN HỆ", contact), ("KỸ NĂNG", skills)],
        "right": sections,
    }  # fmt: skip


def render(p: dict, fmt: str, font: str) -> bytes:
    from scripts.make_cv_samples import (
        make_docx_headings,
        make_docx_layout,
        make_pdf_1col,
        make_pdf_2col,
    )

    if fmt == "pdf_1col":
        return make_pdf_1col(p, font)
    if fmt == "docx_headings":
        return make_docx_headings(p)
    two_col = {**p, "sections": p["right"]}
    return make_pdf_2col(two_col, font) if fmt == "pdf_2col" else make_docx_layout(two_col)


def build(out: Path = OUT, seed: int = SEED, make_zip: bool = False) -> dict:
    from scripts.make_cv_samples import FONTS, make_encrypted_pdf, make_pdf_1col, make_scan_pdf

    font = next((f for f in FONTS if Path(f).exists()), None)
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for i in range(N_GOOD):
        p = persona(i, rng)
        fmt = FORMATS[i % len(FORMATS)]
        ext = "pdf" if fmt.startswith("pdf") else "docx"
        name = f"cv_{i + 1:02d}.{ext}"
        (out / name).write_bytes(render(p, fmt, font))
        files.append({"file": name, "format": fmt, "expect": "parsed", "family": p["family"],
                      "level": p["level"], "years": p["years"], "title": p["title"],
                      "skills": p["skills"], "pii": p["pii"]})  # fmt: skip
    bad_p = persona(N_GOOD, rng)
    bad = [
        ("cv_48_scan.pdf", make_scan_pdf(make_pdf_1col(bad_p, font)), "ocr_required"),
        ("cv_49_mat_khau.pdf", make_encrypted_pdf(bad_p, font), "encrypted"),
        ("cv_50_hong.pdf", b"%PDF-1.4\n" + rng.randbytes(2048), "corrupt_file"),
    ]
    for name, data, code in bad:
        (out / name).write_bytes(data)
        files.append({"file": name, "format": "bad", "expect": "failed", "error": code,
                      "pii": bad_p["pii"]})  # fmt: skip
    manifest = {"seed": seed, "n": len(files), "files": files}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                       encoding="utf-8")  # fmt: skip
    if make_zip:
        with zipfile.ZipFile(out.parent / "cv_batch_50.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(out / f["file"], f["file"])
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--zip", action="store_true")
    args = ap.parse_args(argv)
    m = build(args.out, args.seed, args.zip)
    fams: dict[str, int] = {}
    for f in m["files"]:
        fams[f.get("family", "lỗi")] = fams.get(f.get("family", "lỗi"), 0) + 1
    print(f"{m['n']} file → {args.out} · {fams}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
