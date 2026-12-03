"""S7-D04: rank() xếp hạng bằng K, E, X trước rồi chỉ tính M + câu giải thích cho `keep` tin đầu
(ranker-v1.2 đặt trọng số M = 0). Kết quả phải GIỐNG HỆT cách cũ (tính đầy đủ mọi ứng viên):
cùng tin, cùng thứ tự, cùng điểm, thành phần, kỹ năng khớp / thiếu, câu giải thích."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from ranking.components import load_ranker_config
from ranking.engine import JobMeta, Snapshot
from ranking.rank import CvInput, MatchFilters, RankOutput, allowed_jobs, rank, score_job, signals
from ranking.semantic import SemanticIndex
from retrieval.bm25 import JobDoc, KeywordIndex, query_from_profile
from skillkit.levels.pipeline import SKILLS_YAML
from skillkit.taxonomy import load_taxonomy

TAX = load_taxonomy(SKILLS_YAML)
SKILLS = sorted(s.id for s in TAX if s.level >= 2)[:120]
TODAY = date(2026, 12, 3)


def _snapshot(n: int = 400, seed: int = 7) -> Snapshot:
    rnd = random.Random(seed)
    rng = np.random.default_rng(seed)
    jobs, docs, chunk_ids, vecs = [], [], [], []
    for i in range(1, n + 1):
        picked = rnd.sample(SKILLS, rnd.randint(0, 8))
        skills = tuple((s, TAX.get(s).name, rnd.choice(["required", "preferred"])) for s in picked)
        years = rnd.choice([None, 0.5, 1, 2, 3, 5, 8])
        sen = rnd.choice([None, "junior", "senior", "lead", "manager"])
        jobs.append(
            JobMeta(
                i,
                f"p{i}",
                f"Kỹ sư {i}",
                "Cty",
                "onsite",
                TODAY + timedelta(days=30),
                None,
                years,
                (rnd.choice([1, 79]),),
                ("x",),
                skills,
                sen,
            )
        )
        docs.append(JobDoc(i, f"Kỹ sư {i}", " ".join(TAX.get(s).name for s in picked), None, None))
        for _ in range(rnd.randint(1, 3)):
            chunk_ids.append(i)
            vecs.append(rng.normal(size=16))
    v = np.stack(vecs)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    return Snapshot(
        {j.id: j for j in jobs},
        KeywordIndex.build(docs),
        SemanticIndex(chunk_ids, v.astype(np.float32), model="fake/16"),
    )


def _cv(seed: int, with_vectors: bool = True) -> CvInput:
    rnd = random.Random(1000 + seed)
    picked = rnd.sample(SKILLS, rnd.randint(1, 15))
    skills = [
        {
            "skill_id": s,
            "name": TAX.get(s).name,
            "evidence_level": rnd.choice(["strong", "listed", "user_added"]),
        }
        for s in picked
    ]
    vecs = None
    if with_vectors:
        rng = np.random.default_rng(seed)
        vecs = rng.normal(size=(3, 16)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    return CvInput(
        {s["skill_id"]: s["evidence_level"] for s in skills},
        {s["skill_id"]: s["name"] for s in skills},
        rnd.choice([None, 0.5, 2, 4, 9]),
        query_from_profile({"target_title": "Kỹ sư", "skills": skills}),
        vecs,
        "fake/16",
    )


def _reference(snap, cv, flt, cfg, keep, per_source=100) -> RankOutput:
    """Vòng lặp CŨ của rank() (trước S7-D04), chép nguyên văn: tính đầy đủ mọi ứng viên."""
    allowed = allowed_jobs(snap, flt, TODAY)
    kw, sem = signals(snap, cv)
    candidates: set[int] = set()
    if kw is not None:
        candidates.update(j for j, _ in snap.keyword.top_k(kw, per_source, allowed))
    if sem is not None:
        candidates.update(j for j, _ in snap.semantic.top_k(sem, per_source, allowed))
    if not candidates and kw is None and sem is None:
        candidates = set(allowed)
    scored = []
    for job_id in candidates:
        k = kw.k_of(job_id) if kw is not None else None
        e = sem.e_of(job_id) if sem is not None else None
        hit = score_job(snap.jobs[job_id], cv, k, e, TAX, cfg)
        if hit is not None:
            scored.append(hit)
    scored.sort(key=lambda s: (-s.score, -(s.combined.components.get("E") or 0.0), s.job.id))
    return RankOutput(scored[:keep], len(allowed), len(candidates), snap.corpus_size, [])


def _key(out: RankOutput):
    return [
        (
            s.job.id,
            s.score,
            s.combined.components,
            s.combined.weights_used,
            s.match.rows if s.match else None,
            s.explanation,
        )
        for s in out.results
    ]


@pytest.fixture(scope="module")
def snap():
    return _snapshot()


@pytest.mark.parametrize("keep", [5, 30, 60, 1000])
@pytest.mark.parametrize("seed", range(12))
def test_fast_rank_equals_full_scoring(snap, seed, keep):
    cfg = load_ranker_config()
    assert cfg.weights["M"] == 0  # đường nhanh chỉ dùng khi M có trọng số 0
    cv = _cv(seed, with_vectors=seed % 4 != 0)  # có CV không có vector: E không xác định
    flt = MatchFilters(provinces=(79,)) if seed % 3 == 0 else MatchFilters()
    out = rank(snap, cv, flt, TODAY, TAX, cfg, keep=keep)
    ref = _reference(snap, cv, flt, cfg, keep)
    assert _key(out) == _key(ref)
    assert (out.allowed, out.candidates) == (ref.allowed, ref.candidates)


@pytest.mark.parametrize("floor", [(0.0, 0.0), (0.2, 10.0), (0.5, 30.0), (0.9, 100.0)])
@pytest.mark.parametrize("seed", range(6))
def test_fast_rank_with_skill_floor_equals_full_scoring(snap, seed, floor):
    """v1.3: sàn kỹ năng chỉ trừ điểm sau khi tính M → rank() chấm tiếp tới khi Top `keep` chắc
    chắn; phải ra đúng như tính đầy đủ mọi ứng viên, kể cả khi sàn rất gắt."""
    cfg = replace(load_ranker_config(), m_floor=floor[0], m_penalty=floor[1])
    cv = _cv(seed)
    for keep in (10, 30):
        out = rank(snap, cv, MatchFilters(), TODAY, TAX, cfg, keep=keep)
        assert _key(out) == _key(_reference(snap, cv, MatchFilters(), cfg, keep))


def test_fallback_when_only_m_is_available(snap):
    """CV không từ khóa, không vector, tin không ghi số năm → chỉ còn M: vẫn xếp như cũ."""
    cfg = load_ranker_config()
    jobs = {j: replace(m, years_exp_min=None, seniority=None) for j, m in snap.jobs.items()}
    s2 = Snapshot(jobs, snap.keyword, snap.semantic)
    cv = replace(_cv(3, with_vectors=False), query_tokens=[], years_exp=None)
    out = rank(s2, cv, MatchFilters(), TODAY, TAX, cfg, keep=20)
    assert out.results and _key(out) == _key(_reference(s2, cv, MatchFilters(), cfg, 20))


def test_positive_m_weight_uses_full_scoring(snap):
    cfg = load_ranker_config()
    cfg2 = replace(cfg, weights={"K": 0.25, "M": 0.35, "E": 0.3, "X": 0.1})  # ranker-v1.1
    cv = _cv(5)
    out = rank(snap, cv, MatchFilters(), TODAY, TAX, cfg2, keep=30)
    assert _key(out) == _key(_reference(snap, cv, MatchFilters(), cfg2, 30))
