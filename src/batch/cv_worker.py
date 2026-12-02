"""Worker xử lý lô CV ứng viên từ hàng đợi pgmq `cv_parse` (S6-T02, US-24).

Luồng cho mỗi message `{batch_id, cv_id, file_sha256, pipeline_version}`:
  1. `read_ct > 3` → đánh dấu `failed / retry_exhausted`, cập nhật batch, archive message.
  2. Kiểm tra CV tồn tại, đúng tenant (`org_id`, `batch_id`, `storage_path`), không giả mạo.
  3. Chuyển `parse_status = 'parsing'` và commit ngay để Realtime phát tín hiệu.
  4. Tải file từ Supabase Storage (service_role), kiểm SHA-256 khớp với DB và message.
  5. Chạy `cvparser.pipeline.parse_cv` (trích chữ → che PII → tách mục → kỹ năng) trong
     `ParsePool` (tiến trình riêng, timeout cứng), song song theo số vCPU; cắt đoạn bằng hàm CHUNG
     với API (`embedding.chunker.cv_record_chunks`) và vector hóa GỘP cả lô (S6-D03).
  6. Một transaction cuối ghi `text_redacted`, `parsed_sections`, `app.cv_skills` (upsert),
     thay toàn bộ `app.cv_chunks`, cập nhật trạng thái `app.cv_batches` và xóa message.

Phân loại lỗi:
  - Vĩnh viễn (`PERMANENT_ERRORS`): ghi `failed`, xóa message khỏi queue.
  - Tạm thời (mạng Storage, `EmbedderError`, timeout, lỗi DB thoáng qua): đưa lại `queued`,
    KHÔNG xóa message để pgmq phát lại sau visibility timeout.
  - Không bao giờ ghi nội dung CV, PII, signed URL hay token vào log.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

from cvparser.pipeline import parse_cv as default_parse_cv
from embedding.chunker import Chunk, cv_record_chunks
from embedding.embedder import Embedder, EmbedderError

log = logging.getLogger("batch.cv_worker")

QUEUE_NAME = "cv_parse"
CV_BUCKET = "cvs"
MAX_READ_CT = 3
DEFAULT_VT_SECONDS = 120
DEFAULT_BATCH_SIZE = 10  # S6-D03: 10 CV / lượt đọc → ~60 đoạn, 2 request vector hóa
DEFAULT_PARSE_TIMEOUT_S = 60.0  # timeout CỨNG đọc 1 CV trong ParsePool (kill tiến trình)
PIPELINE_VERSION = "cv-parser-v1"

PERMANENT_ERRORS: frozenset[str] = frozenset(
    {
        "unsupported_type",
        "corrupt_file",
        "ocr_required",
        "unreadable_text",
        "encrypted",
        "empty_file",
        "file_too_large",
        "hash_mismatch",
        "file_not_found",
        "tenant_mismatch",
        "invalid_message",
    }
)

_SUGGESTION_KEYS = ("skill_id", "name", "reason", "evidence", "highlight", "section")


class StorageTemporaryError(RuntimeError):
    """Lỗi mạng hoặc 5xx khi tải file từ Storage: để message retry sau visibility timeout."""


class StorageNotFoundError(RuntimeError):
    """File không tồn tại trên Storage (404): lỗi vĩnh viễn."""


@dataclass(frozen=True)
class QueueMessage:
    msg_id: int
    read_ct: int
    payload: dict[str, Any]


@dataclass(frozen=True)
class CvRecord:
    cv_id: str
    org_id: str | None
    job_id: int | None
    batch_id: str | None
    storage_path: str
    file_sha256: str
    parse_status: str


@dataclass(frozen=True)
class WorkerConfig:
    queue_name: str = QUEUE_NAME
    vt_seconds: int = DEFAULT_VT_SECONDS
    batch_size: int = DEFAULT_BATCH_SIZE
    max_read_ct: int = MAX_READ_CT
    timezone: str = "Asia/Ho_Chi_Minh"
    workers: int = 1
    pipeline: bool = True  # S6-D06: vector hóa lô trước chồng lên đọc lô sau


@dataclass
class ProcessOutcome:
    msg_id: int
    cv_id: str | None
    status: str  # "parsed" | "failed" | "archived" | "retry" | "skipped"
    error_code: str | None = None
    skills_count: int = 0
    chunks_count: int = 0
    elapsed_ms: float = 0.0


@dataclass
class RunSummary:
    processed: int = 0
    parsed: int = 0
    failed: int = 0
    archived: int = 0
    retried: int = 0
    skipped: int = 0
    outcomes: list[ProcessOutcome] = field(default_factory=list)
    # Thời gian từng bước cộng dồn (admit/parse/embed/commit/wall, ms), số lượt gọi model, số đoạn
    stats: dict[str, float] = field(default_factory=dict)

    def record(self, outcome: ProcessOutcome) -> None:
        self.processed += 1
        self.outcomes.append(outcome)
        if outcome.status == "parsed":
            self.parsed += 1
        elif outcome.status == "failed":
            self.failed += 1
        elif outcome.status == "archived":
            self.archived += 1
        elif outcome.status == "retry":
            self.retried += 1
        else:
            self.skipped += 1


@dataclass
class _Job:
    """Một CV đang đi qua các bước của `process_batch`."""

    msg: QueueMessage
    record: CvRecord
    batch_id: str | None
    msg_sha: str = ""
    index: int = 0
    parsed: dict[str, Any] | None = None
    chunks: list[Chunk] = field(default_factory=list)
    vectors: list[list[float]] = field(default_factory=list)


@dataclass
class _Lot:
    """Một lô message đi qua 4 bước; giữ thứ tự kết quả theo message."""

    out: list[ProcessOutcome | None]
    ready: list[_Job]
    t0: float
    embed_error: bool = False


def _add(stats: dict[str, float], key: str, t0: float) -> None:
    stats[key] = round(stats.get(key, 0.0) + (time.perf_counter() - t0) * 1000, 1)


class StorageDownloader(Protocol):
    def download(self, storage_path: str) -> bytes: ...


class BatchStore(Protocol):
    def read_messages(
        self, queue_name: str, vt_seconds: int, batch_size: int
    ) -> list[QueueMessage]: ...

    def load_cv(self, cv_id: str) -> CvRecord | None: ...

    def mark_parsing(self, cv_id: str) -> None: ...

    def mark_queued(self, cv_id: str) -> None: ...

    def delete_message(self, queue_name: str, msg_id: int) -> None: ...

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
    ) -> int: ...

    def commit_failed(
        self,
        *,
        cv_id: str,
        batch_id: str | None,
        queue_name: str,
        msg_id: int,
        error_code: str,
        archive: bool,
    ) -> None: ...


def effective_workers(requested: int, cpu_count: int | None = None) -> int:
    """Số worker không vượt số vCPU và tối thiểu 1."""
    cpus = cpu_count if cpu_count is not None else (os.cpu_count() or 1)
    return max(1, min(requested, max(1, cpus)))


def _vector_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


class SupabaseStorageDownloader:
    """Tải file CV từ bucket private `cvs` bằng service_role key (chỉ chạy ở worker server)."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        *,
        bucket: str = CV_BUCKET,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._bucket = bucket
        self._http = httpx.Client(
            base_url=supabase_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {service_role_key}",
                "apikey": service_role_key,
            },
            timeout=timeout,
            transport=transport,
        )

    def download(self, storage_path: str) -> bytes:
        path = storage_path.lstrip("/")
        try:
            resp = self._http.get(f"/storage/v1/object/{self._bucket}/{path}")
        except httpx.HTTPError as e:
            raise StorageTemporaryError(type(e).__name__) from e

        if resp.status_code in (400, 404):
            raise StorageNotFoundError("file_not_found")
        if resp.status_code >= 500 or resp.status_code in (408, 429):
            raise StorageTemporaryError(f"http_{resp.status_code}")
        if resp.status_code >= 400:
            raise StorageTemporaryError(f"http_{resp.status_code}")
        return resp.content

    def close(self) -> None:
        self._http.close()


class PgBatchStore:
    """Lưu trạng thái CV, kỹ năng, chunks và thao tác pgmq trực tiếp qua psycopg (DATABASE_URL)."""

    def __init__(self, conn) -> None:
        self._conn = conn

    def read_messages(
        self, queue_name: str, vt_seconds: int, batch_size: int
    ) -> list[QueueMessage]:
        rows = self._conn.execute(
            "select msg_id, read_ct, message from pgmq.read(%s, %s, %s)",
            (queue_name, vt_seconds, batch_size),
        ).fetchall()
        self._conn.commit()
        out: list[QueueMessage] = []
        for msg_id, read_ct, message in rows:
            payload = json.loads(message) if isinstance(message, str) else (message or {})
            out.append(QueueMessage(msg_id=int(msg_id), read_ct=int(read_ct), payload=payload))
        return out

    def load_cv(self, cv_id: str) -> CvRecord | None:
        row = self._conn.execute(
            "select id::text, org_id::text, job_id, batch_id::text, storage_path, "
            "       encode(file_sha256, 'hex'), parse_status "
            "  from app.cvs where id = %s::uuid",
            (cv_id,),
        ).fetchone()
        if row is None:
            return None
        return CvRecord(
            cv_id=row[0],
            org_id=row[1],
            job_id=int(row[2]) if row[2] is not None else None,
            batch_id=row[3],
            storage_path=row[4],
            file_sha256=(row[5] or "").lower(),
            parse_status=row[6],
        )

    def mark_parsing(self, cv_id: str) -> None:
        self._conn.execute(
            "update app.cvs set parse_status = 'parsing', parse_error = null, "
            "       parse_started_at = now() "
            " where id = %s::uuid",
            (cv_id,),
        )
        self._conn.commit()

    def mark_queued(self, cv_id: str) -> None:
        self._conn.execute(
            "update app.cvs set parse_status = 'queued' "
            " where id = %s::uuid and parse_status = 'parsing'",
            (cv_id,),
        )
        self._conn.commit()

    def delete_message(self, queue_name: str, msg_id: int) -> None:
        self._conn.execute("select pgmq.delete(%s, %s)", (queue_name, msg_id))
        self._conn.commit()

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
        profile = parsed["profile"]
        suggested = [
            {k: s.get(k) for k in _SUGGESTION_KEYS} for s in profile.get("suggested_skills") or []
        ]
        skills = [
            {k: s[k] for k in ("skill_id", "evidence_level", "evidence", "years")}
            for s in profile.get("skills") or []
        ]
        with self._conn.transaction():
            self._conn.execute(
                "update app.cvs "
                "   set text_redacted    = %s, "
                "       parsed_sections  = %s::jsonb, "
                "       years_exp        = round(%s::numeric, 1), "
                "       target_title     = left(%s, 200), "
                "       parse_status     = 'parsed', "
                "       parse_error      = null, "
                "       parser_version   = %s, "
                "       suggested_skills = %s::jsonb "
                " where id = %s::uuid",
                (
                    parsed["text_redacted"],
                    json.dumps(parsed["sections"], ensure_ascii=False),
                    profile.get("years_exp"),
                    profile.get("target_title"),
                    parsed.get("parser_version"),
                    json.dumps(suggested, ensure_ascii=False),
                    cv_id,
                ),
            )
            # Xóa kỹ năng máy tạo chưa xác nhận rồi upsert để chạy lại không nhân đôi
            self._conn.execute(
                "delete from app.cv_skills "
                " where cv_id = %s::uuid and not confirmed and evidence_level <> 'user_added'",
                (cv_id,),
            )
            skills_saved = 0
            if skills:
                res = self._conn.execute(
                    "insert into app.cv_skills (cv_id, skill_id, evidence_level, evidence, years) "
                    "select %s::uuid, r.id, (x ->> 'evidence_level')::app.evidence_level, "
                    "       left(x ->> 'evidence', 400), nullif(x ->> 'years', '')::numeric "
                    "  from jsonb_array_elements(%s::jsonb) x "
                    "  join ref.skills r on r.slug = x ->> 'skill_id' and r.is_active "
                    " where x ->> 'evidence_level' in ('strong', 'listed') "
                    "on conflict (cv_id, skill_id) do update "
                    "   set evidence_level = excluded.evidence_level, "
                    "       evidence       = excluded.evidence, "
                    "       years          = excluded.years "
                    " where not app.cv_skills.confirmed "
                    "   and app.cv_skills.evidence_level <> 'user_added'",
                    (cv_id, json.dumps(skills, ensure_ascii=False)),
                )
                skills_saved = res.rowcount or 0

            # Thay toàn bộ chunks của cv_id để idempotent khi xử lý lại
            self._conn.execute("delete from app.cv_chunks where cv_id = %s::uuid", (cv_id,))
            if chunks:
                with self._conn.cursor() as cur:
                    cur.executemany(
                        "insert into app.cv_chunks "
                        "  (cv_id, section, chunk_no, content, embedding, model) "
                        "values (%s::uuid, %s, %s, %s, %s::extensions.halfvec, %s)",
                        [
                            (
                                cv_id,
                                c.section,
                                c.chunk_no,
                                c.content,
                                _vector_literal(v),
                                embed_model,
                            )
                            for c, v in zip(chunks, vectors, strict=True)
                        ],
                    )

            if batch_id:
                self._conn.execute("select app.refresh_cv_batch_status(%s::uuid)", (batch_id,))

            self._conn.execute("select pgmq.delete(%s, %s)", (queue_name, msg_id))
        return skills_saved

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
        with self._conn.transaction():
            self._conn.execute(
                "update app.cvs set parse_status = 'failed', parse_error = left(%s, 100) "
                " where id = %s::uuid",
                (error_code, cv_id),
            )
            if batch_id:
                self._conn.execute("select app.refresh_cv_batch_status(%s::uuid)", (batch_id,))
            if archive:
                self._conn.execute("select pgmq.archive(%s, %s)", (queue_name, msg_id))
            else:
                self._conn.execute("select pgmq.delete(%s, %s)", (queue_name, msg_id))


ParseFn = Callable[..., dict[str, Any]]


class CvBatchWorker:
    """Bộ xử lý message từ queue `cv_parse` với đầy đủ kiểm tra tenant, idempotency và retry."""

    def __init__(
        self,
        store: BatchStore,
        storage: StorageDownloader,
        embedder: Embedder,
        *,
        config: WorkerConfig | None = None,
        parse_fn: ParseFn = default_parse_cv,
        today_fn: Callable[[], date] | None = None,
    ) -> None:
        self._store = store
        self._storage = storage
        self._embedder = embedder
        self._cfg = config or WorkerConfig()
        self._parse_fn = parse_fn
        self._today_fn = today_fn or (lambda: datetime.now(ZoneInfo(self._cfg.timezone)).date())

    def process_message(self, msg: QueueMessage) -> ProcessOutcome:
        """Xử lý một message (giữ cho test và gọi lẻ): là `process_batch` với lô 1 message."""
        return self.process_batch([msg])[0]

    def process_batch(
        self, messages: list[QueueMessage], stats: dict[str, float] | None = None
    ) -> list[ProcessOutcome]:
        """Xử lý một lô message (S6-D03), trả kết quả theo đúng thứ tự message.

        1. Kiểm message, tenant, SHA, chuyển `parsing` (tuần tự: dùng chung kết nối DB).
        2. Tải file + đọc CV SONG SONG `config.workers` luồng; mỗi luồng gọi `parse_fn`, trong
           worker thật là `ParsePool.run` (tiến trình riêng, có timeout CỨNG: PDF làm treo
           PDFium bị kill, không giữ Cloud Run Job tới hết giờ). Bước này không chạm DB.
        3. Cắt đoạn bằng hàm chung với API (`cv_record_chunks`) và vector hóa GỘP cả lô trong
           một lượt gọi model (embedder tự chia ≤ 50 đoạn mỗi request) thay vì 1 request / CV.
           Không chạm DB: `run_until_empty` cho bước này chạy nền, chồng lên bước 2 của lô sau.
        4. Ghi từng CV trong giao dịch riêng (lỗi một CV không kéo cả lô), xóa message.
        """
        stats = stats if stats is not None else {}
        lot = self._prepare(messages, stats)
        self._embed_lot(lot, stats)
        return self._commit_lot(lot, stats)

    def _prepare(self, messages: list[QueueMessage], stats: dict[str, float]) -> _Lot:
        """Bước 1–2 (luồng chính, có DB): kiểm message, tải + đọc CV song song."""
        t0 = time.perf_counter()
        lot = _Lot(out=[None] * len(messages), ready=[], t0=t0)
        jobs: list[_Job] = []
        for i, msg in enumerate(messages):
            res = self._admit(msg, t0)
            if isinstance(res, ProcessOutcome):
                lot.out[i] = res
            else:
                res.index = i
                jobs.append(res)
        _add(stats, "admit_ms", t0)

        # 2. Tải + đọc song song (không dùng DB trong luồng)
        t = time.perf_counter()
        if jobs:
            n = max(1, min(self._cfg.workers, len(jobs)))
            if n == 1:
                results = [self._fetch_and_parse(j) for j in jobs]
            else:
                with ThreadPoolExecutor(max_workers=n, thread_name_prefix="cv-parse") as ex:
                    results = list(ex.map(self._fetch_and_parse, jobs))
        else:
            results = []
        _add(stats, "parse_ms", t)
        for job, (kind, value) in zip(jobs, results, strict=True):
            if kind == "ok":
                job.parsed = value
                lot.ready.append(job)
            elif kind == "failed":
                lot.out[job.index] = self._fail(job, value, t0)
            else:
                self._store.mark_queued(job.record.cv_id)
                lot.out[job.index] = self._finish(job.msg, job.record.cv_id, "retry", value, t0)
        return lot

    def _embed_lot(self, lot: _Lot, stats: dict[str, float]) -> None:
        """Bước 3 (KHÔNG chạm DB, chạy nền được): cắt đoạn + một lượt vector hóa cho cả lô."""
        t = time.perf_counter()
        texts: list[str] = []
        for job in lot.ready:
            profile = job.parsed["profile"]
            job.chunks = cv_record_chunks(
                job.parsed.get("sections"), profile.get("target_title"), profile.get("skills")
            )
            texts += [c.content for c in job.chunks]
        vectors: list[list[float]] = []
        if texts:
            try:
                vectors = self._embedder.embed(texts)
                stats["embed_calls"] = stats.get("embed_calls", 0) + 1
            except EmbedderError:
                lot.embed_error = True
            if not lot.embed_error and len(vectors) != len(texts):
                lot.embed_error = True  # model trả thiếu vector: không ghi lệch đoạn ↔ vector
        _add(stats, "embed_ms", t)
        stats["chunks"] = stats.get("chunks", 0) + len(texts)
        pos = 0
        if not lot.embed_error:
            for job in lot.ready:
                job.vectors = vectors[pos : pos + len(job.chunks)]
                pos += len(job.chunks)

    def _commit_lot(self, lot: _Lot, stats: dict[str, float]) -> list[ProcessOutcome]:
        """Bước 4 (luồng chính, có DB): ghi từng CV + xóa message; model lỗi → cả lô thử lại."""
        t0 = lot.t0
        if lot.embed_error:
            for job in lot.ready:
                self._store.mark_queued(job.record.cv_id)
                lot.out[job.index] = self._finish(
                    job.msg, job.record.cv_id, "retry", "embedder_unavailable", t0
                )
            lot.ready = []
        t = time.perf_counter()
        for job in lot.ready:
            try:
                skills_saved = self._store.commit_parsed(
                    cv_id=job.record.cv_id,
                    batch_id=job.batch_id,
                    queue_name=self._cfg.queue_name,
                    msg_id=job.msg.msg_id,
                    parsed=job.parsed,
                    chunks=job.chunks,
                    vectors=job.vectors,
                    embed_model=self._embedder.model,
                )
            except Exception:
                self._store.mark_queued(job.record.cv_id)
                lot.out[job.index] = self._finish(
                    job.msg, job.record.cv_id, "retry", "db_commit_error", t0
                )
                continue
            lot.out[job.index] = self._finish(
                job.msg,
                job.record.cv_id,
                "parsed",
                None,
                t0,
                skills_count=skills_saved,
                chunks_count=len(job.chunks),
            )
        _add(stats, "commit_ms", t)
        return [o for o in lot.out if o is not None]

    def _admit(self, msg: QueueMessage, t0: float) -> ProcessOutcome | _Job:
        """Bước 1: kiểm message trước khi tải file. Trả ProcessOutcome nếu đã xử lý xong."""
        payload = msg.payload if isinstance(msg.payload, dict) else {}
        cv_id = payload.get("cv_id")
        msg_batch_id = payload.get("batch_id")
        msg_sha = (payload.get("file_sha256") or "").lower()

        if not isinstance(cv_id, str) or not cv_id.strip():
            self._store.delete_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, None, "skipped", "invalid_message", t0)

        record = self._store.load_cv(cv_id)
        if record is None:
            # CV đã bị xóa trước khi worker nhận: dọn message an toàn
            self._store.delete_message(self._cfg.queue_name, msg.msg_id)
            return self._finish(msg, cv_id, "skipped", "cv_deleted", t0)

        batch_id = record.batch_id or (msg_batch_id if isinstance(msg_batch_id, str) else None)
        job = _Job(msg=msg, record=record, batch_id=batch_id, msg_sha=msg_sha)

        # Kiểm giới hạn retry để tránh poison message vô hạn
        if msg.read_ct > self._cfg.max_read_ct:
            return self._fail(job, "retry_exhausted", t0, archive=True)
        # Kiểm tra tính hợp lệ tenant & đường dẫn
        if not self._valid_tenant(record, msg_batch_id):
            return self._fail(job, "tenant_mismatch", t0)
        if msg_sha and record.file_sha256 and msg_sha != record.file_sha256:
            return self._fail(job, "hash_mismatch", t0)

        # Đánh dấu parsing ngay để Realtime cập nhật queued → parsing
        self._store.mark_parsing(record.cv_id)
        return job

    def _fetch_and_parse(self, job: _Job) -> tuple[str, Any]:
        """Bước 2 (chạy trong luồng): ("ok", parsed) | ("failed", mã) | ("retry", mã)."""
        try:
            data = self._storage.download(job.record.storage_path)
        except StorageNotFoundError:
            return "failed", "file_not_found"
        except StorageTemporaryError:
            return "retry", "storage_unavailable"
        except Exception:
            return "retry", "storage_unavailable"

        # Kiểm SHA-256 thực tế của file tải về
        actual_sha = hashlib.sha256(data).hexdigest()
        expected_sha = job.record.file_sha256 or job.msg_sha
        if expected_sha and actual_sha != expected_sha:
            return "failed", "hash_mismatch"

        # Trích chữ, che PII, tách section, gán kỹ năng
        filename = job.record.storage_path.rsplit("/", 1)[-1]
        try:
            parsed = self._parse_fn(data, filename=filename, known_names=(),
                                    as_of=self._today_fn())  # fmt: skip
        except TimeoutError:
            return "retry", "parse_timeout"
        except Exception:
            return "retry", "parse_runtime_error"

        if parsed.get("status") == "failed":
            err = parsed.get("error") or {}
            code = str(err.get("code") or "corrupt_file")
            return ("failed" if code in PERMANENT_ERRORS else "retry"), code
        return "ok", parsed

    def _fail(self, job: _Job, code: str, t0: float, *, archive: bool = False) -> ProcessOutcome:
        self._store.commit_failed(
            cv_id=job.record.cv_id,
            batch_id=job.batch_id,
            queue_name=self._cfg.queue_name,
            msg_id=job.msg.msg_id,
            error_code=code,
            archive=archive,
        )
        return self._finish(job.msg, job.record.cv_id, "archived" if archive else "failed",
                            code, t0)  # fmt: skip

    def run_once(self) -> RunSummary:
        """Đọc một lô message và xử lý (song song phần đọc CV); lỗi một file không dừng lô."""
        summary = RunSummary()
        messages = self._store.read_messages(
            self._cfg.queue_name, self._cfg.vt_seconds, self._cfg.batch_size
        )
        if messages:
            for outcome in self.process_batch(messages, summary.stats):
                summary.record(outcome)
        return summary

    def run_until_empty(self, *, max_messages: int | None = None) -> RunSummary:
        """Xử lý cho tới khi hàng đợi hết message (phù hợp chế độ chạy của Cloud Run Job).

        `config.pipeline` (S6-D06): vector hóa lô k chạy NỀN trong lúc đọc lô k+1 (vector hóa là
        chờ mạng Workers AI, đọc CV là CPU), rồi mới ghi lô k. Ghi DB và đọc hàng đợi vẫn ở luồng
        chính, theo đúng thứ tự lô."""
        total = RunSummary()
        t0 = time.perf_counter()
        taken = 0
        pending: tuple[_Lot, Any] | None = None
        ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cv-embed")
        try:
            while max_messages is None or taken < max_messages:
                batch_limit = self._cfg.batch_size
                if max_messages is not None:
                    batch_limit = min(batch_limit, max_messages - taken)
                messages = self._store.read_messages(
                    self._cfg.queue_name, self._cfg.vt_seconds, batch_limit
                )
                if not messages:
                    break
                taken += len(messages)
                lot = self._prepare(messages, total.stats)
                if not self._cfg.pipeline:
                    self._embed_lot(lot, total.stats)
                    for outcome in self._commit_lot(lot, total.stats):
                        total.record(outcome)
                    continue
                if pending is not None:  # lô trước: chờ vector hóa xong rồi ghi
                    pending[1].result()
                    for outcome in self._commit_lot(pending[0], total.stats):
                        total.record(outcome)
                pending = (lot, ex.submit(self._embed_lot, lot, total.stats))
            if pending is not None:
                pending[1].result()
                for outcome in self._commit_lot(pending[0], total.stats):
                    total.record(outcome)
        finally:
            ex.shutdown(wait=True)
        _add(total.stats, "wall_ms", t0)
        return total

    def _valid_tenant(self, record: CvRecord, msg_batch_id: Any) -> bool:
        if not record.org_id or record.job_id is None:
            return False
        if msg_batch_id and record.batch_id and str(msg_batch_id) != record.batch_id:
            return False
        expected_prefix = f"o/{record.org_id}/{record.job_id}/"
        return record.storage_path.startswith(expected_prefix)

    def _finish(
        self,
        msg: QueueMessage,
        cv_id: str | None,
        status: str,
        error_code: str | None,
        t0: float,
        *,
        skills_count: int = 0,
        chunks_count: int = 0,
    ) -> ProcessOutcome:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        # Chỉ ghi ID, trạng thái, mã lỗi và thời gian; tuyệt đối không ghi nội dung CV / PII / token
        log.info(
            "cv_worker msg_id=%s cv_id=%s read_ct=%s status=%s error=%s skills=%s chunks=%s ms=%s",
            msg.msg_id,
            cv_id,
            msg.read_ct,
            status,
            error_code or "-",
            skills_count,
            chunks_count,
            elapsed_ms,
        )
        return ProcessOutcome(
            msg_id=msg.msg_id,
            cv_id=cv_id,
            status=status,
            error_code=error_code,
            skills_count=skills_count,
            chunks_count=chunks_count,
            elapsed_ms=elapsed_ms,
        )
