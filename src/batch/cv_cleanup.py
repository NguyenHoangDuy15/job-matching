"""Worker dọn CV hết hạn an toàn từ hàng đợi pgmq `cv_delete` (S6-T08).

Thứ tự bắt buộc (tránh tình trạng mất dòng DB nhưng còn file mồ côi trên Storage):
  1. Đọc message `{cv_id, org_id, owner_user_id, bucket, storage_path}` từ queue `cv_delete`.
  2. Tải bản ghi `app.cvs` hiện tại; nếu không còn (đã xóa trước đó) → xóa message, idempotent.
     Dòng CV được khóa (FOR UPDATE) tới khi bước 5 commit để HR không bật keep chen giữa.
  3. Kiểm tra khớp tenant + `storage_path`; CV người tìm việc (owner_user_id) nằm ngoài phạm vi
     retention → bỏ qua. Nếu `keep = true` hoặc chưa quá hạn `delete_after` (so bằng
     `current_date` của Postgres, cùng đồng hồ với bước 5) → giữ nguyên Storage lẫn DB, xóa
     message, ghi nhận `kept`.
  4. Gọi Supabase Storage API xóa object vật lý trong bucket `cvs` trước.
     - Lỗi tạm thời (mạng, timeout, 429, 5xx) → giữ dòng DB và giữ message để retry.
     - Thành công (2xx) hoặc object không tồn tại (404 / not_found) → mới sang bước 5.
  5. Trong 1 transaction DB: gọi `app.complete_cv_retention_delete(cv_id, storage_path)`
     (kiểm lại `keep = false AND delete_after < current_date`, FK cascade dọn bảng con)
     cùng `pgmq.delete(queue_name, msg_id)`.
  6. Ghi audit/metric tổng hợp (`deleted`, `kept`, `retried`, `failed`, `skipped`);
     tuyệt đối không ghi nội dung CV, PII hay token vào log.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from batch.cv_worker import CV_BUCKET, QueueMessage

log = logging.getLogger("batch.cv_cleanup")

CLEANUP_QUEUE_NAME = "cv_delete"
DEFAULT_CLEANUP_VT_SECONDS = 120
DEFAULT_CLEANUP_BATCH_SIZE = 20
DEFAULT_CLEANUP_MAX_READ_CT = 5


class StorageDeleteStatus(StrEnum):
    DELETED = "deleted"
    NOT_FOUND = "not_found"


class StorageDeleteTemporaryError(RuntimeError):
    """Lỗi mạng, timeout, 429 hoặc 5xx từ Storage API: giữ DB và giữ message để retry."""


class StorageDeleteAuthError(RuntimeError):
    """Lỗi xác thực 401/403 cấu hình Storage API: giữ DB và giữ message để retry sau khi sửa."""


@dataclass(frozen=True)
class RetentionCvRecord:
    cv_id: str
    org_id: str | None
    owner_user_id: str | None
    storage_path: str
    keep: bool
    delete_after: date | None
    # `delete_after < current_date` tính trong Postgres. Postgres (Supabase, UTC) là nơi quyết định
    # xóa cuối cùng, nên worker phải dùng cùng đồng hồ; None thì worker tự so với today_fn.
    expired: bool | None = None


@dataclass(frozen=True)
class CleanupConfig:
    queue_name: str = CLEANUP_QUEUE_NAME
    bucket: str = CV_BUCKET
    vt_seconds: int = DEFAULT_CLEANUP_VT_SECONDS
    batch_size: int = DEFAULT_CLEANUP_BATCH_SIZE
    max_read_ct: int = DEFAULT_CLEANUP_MAX_READ_CT
    timezone: str = "Asia/Ho_Chi_Minh"


@dataclass
class CleanupOutcome:
    msg_id: int
    cv_id: str | None
    status: str  # "deleted" | "kept" | "retried" | "failed" | "skipped"
    reason: str | None = None
    elapsed_ms: float = 0.0


@dataclass
class CleanupSummary:
    processed: int = 0
    deleted: int = 0
    kept: int = 0
    retried: int = 0
    failed: int = 0
    skipped: int = 0
    outcomes: list[CleanupOutcome] = field(default_factory=list)

    def record(self, outcome: CleanupOutcome) -> None:
        self.processed += 1
        self.outcomes.append(outcome)
        if outcome.status == "deleted":
            self.deleted += 1
        elif outcome.status == "kept":
            self.kept += 1
        elif outcome.status == "retried":
            self.retried += 1
        elif outcome.status == "failed":
            self.failed += 1
        else:
            self.skipped += 1

    def as_metrics(self) -> dict[str, int]:
        return {
            "processed": self.processed,
            "deleted": self.deleted,
            "kept": self.kept,
            "retried": self.retried,
            "failed": self.failed,
            "skipped": self.skipped,
        }


class StorageDeleter(Protocol):
    def delete_object(self, bucket: str, storage_path: str) -> StorageDeleteStatus: ...


class CleanupStore(Protocol):
    def enqueue_expired(self, limit: int = 200) -> int: ...

    def read_messages(
        self, queue_name: str, vt_seconds: int, batch_size: int
    ) -> list[QueueMessage]: ...

    def load_cv(self, cv_id: str, *, lock: bool = False) -> RetentionCvRecord | None: ...

    def release_lock(self) -> None: ...

    def delete_message(self, queue_name: str, msg_id: int) -> None: ...

    def archive_message(self, queue_name: str, msg_id: int) -> None: ...

    def complete_delete(
        self,
        *,
        cv_id: str,
        storage_path: str,
        queue_name: str,
        msg_id: int,
    ) -> bool: ...

    def record_run_audit(self, queue_name: str, metrics: dict[str, int]) -> None: ...


class SupabaseStorageDeleter:
    """Xóa object vật lý trong Supabase Storage bằng service_role key (không xóa thẳng bảng SQL)."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        *,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base = supabase_url.rstrip("/")
        self._key = service_role_key
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def delete_object(self, bucket: str, storage_path: str) -> StorageDeleteStatus:
        clean_path = storage_path.lstrip("/")
        if not clean_path or ".." in clean_path.split("/"):
            raise ValueError("invalid storage_path")
        encoded = quote(clean_path, safe="/")
        url = f"{self._base}/storage/v1/object/{bucket}/{encoded}"
        try:
            res = self._client.delete(
                url,
                headers={
                    "Authorization": f"Bearer {self._key}",
                    "apikey": self._key,
                },
            )
        except httpx.HTTPError as exc:
            raise StorageDeleteTemporaryError("storage_network_error") from exc

        if 200 <= res.status_code < 300:
            return StorageDeleteStatus.DELETED
        if res.status_code == 404 or _is_storage_not_found(res):
            return StorageDeleteStatus.NOT_FOUND
        if res.status_code in (401, 403):
            raise StorageDeleteAuthError(f"storage_auth_{res.status_code}")
        raise StorageDeleteTemporaryError(f"storage_http_{res.status_code}")


def _is_storage_not_found(res: httpx.Response) -> bool:
    """Supabase Storage thường trả HTTP 400 với body {statusCode: '404', error: 'not_found'}."""
    if res.status_code != 400:
        return False
    try:
        payload = res.json()
    except ValueError:
        return False
    if not isinstance(payload, dict):
        return False
    status_code = str(payload.get("statusCode") or "")
    err = str(payload.get("error") or "").lower()
    msg = str(payload.get("message") or "").lower()
    return status_code == "404" or "not_found" in err or "not found" in msg


class PgCleanupStore:
    """Triển khai CleanupStore trên psycopg3 (Session pooler, service_role/postgres)."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def enqueue_expired(self, limit: int = 200) -> int:
        with self._conn.cursor() as cur:
            cur.execute("select app.enqueue_expired_cvs(%s)", (limit,))
            row = cur.fetchone()
        self._conn.commit()
        return int(row[0]) if row and row[0] is not None else 0

    def read_messages(
        self, queue_name: str, vt_seconds: int, batch_size: int
    ) -> list[QueueMessage]:
        with self._conn.cursor() as cur:
            cur.execute(
                "select msg_id, read_ct, message from pgmq.read(%s, %s, %s)",
                (queue_name, vt_seconds, batch_size),
            )
            rows = cur.fetchall()
        self._conn.commit()
        out: list[QueueMessage] = []
        for msg_id, read_ct, message in rows:
            payload = json.loads(message) if isinstance(message, str) else (message or {})
            out.append(QueueMessage(msg_id=int(msg_id), read_ct=int(read_ct), payload=payload))
        return out

    def load_cv(self, cv_id: str, *, lock: bool = False) -> RetentionCvRecord | None:
        # lock=True: giữ khóa dòng (FOR UPDATE) từ lúc kiểm keep tới khi complete_delete commit,
        # để HR không bật keep = true chen giữa lúc Storage đã xóa file mà dòng DB chưa xóa.
        # Khóa được nhả khi store commit (delete/archive/complete_delete) hoặc release_lock().
        sql = """
            select id::text, org_id::text, owner_user_id::text,
                   storage_path, keep, delete_after,
                   (delete_after is not null and delete_after < current_date) as expired
              from app.cvs
             where id = %s::uuid
        """
        if lock:
            sql += " for update"
        with self._conn.cursor() as cur:
            cur.execute(sql, (cv_id,))
            row = cur.fetchone()
        if row is None:
            if lock:
                self._conn.rollback()
            return None
        return RetentionCvRecord(
            cv_id=row[0],
            org_id=row[1],
            owner_user_id=row[2],
            storage_path=row[3],
            keep=bool(row[4]),
            delete_after=row[5],
            expired=bool(row[6]),
        )

    def release_lock(self) -> None:
        self._conn.rollback()

    def delete_message(self, queue_name: str, msg_id: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute("select pgmq.delete(%s, %s::bigint)", (queue_name, msg_id))
        self._conn.commit()

    def archive_message(self, queue_name: str, msg_id: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute("select pgmq.archive(%s, %s::bigint)", (queue_name, msg_id))
        self._conn.commit()

    def complete_delete(
        self,
        *,
        cv_id: str,
        storage_path: str,
        queue_name: str,
        msg_id: int,
    ) -> bool:
        try:
            with self._conn.cursor() as cur:
                cur.execute(
                    "select app.complete_cv_retention_delete(%s::uuid, %s)",
                    (cv_id, storage_path),
                )
                row = cur.fetchone()
                cur.execute("select pgmq.delete(%s, %s::bigint)", (queue_name, msg_id))
            self._conn.commit()
            return bool(row and row[0])
        except Exception:
            self._conn.rollback()
            raise

    def record_run_audit(self, queue_name: str, metrics: dict[str, int]) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                insert into app.audit_log (action, entity, entity_id, detail)
                values ('cv_retention_run', 'cv_retention', %s, %s::jsonb)
                """,
                (queue_name, json.dumps(metrics)),
            )
        self._conn.commit()


def _valid_storage_path(path: str) -> bool:
    if not path or path.startswith("/") or "\x00" in path:
        return False
    return ".." not in path.split("/")


class CvRetentionWorker:
    """Xử lý từng message xóa CV hết hạn: Storage trước → DB sau, tôn trọng `keep = true`."""

    def __init__(
        self,
        store: CleanupStore,
        storage: StorageDeleter,
        *,
        config: CleanupConfig | None = None,
        today_fn: Callable[[], date] | None = None,
    ) -> None:
        self._store = store
        self._storage = storage
        self._cfg = config or CleanupConfig()
        tz = ZoneInfo(self._cfg.timezone)
        self._today_fn = today_fn or (lambda: datetime.now(tz).date())

    def process_message(self, msg: QueueMessage) -> CleanupOutcome:
        t0 = time.perf_counter()
        payload = msg.payload if isinstance(msg.payload, dict) else {}
        cv_id = payload.get("cv_id")
        storage_path = payload.get("storage_path")
        bucket = str(payload.get("bucket") or self._cfg.bucket)

        if msg.read_ct > self._cfg.max_read_ct:
            self._store.archive_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(
                msg,
                str(cv_id) if cv_id else None,
                "failed",
                "retry_exhausted",
                t0,
            )

        if (
            not isinstance(cv_id, str)
            or not cv_id.strip()
            or not isinstance(storage_path, str)
            or not _valid_storage_path(storage_path)
            or bucket != self._cfg.bucket
        ):
            self._store.archive_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, None, "failed", "invalid_message", t0)

        # Khóa dòng CV tới khi xong (xem PgCleanupStore.load_cv); mọi nhánh bên dưới đều commit
        # (delete/archive/complete_delete) hoặc gọi release_lock().
        record = self._store.load_cv(cv_id, lock=True)
        if record is None:
            # Idempotent: CV đã bị xóa ở lần chạy trước hoặc do người dùng tự xóa
            self._store.delete_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, cv_id, "skipped", "already_deleted", t0)

        if not self._matches_tenant_and_path(record, payload, storage_path):
            self._store.archive_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, cv_id, "failed", "tenant_mismatch", t0)

        # Retention 30 ngày chỉ áp dụng cho CV ứng viên do HR tải; CV người tìm việc tự tải
        # không bao giờ bị worker xóa (0015, 0040).
        if record.owner_user_id is not None or not record.org_id:
            self._store.delete_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, cv_id, "skipped", "seeker_cv_out_of_scope", t0)

        if record.keep:
            self._store.delete_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, cv_id, "kept", "keep_enabled", t0)

        if not self._is_expired(record):
            self._store.delete_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, cv_id, "kept", "not_expired", t0)

        # Bước 1: Xóa file vật lý trong Storage TRƯỚC khi xóa dòng DB
        try:
            del_status = self._storage.delete_object(bucket, record.storage_path)
        except (StorageDeleteTemporaryError, StorageDeleteAuthError) as exc:
            # Không xóa DB, không xóa message → retry sau visibility timeout
            self._store.release_lock()
            return self._finish(msg, cv_id, "retried", str(exc), t0)
        except Exception:
            self._store.release_lock()
            return self._finish(msg, cv_id, "retried", "storage_unexpected_error", t0)

        # Bước 2: Storage đã xóa thành công hoặc 404 → mới xóa app.cvs (cascade) + xóa message
        try:
            removed = self._store.complete_delete(
                cv_id=record.cv_id,
                storage_path=record.storage_path,
                queue_name=self._cfg.queue_name,
                msg_id=msg.msg_id,
            )
        except Exception:
            return self._finish(msg, cv_id, "retried", "db_delete_error", t0)

        if not removed:
            # Trường hợp hiếm: CV vừa được bật keep=true hoặc đã xóa đồng thời
            latest = self._store.load_cv(cv_id)
            if latest is not None and latest.keep:
                return self._finish(msg, cv_id, "kept", "keep_enabled_concurrently", t0)
            return self._finish(msg, cv_id, "skipped", "already_deleted", t0)

        return self._finish(msg, cv_id, "deleted", del_status.value, t0)

    def run_once(self) -> CleanupSummary:
        summary = CleanupSummary()
        messages = self._store.read_messages(
            self._cfg.queue_name, self._cfg.vt_seconds, self._cfg.batch_size
        )
        for msg in messages:
            summary.record(self.process_message(msg))
        self._audit_summary(summary)
        return summary

    def run_until_empty(
        self,
        *,
        enqueue_first: bool = False,
        enqueue_limit: int = 200,
        max_messages: int | None = None,
    ) -> CleanupSummary:
        if enqueue_first:
            enqueued = self._store.enqueue_expired(enqueue_limit)
            log.info("cv_cleanup_enqueued queue=%s count=%s", self._cfg.queue_name, enqueued)

        total = CleanupSummary()
        while True:
            if max_messages is not None and total.processed >= max_messages:
                break
            limit = self._cfg.batch_size
            if max_messages is not None:
                limit = min(limit, max_messages - total.processed)
            messages = self._store.read_messages(self._cfg.queue_name, self._cfg.vt_seconds, limit)
            if not messages:
                break
            for msg in messages:
                total.record(self.process_message(msg))
        self._audit_summary(total)
        return total

    def _is_expired(self, record: RetentionCvRecord) -> bool:
        if record.expired is not None:
            return record.expired
        return record.delete_after is not None and record.delete_after < self._today_fn()

    def _matches_tenant_and_path(
        self,
        record: RetentionCvRecord,
        payload: dict[str, Any],
        storage_path: str,
    ) -> bool:
        if record.storage_path != storage_path:
            return False
        msg_org = payload.get("org_id")
        if msg_org is not None and str(msg_org) != (record.org_id or ""):
            return False
        msg_owner = payload.get("owner_user_id")
        if msg_owner is not None and str(msg_owner) != (record.owner_user_id or ""):
            return False
        # Đảm bảo đường dẫn nằm đúng tiền tố tenant của chính bản ghi
        if record.org_id:
            return record.storage_path.startswith((f"o/{record.org_id}/", f"org/{record.org_id}/"))
        if record.owner_user_id:
            return record.storage_path.startswith(f"u/{record.owner_user_id}/")
        return False

    def _audit_summary(self, summary: CleanupSummary) -> None:
        if summary.processed == 0:
            return
        metrics = summary.as_metrics()
        log.info(
            "cv_cleanup_summary queue=%s processed=%s deleted=%s kept=%s "
            "retried=%s failed=%s skipped=%s",
            self._cfg.queue_name,
            metrics["processed"],
            metrics["deleted"],
            metrics["kept"],
            metrics["retried"],
            metrics["failed"],
            metrics["skipped"],
        )
        try:
            self._store.record_run_audit(self._cfg.queue_name, metrics)
        except Exception:
            log.warning("cv_cleanup_audit_failed queue=%s", self._cfg.queue_name)

    def _finish(
        self,
        msg: QueueMessage,
        cv_id: str | None,
        status: str,
        reason: str | None,
        t0: float,
    ) -> CleanupOutcome:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        # Chỉ log ID, trạng thái, mã lý do và thời gian — tuyệt đối không log nội dung CV hay PII
        log.info(
            "cv_cleanup msg_id=%s cv_id=%s read_ct=%s status=%s reason=%s ms=%s",
            msg.msg_id,
            cv_id,
            msg.read_ct,
            status,
            reason or "-",
            elapsed_ms,
        )
        return CleanupOutcome(
            msg_id=msg.msg_id,
            cv_id=cv_id,
            status=status,
            reason=reason,
            elapsed_ms=elapsed_ms,
        )
