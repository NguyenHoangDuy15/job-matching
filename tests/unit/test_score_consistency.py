"""S5-D05 (#525): test tự động cho 2 AC của US-20.

AC 1  "Cùng thang 0–100 với Top N (cùng JD cho cùng điểm ở cả hai nơi)"
      - Chọn tin có trong kho: ĐÚNG điểm, thành phần, trọng số như Top N, mọi hạng, mọi thứ tự gọi.
      - Dán lại văn bản của chính tin đó (đường "ngoài kho"): M, X bằng hệt; K, E lệch ≤ 1/(n+1)
        (phân vị "như thể chèn thêm" vs phân vị trong kho); H lệch ≤ 100/(n+1).
AC 2  "JD không trích được kỹ năng → báo 'Không đủ thông tin kỹ năng' và tính trên các thành
      phần còn lại" — dán, tải file, chọn tin không có kỹ năng; Tầng 3 (S5-D04) cứu được / lỗi.
"""

import dataclasses
import hashlib
import io
import json
import uuid

import httpx
import numpy as np
import pytest

from ranking.components import load_ranker_config
from ranking.engine import Snapshot
from ranking.rank import CvInput, signals
from ranking.semantic import SemanticIndex
from ranking.single import prepare_jd, score_external, score_in_corpus
from retrieval.bm25 import JobDoc, KeywordIndex
from retrieval.text import Analyzer
from skillkit.levels.pipeline import SkillLabeler
from tests.unit import test_api_match as _m
from tests.unit.test_api_cv import token
from tests.unit.test_single_jd import JD, SingleFake, _single, _uuid_snapshot

make_client = _m.make_client  # fixture dùng chung

NO_SKILL_JD = """Nhân viên hành chính văn phòng
Mô tả công việc
- Tiếp khách, nghe điện thoại, sắp xếp lịch họp cho ban giám đốc.
- Theo dõi văn phòng phẩm, đặt nước uống và chuẩn bị phòng họp hằng tuần.
Yêu cầu ứng viên
- Nhanh nhẹn, vui vẻ, có trách nhiệm với công việc được giao.
- Ưu tiên ứng viên sống gần văn phòng, có thể đi làm thứ bảy.
"""
STARTS = "Không đủ thông tin kỹ năng"  # câu chữ AC US-20


@pytest.fixture(scope="module")
def kit():
    lab = SkillLabeler.default()
    return lab, lab.taxonomy, Analyzer(), load_ranker_config()


def _embed(texts):
    """Vector giả xác định theo nội dung (thay Workers AI): cùng chữ → cùng vector."""
    out = []
    for t in texts:
        h = hashlib.sha256(t.encode()).digest()
        v = np.frombuffer(h[:32], dtype=np.uint8).astype(np.float32) - 127.5
        out.append(v / np.linalg.norm(v))
    return np.stack(out)


# ---- AC 1 · công thức: văn bản dán của chính tin trong kho -------------------------------------
STACKS = [
    ("Data Engineer", "Python, SQL", "Airflow", "Spark"),
    ("Backend Developer", "Java, Spring Boot", "PostgreSQL", "Kafka"),
    ("Frontend Developer", "React, TypeScript", "HTML, CSS", "Next.js"),
    ("DevOps Engineer", "Docker, Kubernetes", "AWS", "Terraform"),
    ("QA Engineer", "Selenium, Postman", "Jira", "JMeter"),
    ("Mobile Developer", "Flutter, Dart", "Firebase", "Kotlin"),
    ("Data Analyst", "SQL, Excel", "Power BI", "Python"),
    ("Fullstack Developer", "Node.js, React", "MongoDB", "Docker"),
]


def _jd_text(i: int) -> str:
    title, req, more, pref = STACKS[i % len(STACKS)]
    lvl = ("Junior", "Middle", "Senior")[i % 3]
    return (f"{lvl} {title} {i}\nMô tả công việc\n- Phát triển và vận hành hệ thống cho khách "
            f"hàng doanh nghiệp, phối hợp với nhóm sản phẩm số {i}.\n- Viết tài liệu kỹ thuật, "
            f"tham gia review.\nYêu cầu ứng viên\n- Ít nhất {1 + i % 5} năm kinh nghiệm với "
            f"{req}\n- Thành thạo {more}\nƯu tiên\n- Biết {pref} là lợi thế\n")  # fmt: skip


@pytest.fixture(scope="module")
def corpus(kit):
    """Kho 24 tin dựng ĐÚNG như bước crawl dựng từ cùng văn bản (prepare_jd), vector theo đoạn."""
    lab, tax, an, _cfg = kit
    jds, jobs, docs, chunk_ids, vecs = {}, {}, [], [], []
    for i in range(1, 25):
        jd = prepare_jd(_jd_text(i), lab, tax, an)
        jds[i] = jd
        jobs[i] = dataclasses.replace(jd.as_meta(), id=i, public_id=f"pub-{i}")
        c = jd.sections
        docs.append(JobDoc(i, jd.title, c.get("requirements"), c.get("preferred"),
                           c.get("description"), jd_text=jd.text))  # fmt: skip
        texts = [ch.content for ch in jd.chunks]
        chunk_ids += [i] * len(texts)
        vecs.append(_embed(texts))
    snap = Snapshot(jobs, KeywordIndex.build(docs, an), SemanticIndex(chunk_ids, np.vstack(vecs)))
    cv = CvInput(skills={"python": "strong", "sql": "listed", "docker": "strong"},
                 skill_names={}, years_exp=3.0,
                 query_tokens=an.tokens("data engineer python sql airflow docker"),
                 vectors=_embed(["Xây dựng pipeline Python, Airflow", "SQL, Docker"]))  # fmt: skip
    return snap, jds, cv


def test_pasted_text_matches_in_corpus_formula(kit, corpus):
    _lab, tax, _an, cfg = kit
    snap, jds, cv = corpus
    kw, sem = signals(snap, cv)
    tol = 1 / (len(snap.jobs) + 1) + 1e-6
    for i, jd in jds.items():
        a = score_in_corpus(snap, i, cv, kw, sem, tax, cfg).combined
        b, raw = score_external(snap, jd, cv, kw, sem, tax, cfg, _embed)
        b = b.combined
        assert b.components["M"] == a.components["M"], i  # cùng kỹ năng, cùng công thức
        assert b.components["X"] == a.components["X"], i  # cùng số năm, cùng cấp bậc
        for c in ("K", "E"):
            assert abs(b.components[c] - a.components[c]) <= tol, (i, c)
        assert abs(b.h - a.h) <= 100 * tol, i
        assert b.weights_used == a.weights_used
        assert abs(raw["bm25"] - float(snap.keyword.raw_scores(cv.query_tokens)[
            list(snap.jobs).index(i)])) < 1e-4  # fmt: skip


def test_same_scale_and_weights_sum_to_one(kit, corpus):
    _lab, tax, _an, cfg = kit
    snap, jds, cv = corpus
    kw, sem = signals(snap, cv)
    for i, jd in jds.items():
        for s in (score_in_corpus(snap, i, cv, kw, sem, tax, cfg),
                  score_external(snap, jd, cv, kw, sem, tax, cfg, _embed)[0]):  # fmt: skip
            assert 0 <= s.combined.h <= 100
            assert abs(sum(s.combined.weights_used.values()) - 1) < 1e-9


# ---- AC 1 · API: chọn tin = Top N ở mọi hạng, mọi thứ tự gọi ---------------------------------
def _top(client, n):
    h = {"Authorization": f"Bearer {token()}"}
    return client.post("/match/jobs", json={"cv_id": _m.CV_ID, "top_n": n}, headers=h).json()[
        "results"
    ]


def test_choose_job_equals_top_n_all_ranks(make_client):
    snap = _uuid_snapshot(n_extra=40)  # 43 tin: chấm lẻ cả tin ngoài Top 10
    client, _ = make_client(fake=SingleFake(), snapshot=snap)
    top = _top(client, 50)
    assert len(top) > 10
    for r in top:
        _m.match_module.limiter._hits.clear()  # 40+ lượt: bỏ giới hạn 20 lượt/phút trong test
        body = _single(client, job_public_id=r["public_id"]).json()
        assert (body["score"], body["components"], body["weights_used"]) == (
            r["score"], r["components"], r["weights_used"]), r["rank"]  # fmt: skip


def test_order_independent(make_client):
    """Chấm lẻ TRƯỚC Top N, rồi chấm lại: cache tín hiệu dùng chung không làm lệch điểm."""
    snap = _uuid_snapshot(n_extra=10)
    client, _ = make_client(fake=SingleFake(), snapshot=snap)
    pid = next(j.public_id for j in snap.jobs.values() if j.title == "Data Analyst")
    first = _single(client, job_public_id=pid).json()
    top = {r["public_id"]: r for r in _top(client, 20)}
    again = _single(client, job_public_id=pid).json()
    assert first["score"] == again["score"] == top[pid]["score"]
    assert first["components"] == again["components"] == top[pid]["components"]


# ---- AC 2 · JD không có kỹ năng -------------------------------------------------------------
def _assert_no_skills(body):
    codes = {w["code"]: w for w in body["warnings"]}
    assert "no_skills" in codes and codes["no_skills"]["message_vi"].startswith(STARTS)
    assert body["components"]["M"] is None
    assert "M" not in body["weights_used"]
    assert abs(sum(body["weights_used"].values()) - 1) < 1e-3
    assert "components_dropped" in codes and "M" in codes["components_dropped"]["missing"]
    assert body["score"] is not None and 0 <= body["score"] <= 100  # vẫn có điểm
    assert body["skills_matched"] == [] and body["skills_missing"] == []
    g = body["gap"]
    assert g["items"] == [] and g["missing"] == g["weak"] == g["strong"] == []


def test_pasted_jd_no_skills(make_client, kit):
    lab, tax, an, _cfg = kit
    assert prepare_jd(NO_SKILL_JD, lab, tax, an).skills == ()  # tiền đề: từ điển không bắt gì
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    r = _single(client, jd_text=NO_SKILL_JD)
    assert r.status_code == 200, r.text
    _assert_no_skills(r.json())


def test_file_jd_no_skills(make_client):
    from docx import Document

    doc = Document()
    for line in NO_SKILL_JD.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    r = client.post("/match/single-jd", data={"cv_id": _m.CV_ID},
                    files={"file": ("jd.docx", buf.getvalue(), "application/octet-stream")},
                    headers={"Authorization": f"Bearer {token()}"})  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "file"
    _assert_no_skills(r.json())


def test_corpus_job_no_skills(make_client):
    """Chọn tin trong kho mà tin không có kỹ năng: cũng phải báo (trước S5-D05 không báo)."""
    snap = _uuid_snapshot()
    jid = next(j.id for j in snap.jobs.values() if j.title == "Data Analyst")
    jobs = {**snap.jobs, jid: dataclasses.replace(snap.jobs[jid], skills=())}
    snap = dataclasses.replace(snap, jobs=jobs)
    client, _ = make_client(fake=SingleFake(), snapshot=snap)
    r = _single(client, job_public_id=jobs[jid].public_id)
    assert r.status_code == 200, r.text
    _assert_no_skills(r.json())
    top = {x["public_id"]: x for x in _top(client, 50)}
    assert r.json()["score"] == top[jobs[jid].public_id]["score"]  # vẫn cùng điểm Top N


def test_few_skills_warning(make_client):
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    body = _single(client, jd_text=JD).json()  # JD mẫu: Python, SQL, Airflow, Spark
    codes = {w["code"] for w in body["warnings"]}
    assert "no_skills" not in codes and body["components"]["M"] is not None


# ---- AC 2 · Tầng 3 (S5-D04) -----------------------------------------------------------------
def _with_tier3(app_state, handler):
    from skillkit.llm.gateway import GeminiClient, MemoryStore, Tier3, load_llm_config

    cfg = load_llm_config()
    client = GeminiClient("k", cfg.endpoint, httpx.Client(transport=httpx.MockTransport(handler)))
    lab = SkillLabeler.default()
    app_state.single_labeler = dataclasses.replace(
        lab, tier3=Tier3(client, MemoryStore(), lab.taxonomy, cfg.api, cfg)
    )


def _gemini(items):
    def handler(request):
        text = json.dumps(items, ensure_ascii=False)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}],
                                         "usageMetadata": {}})  # fmt: skip

    return handler


@pytest.fixture
def restore_labeler():
    from api.main import app

    old = getattr(app.state, "single_labeler", None)
    yield app.state
    app.state.single_labeler = old


def test_no_skills_tier3_rescues(make_client, restore_labeler):
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    _with_tier3(restore_labeler, _gemini([
        {"skill_id": "excel", "level": "required", "evidence": "Theo dõi văn phòng phẩm"},
        {"skill_id": "communication", "level": "required", "evidence": "nghe điện thoại"},
        {"skill_id": "teamwork", "level": "preferred", "evidence": "có trách nhiệm"},
    ]))  # fmt: skip
    body = _single(client, jd_text=NO_SKILL_JD).json()
    codes = {w["code"] for w in body["warnings"]}
    assert "no_skills" not in codes
    assert body["components"]["M"] is not None  # Tầng 3 cứu được kỹ năng: M tính được


def test_no_skills_tier3_down(make_client, restore_labeler):
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    _with_tier3(restore_labeler, lambda request: httpx.Response(503, json={}))
    r = _single(client, jd_text=NO_SKILL_JD)
    assert r.status_code == 200, r.text  # AI lỗi không làm hỏng lượt chấm
    _assert_no_skills(r.json())


def test_uuid_helper_is_stable():
    """Kho giả dùng public_id UUID ổn định (uuid5) để Top N và chấm lẻ tra cùng tin."""
    a = _uuid_snapshot()
    b = _uuid_snapshot()
    assert [j.public_id for j in a.jobs.values()] == [j.public_id for j in b.jobs.values()]
    assert all(uuid.UUID(j.public_id) for j in a.jobs.values())
