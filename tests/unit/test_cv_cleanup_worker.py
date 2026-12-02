"""Unit test cho S6-T08: worker dọn CV hết hạn (Storage trước, DB sau, keep = true, idempotent)."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import httpx
import pytest

from batch.cv_cleanup import (
    CleanupConfig,
    CvRetentionWorker,
    RetentionCvRecord,
    StorageDeleteStatus,
    StorageDeleteTemporaryError,
    SupabaseStorageDeleter,
)
from batch.cv_worker import QueueMessage

ORG_A = "10000000-0000-0000-0000-00000000000a"
ORG_B = "10000000-0000-0000-0000-00000000000b"
TODAY = date(2026, 12, 10)


class FakeCleanupStore:
    def __init__(self, cvs: dict[str, RetentionCvRecord]) -> None:
        self.cvs = dict(cvs)
        self.queue: list[QueueMessage] = []
        self.deleted_msgs: list[int] = []
        self.archived_msgs: list[int] = []
        self.audits: list[tuple[str, dict[str, int]]] = []
        self.call_order: list[str] = []
        self._next_msg_id = 1
        self.locks = 0
        self.releases = 0

    def push(self, payload: dict[str, Any], *, read_ct: int = 1) -> int:
        msg_id = self._next_msg_id
        self._next_msg_id += 1
        self.queue.append(QueueMessage(msg_id=msg_id, read_ct=read_ct, payload=payload))
        return msg_id

    def enqueue_expired(self, limit: int = 200) -> int:
        count = 0
        for rec in list(self.cvs.values()):
            if rec.keep or rec.delete_after is None or rec.delete_after >= TODAY:
                continue
            self.push(
                {
                    "cv_id": rec.cv_id,
                    "org_id": rec.org_id,
                    "owner_user_id": rec.owner_user_id,
                    "bucket": "cvs",
                    "storage_path": rec.storage_path,
                    "delete_after": rec.delete_after.isoformat(),
                }
            )
            count += 1
            if count >= limit:
                break
        return count

    def read_messages(
        self, queue_name: str, vt_seconds: int, batch_size: int
    ) -> list[QueueMessage]:
        batch = self.queue[:batch_size]
        self.queue = self.queue[batch_size:]
        return batch

    def load_cv(self, cv_id: str, *, lock: bool = False) -> RetentionCvRecord | None:
        if lock:
            self.locks += 1
        return self.cvs.get(cv_id)

    def release_lock(self) -> None:
        self.releases += 1

    def delete_message(self, queue_name: str, msg_id: int) -> None:
        self.deleted_msgs.append(msg_id)

    def archive_message(self, queue_name: str, msg_id: int) -> None:
        self.archived_msgs.append(msg_id)

    def complete_delete(
        self,
        *,
        cv_id: str,
        storage_path: str,
        queue_name: str,
        msg_id: int,
    ) -> bool:
        self.call_order.append(f"db_delete:{cv_id}")
        rec = self.cvs.get(cv_id)
        self.deleted_msgs.append(msg_id)
        if rec is None or rec.storage_path != storage_path or rec.keep:
            return False
        expired = (
            rec.expired
            if rec.expired is not None
            else rec.delete_after is not None and rec.delete_after < TODAY
        )
        if not expired:
            return False
        del self.cvs[cv_id]
        return True

    def record_run_audit(self, queue_name: str, metrics: dict[str, int]) -> None:
        self.audits.append((queue_name, dict(metrics)))


class FakeStorageDeleter:
    def __init__(
        self,
        *,
        call_order: list[str],
        mode: str = "deleted",
        existing: set[str] | None = None,
    ) -> None:
        self._call_order = call_order
        self.mode = mode
        self.existing = set(existing or ())
        self.deleted_paths: list[str] = []

    def delete_object(self, bucket: str, storage_path: str) -> StorageDeleteStatus:
        self._call_order.append(f"storage_delete:{storage_path}")
        if self.mode == "temporary_error":
            raise StorageDeleteTemporaryError("storage_http_503")
        self.deleted_paths.append(storage_path)
        if storage_path in self.existing:
            self.existing.remove(storage_path)
            return StorageDeleteStatus.DELETED
        if self.mode == "not_found":
            return StorageDeleteStatus.NOT_FOUND
        return StorageDeleteStatus.DELETED


def _rec(
    cv_id: str,
    *,
    org_id: str = ORG_A,
    keep: bool = False,
    delete_after: date | None = date(2026, 12, 1),
    path: str | None = None,
    expired: bool | None = None,
) -> RetentionCvRecord:
    return RetentionCvRecord(
        cv_id=cv_id,
        org_id=org_id,
        owner_user_id=None,
        storage_path=path or f"o/{org_id}/3/{cv_id}.pdf",
        keep=keep,
        delete_after=delete_after,
        expired=expired,
    )


def test_expired_keep_false_deletes_storage_then_db() -> None:
    cv1 = _rec("cv-1", keep=False, delete_after=date(2026, 12, 1))
    store = FakeCleanupStore({"cv-1": cv1})
    storage = FakeStorageDeleter(call_order=store.call_order, existing={cv1.storage_path})
    worker = CvRetentionWorker(store, storage, today_fn=lambda: TODAY)

    summary = worker.run_until_empty(enqueue_first=True)

    assert summary.deleted == 1
    assert summary.kept == 0
    assert summary.retried == 0
    assert summary.failed == 0
    assert "cv-1" not in store.cvs
    assert cv1.storage_path not in storage.existing
    # Bắt buộc xóa Storage trước rồi mới xóa DB
    assert store.call_order == [f"storage_delete:{cv1.storage_path}", "db_delete:cv-1"]
    assert store.audits == [
        (
            "cv_delete",
            {"processed": 1, "deleted": 1, "kept": 0, "retried": 0, "failed": 0, "skipped": 0},
        )
    ]


def test_expired_keep_true_is_preserved_even_if_enqueued() -> None:
    cv_keep = _rec("cv-keep", keep=True, delete_after=date(2026, 11, 1))
    store = FakeCleanupStore({"cv-keep": cv_keep})
    store.push(
        {
            "cv_id": "cv-keep",
            "org_id": ORG_A,
            "bucket": "cvs",
            "storage_path": cv_keep.storage_path,
            "delete_after": "2026-11-01",
        }
    )
    storage = FakeStorageDeleter(call_order=store.call_order, existing={cv_keep.storage_path})
    worker = CvRetentionWorker(store, storage, today_fn=lambda: TODAY)

    summary = worker.run_until_empty()

    assert summary.kept == 1
    assert summary.deleted == 0
    assert "cv-keep" in store.cvs
    assert cv_keep.storage_path in storage.existing
    assert storage.deleted_paths == []
    assert len(store.deleted_msgs) == 1


def test_storage_temporary_error_preserves_db_and_retries() -> None:
    cv1 = _rec("cv-retry", keep=False, delete_after=date(2026, 12, 1))
    store = FakeCleanupStore({"cv-retry": cv1})
    msg_id = store.push(
        {
            "cv_id": "cv-retry",
            "org_id": ORG_A,
            "bucket": "cvs",
            "storage_path": cv1.storage_path,
            "delete_after": "2026-12-01",
        }
    )
    storage = FakeStorageDeleter(
        call_order=store.call_order,
        mode="temporary_error",
        existing={cv1.storage_path},
    )
    worker = CvRetentionWorker(store, storage, today_fn=lambda: TODAY)

    summary = worker.run_once()

    assert summary.retried == 1
    assert summary.deleted == 0
    # Dòng DB phải còn nguyên và message KHÔNG bị xóa khỏi hàng đợi
    assert "cv-retry" in store.cvs
    assert msg_id not in store.deleted_msgs
    assert msg_id not in store.archived_msgs
    # Khóa dòng CV phải được nhả để HR vẫn bật/tắt keep được trong lúc chờ retry
    assert store.locks == 1
    assert store.releases == 1


def test_storage_404_still_cleans_db_and_double_run_is_idempotent() -> None:
    cv1 = _rec("cv-404", keep=False, delete_after=date(2026, 12, 1))
    cv_other = _rec("cv-other-tenant", org_id=ORG_B, keep=False, delete_after=date(2026, 12, 25))
    store = FakeCleanupStore({"cv-404": cv1, "cv-other-tenant": cv_other})
    payload = {
        "cv_id": "cv-404",
        "org_id": ORG_A,
        "bucket": "cvs",
        "storage_path": cv1.storage_path,
        "delete_after": "2026-12-01",
    }
    store.push(payload)
    storage = FakeStorageDeleter(call_order=store.call_order, mode="not_found")
    worker = CvRetentionWorker(store, storage, today_fn=lambda: TODAY)

    first = worker.run_until_empty()
    assert first.deleted == 1
    assert "cv-404" not in store.cvs
    assert "cv-other-tenant" in store.cvs

    # Chạy lặp lại lần 2 với cùng message → không lỗi, idempotent, không đụng tenant khác
    store.push(payload)
    second = worker.run_until_empty()
    assert second.skipped == 1
    assert second.deleted == 0
    assert second.failed == 0
    assert "cv-other-tenant" in store.cvs


def test_cross_tenant_message_is_rejected_and_archived() -> None:
    cv_a = _rec("cv-a", org_id=ORG_A, keep=False, delete_after=date(2026, 12, 1))
    store = FakeCleanupStore({"cv-a": cv_a})
    msg_id = store.push(
        {
            "cv_id": "cv-a",
            "org_id": ORG_B,  # sai tenant
            "bucket": "cvs",
            "storage_path": cv_a.storage_path,
        }
    )
    storage = FakeStorageDeleter(call_order=store.call_order, existing={cv_a.storage_path})
    worker = CvRetentionWorker(store, storage, today_fn=lambda: TODAY)

    summary = worker.run_once()
    assert summary.failed == 1
    assert msg_id in store.archived_msgs
    assert "cv-a" in store.cvs
    assert storage.deleted_paths == []


def test_retry_exhausted_archives_without_deleting_db() -> None:
    cv1 = _rec("cv-max", keep=False, delete_after=date(2026, 12, 1))
    store = FakeCleanupStore({"cv-max": cv1})
    msg_id = store.push(
        {"cv_id": "cv-max", "org_id": ORG_A, "bucket": "cvs", "storage_path": cv1.storage_path},
        read_ct=6,
    )
    storage = FakeStorageDeleter(call_order=store.call_order, existing={cv1.storage_path})
    worker = CvRetentionWorker(
        store, storage, config=CleanupConfig(max_read_ct=5), today_fn=lambda: TODAY
    )

    summary = worker.run_once()
    assert summary.failed == 1
    assert msg_id in store.archived_msgs
    assert "cv-max" in store.cvs
    assert storage.deleted_paths == []


def test_supabase_storage_deleter_handles_200_404_and_503(
    caplog: pytest.LogCaptureFixture,
) -> None:
    responses = [
        httpx.Response(200, json={"message": "Successfully deleted"}),
        httpx.Response(
            400,
            json={"statusCode": "404", "error": "not_found", "message": "Object not found"},
        ),
        httpx.Response(503, text="service unavailable"),
    ]
    seen_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_urls.append(str(req.url))
        assert req.headers["Authorization"] == "Bearer secret-service-key"
        return responses.pop(0)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    deleter = SupabaseStorageDeleter(
        "https://proj.supabase.co", "secret-service-key", client=client
    )

    with caplog.at_level(logging.INFO):
        assert deleter.delete_object("cvs", f"o/{ORG_A}/3/a.pdf") == StorageDeleteStatus.DELETED
        assert deleter.delete_object("cvs", f"o/{ORG_A}/3/b.pdf") == StorageDeleteStatus.NOT_FOUND
        with pytest.raises(StorageDeleteTemporaryError):
            deleter.delete_object("cvs", f"o/{ORG_A}/3/c.pdf")

    assert seen_urls[0] == f"https://proj.supabase.co/storage/v1/object/cvs/o/{ORG_A}/3/a.pdf"
    assert "secret-service-key" not in caplog.text


SEEKER = "00000000-0000-0000-0000-00000000000a"


def test_seeker_cv_is_out_of_scope_even_if_enqueued() -> None:
    """Retention chỉ áp dụng cho CV ứng viên do HR tải (0015, 0040), không cho CV người tìm việc."""
    seeker_cv = RetentionCvRecord(
        cv_id="cv-seeker",
        org_id=None,
        owner_user_id=SEEKER,
        storage_path=f"u/{SEEKER}/cv-seeker.pdf",
        keep=False,
        delete_after=date(2026, 11, 1),
        expired=True,
    )
    store = FakeCleanupStore({"cv-seeker": seeker_cv})
    msg_id = store.push(
        {
            "cv_id": "cv-seeker",
            "org_id": None,
            "owner_user_id": SEEKER,
            "bucket": "cvs",
            "storage_path": seeker_cv.storage_path,
        }
    )
    storage = FakeStorageDeleter(call_order=store.call_order, existing={seeker_cv.storage_path})
    worker = CvRetentionWorker(store, storage, today_fn=lambda: TODAY)

    summary = worker.run_once()

    assert summary.skipped == 1
    assert summary.deleted == 0
    assert summary.failed == 0
    assert "cv-seeker" in store.cvs
    assert storage.deleted_paths == []
    assert msg_id in store.deleted_msgs
    assert summary.outcomes[0].reason == "seeker_cv_out_of_scope"


def test_db_clock_decides_expiry_not_worker_timezone() -> None:
    """03:17 giờ VN là 20:17 UTC ngày hôm trước: Postgres (UTC) mới là nơi quyết định hết hạn.

    Nếu worker so bằng ngày VN thì sẽ xóa file Storage nhưng complete_delete (current_date UTC)
    từ chối xóa dòng DB, để lại CV mất file. Worker phải theo cờ expired của DB.
    """
    # delete_after = hôm nay theo UTC: ngày VN đã sang hôm sau nhưng DB chưa coi là hết hạn
    not_yet = _rec("cv-utc-today", delete_after=TODAY, expired=False)
    store = FakeCleanupStore({"cv-utc-today": not_yet})
    store.push(
        {
            "cv_id": "cv-utc-today",
            "org_id": ORG_A,
            "bucket": "cvs",
            "storage_path": not_yet.storage_path,
        }
    )
    storage = FakeStorageDeleter(call_order=store.call_order, existing={not_yet.storage_path})
    tomorrow_vn = date(2026, 12, 11)
    worker = CvRetentionWorker(store, storage, today_fn=lambda: tomorrow_vn)

    summary = worker.run_once()

    assert summary.kept == 1
    assert summary.outcomes[0].reason == "not_expired"
    assert storage.deleted_paths == []
    assert "cv-utc-today" in store.cvs


def test_db_expired_flag_deletes_even_if_worker_date_lags() -> None:
    expired = _rec("cv-expired-db", delete_after=TODAY, expired=True)
    store = FakeCleanupStore({"cv-expired-db": expired})
    store.push(
        {
            "cv_id": "cv-expired-db",
            "org_id": ORG_A,
            "bucket": "cvs",
            "storage_path": expired.storage_path,
        }
    )
    storage = FakeStorageDeleter(call_order=store.call_order, existing={expired.storage_path})
    worker = CvRetentionWorker(store, storage, today_fn=lambda: date(2026, 12, 9))

    summary = worker.run_once()

    assert summary.deleted == 1
    assert storage.deleted_paths == [expired.storage_path]
    assert "cv-expired-db" not in store.cvs
    assert store.locks == 1
