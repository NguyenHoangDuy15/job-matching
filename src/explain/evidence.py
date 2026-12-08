"""Bảng bằng chứng của một cặp CV–JD (S7-D01, US-30): nguồn DUY NHẤT LLM được dựa vào khi viết
giải thích, và cũng là thước để kiểm tra "không bịa".

Dựng từ kết quả chấm sẵn có, không đọc lại CV / JD:
  gap (ranking.gap.build_gap)   kỹ năng JD bắt buộc / ưu tiên, mỗi kỹ năng một nhóm
                                 strong (có bằng chứng) · weak (chưa rõ) · missing (CV chưa có)
  điểm H, số năm CV / số năm tin yêu cầu

Không đưa đoạn trích CV vào bảng (quyền riêng tư: bảng được gửi cho Gemini). Đoạn trích JD là tin
tuyển dụng công khai nên giữ, cắt ngắn.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from functools import lru_cache

GROUPS = ("strong", "weak", "missing")
GROUP_VI = {"strong": "có bằng chứng", "weak": "chưa thể hiện rõ", "missing": "CV chưa thể hiện"}


def fit_level(score: int | None) -> str | None:
    """Mức độ phù hợp thay cho con số (S7-D06: câu giải thích hay nhắc lại "Bạn đạt 65 điểm" dù
    thẻ đã hiện điểm). Ngưỡng theo phân bố điểm Top N thật: < 50 thấp, < 75 trung bình."""
    if score is None:
        return None
    return "thấp" if score < 50 else ("trung bình" if score < 75 else "cao")


LEVEL_VI = {"required": "bắt buộc", "preferred": "ưu tiên"}
CV_EVIDENCE_VI = {
    "strong": "có trong kinh nghiệm/dự án",
    "listed": "chỉ liệt kê",
    "user_added": "người dùng tự thêm",
}


@dataclass(frozen=True)
class Row:
    id: str  # slug kỹ năng JD
    name: str
    level: str  # required | preferred
    group: str  # strong | weak | missing
    via_id: str | None = None  # kỹ năng CV dùng để khớp khi không khớp đúng tên
    via: str | None = None
    cv_evidence: str | None = None  # strong | listed | user_added
    jd_quote: str | None = None
    market_pct: int | None = None  # % tin cùng nhóm nghề yêu cầu kỹ năng


@dataclass(frozen=True)
class EvidenceTable:
    job_title: str
    score: int | None  # H 0–100
    cv_years: float | None
    required_years: float | None
    rows: tuple[Row, ...] = field(default_factory=tuple)
    dropped: int = 0  # số kỹ năng bị bỏ vì vượt max_rows

    # ---- tập hợp dùng cho kiểm tra -------------------------------------------------------
    def ids(self, *groups: str) -> set[str]:
        gs = groups or GROUPS
        return {r.id for r in self.rows if r.group in gs}

    def via_ids(self, *groups: str) -> set[str]:
        gs = groups or GROUPS
        return {r.via_id for r in self.rows if r.group in gs and r.via_id}

    def row(self, skill_id: str) -> Row | None:
        return next((r for r in self.rows if r.id == skill_id), None)

    def numbers(self) -> set[str]:
        """Mọi con số câu giải thích được phép nhắc (chuẩn hóa: dấu phẩy thập phân → chấm)."""
        out: set[str] = set()

        def add(v):
            if v is None:
                return
            f = float(v)
            out.add(f"{f:g}")
            out.add(str(round(f)))

        add(self.cv_years)
        add(self.required_years)
        for r in self.rows:
            add(r.market_pct)
        for lvl in ("required", "preferred"):
            rows = [r for r in self.rows if r.level == lvl]
            add(len(rows))
            add(sum(r.group != "missing" for r in rows))
            add(sum(r.group == "strong" for r in rows))
        add(len(self.rows))
        return out

    # ---- tuần tự hóa ---------------------------------------------------------------------
    def as_prompt_dict(self) -> dict:
        years = None
        if self.cv_years is not None or self.required_years is not None:
            enough = (
                None
                if self.cv_years is None or self.required_years is None
                else self.cv_years >= self.required_years
            )
            years = {"cv": self.cv_years, "tin_yeu_cau": self.required_years, "du": enough}
        return {
            "vi_tri": self.job_title,
            "muc_do_phu_hop": fit_level(self.score),
            "so_nam_kinh_nghiem": years,
            "ky_nang": [
                {
                    k: v
                    for k, v in {
                        "skill_id": r.id,
                        "ten": r.name,
                        "muc": LEVEL_VI[r.level],
                        "nhom": GROUP_VI[r.group],
                        "khop_qua": r.via,
                        "bang_chung_cv": CV_EVIDENCE_VI.get(r.cv_evidence or ""),
                        "trich_jd": r.jd_quote,
                        "pct_tin_cung_nhom": r.market_pct,
                    }.items()
                    if v is not None
                }
                for r in self.rows
            ],
        }

    def digest(self, prompt_version: str) -> bytes:
        """Khóa cache: cùng bảng + cùng phiên bản prompt → cùng giải thích."""
        raw = json.dumps(self.as_prompt_dict(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(f"{prompt_version}\n{raw}".encode()).digest()


def _quote(item: dict, limit: int) -> str | None:
    s = item.get("jd_snippet")
    text = s.get("text") if isinstance(s, dict) else s
    if not text:
        return None
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_table(
    gap: dict | None,
    *,
    job_title: str,
    score: float | None,
    cv_years: float | None,
    required_years: float | None,
    max_rows: int = 20,
    max_per_group: int | dict | None = None,
    quote_chars: int = 120,
) -> EvidenceTable:
    """gap: JSON của build_gap (dùng `items` đầy đủ). Bắt buộc trước, trong mỗi mức theo nhóm
    có bằng chứng → chưa rõ → thiếu; mỗi nhóm giữ tối đa `max_per_group` kỹ năng (bắt buộc trước,
    rồi % tin cùng nhóm nghề yêu cầu), tổng tối đa `max_rows`."""
    items = list((gap or {}).get("items") or [])
    order = {g: i for i, g in enumerate(GROUPS)}
    items.sort(key=lambda it: (it.get("level") != "required", order.get(it.get("group"), 9)))
    rows = []
    for it in items[:max_rows]:
        g = it.get("group")
        if g not in GROUPS or it.get("level") not in LEVEL_VI:
            continue
        ms = it.get("market_share")
        share = ms.get("share") if isinstance(ms, dict) else ms
        rows.append(
            Row(
                id=it["skill_id"],
                name=it.get("skill") or it["skill_id"],
                level=it["level"],
                group=g,
                via_id=it.get("via") if g != "missing" else None,
                via=it.get("via_skill") if g != "missing" else None,
                cv_evidence=it.get("evidence") if g != "missing" else None,
                jd_quote=_quote(it, quote_chars),
                market_pct=None if share is None else round(float(share) * 100),
            )
        )
    table = EvidenceTable(
        job_title=(job_title or "").strip()[:120],
        score=None if score is None else round(score),
        cv_years=None if cv_years is None else round(float(cv_years), 1),
        required_years=None if required_years is None else round(float(required_years), 1),
        rows=tuple(rows),
        dropped=max(0, len(items) - max_rows),
    )
    return trim(table, max_per_group) if max_per_group is not None else table


def trim(table: EvidenceTable, max_per_group: int | dict) -> EvidenceTable:
    """Mỗi nhóm giữ tối đa `max_per_group` kỹ năng: bắt buộc trước, rồi % tin cùng nhóm nghề yêu
    cầu giảm dần. Bảng nhỏ → LLM không liệt kê dài (S7-D01, prompt v2: gửi 20 dòng thì LLM liệt kê
    5–12 kỹ năng một câu). `max_per_group`: một số cho mọi nhóm hoặc {nhóm: số}."""
    caps = (
        max_per_group if isinstance(max_per_group, dict) else dict.fromkeys(GROUPS, max_per_group)
    )
    soft = _soft_ids()
    keep: list[Row] = []
    for g in GROUPS:
        rows = [r for r in table.rows if r.group == g]
        # S8 (đọc 20 ca HR điểm thấp): kỹ năng mềm (Giao tiếp, Tiếng Anh…) có % thị trường cao nên
        # chiếm hết 2 chỗ của nhóm thiếu → "Software Engineer Java, C#, Scala" khuyên hỏi về Tiếng
        # Anh, Giao tiếp. Kỹ năng chuyên môn đứng trước kỹ năng mềm cùng mức.
        rows.sort(key=lambda r: (r.level != "required", r.id in soft, -(r.market_pct or 0)))
        keep += rows[: int(caps.get(g, len(rows)))]
    keep.sort(key=lambda r: (r.level != "required", GROUPS.index(r.group)))
    return replace(table, rows=tuple(keep), dropped=table.dropped + len(table.rows) - len(keep))


@lru_cache(maxsize=1)
def _soft_ids() -> frozenset[str]:
    """Kỹ năng `kind: soft` trong config/skills.yaml (Giao tiếp, Tiếng Anh, Làm việc nhóm…)."""
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    return frozenset(s.id for s in load_taxonomy(SKILLS_YAML) if s.kind == "soft")


# ---- Kết quả đã lưu → bảng (S7-D02) ------------------------------------------------------------
def _via_slug(name: str | None, tax) -> str | None:
    """Top N lưu "via" là TÊN kỹ năng CV; Guard cần slug để nhận ra tên đó trong câu."""
    if not name or tax is None:
        return None
    index = tax.__dict__.setdefault("_name_index", {}) if hasattr(tax, "__dict__") else {}
    if not index:
        for slug, sk in tax._by_id.items():
            for n in [sk.name, *sk.aliases]:
                if n:
                    index.setdefault(n.casefold(), slug)
    return index.get(name.casefold())


def _name(slug: str | None, tax) -> str | None:
    if not slug:
        return None
    try:
        return tax.get(slug).name or slug
    except Exception:  # noqa: BLE001
        return slug


def items_from_stored(gap: dict | None, tax=None) -> list[dict]:
    """`gap` đã lưu ở app.match_results → dòng kiểu build_gap (`items`). Ba kiểu:
      chấm 1 JD   {"items": [...]}                      (build_gap, S5-D02): dùng nguyên
      Top N       {"matched": [...], "missing": [...]}  (save_match): suy nhóm như group_of
      HR xếp hạng {"strong"|"weak"|"missing": [...]}    (hr_rank): BỎ câu trích CV (`evidence`)
    Không dòng nào mang câu trích CV ra ngoài: bảng gửi LLM chỉ có tên, mức, nhóm."""
    gap = gap or {}
    if isinstance(gap.get("items"), list):
        return [{k: v for k, v in it.items() if k != "cv_snippet"} for it in gap["items"]]
    out: list[dict] = []
    if "matched" in gap:  # Top N
        for r in gap.get("matched") or []:
            strong = r.get("evidence") == "strong" and r.get("relation") in ("exact", "child")
            via_name = r.get("via") if r.get("relation") != "exact" else None
            via = _via_slug(via_name, tax)
            out.append(
                {
                    "skill_id": r["skill_id"],
                    "skill": r.get("skill"),
                    "level": r.get("level"),
                    "group": "strong" if strong else "weak",
                    "via": via,
                    "via_skill": via_name if via else None,
                    "evidence": r.get("evidence"),
                }
            )
        for r in gap.get("missing") or []:
            out.append(
                {
                    "skill_id": r["skill_id"],
                    "skill": r.get("skill"),
                    "level": r.get("level"),
                    "group": "missing",
                }
            )
        return out
    for group in ("strong", "weak", "missing"):  # HR xếp hạng
        for r in gap.get(group) or []:
            via = r.get("cv_skill") if r.get("relation") not in (None, "exact") else None
            out.append(
                {
                    "skill_id": r["skill_id"],
                    "skill": r.get("name"),
                    "level": r.get("level"),
                    "group": group,
                    "via": via if group != "missing" else None,
                    "via_skill": _name(via, tax) if group != "missing" else None,
                    "evidence": r.get("evidence_level") if group != "missing" else None,
                }
            )
    return out


def table_from_stored(
    gap: dict | None,
    *,
    job_title: str,
    score: float | None,
    cv_years: float | None,
    required_years: float | None,
    tax=None,
    max_rows: int = 20,
) -> EvidenceTable:
    """Bảng bằng chứng của MỘT dòng kết quả đã lưu (POST /explain)."""
    return build_table(
        {"items": items_from_stored(gap, tax)},
        job_title=job_title,
        score=score,
        cv_years=cv_years,
        required_years=required_years,
        max_rows=max_rows,
    )
