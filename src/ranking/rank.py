"""Top N việc phù hợp cho một CV (S4-D04, US-16). Hàm thuần: không gọi DB hay mạng.

1. Lọc cứng: tỉnh/thành (tin remote hoặc không ghi tỉnh luôn qua), hình thức, còn hạn.
2. Ứng viên: top `per_source` theo BM25 ∪ top `per_source` theo vector, trong tập đã lọc.
3. Chấm K, E (phân vị TOÀN kho), M, X → H (chia lại trọng số khi thiếu thành phần).
4. Sắp H giảm dần (hòa: E rồi id), kèm kỹ năng khớp / chưa thể hiện và giải thích ngắn.
"""

from __future__ import annotations

import hashlib
import heapq
import threading
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from ranking.components import (
    Combined,
    MatchDetail,
    RankerConfig,
    combine,
    m_score,
    required_years,
    x_score,
)
from ranking.engine import JobMeta, Snapshot

WORK_MODES = ("onsite", "hybrid", "remote")


@dataclass(frozen=True)
class MatchFilters:
    provinces: tuple[int, ...] = ()
    work_modes: tuple[str, ...] = ()

    def as_json(self) -> dict:
        return {"provinces": list(self.provinces), "work_modes": list(self.work_modes)}


@dataclass(frozen=True)
class CvInput:
    skills: dict[str, str]  # slug → strong | listed | user_added
    skill_names: dict[str, str]  # slug → tên hiển thị
    years_exp: float | None
    query_tokens: list[str]  # truy vấn BM25 (retrieval.bm25.query_from_profile)
    vectors: np.ndarray | None  # vector các đoạn CV; None → E không xác định
    vectors_model: str | None = None


@dataclass(frozen=True)
class ScoredJob:
    job: JobMeta
    combined: Combined
    match: MatchDetail | None
    explanation: str

    @property
    def score(self) -> float:
        return self.combined.h if self.combined.h is not None else 0.0


@dataclass(frozen=True)
class RankOutput:
    results: list[ScoredJob]  # đã sắp, dài hơn top_n để API bù tin vừa đóng
    allowed: int  # số tin qua bộ lọc
    candidates: int
    corpus_size: int
    notes: list[str] = field(default_factory=list)


def allowed_jobs(snapshot: Snapshot, filters: MatchFilters, today: date) -> set[int]:
    provinces = set(filters.provinces)
    modes = set(filters.work_modes)
    out = set()
    for job in snapshot.jobs.values():
        if job.valid_through is not None and job.valid_through < today:
            continue
        if modes and job.work_mode not in modes:
            continue
        # Tin remote hoặc không ghi tỉnh luôn qua bộ lọc tỉnh.
        outside = provinces and job.work_mode != "remote" and job.provinces
        if outside and not provinces.intersection(job.provinces):
            continue
        out.add(job.id)
    return out


def _fmt_years(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def cv_input_from_profile(cv: dict, vectors, model: str | None) -> CvInput:
    """CvInput từ hồ sơ CV đọc qua RPC (`skills`: skill_id, name, evidence_level; `years_exp`;
    `target_title`). Top N, chấm 1 JD (api.match.build_cv_input) và HR xếp hạng (S6-D01) dùng
    CHUNG hàm này → cùng CV ra cùng truy vấn BM25 và cùng kỹ năng cho M."""
    from retrieval.bm25 import query_from_profile

    skills = cv.get("skills") or []
    return CvInput(
        skills={s["skill_id"]: s["evidence_level"] for s in skills},
        skill_names={s["skill_id"]: s.get("name") or s["skill_id"] for s in skills},
        years_exp=None if cv.get("years_exp") is None else float(cv["years_exp"]),
        query_tokens=query_from_profile({"target_title": cv.get("target_title"), "skills": skills}),
        vectors=vectors,
        vectors_model=model,
    )


def explain(
    job: JobMeta,
    combined: Combined,
    match: MatchDetail | None,
    cv_years,
    cfg: RankerConfig | None = None,
) -> str:
    parts = []
    if match is not None:
        req = [r for r in match.rows if r.level == "required"]
        pref = [r for r in match.rows if r.level == "preferred"]
        if req:
            parts.append(f"Khớp {sum(r.credit > 0 for r in req)}/{len(req)} kỹ năng bắt buộc")
        if pref:
            parts.append(f"{sum(r.credit > 0 for r in pref)}/{len(pref)} kỹ năng ưu tiên")
    else:
        parts.append("Tin không ghi kỹ năng bắt buộc/ưu tiên")
    x = combined.components.get("X")
    need = required_years(job.years_exp_min, job.seniority, cfg)
    if x is not None and need is not None:
        lvl = f" cấp {job.seniority}" if need > (job.years_exp_min or 0) else ""
        if x >= 1:
            parts.append(f"đủ kinh nghiệm (yêu cầu {_fmt_years(need)} năm{lvl})")
        else:
            parts.append(f"kinh nghiệm {_fmt_years(cv_years)}/{_fmt_years(need)} năm yêu cầu{lvl}")
    elif job.years_exp_min is None:
        parts.append("tin không ghi số năm kinh nghiệm")
    e = combined.components.get("E")
    if e is not None:
        parts.append(f"nội dung CV gần với tin này hơn {e * 100:.0f}% tin đang mở")
    if combined.penalty:
        parts.append(f"trừ {combined.penalty:g} điểm vì CV khớp rất ít kỹ năng của tin")
    return " · ".join(parts)


class SignalsCache:
    """K, E trên TOÀN kho của một CV (BM25 mọi tin + nhân ma trận mọi đoạn), nhớ theo snapshot +
    nội dung truy vấn: đổi N hay bộ lọc cho cùng CV không tính lại (S4-D05: trên 0,1 CPU phép
    nhân ma trận chiếm phần lớn thời gian một lượt)."""

    def __init__(self, max_items: int = 64):
        self.max_items = max_items
        self._data: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit is not None:
                self._data.move_to_end(key)
            return hit

    def put(self, key, value) -> None:
        with self._lock:
            self._data[key] = value
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)


def _signals(snapshot: Snapshot, cv: CvInput, cache: SignalsCache | None):
    key = None
    if cache is not None:
        h = hashlib.sha256(" ".join(cv.query_tokens).encode())
        if cv.vectors is not None:
            h.update(np.ascontiguousarray(cv.vectors, dtype=np.float32).tobytes())
        key = (id(snapshot), snapshot.built_at, cv.vectors_model, h.hexdigest())
        hit = cache.get(key)
        if hit is not None:
            return hit
    kw = snapshot.keyword.score(cv.query_tokens) if cv.query_tokens else None
    sem = None
    if cv.vectors is not None and len(cv.vectors):
        sem = snapshot.semantic.score(cv.vectors, model=cv.vectors_model)
    if cache is not None:
        cache.put(key, (kw, sem))
    return kw, sem


def score_job(
    job: JobMeta,
    cv: CvInput,
    k: float | None,
    e: float | None,
    tax,
    cfg: RankerConfig,
) -> ScoredJob | None:
    """Chấm MỘT tin khi đã có K, E (phân vị toàn kho). Top N (rank) và chấm lẻ
    (/match/single-jd, S5-D01) cùng gọi hàm này, nên cùng tin + cùng CV ra cùng điểm."""
    match = m_score([(s, lvl) for s, _, lvl in job.skills], cv.skills, tax, cfg)
    comps = {
        "K": k,
        "M": match.score if match is not None else None,
        "E": e,
        "X": x_score(cv.years_exp, job.years_exp_min, job.seniority, cfg),
    }
    combined = combine(comps, cfg)
    if combined.h is None:
        return None
    return ScoredJob(job, combined, match, explain(job, combined, match, cv.years_exp, cfg))


def signals(snapshot: Snapshot, cv: CvInput, cache: SignalsCache | None = None):
    """(K, E) của CV trên toàn kho, dùng chung cache với Top N."""
    return _signals(snapshot, cv, cache)


def rank(
    snapshot: Snapshot,
    cv: CvInput,
    filters: MatchFilters,
    today: date,
    tax,
    cfg: RankerConfig,
    per_source: int = 100,
    keep: int = 60,
    signals_cache: SignalsCache | None = None,
) -> RankOutput:
    allowed = allowed_jobs(snapshot, filters, today)
    notes: list[str] = []
    kw, sem = _signals(snapshot, cv, signals_cache)
    if kw is None:
        notes.append("K không xác định: CV không có kỹ năng và chức danh")
    if sem is None:
        notes.append("E không xác định: chưa có vector CV")

    candidates: set[int] = set()
    if kw is not None:
        candidates.update(j for j, _ in snapshot.keyword.top_k(kw, per_source, allowed))
    if sem is not None:
        candidates.update(j for j, _ in snapshot.semantic.top_k(sem, per_source, allowed))
    if not candidates and kw is None and sem is None:
        candidates = set(allowed)  # không có tín hiệu tìm kiếm: chấm tất cả bằng M, X

    def ke(job_id):
        return (kw.k_of(job_id) if kw is not None else None,
                sem.e_of(job_id) if sem is not None else None)  # fmt: skip

    scored: list[ScoredJob] = []
    if cfg.weights.get("M", 0) > 0:
        for job_id in candidates:
            hit = score_job(snapshot.jobs[job_id], cv, *ke(job_id), tax, cfg)
            if hit is not None:
                scored.append(hit)
    else:
        # S7-D04: M có trọng số 0 (ranker-v1.2) → H không phụ thuộc M. Xếp hạng mọi ứng viên bằng
        # K, E, X (rẻ), rồi chỉ tính M + câu giải thích cho `keep` tin đầu (m_score chiếm ~65% CPU
        # mỗi lượt khi tính cho ~150 ứng viên). Kết quả giống hệt cách cũ (có test so sánh).
        pre: list[tuple[float, float, int]] = []
        for job_id in candidates:
            job = snapshot.jobs[job_id]
            k, e = ke(job_id)
            comps = {"K": k, "M": None, "E": e,
                     "X": x_score(cv.years_exp, job.years_exp_min, job.seniority, cfg)}  # fmt: skip
            if not any(v is not None and cfg.weights.get(c, 0) > 0 for c, v in comps.items()):
                # Dự phòng của combine(): chỉ còn thành phần trọng số 0 → cần M, tính đầy đủ
                hit = score_job(job, cv, k, e, tax, cfg)
                if hit is not None:
                    pre.append((hit.score, hit.combined.components.get("E") or 0.0, job_id))
                continue
            h = combine(comps, cfg).h
            if h is not None:
                pre.append((h, e or 0.0, job_id))
        pre.sort(key=lambda t: (-t[0], -t[1], t[2]))
        # H trước khi tính M là cận trên của H cuối (sàn kỹ năng chỉ trừ điểm): chấm đủ theo thứ
        # tự đó tới khi `keep` tin tốt nhất đã chắc chắn hơn mọi tin chưa chấm → đúng Top `keep`
        # như khi tính M cho mọi ứng viên. Sàn tắt (v1.2) thì dừng ngay sau `keep` tin như cũ.
        best: list[float] = []  # heap nhỏ nhất: `keep` điểm cuối cao nhất đã có
        for h_pre, _, job_id in pre:
            if len(best) >= keep and best[0] > h_pre:
                break
            hit = score_job(snapshot.jobs[job_id], cv, *ke(job_id), tax, cfg)
            if hit is None:
                continue
            scored.append(hit)
            if len(best) < keep:
                heapq.heappush(best, hit.score)
            elif hit.score > best[0]:
                heapq.heapreplace(best, hit.score)
    scored.sort(key=lambda s: (-s.score, -(s.combined.components.get("E") or 0.0), s.job.id))
    return RankOutput(scored[:keep], len(allowed), len(candidates), snapshot.corpus_size, notes)


def skill_rows(match: MatchDetail | None, names: dict[str, str]) -> tuple[list, list]:
    """(kỹ năng khớp, kỹ năng CV chưa thể hiện) cho thẻ kết quả, bắt buộc trước."""
    if match is None:
        return [], []

    def name(slug: str | None) -> str | None:
        return None if slug is None else names.get(slug, slug)

    matched = [
        {
            "skill_id": r.skill_id,
            "skill": name(r.skill_id),
            "level": r.level,
            "via": name(r.cv_skill) if r.relation != "exact" else None,
            "relation": r.relation,
            "evidence": r.evidence,
        }
        for r in match.matched
    ]
    missing = [
        {"skill_id": r.skill_id, "skill": name(r.skill_id), "level": r.level} for r in match.missing
    ]
    return matched, missing


def job_skill_names(jobs: Iterable[JobMeta]) -> dict[str, str]:
    return {slug: nm for j in jobs for slug, nm, _ in j.skills}
