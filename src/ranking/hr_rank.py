"""Chấm và xếp hạng một lô ứng viên (tối đa 50 CV đã parsed) cho một JD của HR (S6-T04 → S6-D01,
US-25) bằng ĐÚNG engine phía ứng viên.

JD của HR không nằm trong kho tin, nên được chấm như JD dán ở /match/single-jd (S5-D01):
  - JD: `ranking.single.prepare_hr_job` (cột section + kỹ năng HR đã duyệt) → token BM25, đoạn,
    vector JD tính MỘT lần cho cả lô (`jd_vectors`).
  - CV: `ranking.rank.cv_input_from_profile` (hàm chung với /match/jobs, /match/single-jd), vector
    đoạn CV lưu ở `app.cv_chunks` (đoạn đồng nhất với API từ S6-D03), thiếu thì vector hóa gộp.
  - K = BM25 bằng IDF của kho, E = max-cosine đoạn CV → JD; cả hai lấy PHÂN VỊ SO VỚI TOÀN KHO
    (`percentile_of`), M, X, H bằng `score_job` → `ranking.single.score_external`.
Vì cùng hàm, cùng cặp CV–JD ra cùng K/M/E/X/H như phía ứng viên dán JD đó (AC S6-D01).

Thứ tự ổn định khi bằng điểm H: (-H, -M, -K, -X, -E, -năm KN, cv_id).
Bảng 3 nhóm kỹ năng (`missing`, `weak`, `strong`) lưu vào `app.match_results.gap` cho trang chi
tiết ứng viên (S6-T05).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from ranking.components import MatchDetail, RankerConfig, load_ranker_config
from ranking.engine import Snapshot
from ranking.rank import SignalsCache, cv_input_from_profile, signals
from ranking.single import PreparedJd, jd_vectors, score_external

ENGINE_PREFIX = "hr-rank-v2"
MAX_CANDIDATES = 50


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


def _components(scored) -> dict[str, float | None]:
    comps = scored.combined.components if scored is not None else {}
    return {c: (round(float(v), 4) if v is not None else None)
            for c, v in ((c, comps.get(c)) for c in ("K", "M", "E", "X"))}  # fmt: skip


def _stored_vector(raw: Any) -> list[float] | None:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.startswith("["):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return None


def resolve_cv_vectors(
    candidates: list[Mapping[str, Any]],
    model: str | None,
    embed: Callable[[list[str]], Any] | None,
) -> tuple[dict[str, np.ndarray | None], dict[str, int]]:
    """Vector đoạn CV cho cả lô: dùng `app.cv_chunks` đã lưu khi nội dung đoạn khớp ĐÚNG đoạn API
    cắt (`cv_chunk_list`, như `api.match.cv_vectors`); CV nào lệch / thiếu thì gom lại vector hóa
    MỘT lượt. Không có embedder hoặc model lỗi → None (E không xác định, H chia lại trọng số)."""
    from embedding.chunker import cv_record_chunks

    out: dict[str, np.ndarray | None] = {}
    todo: list[tuple[str, list[str]]] = []
    stats = {"reused": 0, "embedded": 0, "no_chunks": 0}
    for cand in candidates:
        cv_id = str(cand["cv_id"])
        chunks = cv_record_chunks(cand.get("sections"), cand.get("target_title"),
                                  cand.get("skills"))  # fmt: skip
        if not chunks:
            out[cv_id] = None
            stats["no_chunks"] += 1
            continue
        stored = {
            (r.get("section"), r.get("chunk_no"), r.get("content")): r.get("embedding")
            for r in cand.get("chunks") or []
            if model is None or r.get("model") in (None, model)
        }
        want = [(c.section, c.chunk_no, c.content) for c in chunks]
        vecs = [_stored_vector(stored.get(k)) for k in want]
        if len(stored) == len(want) and all(v is not None for v in vecs):
            out[cv_id] = np.asarray(vecs, dtype=np.float32)
            stats["reused"] += 1
        else:
            todo.append((cv_id, [c.content for c in chunks]))
    if todo and embed is not None:
        texts = [t for _, ts in todo for t in ts]
        try:
            allv = np.asarray(embed(texts), dtype=np.float32)
        except Exception:  # Workers AI lỗi: vẫn chấm, E không xác định (như /match/jobs)
            allv = None
        if allv is not None and len(allv) == len(texts):
            pos = 0
            for cv_id, ts in todo:
                out[cv_id] = allv[pos : pos + len(ts)]
                pos += len(ts)
                stats["embedded"] += 1
    for cv_id, _ in todo:
        out.setdefault(cv_id, None)
    return out, stats


def rank_hr_candidates(
    snapshot: Snapshot,
    jd: PreparedJd,
    candidates: list[Mapping[str, Any]],
    tax,
    *,
    vectors: Mapping[str, np.ndarray | None] | None = None,
    vectors_model: str | None = None,
    embed: Callable[[list[str]], Any] | None = None,
    cfg: RankerConfig | None = None,
    cache: SignalsCache | None = None,
    timings: dict[str, float] | None = None,
) -> tuple[list[RankedCandidate], RankerConfig]:
    """Chấm cả lô (tối đa 50 CV) với MỘT JD trên kho `snapshot`, sắp xếp ổn định.

    `candidates`: hồ sơ CV như RPC trả (`cv_id`, `skills` [skill_id, name, evidence_level,
    evidence], `years_exp`, `target_title`); `vectors`: cv_id → vector đoạn CV (resolve_cv_vectors);
    `embed`: vector hóa đoạn JD (một lượt)."""
    cfg = cfg or load_ranker_config()
    timings = timings if timings is not None else {}
    vectors = vectors or {}
    t = time.perf_counter()
    jd_vecs = jd_vectors(jd, embed) if any(v is not None for v in vectors.values()) else None
    timings["jd_embed"] = round((time.perf_counter() - t) * 1000, 1)
    names = {slug: name for slug, name, _ in jd.skills}

    t = time.perf_counter()
    scored: list[RankedCandidate] = []
    for cand in candidates[:MAX_CANDIDATES]:
        cv_id = str(cand["cv_id"])
        cv = cv_input_from_profile(cand, vectors.get(cv_id), vectors_model)
        kw, sem = signals(snapshot, cv, cache)
        res, _raw = score_external(snapshot, jd, cv, kw, sem, tax, cfg, None, jd_vecs)
        comps = _components(res)
        skill_map = {str(s["skill_id"]): s for s in cand.get("skills") or [] if s.get("skill_id")}
        scored.append(
            RankedCandidate(
                rank=0,
                cv_id=cv_id,
                score_h=round(res.score, 2) if res is not None else 0.0,
                k=comps["K"],
                m=comps["M"],
                e=comps["E"],
                x=comps["X"],
                gap=_build_three_group_gap(res.match if res else None, names, skill_map),
                explanation=res.explanation if res is not None else "Không đủ dữ liệu để chấm",
                years_exp=cv.years_exp,
            )
        )
    timings["score"] = round((time.perf_counter() - t) * 1000, 1)

    def key(c: RankedCandidate):
        def neg(v):
            return -(v if v is not None else -1.0)

        return (-c.score_h, neg(c.m), neg(c.k), neg(c.x), neg(c.e), neg(c.years_exp), c.cv_id)

    scored.sort(key=key)
    ranked = [
        RankedCandidate(
            i + 1, c.cv_id, c.score_h, c.k, c.m, c.e, c.x, c.gap, c.explanation, c.years_exp
        )  # fmt: skip
        for i, c in enumerate(scored)
    ]
    return ranked, cfg


def input_fingerprint(
    job: Mapping[str, Any],
    candidates: list[Mapping[str, Any]],
    engine_version: str,
    corpus_day: str,
) -> str:
    """Dấu vân tay đầu vào một lượt hr_rank (S6-D02): đổi → phải chấm lại, trùng → dùng lại lần cũ.

    Gồm mọi thứ làm điểm thay đổi: nội dung + kỹ năng + số năm + cấp bậc của JD; hồ sơ từng CV
    (chức danh, số năm, mục đã đọc, kỹ năng + mức bằng chứng), thứ tự không quan trọng; engine
    (`hr-rank-v2+<ranker>`); NGÀY của kho tin (phân vị K/E trôi nhẹ khi kho đổi, nên kết quả dùng
    lại tối đa trong ngày). KHÔNG gồm vector đã lưu (suy ra từ nội dung đoạn) và thời điểm."""
    keys = ("title", "description", "requirements", "preferred", "years_exp_min", "seniority",
            "work_mode", "job_family_id")  # fmt: skip
    jd: dict[str, Any] = {k: job.get(k) for k in keys}
    jd["skills"] = sorted(
        (str(s.get("skill_id") or s.get("slug")), str(s.get("level")))
        for s in job.get("skills") or []
    )
    cvs = sorted(
        (
            str(c["cv_id"]),
            c.get("target_title"),
            c.get("years_exp"),
            c.get("sections") or {},
            sorted(
                (str(s.get("skill_id") or s.get("slug")), str(s.get("evidence_level")))
                for s in c.get("skills") or []
            ),  # fmt: skip
        )
        for c in candidates
    )
    blob = json.dumps([engine_version, corpus_day, jd, cvs], ensure_ascii=False, sort_keys=True,
                      default=str)  # fmt: skip
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
