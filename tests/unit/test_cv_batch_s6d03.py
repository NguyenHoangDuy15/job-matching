"""S6-D03: worker lô CV dùng parser chung, đọc song song, vector hóa gộp. AC #547 "50 CV ≤ 60
giây" đo bằng scripts/bench_cv_batch.py (CV thật); ở đây kiểm cơ chế, không gọi mạng."""

from __future__ import annotations

import threading
import time
from datetime import date

from api.match import cv_chunk_list
from batch.cv_worker import CvBatchWorker, QueueMessage, WorkerConfig
from embedding.chunker import cv_record_chunks
from embedding.embedder import EmbedderError, FakeEmbedder
from tests.unit.test_cv_batch_worker import (
    ORG_A,
    InMemoryBatchStore,
    InMemoryStorage,
    _fake_parse_ok,
)


class VecStore(InMemoryBatchStore):
    """Giữ thêm vector đã ghi để kiểm đoạn ↔ vector không lệch khi gộp cả lô."""

    def __init__(self) -> None:
        super().__init__()
        self.vectors: dict[str, list[list[float]]] = {}

    def commit_parsed(self, **kw) -> int:
        self.vectors[kw["cv_id"]] = kw["vectors"]
        return super().commit_parsed(**kw)


class CountingEmbedder(FakeEmbedder):
    def __init__(self, fail: bool = False, short: bool = False) -> None:
        self.calls: list[int] = []
        self.fail = fail
        self.short = short

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(len(texts))
        if self.fail:
            raise EmbedderError("quota")
        out = super().embed(texts)
        return out[:-1] if self.short else out


def _parse_varied(data: bytes, *, filename, known_names, as_of):
    """CV khác nhau theo nội dung file: số đoạn khác nhau, kỹ năng ở thứ tự bộ đọc tìm thấy."""
    if data.startswith(b"CORRUPT"):
        return {"status": "failed", "error": {"code": "corrupt_file", "message_vi": "hỏng"}}
    n = int(data.split(b"#")[1])
    parsed = _fake_parse_ok(data, filename=filename, known_names=known_names, as_of=as_of)
    parsed["sections"] = {"experience": [f"Dự án {n}: dòng {k} " * 12 for k in range(n % 4 + 1)]}
    parsed["profile"]["skills"] = list(reversed(parsed["profile"]["skills"]))  # sql trước python
    return parsed


def _fill(store, storage, n: int, corrupt: tuple[int, ...] = ()):
    ids = []
    for i in range(1, n + 1):
        cv_id = f"d3000000-0000-0000-0000-{i:012d}"
        raw = (b"CORRUPT#%d" if i in corrupt else b"%%PDF-1.7 #%d") % i
        store.add_cv(cv_id, raw)
        storage.files[f"o/{ORG_A}/3/{cv_id}.pdf"] = raw
        ids.append(cv_id)
    return ids


def _worker(store, storage, emb, parse_fn=_parse_varied, **cfg):
    return CvBatchWorker(store, storage, emb, config=WorkerConfig(**cfg), parse_fn=parse_fn,
                         today_fn=lambda: date(2026, 12, 8))  # fmt: skip


def test_worker_chunks_equal_api_chunks():
    """Đoạn worker ghi = đoạn API tự cắt từ cùng hồ sơ → vector lưu dùng lại được, E cùng thang."""
    store, storage = VecStore(), InMemoryStorage()
    (cv_id,) = _fill(store, storage, 1)
    _worker(store, storage, FakeEmbedder()).run_until_empty()
    parsed = _parse_varied(b"x#1", filename=None, known_names=(), as_of=date(2026, 12, 8))
    # API đọc hồ sơ qua RPC: kỹ năng theo slug (python, sql), tên từ ref.skills
    api_cv = {"sections": parsed["sections"], "target_title": "Backend Engineer",
              "skills": [{"skill_id": "python", "name": "Python"},
                         {"skill_id": "sql", "name": "SQL"}]}  # fmt: skip
    want = [(c.section, c.chunk_no, c.content) for c in cv_chunk_list(api_cv)]
    got = [(c.section, c.chunk_no, c.content) for c in store.cvs[cv_id].chunks]
    assert got == want
    assert "Kỹ năng: Python, SQL" in got[0][2]  # thứ tự theo slug, không theo thứ tự bộ đọc


def test_record_chunks_sorted_by_skill_id_and_never_loads_tokenizer(monkeypatch):
    import embedding.chunker as ch

    def boom():
        raise AssertionError("không được nạp tokenizer bge-m3 (~400 MB)")

    monkeypatch.setattr(ch, "bge_m3_counter", boom)
    a = cv_record_chunks({"skills": ["Go"]}, "Dev", [{"skill_id": "sql", "name": "SQL"},
                                                     {"skill_id": "go", "name": "Go"}])  # fmt: skip
    assert a[0].content.endswith("Kỹ năng: Go, SQL")


def test_batch_embeds_whole_lot_in_one_call_and_maps_vectors_back():
    store, storage, emb = VecStore(), InMemoryStorage(), CountingEmbedder()
    ids = _fill(store, storage, 10)
    summary = _worker(store, storage, emb, batch_size=10).run_until_empty()
    assert summary.parsed == 10 and len(emb.calls) == 1  # 1 lượt cho cả 10 CV
    assert emb.calls[0] == sum(len(store.cvs[i].chunks) for i in ids)
    for cv_id in ids:  # vector của đúng đoạn của đúng CV
        texts = [c.content for c in store.cvs[cv_id].chunks]
        assert store.vectors[cv_id] == FakeEmbedder().embed(texts)
    assert summary.stats["embed_calls"] == 1 and summary.stats["chunks"] == emb.calls[0]
    assert {"admit_ms", "parse_ms", "embed_ms", "commit_ms", "wall_ms"} <= set(summary.stats)


def test_parse_runs_in_parallel_up_to_workers():
    active, peak, lock = [0], [0], threading.Lock()

    def slow_parse(data, **kw):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.15)
        with lock:
            active[0] -= 1
        return _parse_varied(data, **kw)

    store, storage = VecStore(), InMemoryStorage()
    _fill(store, storage, 8)
    t = time.perf_counter()
    s = _worker(store, storage, FakeEmbedder(), parse_fn=slow_parse, batch_size=8,
                workers=4).run_until_empty()  # fmt: skip
    assert s.parsed == 8 and peak[0] == 4
    assert time.perf_counter() - t < 8 * 0.15 / 2  # tuần tự cần 1,2 giây


def test_bad_file_in_lot_does_not_block_others_and_order_is_kept():
    store, storage, emb = VecStore(), InMemoryStorage(), CountingEmbedder()
    _fill(store, storage, 6, corrupt=(2, 5))
    msgs = store.read_messages("cv_parse", 120, 10)
    out = _worker(store, storage, emb, workers=3).process_batch(msgs)
    assert [o.msg_id for o in out] == [m.msg_id for m in msgs]
    assert [o.status for o in out] == ["parsed", "failed", "parsed", "parsed", "failed", "parsed"]
    assert len(emb.calls) == 1 and sorted(store.deleted_msgs) == [1, 2, 3, 4, 5, 6]


def test_embedder_error_or_short_answer_retries_whole_lot_without_deleting():
    for emb in (CountingEmbedder(fail=True), CountingEmbedder(short=True)):
        store, storage = VecStore(), InMemoryStorage()
        ids = _fill(store, storage, 4)
        msgs = store.read_messages("cv_parse", 120, 10)
        out = _worker(store, storage, emb).process_batch(msgs)
        assert {(o.status, o.error_code) for o in out} == {("retry", "embedder_unavailable")}
        assert store.deleted_msgs == [] and store.vectors == {}
        assert all(store.cvs[i].record.parse_status == "queued" for i in ids)


def test_parse_timeout_is_retry_then_exhausted_after_limit():
    def hang(data, **kw):
        raise TimeoutError  # ParsePool.run: tiến trình đọc quá hạn đã bị kill

    store, storage = VecStore(), InMemoryStorage()
    (cv_id,) = _fill(store, storage, 1)
    msg = store.queue[0]
    out = _worker(store, storage, FakeEmbedder(), parse_fn=hang).process_message(msg)
    assert (out.status, out.error_code) == ("retry", "parse_timeout")
    late = QueueMessage(msg.msg_id, 4, msg.payload)
    out = _worker(store, storage, FakeEmbedder(), parse_fn=hang).process_message(late)
    assert (out.status, out.error_code) == ("archived", "retry_exhausted")
