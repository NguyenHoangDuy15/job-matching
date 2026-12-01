"""Kiểm thử worker xử lý lô CV từ hàng đợi pgmq cv_parse (S6-T02, US-24)."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
import pytest

from batch.cv_worker import (
    CvBatchWorker,
    CvRecord,
    QueueMessage,
    StorageNotFoundError,
    StorageTemporaryError,
    SupabaseStorageDownloader,
    WorkerConfig,
    effective_workers,
)
from embedding.chunker import Chunk, approx_tokens
from embedding.embedder import EmbedderError, FakeEmbedder

ORG_A = "10000000-0000-0000-0000-00000000000a"
ORG_B = "10000000-0000-0000-0000-00000000000b"
BATCH_1 = "b1000000-0000-0000-0000-000000000001"


@dataclass
class _CvRowState:
    record: CvRecord
    history: list[str] = field(default_factory=list)
    parse_error: str | None = None
    skills: dict[str, dict[str, Any]] = field(default_factory=dict)
    chunks: list[Chunk] = field(default_factory=list)


class InMemoryBatchStore:
    """Giả lập Postgres + pgmq trong bộ nhớ để kiểm tra đầy đủ trạng thái, idempotency và retry."""

    def __init__(self) -> None:
        self.cvs: dict[str, _CvRowState] = {}
        self.queue: list[QueueMessage] = []
        self.deleted_msgs: list[int] = []
        self.archived_msgs: list[int] = []
        self._cursor = 0

    def add_cv(
        self,
        cv_id: str,
        payload_bytes: bytes,
        *,
        org_id: str = ORG_A,
        job_id: int = 3,
        batch_id: str = BATCH_1,
        storage_path: str | None = None,
        read_ct: int = 1,
        msg_id: int | None = None,
        msg_sha: str | None = None,
        msg_batch_id: str | None = None,
    ) -> QueueMessage:
        sha = hashlib.sha256(payload_bytes).hexdigest()
        path = storage_path or f"o/{org_id}/{job_id}/{cv_id}.pdf"
        rec = CvRecord(
            cv_id=cv_id,
            org_id=org_id,
            job_id=job_id,
            batch_id=batch_id,
            storage_path=path,
            file_sha256=sha,
            parse_status="queued",
        )
        self.cvs[cv_id] = _CvRowState(record=rec, history=["queued"])
        mid = msg_id if msg_id is not None else len(self.queue) + 1
        msg = QueueMessage(
            msg_id=mid,
            read_ct=read_ct,
            payload={
                "batch_id": msg_batch_id if msg_batch_id is not None else batch_id,
                "cv_id": cv_id,
                "file_sha256": msg_sha if msg_sha is not None else sha,
                "pipeline_version": "cv-parser-v1",
            },
        )
        self.queue.append(msg)
        return msg

    def read_messages(
        self, queue_name: str, vt_seconds: int, batch_size: int
    ) -> list[QueueMessage]:
        batch = self.queue[self._cursor : self._cursor + batch_size]
        self._cursor += len(batch)
        return batch

    def load_cv(self, cv_id: str) -> CvRecord | None:
        st = self.cvs.get(cv_id)
        return st.record if st else None

    def mark_parsing(self, cv_id: str) -> None:
        st = self.cvs[cv_id]
        st.record = CvRecord(**{**st.record.__dict__, "parse_status": "parsing"})
        st.history.append("parsing")

    def mark_queued(self, cv_id: str) -> None:
        st = self.cvs[cv_id]
        st.record = CvRecord(**{**st.record.__dict__, "parse_status": "queued"})
        st.history.append("queued")

    def delete_message(self, queue_name: str, msg_id: int) -> None:
        self.deleted_msgs.append(msg_id)

    def commit_parsed(
        self,
        *,
        cv_id: str,
        batch_id: str | None,
        queue_name: str,
        msg_id: int,
        parsed: dict[str, Any],
        chunks: list[Chunk],
        vectors: list[list[float]],
        embed_model: str,
    ) -> int:
        st = self.cvs[cv_id]
        st.record = CvRecord(**{**st.record.__dict__, "parse_status": "parsed"})
        st.history.append("parsed")
        st.parse_error = None
        # Upsert skills (không nhân đôi khi chạy lại)
        st.skills = {s["skill_id"]: s for s in parsed["profile"]["skills"]}
        # Thay toàn bộ chunks của cv_id (không nhân đôi khi chạy lại)
        st.chunks = list(chunks)
        self.deleted_msgs.append(msg_id)
        return len(st.skills)

    def commit_failed(
        self,
        *,
        cv_id: str,
        batch_id: str | None,
        queue_name: str,
        msg_id: int,
        error_code: str,
        archive: bool,
    ) -> None:
        st = self.cvs[cv_id]
        st.record = CvRecord(**{**st.record.__dict__, "parse_status": "failed"})
        st.history.append("failed")
        st.parse_error = error_code
        if archive:
            self.archived_msgs.append(msg_id)
        else:
            self.deleted_msgs.append(msg_id)


class InMemoryStorage:
    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.files: dict[str, bytes] = files or {}
        self.fail_temp: set[str] = set()

    def download(self, storage_path: str) -> bytes:
        if storage_path in self.fail_temp:
            raise StorageTemporaryError("timeout")
        if storage_path not in self.files:
            raise StorageNotFoundError("file_not_found")
        return self.files[storage_path]


def _fake_parse_ok(data: bytes, *, filename: str | None, known_names, as_of: date) -> dict:
    if data.startswith(b"CORRUPT"):
        return {
            "status": "failed",
            "error": {"code": "corrupt_file", "message_vi": "File hỏng"},
        }
    return {
        "status": "parsed",
        "error": None,
        "text_redacted": "[ĐÃ CHE] Backend Python SQL 3 năm",
        "sections": {"experience": ["Phát triển backend Python và SQL 3 năm"]},
        "profile": {
            "years_exp": 3.0,
            "target_title": "Backend Engineer",
            "skills": [
                {
                    "skill_id": "python",
                    "name": "Python",
                    "evidence_level": "strong",
                    "evidence": "Backend Python",
                    "years": 3.0,
                },
                {
                    "skill_id": "sql",
                    "name": "SQL",
                    "evidence_level": "listed",
                    "evidence": None,
                    "years": None,
                },
            ],
            "suggested_skills": [],
        },
        "parser_version": "test-v1",
    }


def test_20_valid_messages_end_parsed_and_deleted_in_order():
    store = InMemoryBatchStore()
    storage = InMemoryStorage()
    for i in range(1, 21):
        cv_id = f"c1000000-0000-0000-0000-{i:012d}"
        raw = f"%PDF-1.7 sample {i}".encode()
        store.add_cv(cv_id, raw)
        storage.files[f"o/{ORG_A}/3/{cv_id}.pdf"] = raw

    worker = CvBatchWorker(
        store,
        storage,
        FakeEmbedder(),
        config=WorkerConfig(batch_size=5),
        parse_fn=_fake_parse_ok,
        token_counter=approx_tokens,
        today_fn=lambda: date(2026, 12, 8),
    )
    summary = worker.run_until_empty()

    assert summary.processed == 20
    assert summary.parsed == 20
    assert summary.failed == 0
    assert len(store.deleted_msgs) == 20
    assert len(store.archived_msgs) == 0
    for st in store.cvs.values():
        assert st.history == ["queued", "parsing", "parsed"]
        assert set(st.skills.keys()) == {"python", "sql"}
        assert len(st.chunks) >= 1


def test_1_corrupt_file_does_not_block_19_valid_files():
    store = InMemoryBatchStore()
    storage = InMemoryStorage()
    for i in range(1, 21):
        cv_id = f"c2000000-0000-0000-0000-{i:012d}"
        raw = b"CORRUPT_BYTES" if i == 7 else f"%PDF-1.7 valid {i}".encode()
        store.add_cv(cv_id, raw)
        storage.files[f"o/{ORG_A}/3/{cv_id}.pdf"] = raw

    worker = CvBatchWorker(
        store,
        storage,
        FakeEmbedder(),
        config=WorkerConfig(batch_size=5),
        parse_fn=_fake_parse_ok,
        token_counter=approx_tokens,
    )
    summary = worker.run_until_empty()

    assert summary.processed == 20
    assert summary.parsed == 19
    assert summary.failed == 1
    assert len(store.deleted_msgs) == 20
    bad = store.cvs["c2000000-0000-0000-0000-000000000007"]
    assert bad.history == ["queued", "parsing", "failed"]
    assert bad.parse_error == "corrupt_file"


def test_redelivered_message_is_idempotent_no_duplicate_skills_or_chunks():
    store = InMemoryBatchStore()
    storage = InMemoryStorage()
    cv_id = "c3000000-0000-0000-0000-000000000001"
    raw = b"%PDF-1.7 same file"
    msg1 = store.add_cv(cv_id, raw, msg_id=10)
    storage.files[f"o/{ORG_A}/3/{cv_id}.pdf"] = raw

    worker = CvBatchWorker(
        store,
        storage,
        FakeEmbedder(),
        parse_fn=_fake_parse_ok,
        token_counter=approx_tokens,
    )
    out1 = worker.process_message(msg1)
    skills_after_1 = len(store.cvs[cv_id].skills)
    chunks_after_1 = len(store.cvs[cv_id].chunks)

    # Xử lý lại cùng message (at-least-once delivery)
    msg2 = QueueMessage(msg_id=11, read_ct=2, payload=msg1.payload)
    out2 = worker.process_message(msg2)

    assert out1.status == "parsed"
    assert out2.status == "parsed"
    assert len(store.cvs[cv_id].skills) == skills_after_1 == 2
    assert len(store.cvs[cv_id].chunks) == chunks_after_1


def test_read_ct_over_limit_marks_retry_exhausted_and_archives_message():
    store = InMemoryBatchStore()
    storage = InMemoryStorage()
    cv_id = "c4000000-0000-0000-0000-000000000001"
    raw = b"%PDF-1.7 poison"
    msg = store.add_cv(cv_id, raw, read_ct=4, msg_id=44)
    storage.files[f"o/{ORG_A}/3/{cv_id}.pdf"] = raw

    worker = CvBatchWorker(store, storage, FakeEmbedder(), parse_fn=_fake_parse_ok)
    out = worker.process_message(msg)

    assert out.status == "archived"
    assert out.error_code == "retry_exhausted"
    assert store.cvs[cv_id].record.parse_status == "failed"
    assert store.cvs[cv_id].parse_error == "retry_exhausted"
    assert store.archived_msgs == [44]
    assert store.deleted_msgs == []


def test_temporary_storage_and_embedder_errors_leave_message_for_retry():
    store = InMemoryBatchStore()
    storage = InMemoryStorage()
    cv_id = "c5000000-0000-0000-0000-000000000001"
    raw = b"%PDF-1.7 temp"
    msg = store.add_cv(cv_id, raw, msg_id=55)
    path = f"o/{ORG_A}/3/{cv_id}.pdf"
    storage.files[path] = raw
    storage.fail_temp.add(path)

    worker = CvBatchWorker(
        store,
        storage,
        FakeEmbedder(),
        parse_fn=_fake_parse_ok,
        token_counter=approx_tokens,
    )
    out1 = worker.process_message(msg)
    assert out1.status == "retry"
    assert store.cvs[cv_id].record.parse_status == "queued"
    assert store.deleted_msgs == []
    assert store.archived_msgs == []

    # Lỗi tạm thời từ Embedder cũng giữ message để retry
    storage.fail_temp.clear()

    class BrokenEmbedder:
        model = "broken"
        dim = 1024

        def embed(self, texts: list[str]) -> list[list[float]]:
            raise EmbedderError("quota")

    worker2 = CvBatchWorker(
        store,
        storage,
        BrokenEmbedder(),
        parse_fn=_fake_parse_ok,
        token_counter=approx_tokens,
    )
    out2 = worker2.process_message(msg)
    assert out2.status == "retry"
    assert out2.error_code == "embedder_unavailable"
    assert store.deleted_msgs == []


def test_sha_mismatch_and_tenant_mismatch_fail_permanently_and_logs_contain_no_pii(caplog):
    store = InMemoryBatchStore()
    storage = InMemoryStorage()

    cv_sha = "c6000000-0000-0000-0000-000000000001"
    msg_sha = store.add_cv(cv_sha, b"expected bytes", msg_id=61)
    storage.files[f"o/{ORG_A}/3/{cv_sha}.pdf"] = b"TAMPERED SECRET_NAME_NGUYEN_VAN_A"

    cv_tenant = "c6000000-0000-0000-0000-000000000002"
    msg_tenant = store.add_cv(
        cv_tenant,
        b"%PDF-1.7",
        org_id=ORG_A,
        storage_path=f"o/{ORG_B}/3/{cv_tenant}.pdf",  # sai org trên path
        msg_id=62,
    )

    worker = CvBatchWorker(store, storage, FakeEmbedder(), parse_fn=_fake_parse_ok)
    with caplog.at_level(logging.INFO, logger="batch.cv_worker"):
        o1 = worker.process_message(msg_sha)
        o2 = worker.process_message(msg_tenant)

    assert o1.status == "failed" and o1.error_code == "hash_mismatch"
    assert o2.status == "failed" and o2.error_code == "tenant_mismatch"
    assert store.deleted_msgs == [61, 62]
    assert "SECRET_NAME_NGUYEN_VAN_A" not in caplog.text


def test_effective_workers_clamped_to_vcpu_count():
    assert effective_workers(8, cpu_count=2) == 2
    assert effective_workers(1, cpu_count=4) == 1
    assert effective_workers(0, cpu_count=4) == 1


def test_supabase_storage_downloader_maps_http_status():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/ok.pdf"):
            return httpx.Response(200, content=b"%PDF-1.7")
        if request.url.path.endswith("/missing.pdf"):
            return httpx.Response(404, json={"error": "not_found"})
        return httpx.Response(503, text="unavailable")

    dl = SupabaseStorageDownloader(
        "https://demo.supabase.co",
        "service-secret",
        transport=httpx.MockTransport(handler),
    )
    try:
        assert dl.download("o/a/1/ok.pdf") == b"%PDF-1.7"
        with pytest.raises(StorageNotFoundError):
            dl.download("o/a/1/missing.pdf")
        with pytest.raises(StorageTemporaryError):
            dl.download("o/a/1/flaky.pdf")
    finally:
        dl.close()
