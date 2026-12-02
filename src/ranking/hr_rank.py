"""Chấm và xếp hạng một lô ứng viên (tối đa 50 CV đã parsed) cho một JD của HR (S6-T04, US-25).

Dùng chung công thức K / M / E / X → H từ `ranking.components`:
  - K: độ phủ từ khóa giữa nội dung JD và văn bản CV đã che PII (0–1), None nếu thiếu văn bản.
  - M: khớp kỹ năng qua cây taxonomy + mức bằng chứng (`m_score`), None nếu JD chưa có kỹ năng.
  - E: max-cosine giữa vector đoạn JD và vector đoạn CV (nếu có embedding), None nếu chưa có.
  - X: `x_score(cv_years, jd_years, seniority)` (0–1), None nếu JD hoặc CV không có số năm.
  - H: `combine` tự chia lại trọng số khi có thành phần None.

Thứ tự ổn định (tie-break) khi bằng điểm H:
  (-score_h, -m, -k, -x, -e, -years_exp, cv_id) để xếp hạng luôn xác định và ổn định.
Đồng thời dựng bảng 3 nhóm kỹ năng (`missing`, `weak`, `strong`) lưu vào `app.match_results.gap`
phục vụ trang chi tiết ứng viên (S6-T05).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from ranking.components import (
    MatchDetail,
    RankerConfig,
    combine,
    load_ranker_config,
    m_score,
    x_score,
)

ENGINE_PREFIX = "hr-rank-v1"
MAX_CANDIDATES = 50
_TOKEN_RE = re.compile(r"[a-z0-9+#.]{2,}", re.IGNORECASE)
_STOP = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "have",
        "will",
        "your",
        "cua",
        "cho",
        "voi",
        "cac",
        "trong",
        "nhung",
        "duoc",
        "khong",
        "nhu",
    }
)


@dataclass(frozen=True)
class RankedCandidate:
    rank: int
    cv_id: str
    score_h: float
    k: float | None
    m: float | None
    e: float | None
    x: float | None
    gap: dict[str, Any]
    explanation: str
    years_exp: float | None


def _tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    return {t.lower() for t in _TOKEN_RE.findall(text) if t.lower() not in _STOP}


def _keyword_score(jd_tokens: set[str], cv_text: str | None) -> float | None:
    if not jd_tokens or not cv_text or not cv_text.strip():
        return None
    cv_toks = _tokens(cv_text)
    if not cv_toks:
        return None
    hit = len(jd_tokens & cv_toks)
    # Chuẩn hóa mượt theo độ phủ từ khóa JD (0–1)
    return round(min(1.0, hit / max(1.0, math.sqrt(len(jd_tokens) * min(len(jd_tokens), 40)))), 4)


def _parse_vector(raw: Any) -> np.ndarray | None:
    if isinstance(raw, list) and raw:
        arr = np.asarray(raw, dtype=np.float32)
    elif isinstance(raw, str) and raw.startswith("[") and raw.endswith("]"):
        try:
            vals = [float(x) for x in raw[1:-1].split(",") if x.strip()]
            arr = np.asarray(vals, dtype=np.float32) if vals else None
        except ValueError:
            return None
    else:
        return None
    if arr is None or arr.size == 0:
        return None
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm > 0 else None


def _semantic_score(jd_vecs: list[np.ndarray], cv_chunks: list[dict[str, Any]]) -> float | None:
    if not jd_vecs or not cv_chunks:
        return None
    cv_vecs = [v for ch in cv_chunks if (v := _parse_vector(ch.get("embedding"))) is not None]
    if not cv_vecs:
        return None
    # Trung bình max-cosine từ mỗi đoạn JD sang tập đoạn CV, ánh xạ [0, 1]
    scores = []
    for jv in jd_vecs:
        best = max((float(np.dot(jv, cv)) for cv in cv_vecs if cv.shape == jv.shape), default=None)
        if best is not None:
            scores.append(max(0.0, min(1.0, best)))
    if not scores:
        return None
    return round(sum(scores) / len(scores), 4)


def _build_three_group_gap(
    detail: MatchDetail | None,
    jd_skill_names: Mapping[str, str],
    cv_skill_map: Mapping[str, dict[str, Any]],
) -> dict[str, Any]:
    """Dựng 3 nhóm kỹ năng (missing / weak / strong) cho màn chi tiết ứng viên (S6-T05)."""
    missing: list[dict[str, Any]] = []
    weak: list[dict[str, Any]] = []
    strong: list[dict[str, Any]] = []

    if detail is None:
        return {"missing": missing, "weak": weak, "strong": strong}

    for row in detail.rows:
        name = jd_skill_names.get(row.skill_id, row.skill_id)
        cv_info = cv_skill_map.get(row.cv_skill or row.skill_id) or {}
        evidence_text = (cv_info.get("evidence") or "")[:240] or None
        item = {
            "skill_id": row.skill_id,
            "name": name,
            "level": row.level,
            "cv_skill": row.cv_skill,
            "relation": row.relation,
            "evidence_level": row.evidence,
            "evidence": evidence_text,
            "credit": round(row.credit, 3),
        }
        if row.credit <= 0:
            missing.append(item)
        elif row.evidence == "strong" and row.relation in ("exact", "child"):
            strong.append(item)
        else:
            weak.append(item)

    return {"missing": missing, "weak": weak, "strong": strong}


def _short_explanation(
    detail: MatchDetail | None,
    years_exp: float | None,
    jd_years: float | None,
) -> str:
    parts: list[str] = []
    if detail is not None:
        req = [r for r in detail.rows if r.level == "required"]
        req_hit = sum(1 for r in req if r.credit > 0)
        if req:
            parts.append(f"Khớp {req_hit}/{len(req)} kỹ năng bắt buộc")
        else:
            hit = len(detail.matched)
            parts.append(f"Khớp {hit}/{len(detail.rows)} kỹ năng JD")
    if jd_years is not None and jd_years > 0:
        if years_exp is not None:
            parts.append(f"{years_exp:g}/{jd_years:g} năm KN")
        else:
            parts.append("Chưa rõ số năm KN")
    return " · ".join(parts) if parts else "Chấm theo nội dung JD và CV"


def rank_hr_candidates(
    job: Mapping[str, Any],
    candidates: list[Mapping[str, Any]],
    tax,
    *,
    cfg: RankerConfig | None = None,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
) -> tuple[list[RankedCandidate], RankerConfig]:
    """Chấm toàn bộ ứng viên đã parsed (tối đa 50) một lần và sắp xếp ổn định."""
    cfg = cfg or load_ranker_config()

    jd_skills_raw = job.get("skills") or []
    jd_skill_pairs = [
        (str(s["slug"]), str(s["level"]))
        for s in jd_skills_raw
        if s.get("slug") and s.get("level") in ("required", "preferred")
    ]
    jd_skill_names = {
        str(s["slug"]): str(s.get("name") or s["slug"]) for s in jd_skills_raw if s.get("slug")
    }
    jd_text = "\n".join(
        p
        for p in (
            job.get("title"),
            job.get("description"),
            job.get("requirements"),
            job.get("preferred"),
            " ".join(jd_skill_names.values()),
        )
        if p
    )
    jd_tokens = _tokens(jd_text)
    jd_years = float(job["years_exp_min"]) if job.get("years_exp_min") is not None else None
    seniority = job.get("seniority")

    jd_vecs: list[np.ndarray] = []
    if embed_fn is not None and jd_text.strip():
        try:
            raw_vecs = embed_fn([jd_text[:2000]])
            jd_vecs = [v for rv in raw_vecs if (v := _parse_vector(rv)) is not None]
        except Exception:
            jd_vecs = []

    scored: list[RankedCandidate] = []
    for cand in candidates[:MAX_CANDIDATES]:
        cv_id = str(cand["cv_id"])
        cv_skills = cand.get("skills") or []
        cv_evidence = {
            str(s["slug"]): str(s["evidence_level"])
            for s in cv_skills
            if s.get("slug") and s.get("evidence_level")
        }
        cv_skill_map = {str(s["slug"]): s for s in cv_skills if s.get("slug")}

        years_exp = float(cand["years_exp"]) if cand.get("years_exp") is not None else None
        k_val = _keyword_score(jd_tokens, cand.get("text_redacted"))
        m_det = m_score(jd_skill_pairs, cv_evidence, tax, cfg)
        m_val = round(m_det.score, 4) if m_det is not None else None
        e_val = _semantic_score(jd_vecs, cand.get("chunks") or [])
        x_raw = x_score(years_exp, jd_years, seniority, cfg)
        x_val = round(x_raw, 4) if x_raw is not None else None

        combined = combine({"K": k_val, "M": m_val, "E": e_val, "X": x_val}, cfg)
        score_h = float(combined.h) if combined.h is not None else 0.0
        gap = _build_three_group_gap(m_det, jd_skill_names, cv_skill_map)
        explanation = _short_explanation(m_det, years_exp, jd_years)

        scored.append(
            RankedCandidate(
                rank=0,
                cv_id=cv_id,
                score_h=round(score_h, 2),
                k=k_val,
                m=m_val,
                e=e_val,
                x=x_val,
                gap=gap,
                explanation=explanation,
                years_exp=years_exp,
            )
        )

    # Tie-break xác định, ổn định khi bằng điểm H
    scored.sort(
        key=lambda c: (
            -c.score_h,
            -(c.m if c.m is not None else -1.0),
            -(c.k if c.k is not None else -1.0),
            -(c.x if c.x is not None else -1.0),
            -(c.e if c.e is not None else -1.0),
            -(c.years_exp if c.years_exp is not None else -1.0),
            c.cv_id,
        )
    )

    ranked = [
        RankedCandidate(
            rank=idx + 1,
            cv_id=c.cv_id,
            score_h=c.score_h,
            k=c.k,
            m=c.m,
            e=c.e,
            x=c.x,
            gap=c.gap,
            explanation=c.explanation,
            years_exp=c.years_exp,
        )
        for idx, c in enumerate(scored)
    ]
    return ranked, cfg
