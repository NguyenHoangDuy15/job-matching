"""Nhận diện JD cho HR (S5-D03, US-23): kỹ năng bắt buộc / ưu tiên, số năm kinh nghiệm, cấp bậc.

Hàm thuần, không gọi DB / mạng: dùng lại `prepare_jd` (cùng bộ gắn kỹ năng khi crawl và khi chấm
JD dán), thêm phần HR cần để chỉnh rồi lưu:
  - mỗi kỹ năng kèm đoạn trích JD tô vàng, độ tin cậy, nguồn (từ điển / mô hình)
  - khoảng số năm "3–5 năm" → (3, 5) kèm câu trích
  - cấp bậc: tiêu đề → dòng "Cấp bậc: …" trong JD → số năm, kèm cách suy
  - nhóm nghề, hình thức làm việc, các mục JD đã tách để điền sẵn form
Không ghi gì: HR chỉnh xong thì web lưu thẳng core.jobs / core.job_skills qua Supabase (RLS).
"""

from __future__ import annotations

import re

from ranking.gap import FAMILY_NAMES, _terms, snippet
from ranking.single import FEW_SKILLS, PreparedJd, prepare_jd, years_range_from_jd

# "Cấp bậc: Trưởng nhóm", "Level: Senior", "Vị trí: Junior Developer" (một dòng riêng)
_LEVEL_LINE = re.compile(
    r"^\s*[-•*]?\s*(?:cấp bậc|cấp độ|level|job level|seniority|vị trí|position)"
    r"\s*[:：-]\s*(.{2,80})$",
    re.IGNORECASE | re.MULTILINE,
)
WARNINGS_VI = {
    "no_skills": "Không nhận diện được kỹ năng nào. Hãy thêm kỹ năng bằng tay.",
    "few_skills": "Chỉ nhận diện được ít kỹ năng ({n}). Kiểm tra và thêm kỹ năng còn thiếu.",
    "no_required": "Chưa có kỹ năng bắt buộc. JD nên có mục Yêu cầu để lọc ứng viên chính xác.",
    "no_years": "JD không ghi số năm kinh nghiệm. Có thể nhập tay nếu cần.",
    "seniority_unknown": "Chưa suy được cấp bậc từ tiêu đề hay số năm. Hãy chọn cấp bậc.",
    "llm_added": "{n} kỹ năng do AI gợi ý thêm (JD ít từ khóa quen thuộc). Kiểm tra trước khi lưu.",
    "llm_unavailable": "Chưa gọi được AI để gợi ý thêm kỹ năng. Hãy thêm kỹ năng bằng tay.",
}


def _warn(code: str, **kw) -> dict:
    return {"code": code, **kw, "message_vi": WARNINGS_VI[code].format(**kw)}


def _sentence(text: str, span: tuple[int, int] | None) -> str | None:
    """Dòng chứa đoạn khớp (câu trích cho số năm)."""
    if not span:
        return None
    a = text.rfind("\n", 0, span[0]) + 1
    b = text.find("\n", span[1])
    return text[a : b if b >= 0 else len(text)].strip(" -•*\t") or None


def seniority_of(jd: PreparedJd, years: float | None) -> tuple[str | None, str, str | None]:
    """(cấp bậc, cách suy, đoạn căn cứ): tiêu đề → dòng "Cấp bậc:" → số năm (mức HR thấy)."""
    from ingestion.seniority import from_source, from_title, from_years

    if lv := from_title(jd.title):
        return lv, "title", jd.title
    for m in _LEVEL_LINE.finditer(jd.text):
        value = m.group(1).strip()
        if lv := from_title(value) or from_source(value):
            return lv, "jd_level", m.group(0).strip(" -•*\t")
    if (lv := from_years(years)) is not None:
        return lv, "years", None
    return None, "none", None


def parse_jd(raw_text: str, labeler, tax, analyzer) -> dict:
    """Văn bản JD → đề xuất cho form tạo JD của HR. JdError khi JD quá ngắn / quá dài."""
    jd = prepare_jd(raw_text, labeler, tax, analyzer, count=lambda s: len(s.split()))
    by_slug = {r.skill_id: r for r in jd.labels}
    skills = []
    for slug, name, level in jd.skills:  # đã sắp: bắt buộc trước
        r = by_slug.get(slug)
        skills.append({
            "skill_id": slug, "name": name, "level": level,
            "confidence": round(float(r.confidence), 2) if r else None,
            "extractor": r.extractor if r else "dict",
            "evidence": snippet(jd.evidence.get(slug), _terms(slug, tax, (name,))),
        })  # fmt: skip
    listed = {s["skill_id"] for s in skills}
    mentioned = sorted(
        {r.skill_id for r in jd.labels if r.level == "mentioned" and r.skill_id not in listed}
    )
    lo, hi, span = years_range_from_jd(jd.text, pick="max")
    sen, sen_method, sen_basis = seniority_of(jd, lo)
    fam = jd.family_id or 8
    n_req = sum(1 for s in skills if s["level"] == "required")

    warnings = []
    if not skills:
        warnings.append(_warn("no_skills"))
    elif len(skills) <= FEW_SKILLS:
        warnings.append(_warn("few_skills", n=len(skills)))
    if skills and n_req == 0:
        warnings.append(_warn("no_required"))
    if lo is None:
        warnings.append(_warn("no_years"))
    if sen is None:
        warnings.append(_warn("seniority_unknown"))
    llm = jd.llm or {"status": "off"}
    if llm.get("added"):
        warnings.append(_warn("llm_added", n=llm["added"]))
    elif llm.get("status") in ("unavailable", "over_budget"):
        warnings.append(_warn("llm_unavailable"))

    from ranking.single import _skill_name

    return {
        "title": jd.title,
        "skills": skills,
        "counts": {"required": n_req, "preferred": len(skills) - n_req},
        "mentioned": [{"skill_id": s, "name": _skill_name(tax, s)} for s in mentioned],
        "years_exp_min": lo,
        "years_exp_max": hi,
        "years_evidence": _sentence(jd.text, span),
        "seniority": sen,
        "seniority_method": sen_method,
        "seniority_evidence": sen_basis,
        "job_family": {
            "id": fam,
            "name": FAMILY_NAMES[fam],
            "method": jd.family_method,
        },  # fmt: skip
        "work_mode": jd.work_mode,
        "sections": {
            k: jd.sections.get(k) for k in ("description", "requirements", "preferred", "benefits")
        },  # fmt: skip
        "section_method": jd.section_method,
        "jd_sha256": jd.sha256,
        "warnings": warnings,
        "llm": {k: llm.get(k) for k in ("status", "model", "added") if k in llm},
    }
