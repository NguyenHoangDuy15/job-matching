"""Chấm độ khớp CV với MỘT JD (S5-D01, US-20): tin có sẵn trong kho, JD dán, hoặc JD tải file.

Cùng thang 0–100 với Top N (S4-D04):
- Tin có sẵn: K, E lấy đúng phân vị của tin trong kho, chấm bằng `ranking.rank.score_job` (hàm
  Top N dùng) → cùng tin + cùng CV ra CÙNG điểm.
- JD ngoài kho: làm sạch → tách section (skillkit.sections) → trích kỹ năng (SkillLabeler, cùng bộ
  gắn nhãn khi crawl) → số năm, cấp bậc, hình thức → cắt đoạn + vector (cùng chunker, cùng model
  với kho) → K = BM25 bằng IDF của kho, E = max-cosine theo đoạn; cả hai lấy phân vị SO VỚI KHO
  (`percentile_of`) → M, X, H bằng `score_job`.
Hàm thuần trừ `embed` (truyền vào), để test không cần mạng.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from ranking.engine import JobMeta, Snapshot
from ranking.percentile import percentile_of
from ranking.rank import CvInput, ScoredJob, score_job
from ranking.semantic import maxsim

MIN_CHARS = 200
MAX_CHARS = 20_000
FEW_SKILLS = 3  # JD chỉ nêu ≤ 3 kỹ năng: M kém tin cậy (cảnh báo, S4-D06 trường hợp 3)
PASTE_ID = -1  # id giả cho JD ngoài kho trong JobMeta (không trùng id thật)

_YEARS = [  # (mẫu, nhóm số) — lấy số NHỎ NHẤT của khoảng "2–4 năm", "3+ years"
    re.compile(
        r"(?:ít nhất|tối thiểu|trên|từ|hơn|>=?|≥)?\s*(\d+(?:[.,]\d+)?)\s*(?:\+|\s*(?:[-–~]|đến|to)"
        r"\s*(\d+(?:[.,]\d+)?))?\s*(?:năm|years?|yrs?)\b(?:[^.\n]{0,40}?)(?:kinh nghiệm|"
        r"experience|kn\b)",
        re.IGNORECASE,
    ),  # fmt: skip
    re.compile(
        r"(?:kinh nghiệm|experience)[^.\n\d]{0,30}?(\d+(?:[.,]\d+)?)\s*(?:\+|\s*(?:[-–~]|đến|to)"
        r"\s*(\d+(?:[.,]\d+)?))?\s*(?:năm|years?|yrs?)\b",
        re.IGNORECASE,
    ),  # fmt: skip
    # "at least 2 years as a mobile developer", "3+ năm ở vị trí tương đương" (S5-D06): không có
    # chữ "kinh nghiệm / experience" nhưng nói rõ số năm làm một vai trò
    re.compile(
        r"(?:at least|minimum(?: of)?|ít nhất|tối thiểu)?\s*(\d+(?:[.,]\d+)?)\s*(?:\+|\s*[-–~]\s*"
        r"(\d+(?:[.,]\d+)?))?\s*(?:năm|years?)\s+(?:as an?|as|in the role of|ở vị trí)\s",
        re.IGNORECASE,
    ),  # fmt: skip
]
_NO_EXP = re.compile(
    r"không (?:yêu cầu|cần) kinh nghiệm|chưa có kinh nghiệm|no experience (?:required|needed)"
    r"|fresh(?:er)? (?:welcome|graduates?)",
    re.IGNORECASE,
)


class JdError(ValueError):
    """JD không dùng được: mã lỗi cho API (jd_too_short, jd_too_long, ...)."""

    def __init__(self, code: str, message_vi: str):
        super().__init__(code)
        self.code = code
        self.message_vi = message_vi


def normalize_jd_text(text: str) -> str:
    """Bỏ thẻ HTML nếu dán từ trang web, gộp khoảng trắng thừa, giữ xuống dòng (để tách section).
    Không kiểm độ dài: JD HR đã lưu dùng thẳng (S6-D01)."""
    from skillkit.sections import html_to_text

    if "<" in text and re.search(r"</?(?:p|div|br|li|ul|h\d)\b", text, re.IGNORECASE):
        text = html_to_text(text)
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in text.replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def clean_jd_text(text: str) -> str:
    """`normalize_jd_text` + kiểm độ dài cho JD dán / tải file."""
    out = normalize_jd_text(text)
    if len(out) < MIN_CHARS:
        raise JdError("jd_too_short", f"Nội dung JD quá ngắn (tối thiểu {MIN_CHARS} ký tự), "
                      "hãy dán đủ phần mô tả và yêu cầu.")  # fmt: skip
    if len(out) > MAX_CHARS:
        raise JdError("jd_too_long", f"Nội dung JD quá dài (tối đa {MAX_CHARS:,} ký tự)."
                      .replace(",", "."))  # fmt: skip
    return out


def years_from_jd(text: str) -> float | None:
    """Số năm kinh nghiệm TỐI THIỂU JD yêu cầu: '3+ years experience' → 3, 'từ 2–4 năm kinh
    nghiệm' → 2, 'không yêu cầu kinh nghiệm' → 0. Không thấy → None (X không áp dụng)."""
    return years_range_from_jd(text)[0]


def years_range_from_jd(
    text: str, pick: str = "min"
) -> tuple[float | None, float | None, tuple[int, int] | None]:
    """(tối thiểu, tối đa, vị trí đoạn khớp) — '2–4 năm' → (2, 4), '3+ năm' → (3, None).
    Nhiều lần nhắc: `pick="min"` lấy lần có số nhỏ nhất (X khi chấm điểm, như S5-D01);
    `pick="max"` lấy lần lớn nhất — "10+ năm, trong đó 4+ năm kiến trúc" → 10: ứng viên phải đạt
    mọi mức JD nêu (form HR, S5-D03)."""
    if m := _NO_EXP.search(text):
        return 0.0, None, m.span()
    best = None
    for pat in _YEARS:
        for m in pat.finditer(text):
            lo = float(m.group(1).replace(",", "."))
            hi = float(m.group(2).replace(",", ".")) if m.group(2) else None
            if not 0 < lo <= 20 or (hi is not None and not lo <= hi <= 30):
                continue
            if best is None or (lo < best[0] if pick == "min" else lo > best[0]):
                best = (lo, hi, m.span())
    return best if best else (None, None, None)


def text_from_columns(
    title: str | None,
    description: str | None,
    requirements: str | None,
    preferred: str | None,
    jd_text: str | None = None,
) -> str:
    """Ghép các cột section của tin crawl thành văn bản JD CÓ tiêu đề mục, để tách section ra
    lại đúng cột (không có tiêu đề: mọi dòng rơi vào Mô tả, kỹ năng bắt buộc thành "chỉ nhắc")."""
    parts = [title or ""]
    for head, body in (("Mô tả công việc", description), ("Yêu cầu ứng viên", requirements),
                       ("Ưu tiên", preferred)):  # fmt: skip
        if body and body.strip():
            parts.append(f"{head}\n{body.strip()}")
    if len(parts) == 1 and jd_text:
        parts.append(jd_text)
    return "\n\n".join(p for p in parts if p)


def guess_title(text: str) -> str:
    """Dòng đầu có chữ, ngắn: thường là chức danh khi dán JD."""
    for line in text.splitlines():
        line = line.strip(" -*•:#")
        if 3 <= len(line) <= 120:
            return line
    return "JD đã dán"


@dataclass(frozen=True)
class PreparedJd:
    title: str
    text: str  # đã làm sạch
    sha256: str
    sections: dict[str, str | None]
    skills: tuple[tuple[str, str, str], ...]  # (slug, tên, required | preferred)
    years_exp_min: float | None
    seniority: str | None
    work_mode: str
    tokens: list[str]
    chunks: list = field(default_factory=list)  # embedding.chunker.Chunk
    section_method: str = "fallback"
    evidence: dict = field(default_factory=dict)  # slug → câu JD chứa kỹ năng (S5-D02)
    family_id: int | None = None  # None: không rõ nhóm nghề → so với mọi nhóm nghề
    labels: tuple = ()  # mọi JobSkill bộ gắn kỹ năng trả (cả "mentioned"), cho /jd/parse
    family_method: str = "other"
    llm: dict = field(default_factory=dict)  # Tầng 3: status, model, added (S5-D04)

    def as_meta(self) -> JobMeta:
        return JobMeta(id=PASTE_ID, public_id=None, title=self.title, company=None,
                       work_mode=self.work_mode, valid_through=None, apply_url=None,
                       years_exp_min=self.years_exp_min, skills=self.skills,
                       seniority=self.seniority, family_id=self.family_id)  # fmt: skip


def prepare_jd(raw_text: str, labeler, tax, analyzer, count=None) -> PreparedJd:
    """Văn bản JD (đã trích từ file nếu có) → mọi thứ cần để chấm. Không gọi mạng."""
    from ingestion.seniority import from_title, from_years
    from ingestion.work_mode import mode_from_text
    from skillkit.sections import split_text

    text = clean_jd_text(raw_text)
    title = guess_title(text)
    secs = split_text(text)
    cols = secs.columns()
    if hasattr(labeler, "label_columns_info"):  # phễu 3 tầng (S5-D04)
        rows, llm = labeler.label_columns_info("paste", cols)
    else:
        rows, llm = labeler.label_columns("paste", cols), {"status": "off"}
    skills = _order_skills(
        (r.skill_id, _skill_name(tax, r.skill_id), r.level)
        for r in rows
        if r.level in ("required", "preferred")
    )
    from ingestion.job_family import infer_job_family

    fam, fam_method = infer_job_family(title, [s for s, _, lvl in skills if lvl == "required"])
    evidence = {r.skill_id: r.evidence for r in rows if r.level in ("required", "preferred")}
    years = years_from_jd(text)
    return _materialize(
        text, title, cols, skills, analyzer, count,
        years=years, seniority=from_title(title) or from_years(years),
        work_mode=mode_from_text(text) or "onsite", section_method=secs.method,
        evidence=evidence, family_id=None if fam_method == "other" else fam,
        family_method=fam_method, labels=tuple(rows), llm=llm,
    )  # fmt: skip


def prepare_hr_job(job: dict, tax, analyzer, count=None) -> PreparedJd:
    """JD HR đã lưu (`core.jobs` origin='hr' + `core.job_skills`, S6-D01) → PreparedJd chấm như JD
    dán ở /match/single-jd: CÙNG văn bản ghép từ cột section (`text_from_columns`), tách section
    lại bằng CÙNG bộ tách, CÙNG token BM25, CÙNG đoạn + vector, nên cùng CV ra cùng K, E, M, X, H
    như ứng viên dán đúng JD đó.

    Khác JD dán ở chỗ KHÔNG gắn kỹ năng lại: lấy kỹ năng, số năm, cấp bậc HR đã duyệt trong DB
    (HR có thể sửa tay kỹ năng, extractor='human'); thiếu số năm / cấp bậc thì suy như JD dán."""
    from ingestion.seniority import from_title, from_years
    from ingestion.work_mode import mode_from_text
    from skillkit.sections import split_text

    title = (job.get("title") or "").strip() or "JD"
    joined = text_from_columns(
        title, job.get("description"), job.get("requirements"), job.get("preferred")
    )
    text = normalize_jd_text(joined)
    # Tách lại section từ văn bản ghép, KHÔNG dùng thẳng cột DB: JD dán và tin crawl đều qua bộ
    # tách này (vd. dòng kết thúc bằng ":" là tiêu đề, không vào nội dung) → cùng token, cùng đoạn
    secs = split_text(text)
    cols = secs.columns()
    skills = _order_skills(
        (str(s.get("skill_id") or s["slug"]), str(s.get("name") or s.get("skill_id") or s["slug"]),
         str(s["level"]))
        for s in job.get("skills") or []
        if s.get("level") in ("required", "preferred") and (s.get("skill_id") or s.get("slug"))
    )  # fmt: skip
    years = job.get("years_exp_min")
    years = float(years) if years is not None else years_from_jd(text)
    seniority = job.get("seniority") or from_title(title) or from_years(years)
    family = job.get("job_family_id")
    return _materialize(
        text, title, cols, skills, analyzer, count,
        years=years, seniority=seniority,
        work_mode=(job.get("work_mode") if job.get("work_mode") not in (None, "unknown") else None)
        or mode_from_text(text) or "onsite",
        section_method=secs.method, evidence={},
        family_id=int(family) if family is not None else None,
        family_method="db" if family is not None else "other",
    )  # fmt: skip


def _order_skills(items) -> tuple[tuple[str, str, str], ...]:
    """Bắt buộc trước, rồi theo slug: cùng thứ tự cho JD dán và JD HR (đoạn tóm tắt, M)."""
    return tuple(sorted(items, key=lambda x: (x[2] != "required", x[0])))


def _materialize(
    text: str, title: str, cols: dict, skills: tuple, analyzer, count, *, years, seniority,
    work_mode: str, section_method: str, evidence: dict, family_id, family_method: str,
    labels: tuple = (), llm: dict | None = None,
) -> PreparedJd:  # fmt: skip
    """Phần chung của JD dán và JD HR: token BM25, đoạn để vector hóa."""
    from embedding.chunker import JobText, approx_tokens, job_chunks
    from retrieval.bm25 import JobDoc, job_tokens

    doc = JobDoc(PASTE_ID, title, cols.get("requirements"), cols.get("preferred"),
                 cols.get("description"), jd_text=text)  # fmt: skip
    jt = JobText(
        title=title, seniority=seniority, work_mode=work_mode,
        skills_required=tuple(n for _, n, lvl in skills if lvl == "required"),
        skills_preferred=tuple(n for _, n, lvl in skills if lvl == "preferred"),
        sections={k: cols.get(k) for k in ("description", "requirements", "preferred")},
        jd_text=None if any(cols.get(k) for k in ("description", "requirements")) else text,
    )  # fmt: skip
    # Đếm token bằng ước lượng dư, KHÔNG để job_chunks tự nạp tokenizer bge-m3 (~400 MB): API
    # trên Render chỉ có 512 MB, nạp tokenizer là bị kill (sự cố 01/12; như cv_chunk_list, match.py)
    chunks = job_chunks(jt, count or approx_tokens)
    return PreparedJd(
        title=title, text=text, sha256=hashlib.sha256(text.encode()).hexdigest(),
        sections=cols, skills=skills, years_exp_min=years, seniority=seniority,
        work_mode=work_mode, tokens=job_tokens(doc, analyzer), chunks=chunks,
        section_method=section_method, evidence=evidence, family_id=family_id,
        labels=labels, family_method=family_method, llm=llm or {},
    )  # fmt: skip


def _skill_name(tax, slug: str) -> str:
    try:
        return tax.get(slug).name
    except Exception:  # noqa: BLE001 — slug lạ: hiện slug
        return slug


def score_in_corpus(snapshot: Snapshot, job_id: int, cv: CvInput, kw, sem, tax, cfg):
    """Tin có trong kho: CÙNG đường Top N (phân vị của tin trong kho + score_job)."""
    job = snapshot.jobs[job_id]
    k = kw.k_of(job_id) if kw is not None else None
    e = sem.e_of(job_id) if sem is not None else None
    return score_job(job, cv, k, e, tax, cfg)


def jd_vectors(jd: PreparedJd, embed: Callable[[list[str]], np.ndarray] | None):
    """Vector các đoạn JD (chuẩn hóa L2), tính MỘT lần rồi chấm nhiều CV (HR, S6-D01)."""
    if embed is None or not jd.chunks:
        return None
    vecs = np.asarray(embed([c.content for c in jd.chunks]), dtype=np.float32)
    return vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-12)


def score_external(
    snapshot: Snapshot,
    jd: PreparedJd,
    cv: CvInput,
    kw,
    sem,
    tax,
    cfg,
    embed: Callable[[list[str]], np.ndarray] | None,
    jd_vecs: np.ndarray | None = None,
) -> tuple[ScoredJob | None, dict]:
    """JD ngoài kho: K, E = phân vị so với kho; trả (kết quả, số thô để ghi log / test).
    `jd_vecs`: vector JD đã tính (`jd_vectors`), bỏ qua `embed` — HR chấm 1 JD với cả lô CV."""
    raw: dict = {}
    k = None
    if kw is not None:
        raw["bm25"] = snapshot.keyword.external_raw(cv.query_tokens, jd.tokens)
        k = percentile_of(raw["bm25"], kw.scores, zero_is_zero=True)
    e = None
    if sem is not None and cv.vectors is not None:
        vecs = jd_vecs if jd_vecs is not None else jd_vectors(jd, embed)
        if vecs is not None and len(vecs):
            q = np.asarray(cv.vectors, dtype=np.float32)
            q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
            raw["e_raw"] = float(maxsim(q, vecs, np.zeros(1, dtype=np.int64))[0])
            e = percentile_of(raw["e_raw"], sem.raw)
    return score_job(jd.as_meta(), cv, k, e, tax, cfg), raw


WARNINGS_VI = {
    "no_skills": "Không đủ thông tin kỹ năng: JD không nêu kỹ năng nào trong từ điển, điểm tính "
    "trên các thành phần còn lại.",
    "few_skills": "JD chỉ nêu {n} kỹ năng, điểm Kỹ năng kém tin cậy.",
    "short_jd": "JD ngắn, nên dán đủ phần Yêu cầu.",
    "components_dropped": "Điểm chỉ dựa trên {k}/4 thành phần, trọng số đã chia lại (tổng vẫn "
    "bằng 1).",
    "cv_not_confirmed": "CV chưa xác nhận hồ sơ: xác nhận để điểm sát hơn.",
    "job_closed": "Tin này đã đóng hoặc hết hạn: điểm chấm theo nội dung tin lúc đóng.",
}


def _warn(code: str, **kw) -> dict:
    extra = {k: v for k, v in kw.items() if k != "n" and k != "k"}
    return {"code": code, "message_vi": WARNINGS_VI[code].format(**kw), **extra}


def warnings_for(jd: PreparedJd | None, scored: ScoredJob | None, cv_confirmed: bool) -> list:
    """Cảnh báo cho trang kết quả (wireframe S4-H08 màn 2). Số kỹ năng lấy từ JD dán / file, hoặc
    từ tin trong kho khi chọn tin (S5-D05: tin không có kỹ năng cũng phải báo "Không đủ thông tin
    kỹ năng", AC US-20)."""
    out = []
    skills = jd.skills if jd is not None else (scored.job.skills if scored is not None else None)
    if skills is not None:
        n = len(skills)
        if n == 0:
            out.append(_warn("no_skills"))
        elif n <= FEW_SKILLS:
            out.append(_warn("few_skills", n=n))
    if jd is not None and jd.section_method == "fallback" and len(jd.text) < 600:
        out.append(_warn("short_jd"))
    if scored is not None:
        miss = [c for c, v in scored.combined.components.items() if v is None]
        if miss:
            out.append(_warn("components_dropped", k=4 - len(miss), missing=miss))
    if not cv_confirmed:
        out.append(_warn("cv_not_confirmed"))
    return out
