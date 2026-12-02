"""Entrypoint chạy worker dọn CV hết hạn từ hàng đợi pgmq `cv_delete` (S6-T08).

Dùng cho Cloud Run Job chạy định kỳ hằng ngày (--once --enqueue) hoặc rút sạch hàng đợi
sau khi pg_cron gọi app.enqueue_expired_cvs().

Biến môi trường bắt buộc:
  DATABASE_URL              chuỗi Session pooler của Supabase (service/postgres)
  SUPABASE_URL              URL dự án Supabase (gọi Storage API xóa object trong bucket `cvs`)
  SUPABASE_SERVICE_ROLE_KEY khóa service_role (chỉ ở server/Secret Manager, không lộ log)
"""

from __future__ import annotations

import argparse
import logging
import os

import psycopg

from batch.cv_cleanup import (
    CLEANUP_QUEUE_NAME,
    DEFAULT_CLEANUP_BATCH_SIZE,
    DEFAULT_CLEANUP_VT_SECONDS,
    CleanupConfig,
    CvRetentionWorker,
    PgCleanupStore,
    SupabaseStorageDeleter,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("run_cv_cleanup_worker")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Worker dọn CV hết hạn (Storage trước, DB sau — S6-T08)."
    )
    p.add_argument(
        "--queue",
        default=CLEANUP_QUEUE_NAME,
        help="Tên hàng đợi pgmq (mặc định: cv_delete)",
    )
    p.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_CLEANUP_BATCH_SIZE,
        help="Số message lấy mỗi lượt đọc (mặc định: 20)",
    )
    p.add_argument(
        "--vt",
        type=int,
        default=DEFAULT_CLEANUP_VT_SECONDS,
        help="Visibility timeout tính bằng giây (mặc định: 120)",
    )
    p.add_argument(
        "--enqueue",
        action="store_true",
        help="Gọi app.enqueue_expired_cvs() trước khi rút hàng đợi",
    )
    p.add_argument(
        "--enqueue-limit",
        type=int,
        default=200,
        help="Số CV tối đa đưa vào hàng đợi khi bật --enqueue (mặc định: 200)",
    )
    p.add_argument(
        "--max-messages",
        type=int,
        default=None,
        help="Giới hạn tổng số message xử lý trong một lượt chạy",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db_url = os.environ.get("DATABASE_URL")
    sb_url = os.environ.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not db_url or not sb_url or not service_key:
        log.error("Thiếu DATABASE_URL, SUPABASE_URL hoặc SUPABASE_SERVICE_ROLE_KEY.")
        return 2

    cfg = CleanupConfig(
        queue_name=args.queue,
        vt_seconds=args.vt,
        batch_size=args.batch_size,
    )
    storage = SupabaseStorageDeleter(sb_url, service_key)

    try:
        with psycopg.connect(db_url) as conn:
            worker = CvRetentionWorker(PgCleanupStore(conn), storage, config=cfg)
            log.info(
                "cv_cleanup_start queue=%s batch_size=%s vt=%s enqueue=%s",
                cfg.queue_name,
                cfg.batch_size,
                cfg.vt_seconds,
                args.enqueue,
            )
            summary = worker.run_until_empty(
                enqueue_first=args.enqueue,
                enqueue_limit=args.enqueue_limit,
                max_messages=args.max_messages,
            )
            log.info(
                "cv_cleanup_done processed=%s deleted=%s kept=%s retried=%s failed=%s skipped=%s",
                summary.processed,
                summary.deleted,
                summary.kept,
                summary.retried,
                summary.failed,
                summary.skipped,
            )
    finally:
        storage.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
