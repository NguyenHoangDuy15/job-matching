"""S6-D02 (#546): lưu kết quả, lấy Top N + lọc không chấm lại; gọi lại khi đầu vào không đổi thì
trả lần chấm cũ. AC "Đổi N phản hồi ≤ 300 ms" đo bằng scripts/bench_hr_topn.py (RPC
api.hr_ranked_top); ở đây kiểm cơ chế không chấm lại, không gọi mạng."""

from __future__ import annotations

import copy
import json

import httpx

from ranking.hr_rank import input_fingerprint
from tests.unit import test_api_match as _m
from tests.unit.test_hr_rank import HrFake, _api_case, _hr
from tests.unit.test_score_consistency import kit  # noqa: F401

make_client = _m.make_client  # fixture dùng chung

JOB = {"title": "Data Engineer", "description": "Xây pipeline", "requirements": "Python, SQL",
       "preferred": None, "years_exp_min": 2, "seniority": "middle", "work_mode": "onsite",
       "job_family_id": 3,
       "skills": [{"skill_id": "python", "level": "required"},
                  {"skill_id": "sql", "level": "required"}]}  # fmt: skip
CVS = [
    {"cv_id": "a", "target_title": "DE", "years_exp": 3, "sections": {"skills": ["Python"]},
     "skills": [{"skill_id": "python", "evidence_level": "strong"}],
     "chunks": [{"embedding": "[0.1,0.2]"}]},
    {"cv_id": "b", "target_title": "BE", "years_exp": 1, "sections": {}, "skills": [],
     "chunks": []},
]  # fmt: skip


def _fp(job=JOB, cvs=CVS, engine="hr-rank-v2+r1", day="2026-12-02"):
    return input_fingerprint(job, cvs, engine, day)


def test_fingerprint_stable_and_order_free():
    assert _fp() == _fp(cvs=list(reversed(CVS)))
    job2 = {**JOB, "skills": list(reversed(JOB["skills"]))}
    assert _fp() == _fp(job=job2)
    no_vec = copy.deepcopy(CVS)
    no_vec[0]["chunks"] = []  # vector đã lưu không ảnh hưởng: suy ra từ nội dung đoạn
    assert _fp() == _fp(cvs=no_vec)
    assert len(_fp()) == 64


def test_fingerprint_changes_when_score_inputs_change():
    base = _fp()
    changed = []
    j = copy.deepcopy(JOB)
    j["skills"].append({"skill_id": "docker", "level": "preferred"})
    changed.append(_fp(job=j))
    changed.append(_fp(job={**JOB, "years_exp_min": 3}))
    changed.append(_fp(job={**JOB, "requirements": "Python, SQL, Spark"}))
    c = copy.deepcopy(CVS)
    c[0]["skills"][0]["evidence_level"] = "listed"  # HR/ứng viên xác nhận lại kỹ năng
    changed.append(_fp(cvs=c))
    changed.append(_fp(cvs=CVS[:1]))  # bớt CV (xóa / CV lỗi)
    changed.append(_fp(cvs=[*CVS, {**CVS[1], "cv_id": "c"}]))  # CV mới đọc xong
    changed.append(_fp(engine="hr-rank-v2+r2"))  # đổi trọng số / công thức
    changed.append(_fp(day="2026-12-03"))  # kho tin ngày khác
    assert base not in changed and len(set(changed)) == len(changed)


class MemoryHr(HrFake):
    """Như Supabase: lưu input_hash của lượt chấm, trả lại ở `last_rank` lần đọc sau."""

    def __init__(self, job, cands):
        super().__init__(job, cands)
        self.last = None
        self.saves = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "hr_get_rank_inputs":
            return httpx.Response(200, json={"job": self.job, "candidates": self.cands,
                                             "last_rank": self.last})  # fmt: skip
        if name == "hr_save_rank_results":
            body = json.loads(request.content)
            self.saves += 1
            self.last = {"request_id": 100 + self.saves, "input_hash": body["p_input_hash"],
                         "engine_version": body["p_engine_version"], "ranked_at": "2026-12-02",
                         "ranked_count": len(body["p_results"]),
                         "corpus_size": body["p_corpus_size"]}  # fmt: skip
            return httpx.Response(200, json={"request_id": self.last["request_id"],
                                             "ranked_count": len(body["p_results"])})  # fmt: skip
        return super().handler(request)


def _post(client, **body):
    return client.post("/match/hr-rank", json={"job_id": 3, **body}, headers=_hr())


def test_second_call_with_same_inputs_is_cached(make_client, kit):  # noqa: F811
    row, cand = _api_case(kit)
    fake = MemoryHr(row, [cand])
    client, _ = make_client(fake=fake)
    first = _post(client).json()
    assert first["cached"] is False and fake.saves == 1
    again = _post(client)
    body = again.json()
    assert body["cached"] is True and body["request_id"] == first["request_id"]
    assert body["engine_version"] == first["engine_version"] and fake.saves == 1
    assert "total;dur=" in again.headers["server-timing"]
    assert "jd_prepare" not in again.headers["server-timing"]  # không chấm lại


def test_force_or_changed_cv_reranks(make_client, kit):  # noqa: F811
    row, cand = _api_case(kit)
    fake = MemoryHr(row, [cand])
    client, _ = make_client(fake=fake)
    _post(client)
    forced = _post(client, force=True).json()
    assert forced["cached"] is False and fake.saves == 2
    fake.cands = [cand, {**cand, "cv_id": "c0000000-0000-0000-0000-000000000009"}]  # CV mới
    fresh = _post(client).json()
    assert fresh["cached"] is False and fresh["ranked_count"] == 2 and fake.saves == 3
    row2 = {**row, "years_exp_min": (row["years_exp_min"] or 0) + 1}  # HR sửa JD
    fake.job = row2
    assert _post(client).json()["cached"] is False and fake.saves == 4
