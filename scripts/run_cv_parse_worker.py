"""Entrypoint chạy worker xử lý lô CV từ pgmq `cv_parse` (S6-T02, US-24).

Dùng cho Cloud Run Job (--once: rút sạch hàng đợi rồi thoát)
hoặc chạy liên tục cục bộ (--poll-seconds).
Biến môi trường bắt buộc:
  DATABASE_URL              chuỗi Session pooler của Supabase (không dùng cho trình duyệt)
  SUPABASE_URL              URL dự án Supabase (tải file từ bucket private `cvs`)
  SUPABASE_SERVICE_ROLE_KEY khóa service_role (chỉ ở server/Secret Manager, không lộ log)
  EMBEDDER                  workers_ai | fake (mặc định workers_ai cần CF_ACCOUNT_ID + CF_API_TOKEN)
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from api.worker import ParsePool
from batch.cv_worker import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_PARSE_TIMEOUT_S,
    DEFAULT_VT_SECONDS,
    QUEUE_NAME,
    CvBatchWorker,
    PgBatchStore,
    SupabaseStorageDownloader,
    WorkerConfig,
    effective_workers,
)
from embedding.embedder import from_env as embedder_from_env

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("run_cv_parse_worker")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Worker đọc hàng đợi pgmq cv_parse (S6-T02).")
    p.add_argument("--queue", default=QUEUE_NAME, help="Tên hàng đợi pgmq (mặc định: cv_parse)")
    p.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Số message lấy mỗi lần đọc (mặc định: {DEFAULT_BATCH_SIZE})",
    )
    p.add_argument(
        "--vt",
        type=int,
        default=DEFAULT_VT_SECONDS,
        help="Visibility timeout tính bằng giây (mặc định: 120)",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=os.cpu_count() or 1,
        help="Số tiến trình đọc CV song song (mặc định: số vCPU), tự giới hạn không vượt số vCPU",
    )
    p.add_argument(
        "--parse-timeout",
        type=float,
        default=DEFAULT_PARSE_TIMEOUT_S,
        help="Timeout CỨNG đọc 1 CV (giây): quá thì kill tiến trình đọc, CV thử lại sau",
    )
    p.add_argument(
        "--max-messages",
        type=int,
        default=None,
        help="Giới hạn tổng số message xử lý trong một lượt chạy",
    )
    p.add_argument(
        "--skip-if-empty",
        action="store_true",
        help="Hàng đợi rỗng thì thoát ngay, không nạp mô hình (lượt chạy theo lịch của workflow)",
    )
    p.add_argument(
        "--once",
        action="store_true",
        help="Xử lý hết hàng đợi hiện có rồi thoát (chế độ Cloud Run Job)",
    )
    p.add_argument(
        "--poll-seconds",
        type=float,
        default=3.0,
        help="Thời gian nghỉ giữa các lần poll khi không bật --once",
    )
    return p.parse_args(argv)


def queue_size(db_url: str, queue: str) -> int:
    """Số message trong hàng đợi pgmq (kể cả đang ẩn vì có worker khác giữ)."""
    if not queue.replace("_", "").isalnum():
        raise ValueError("tên hàng đợi không hợp lệ")
    with psycopg.connect(db_url) as conn:
        return int(conn.execute(f"select count(*) from pgmq.q_{queue}").fetchone()[0])


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db_url = os.environ.get("DATABASE_URL")
    sb_url = os.environ.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not db_url or not sb_url or not service_key:
        log.error("Thiếu DATABASE_URL, SUPABASE_URL hoặc SUPABASE_SERVICE_ROLE_KEY.")
        return 2

    workers = effective_workers(args.workers)
    cfg = WorkerConfig(
        queue_name=args.queue,
        vt_seconds=args.vt,
        batch_size=args.batch_size,
        workers=workers,
    )
    if args.skip_if_empty and queue_size(db_url, args.queue) == 0:
        log.info("cv_worker_skip queue=%s empty", args.queue)
        return 0

    embedder = embedder_from_env()
    if embedder is None:
        log.error("Thiếu cấu hình embedder (CF_ACCOUNT_ID, CF_API_TOKEN hoặc EMBEDDER=fake).")
        return 2
    storage = SupabaseStorageDownloader(sb_url, service_key)
    # Đọc CV trong tiến trình riêng đã nạp sẵn mô hình, timeout CỨNG (S6-D03): PDF làm treo PDFium
    # bị kill thay vì giữ Cloud Run Job tới hết task-timeout; N tiến trình = N CV đọc song song.
    pool = ParsePool(workers, args.parse_timeout)
    if not pool.warm():
        log.error("ParsePool không nạp được mô hình đọc CV.")
        pool.close()
        return 2

    try:
        with psycopg.connect(db_url) as conn:
            worker = CvBatchWorker(
                PgBatchStore(conn), storage, embedder, config=cfg, parse_fn=pool.run
            )
            log.info(
                "cv_worker_start queue=%s batch_size=%s vt=%s workers=%s once=%s",
                cfg.queue_name,
                cfg.batch_size,
                cfg.vt_seconds,
                cfg.workers,
                args.once,
            )
            if args.once:
                summary = worker.run_until_empty(max_messages=args.max_messages)
                log.info(
                    "cv_worker_done processed=%s parsed=%s failed=%s archived=%s retried=%s "
                    "stats=%s",
                    summary.processed,
                    summary.parsed,
                    summary.failed,
                    summary.archived,
                    summary.retried,
                    summary.stats,
                )
                return 0

            processed_total = 0
            while True:
                summary = worker.run_once()
                processed_total += summary.processed
                if args.max_messages is not None and processed_total >= args.max_messages:
                    break
                if summary.processed == 0:
                    time.sleep(args.poll_seconds)
    finally:
        pool.close()
        storage.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
