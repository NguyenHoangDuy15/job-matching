"""S5-D01: POST /match/single-jd. AC #514 "Cùng JD ở Top N và chấm lẻ ra cùng điểm"."""

import dataclasses
import io
import uuid

import httpx
import numpy as np
import pytest

from ranking.percentile import percentile_of, percentile_rank
from ranking.single import JdError, clean_jd_text, years_from_jd
from retrieval.bm25 import JobDoc, KeywordIndex, job_tokens
from retrieval.text import Analyzer
from tests.unit import test_api_match as _m
from tests.unit.test_api_cv import token
from tests.unit.test_api_match import CV_ID, FakeDB, FakeSupabase, _snapshot

make_client = _m.make_client  # fixture dùng chung với test /match/jobs

JD = """Data Engineer
Mô tả công việc
- Xây dựng pipeline dữ liệu bằng Python và Airflow cho hệ thống báo cáo
- Tối ưu truy vấn SQL trên kho dữ liệu, phối hợp với nhóm phân tích
Yêu cầu
- Ít nhất 3 năm kinh nghiệm lập trình Python, SQL
- Có kinh nghiệm với Airflow hoặc công cụ điều phối tương tự
Ưu tiên
- Biết Spark là lợi thế
"""


def _uuid_snapshot(n_extra=20):
    """Kho giả với public_id dạng UUID (API nhận job_public_id kiểu UUID)."""
    snap = _snapshot(n_extra)
    jobs = {
        i: dataclasses.replace(j, public_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"job-{i}")))
        for i, j in snap.jobs.items()
    }
    return dataclasses.replace(snap, jobs=jobs)


class SingleFake(FakeSupabase):
    def handler(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "save_single_match":
            import json

            body = json.loads(request.content)
            self.calls.append((name, body))
            pid = None if body["p_jd"] else "job-from-db"
            return httpx.Response(200, json={"request_id": 88, "job_public_id": pid, "origin": "x"})
        return super().handler(request)


def _single(client, **body):
    return client.post("/match/single-jd", json={"cv_id": CV_ID, **body},
                       headers={"Authorization": f"Bearer {token()}"})  # fmt: skip


def test_same_job_same_score_as_top_n(make_client):
    """AC: mọi tin trong Top N chấm lẻ (chọn tin) ra ĐÚNG điểm và 4 thành phần như Top N."""
    snap = _uuid_snapshot()
    client, _ = make_client(fake=SingleFake(), snapshot=snap)
    top = client.post("/match/jobs", json={"cv_id": CV_ID, "top_n": 10},
                      headers={"Authorization": f"Bearer {token()}"}).json()  # fmt: skip
    assert len(top["results"]) == 10
    for r in top["results"]:
        one = _single(client, job_public_id=r["public_id"])
        assert one.status_code == 200, one.text
        body = one.json()
        assert body["score"] == r["score"]
        assert body["components"] == r["components"]
        assert body["weights_used"] == r["weights_used"]
        assert body["job"]["in_corpus"] is True and body["source"] == "job"


def test_pasted_jd_scored_against_corpus_and_saved_privately(make_client):
    fake = SingleFake()
    client, _ = make_client(fake=fake, snapshot=_uuid_snapshot())
    r = _single(client, jd_text=JD)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "text" and body["request_id"] == 88
    assert 0 <= body["score"] <= 100
    assert all(v is None or 0 <= v <= 1 for v in body["components"].values())
    assert body["job"]["years_exp_min"] == 3 and body["job"]["in_corpus"] is False
    strong = {it["skill_id"] for it in body["gap"]["items"] if it["group"] == "strong"}
    assert "python" in strong
    saved = next(b for n, b in fake.calls if n == "save_single_match")
    assert saved["p_job_id"] is None and len(saved["p_jd"]["sha256"]) == 64
    assert saved["p_result"]["score"] == body["score"]
    assert "Server-Timing" in r.headers


def test_pasted_jd_never_loads_tokenizer(make_client, monkeypatch):
    """Sự cố 01/12: JD dán nạp tokenizer bge-m3 (~400 MB) → Render 512 MB bị kill. Đường API
    phải đếm token bằng approx_tokens; gọi tới bge_m3_counter là lỗi."""
    import embedding.chunker as chunker

    def boom():
        raise AssertionError("API không được nạp tokenizer bge-m3")

    monkeypatch.setattr(chunker, "bge_m3_counter", boom)
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    r = _single(client, jd_text=JD)
    assert r.status_code == 200, r.text


def test_file_upload_docx(make_client):
    from docx import Document

    doc = Document()
    for line in JD.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    r = client.post("/match/single-jd", data={"cv_id": CV_ID},
                    files={"file": ("JD.docx", buf.getvalue(), "application/octet-stream")},
                    headers={"Authorization": f"Bearer {token()}"})  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "file"


@pytest.mark.parametrize(
    ("kwargs", "status", "code"),
    [
        ({}, 400, "bad_input"),
        ({"jd_text": JD, "job_public_id": str(uuid.uuid4())}, 400, "bad_input"),
        ({"jd_text": "Ngắn quá"}, 422, "jd_too_short"),
        ({"job_public_id": str(uuid.uuid4())}, 404, "job_not_found"),
    ],
)
def test_input_errors(make_client, kwargs, status, code):
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    r = _single(client, **kwargs)
    assert (r.status_code, r.json()["error"]) == (status, code)


def test_file_errors(make_client):
    client, _ = make_client(fake=SingleFake(), snapshot=_uuid_snapshot())
    h = {"Authorization": f"Bearer {token()}"}
    r = client.post("/match/single-jd", data={"cv_id": CV_ID},
                    files={"file": ("jd.txt", b"plain text " * 50, "text/plain")},
                    headers=h)  # fmt: skip
    assert (r.status_code, r.json()["error"]) == (422, "unsupported_type")
    big = b"%PDF-" + b"0" * (5 * 1024 * 1024)
    r = client.post("/match/single-jd", data={"cv_id": CV_ID},
                    files={"file": ("jd.pdf", big, "application/pdf")}, headers=h)  # fmt: skip
    assert (r.status_code, r.json()["error"]) == (413, "file_too_large")


def test_closed_job_scored_from_text_with_warning(make_client):
    pid = str(uuid.uuid4())

    class ClosedDB(FakeDB):
        def job_text(self, public_id):
            assert public_id == pid
            return {"id": 9, "title": "Data Engineer cũ", "company": "Công ty Z", "status":
                    "closed", "valid_through": None, "apply_url": "https://x/9", "public_id": pid,
                    "description": JD, "requirements": None, "preferred": None,
                    "jd_text": None}  # fmt: skip

    fake = SingleFake()
    client, _ = make_client(fake=fake, snapshot=_uuid_snapshot(), db=ClosedDB())
    r = _single(client, job_public_id=pid)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (
        body["warnings"][0]["code"] == "job_closed" and body["job"]["title"] == "Data Engineer cũ"
    )
    saved = next(b for n, b in fake.calls if n == "save_single_match")
    assert saved["p_job_id"] == 9 and saved["p_jd"] is None  # lịch sử trỏ về tin crawl gốc


def test_warming_and_unconfigured(make_client):
    client, _ = make_client(fake=SingleFake(), ready=False)
    assert _single(client, jd_text=JD).json()["error"] == "engine_warming"


# ---- Hàm thuần -------------------------------------------------------------------------
def test_external_bm25_equals_in_corpus_and_percentile_close():
    """Văn bản của một tin trong kho chấm theo đường "ngoài kho": BM25 thô bằng hệt, phân vị
    lệch không quá 1/(n+1)."""
    a = Analyzer()
    docs = [JobDoc(i, f"Data Engineer {i}", "Python SQL Airflow " * (i % 3 + 1), None, "Mô tả")
            for i in range(40)] + [JobDoc(99, "Kế toán", "Excel", None, None)]  # fmt: skip
    idx = KeywordIndex.build(docs, a)
    q = a.tokens("python airflow data engineer") * 2
    raw = idx.raw_scores(q)
    p_in = percentile_rank(raw, zero_is_zero=True)
    for i, d in enumerate(docs):
        ext = idx.external_raw(q, job_tokens(d, a))
        assert abs(ext - float(raw[i])) < 1e-4
        assert abs(percentile_of(ext, raw, zero_is_zero=True) - p_in[i]) <= 1 / (len(raw) + 1)


def test_percentile_of_edges():
    s = np.array([0.1, 0.2, 0.3, 0.4])
    assert percentile_of(1.0, s) == pytest.approx(4.5 / 5)
    assert percentile_of(0.0, s, zero_is_zero=True) == 0.0
    assert percentile_of(0.2, s) == pytest.approx((1 + 0.5 * 2) / 5)


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("Có ít nhất 3 năm kinh nghiệm với Java", 3),
        ("3+ years of experience in backend", 3),
        ("Từ 2 - 4 năm kinh nghiệm lập trình", 2),
        ("Experience: 5 years with AWS", 5),
        ("Không yêu cầu kinh nghiệm, đào tạo từ đầu", 0),
        ("Lương 15 triệu, làm 5 ngày/tuần", None),
    ],
)
def test_years_from_jd(text, years):
    assert years_from_jd(text) == years


def test_clean_jd_text_strips_html_and_limits():
    html = "<div><h2>Yêu cầu</h2><ul><li>Python</li></ul></div>" + "<p>Mô tả công việc.</p>" * 30
    out = clean_jd_text(html)
    assert "<" not in out and "Python" in out
    with pytest.raises(JdError) as e:
        clean_jd_text("x" * 20_001)
    assert e.value.code == "jd_too_long"
