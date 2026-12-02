"""Chấm & xếp hạng ứng viên theo lô cho HR (S6-T04 → S6-D01, US-25).

AC S6-D01 (#541) "Cùng cặp CV–JD ra cùng điểm với phía ứng viên": JD HR chấm qua
`rank_hr_candidates` phải ra ĐÚNG H, K, M, E, X như ứng viên dán chính JD đó ở /match/single-jd
(`prepare_jd` + `score_external`), trên cùng kho tin — kiểm ở mức hàm (kho 24 tin) và qua API.
"""

from __future__ import annotations

import json

import httpx
import numpy as np
import pytest

from embedding.chunker import cv_record_chunks
from ranking.hr_rank import ENGINE_PREFIX, rank_hr_candidates, resolve_cv_vectors
from ranking.rank import cv_input_from_profile, signals
from ranking.single import prepare_hr_job, prepare_jd, score_external, text_from_columns
from tests.unit import test_api_match as _m
from tests.unit.test_api_cv import token
from tests.unit.test_score_consistency import _embed, _jd_text, corpus, kit  # noqa: F401
from tests.unit.test_single_jd import JD, SingleFake, _single

make_client = _m.make_client  # fixture dùng chung

PROFILES = [
    ("Data Engineer", 3.0, [("python", "Python", "strong"), ("sql", "SQL", "listed"),
                            ("airflow", "Airflow", "strong")]),
    ("Backend Developer", 5.0, [("java", "Java", "strong"), ("spring_boot", "Spring Boot",
                                 "listed"), ("postgresql", "PostgreSQL", "strong")]),
    ("Frontend Developer", 1.0, [("react", "React", "listed"), ("typescript", "TypeScript",
                                  "strong")]),
    ("Data Analyst", 2.0, [("sql", "SQL", "strong"), ("python", "Python", "listed")]),
    ("Fresher", None, []),
]  # fmt: skip


def _cands():
    out = []
    for i, (title, years, skills) in enumerate(PROFILES, 1):
        out.append({
            "cv_id": f"c0000000-0000-0000-0000-{i:012d}",
            "target_title": title, "years_exp": years,
            "sections": {"experience": [f"{title}: dự án {i} dùng " +
                                        ", ".join(n for _, n, _ in skills)]},
            "skills": [{"skill_id": s, "name": n, "evidence_level": ev, "evidence": f"Dùng {n}"}
                       for s, n, ev in skills],
            "chunks": [],
        })  # fmt: skip
    return out


def _row_from_paste(paste: str, kit_):
    """JD HR như S5-T05 lưu từ gợi ý /jd/parse: cột section + kỹ năng + số năm + cấp bậc."""
    lab, tax, an, _cfg = kit_
    jd = prepare_jd(paste, lab, tax, an)
    return {
        "id": 3, "title": jd.title, **{k: jd.sections.get(k) for k in
                                       ("description", "requirements", "preferred")},
        "years_exp_min": jd.years_exp_min, "seniority": jd.seniority,
        "work_mode": jd.work_mode, "job_family_id": jd.family_id,
        "skills": [{"skill_id": s, "slug": s, "name": n, "level": lvl} for s, n, lvl in jd.skills],
    }  # fmt: skip


def _paste_of(row):
    return text_from_columns(row["title"], row["description"], row["requirements"],
                             row["preferred"])  # fmt: skip


def _vectors(cands):
    return {c["cv_id"]: _embed([ch.content for ch in cv_record_chunks(
        c["sections"], c["target_title"], c["skills"])]) for c in cands}  # fmt: skip


# ---- AC: cùng cặp CV–JD ra cùng điểm với phía ứng viên ----------------------------------------
@pytest.mark.parametrize("i", [1, 2, 5, 9, 14, 23])
def test_same_pair_same_score_as_seeker_paste(kit, corpus, i):  # noqa: F811
    lab, tax, an, cfg = kit
    snap, _jds, _cv = corpus
    row = _row_from_paste(_paste_of(_row_from_paste(_jd_text(i), kit)), kit)
    cands, vecs = _cands(), _vectors(_cands())

    hr_jd = prepare_hr_job(row, tax, an)
    paste_jd = prepare_jd(_paste_of(row), lab, tax, an)  # ứng viên dán đúng JD đó
    assert (hr_jd.tokens, [c.content for c in hr_jd.chunks], hr_jd.skills) == (
        paste_jd.tokens, [c.content for c in paste_jd.chunks], paste_jd.skills)  # fmt: skip

    ranked, _ = rank_hr_candidates(snap, hr_jd, cands, tax, vectors=vecs, embed=_embed, cfg=cfg)
    by_id = {r.cv_id: r for r in ranked}
    for c in cands:  # phía ứng viên: /match/single-jd, đường JD dán
        cv = cv_input_from_profile(c, vecs[c["cv_id"]], None)
        kw, sem = signals(snap, cv)
        seeker, _ = score_external(snap, paste_jd, cv, kw, sem, tax, cfg, _embed)
        hr = by_id[c["cv_id"]]
        assert hr.score_h == seeker.combined.h, c["cv_id"]
        for comp, got in (("K", hr.k), ("M", hr.m), ("E", hr.e), ("X", hr.x)):
            want = seeker.combined.components[comp]
            assert (got is None and want is None) or abs(got - want) < 1e-4, (c["cv_id"], comp)
        assert hr.explanation == seeker.explanation


def test_k_and_e_are_corpus_percentiles_not_batch_relative(kit, corpus):  # noqa: F811
    """Phân vị so với KHO, không so trong lô: thêm/bớt CV khác không đổi điểm một CV."""
    _lab, tax, an, cfg = kit
    snap, _jds, _cv = corpus
    hr_jd = prepare_hr_job(_row_from_paste(_jd_text(1), kit), tax, an)
    cands, vecs = _cands(), _vectors(_cands())
    full, _ = rank_hr_candidates(snap, hr_jd, cands, tax, vectors=vecs, embed=_embed, cfg=cfg)
    alone, _ = rank_hr_candidates(snap, hr_jd, cands[:1], tax, vectors=vecs, embed=_embed,
                                  cfg=cfg)  # fmt: skip
    one = next(r for r in full if r.cv_id == cands[0]["cv_id"])
    assert (one.score_h, one.k, one.e) == (alone[0].score_h, alone[0].k, alone[0].e)
    assert all(0 <= r.k <= 1 for r in full if r.k is not None)


def test_order_gap_and_tie_break(kit, corpus):  # noqa: F811
    _lab, tax, an, cfg = kit
    snap, _jds, _cv = corpus
    hr_jd = prepare_hr_job(_row_from_paste(_jd_text(8), kit), tax, an)  # Data Engineer
    cands = _cands()
    twin = {**cands[0], "cv_id": "c0000000-0000-0000-0000-000000000000"}  # cùng hồ sơ, id nhỏ hơn
    ranked, _ = rank_hr_candidates(snap, hr_jd, [cands[0], twin, *cands[1:]], tax, cfg=cfg)
    again, _ = rank_hr_candidates(snap, hr_jd, [*reversed(cands), twin], tax, cfg=cfg)
    assert [r.cv_id for r in again] == [r.cv_id for r in ranked]  # không phụ thuộc thứ tự vào
    assert [r.rank for r in ranked] == list(range(1, len(ranked) + 1))
    assert [r.score_h for r in ranked] == sorted((r.score_h for r in ranked), reverse=True)
    assert [r.cv_id for r in ranked[:2]] == [twin["cv_id"], cands[0]["cv_id"]]  # hòa → cv_id
    de = ranked[0]
    assert {g["skill_id"] for g in de.gap["strong"]} >= {"python"}
    assert all(set(r.gap) == {"missing", "weak", "strong"} for r in ranked)
    assert ranked[-1].m is None or ranked[-1].m <= de.m
    assert de.e is None  # không truyền vector: E không xác định, H chia lại trọng số


# ---- Vector CV: dùng lại vector đã lưu, vector hóa gộp phần thiếu ---------------------------
class _Emb:
    def __init__(self, fail=False):
        self.calls: list[int] = []
        self.fail = fail

    def __call__(self, texts):
        self.calls.append(len(texts))
        if self.fail:
            raise RuntimeError("quota")
        return _embed(texts)


def _stored(cand, model="m1", tamper=False):
    chunks = cv_record_chunks(cand["sections"], cand["target_title"], cand["skills"])
    vec = _embed([c.content for c in chunks])
    return [{"section": c.section, "chunk_no": c.chunk_no,
             "content": c.content + (" (cũ)" if tamper else ""), "model": model,
             "embedding": json.dumps([float(x) for x in v])}
            for c, v in zip(chunks, vec, strict=True)]  # fmt: skip


def test_resolve_reuses_stored_and_embeds_rest_in_one_call():
    a, b, c, d = _cands()[:4]
    a["chunks"] = _stored(a)  # khớp: dùng lại
    b["chunks"] = _stored(b, tamper=True)  # nội dung đoạn đổi: vector hóa lại
    c["chunks"] = _stored(c, model="m0")  # model khác: vector hóa lại
    emb = _Emb()
    out, stats = resolve_cv_vectors([a, b, c, d], "m1", emb)
    assert stats == {"reused": 1, "embedded": 3, "no_chunks": 0} and len(emb.calls) == 1
    for cand in (a, b, c, d):
        want = _embed([ch.content for ch in cv_record_chunks(
            cand["sections"], cand["target_title"], cand["skills"])])  # fmt: skip
        assert np.allclose(out[cand["cv_id"]], want, atol=1e-6)


def test_resolve_embed_failure_or_no_embedder_gives_none():
    cands = _cands()[:2]
    for emb in (_Emb(fail=True), None):
        out, _ = resolve_cv_vectors(cands, "m1", emb)
        assert out == {c["cv_id"]: None for c in cands}


# ---- API /match/hr-rank -------------------------------------------------------------------
class HrFake(SingleFake):
    def __init__(self, job, cands, **kw):
        super().__init__(**kw)
        self.job, self.cands = job, cands

    def handler(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "hr_get_rank_inputs":
            return httpx.Response(200, json={"job": self.job, "candidates": self.cands})
        if name == "hr_save_rank_results":
            body = json.loads(request.content)
            self.calls.append((name, body))
            return httpx.Response(200, json={"request_id": 9, "ranked_count": len(
                body["p_results"]), "corpus_size": body["p_corpus_size"]})  # fmt: skip
        return super().handler(request)


def _hr(**claims):
    return {"Authorization": f"Bearer {token(user_role='hr', org_id='org-a', **claims)}"}


def _api_case(kit_):
    row = _row_from_paste(_paste_of(_row_from_paste(JD, kit_)), kit_)
    cv = _m.FakeSupabase().cv
    cand = {**cv, "cv_id": "c0000000-0000-0000-0000-000000000001", "chunks": []}
    return row, cand


def test_api_same_score_as_single_jd_paste(make_client, kit):  # noqa: F811
    """Qua API: HR xếp hạng = ứng viên dán đúng JD đó ở /match/single-jd (cùng kho, cùng CV)."""
    row, cand = _api_case(kit)
    fake = HrFake(row, [cand])
    client, _ = make_client(fake=fake, snapshot=_m._snapshot(n_extra=20))
    r = client.post("/match/hr-rank", json={"job_id": 3}, headers=_hr())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine_version"].startswith(ENGINE_PREFIX + "+")
    assert body["corpus_size"] == 23 and body["ranked_count"] == 1
    assert "inputs;dur=" in r.headers["server-timing"]
    ((_, saved),) = [c for c in fake.calls if c[0] == "hr_save_rank_results"]
    assert saved["p_corpus_size"] == 23  # số tin trong kho, không phải số CV
    hr = saved["p_results"][0]

    seeker = _single(client, jd_text=_paste_of(row)).json()  # cùng client: cùng kho, cùng CV
    assert hr["score_h"] == seeker["score"]
    for comp in ("K", "M", "E", "X"):
        want = seeker["components"][comp]
        got = hr[comp.lower()]
        assert (got is None and want is None) or abs(got - want) < 1e-3, comp
    assert hr["e"] is not None  # có embedder: E tính được ở cả hai phía


def test_api_roles_and_engine_warming(make_client, kit):  # noqa: F811
    row, cand = _api_case(kit)
    client, _ = make_client(fake=HrFake(row, [cand]))
    seeker = {"Authorization": f"Bearer {token()}"}
    r = client.post("/match/hr-rank", json={"job_id": 3}, headers=seeker)
    assert r.status_code == 403 and r.json()["error"] == "forbidden"
    client, _ = make_client(fake=HrFake(row, [cand]), ready=False)
    r = client.post("/match/hr-rank", json={"job_id": 3}, headers=_hr())
    assert r.status_code == 503 and r.json()["error"] == "engine_warming"


def test_api_no_parsed_cvs(make_client, kit):  # noqa: F811
    row, _ = _api_case(kit)
    client, _ = make_client(fake=HrFake(row, []))
    r = client.post("/match/hr-rank", json={"job_id": 3}, headers=_hr())
    assert r.status_code == 422 and r.json()["error"] == "no_parsed_cvs"
