"""Bảng kỹ năng 3 nhóm cho Chấm độ khớp (S5-D02, US-21). Hàm thuần, không gọi DB / mạng.

Mỗi kỹ năng JD (bắt buộc / ưu tiên) vào đúng một nhóm:
  missing  CV chưa thể hiện kỹ năng này hay kỹ năng liên quan
  weak     có nhưng chưa thể hiện rõ: chỉ liệt kê, tự thêm, hoặc chỉ khớp qua kỹ năng cha / anh em
  strong   có bằng chứng trong kinh nghiệm / dự án, khớp đúng hoặc qua kỹ năng con
Kèm đoạn trích JD và CV song song (tên kỹ năng ở `highlight`), mục CV, % tin trong nhóm nghề yêu
cầu kỹ năng (mart.skill_weekly, tuần mới nhất) và việc nên làm. Thứ tự: thiếu → yếu → có bằng
chứng; trong mỗi nhóm bắt buộc trước, rồi % thị trường giảm dần.

Câu chữ: không bao giờ nói người dùng "không biết" một kỹ năng, chỉ nói "CV chưa thể hiện" (AC
US-21; có test).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from ranking.components import MatchDetail

SNIPPET_CHARS = 160
MIN_FAMILY_JOBS = 20  # nhóm nghề ít tin hơn: % không ổn định → dùng số của mọi nhóm nghề
ALL_FAMILIES = 0
FAMILY_NAMES = {
    0: "mọi nhóm nghề", 1: "Backend", 2: "Frontend", 3: "Fullstack", 4: "Mobile", 5: "Data & AI",
    6: "DevOps & Cloud", 7: "QA / Tester", 8: "Product / BA / Khác",
}  # fmt: skip
CV_SECTION_VI = {"experience": "Kinh nghiệm", "projects": "Dự án", "skills": "Kỹ năng",
                 "summary": "Giới thiệu", "education": "Học vấn", "certifications": "Chứng chỉ",
                 "languages": "Ngoại ngữ", "activities": "Hoạt động", "other": "Khác",
                 "header": "Đầu CV"}  # fmt: skip
ACTIONS = {
    "missing": "Đã dùng thật? Thêm vào Hồ sơ CV (nhãn Tự thêm).",
    "listed": 'Thêm 1 câu vào Kinh nghiệm/Dự án để thành "có bằng chứng".',
    "user_added": "Thêm 1 câu vào Kinh nghiệm/Dự án mô tả việc đã dùng kỹ năng này.",
    "related": "Đang tính một phần điểm qua kỹ năng liên quan; ghi rõ kỹ năng này nếu đã dùng.",
}
GROUP_ORDER = {"missing": 0, "weak": 1, "strong": 2}


@dataclass(frozen=True)
class MarketShare:
    share: float  # 0–1
    volume: int  # số tin mở yêu cầu kỹ năng
    n_open: int  # số tin mở trong nhóm nghề
    family_id: int
    week: str  # yyyy-mm-dd

    def as_dict(self, fallback: bool) -> dict:
        return {"share": round(self.share, 4), "volume": self.volume, "n_open": self.n_open,
                "family_id": self.family_id, "family": FAMILY_NAMES.get(self.family_id, "?"),
                "week": self.week, "family_fallback": fallback}  # fmt: skip


class MarketIndex:
    """% thị trường tuần mới nhất: (nhóm nghề, slug) → MarketShare. Rỗng khi DB chưa cho đọc."""

    def __init__(self, rows: list[tuple] = ()):
        self._data: dict[tuple[int, str], MarketShare] = {}
        self._n_open: dict[int, int] = {}
        for week, fam, slug, n_open, volume, share in rows:
            self._data[(int(fam), slug)] = MarketShare(float(share), int(volume), int(n_open),
                                                       int(fam), str(week))  # fmt: skip
            self._n_open[int(fam)] = int(n_open)

    def lookup(self, family_id: int | None, slug: str) -> dict | None:
        fam = family_id if family_id else ALL_FAMILIES
        fallback = fam != ALL_FAMILIES and self._n_open.get(fam, 0) < MIN_FAMILY_JOBS
        if fallback:
            fam = ALL_FAMILIES
        hit = self._data.get((fam, slug))
        if hit is None:  # nhóm có tin nhưng chưa ai yêu cầu kỹ năng này: 0%
            n = self._n_open.get(fam)
            if n is None:
                return None
            hit = MarketShare(0.0, 0, n, fam, next(iter(self._data.values())).week)
        return hit.as_dict(fallback or (family_id not in (None, 0) and fam == ALL_FAMILIES))


_MARKET_SQL = """
select w.week_start, w.job_family_id, s.slug, w.n_open, w.volume, w.share
  from mart.skill_weekly w join ref.skills s on s.id = w.skill_id
 where w.week_start = (select max(week_start) from mart.skill_weekly)
"""


def load_market(conn) -> MarketIndex:
    """Đọc tuần mới nhất (matcher_ro cần migration 0025). Thiếu quyền → rỗng, không lỗi."""
    try:
        with conn.transaction():  # savepoint: lỗi quyền không hủy giao dịch nạp kho
            return MarketIndex(conn.execute(_MARKET_SQL).fetchall())
    except Exception:  # noqa: BLE001 — DB chưa chạy 0025
        return MarketIndex()


# ---- Đoạn trích ------------------------------------------------------------------------
def _terms(slug: str, tax, extra: tuple[str, ...] = ()) -> list[str]:
    terms = list(extra)
    try:
        sk = tax.get(slug)
        terms += [sk.name or ""] + list(sk.aliases)
    except Exception:  # noqa: BLE001
        pass
    terms.append(slug.replace("_", " "))
    return sorted({t for t in terms if t and len(t) >= 1}, key=len, reverse=True)


def snippet(text: str | None, terms: list[str], width: int = SNIPPET_CHARS) -> dict | None:
    """Cắt ~`width` ký tự quanh lần nhắc đầu tiên của kỹ năng, thêm "…" khi cắt. highlight =
    [đầu, cuối) của tên kỹ năng TRONG đoạn đã cắt (UI tô vàng). Không thấy tên: đoạn đầu, không
    highlight."""
    if not text:
        return None
    text = " ".join(text.split())
    hit = None
    for t in terms:
        m = re.search(r"(?<![\w+#.])" + re.escape(t) + r"(?![\w+#])", text, re.IGNORECASE)
        if m and (hit is None or m.start() < hit.start()):
            hit = m
    if hit is None:
        cut = text[:width]
        return {"text": cut + ("…" if len(text) > width else ""), "highlight": None}
    start = max(0, hit.start() - (width - (hit.end() - hit.start())) // 2)
    end = min(len(text), start + width)
    start = max(0, end - width)
    pre, post = ("…" if start > 0 else ""), ("…" if end < len(text) else "")
    hl = [hit.start() - start + len(pre), hit.end() - start + len(pre)]
    return {"text": pre + text[start:end] + post, "highlight": hl}


def cv_section_of(evidence: str | None, sections: Mapping) -> str | None:
    """Mục CV chứa câu trích (parsed_sections: tên mục → danh sách đoạn)."""
    if not evidence:
        return None
    key = " ".join(evidence.split())[:60]
    for name, blocks in (sections or {}).items():
        body = " ".join(" ".join(blocks if isinstance(blocks, list) else [str(blocks)]).split())
        if key and key in body:
            return name
    return None


# ---- Bảng 3 nhóm -----------------------------------------------------------------------
def group_of(relation: str | None, evidence: str | None, credit: float) -> str:
    if credit <= 0 or relation is None:
        return "missing"
    if evidence == "strong" and relation in ("exact", "child"):
        return "strong"
    return "weak"


def build_gap(
    match: MatchDetail | None,
    *,
    jd_evidence: Mapping[str, str | None],
    cv_skills: list[dict],
    cv_sections: Mapping,
    family_id: int | None,
    market: MarketIndex | None,
    tax,
    names: Mapping[str, str],
) -> dict:
    """→ {"items", "counts", "family", "missing", "weak", "strong"} (JSON lưu
    app.match_results.gap). missing / weak / strong = cùng các dòng của items, dạng phẳng (flat)."""
    fam_name = FAMILY_NAMES.get(family_id or 0, "mọi nhóm nghề")
    out = {"items": [], "counts": {"missing": 0, "weak": 0, "strong": 0},
           "family": {"id": family_id or 0, "name": fam_name},
           "missing": [], "weak": [], "strong": []}  # fmt: skip
    if match is None:
        return out
    cv_by_slug = {s["skill_id"]: s for s in cv_skills}
    items = []
    for r in match.rows:
        g = group_of(r.relation, r.evidence, r.credit)
        via = r.cv_skill if (r.cv_skill and r.relation != "exact") else None
        cv_src = cv_by_slug.get(r.cv_skill or r.skill_id) if g != "missing" else None
        cv_ev = (cv_src or {}).get("evidence")
        jd_terms = _terms(r.skill_id, tax, (names.get(r.skill_id, ""),))
        cv_terms = _terms(r.cv_skill or r.skill_id, tax, (names.get(r.cv_skill or "", ""),))
        if g == "missing":
            action = ACTIONS["missing"]
        elif r.relation in ("parent_only", "sibling"):
            action = ACTIONS["related"]
        elif r.evidence in ("listed", "user_added"):
            action = ACTIONS[r.evidence]
        else:
            action = None
        sec = cv_section_of(cv_ev, cv_sections)
        items.append({
            "skill_id": r.skill_id, "skill": names.get(r.skill_id, r.skill_id), "level": r.level,
            "group": g, "relation": r.relation if g != "missing" else None,
            "via": via, "via_skill": names.get(via, via) if via else None,
            "evidence": r.evidence if g != "missing" else None, "credit": round(r.credit, 3),
            "jd_snippet": snippet(jd_evidence.get(r.skill_id), jd_terms),
            "cv_snippet": snippet(cv_ev, cv_terms) if cv_ev else None,
            "cv_section": sec, "cv_section_vi": CV_SECTION_VI.get(sec) if sec else None,
            "market_share": market.lookup(family_id, r.skill_id) if market else None,
            "action": action,
        })  # fmt: skip
        out["counts"][g] += 1

    def order(it: dict) -> tuple:
        share = (it["market_share"] or {}).get("share") or 0
        return (GROUP_ORDER[it["group"]], it["level"] != "required", -share, it["skill_id"])

    items.sort(key=order)
    out["items"] = items
    for g in ("missing", "weak", "strong"):
        out[g] = [flat(it) for it in items if it["group"] == g]
    return out


def flat(it: dict) -> dict:
    """Một dòng dạng phẳng cho web S5-H03 (lib/skill-gap.ts, tên trường Thịnh chốt 01/12):
    `gap.missing / weak / strong`, snippet là chuỗi, market_share là số 0–1, market_family = tên
    nhóm nghề (null = mọi nhóm nghề). `items[]` giữ bản đầy đủ (vị trí tô vàng, action…)."""
    ms = it["market_share"]
    row = {"skill_id": it["skill_id"], "skill": it["skill"], "level": it["level"]}
    if it["group"] != "missing":
        row.update(via=it["via_skill"], relation=it["relation"], evidence=it["evidence"])
    row.update(
        jd_snippet=(it["jd_snippet"] or {}).get("text"),
        cv_snippet=(it["cv_snippet"] or {}).get("text"),
        cv_section=it["cv_section"],
        market_share=ms["share"] if ms else None,
        market_family=ms["family"] if ms and ms["family_id"] else None,
    )
    return row
