"""Entrypoint chạy worker dọn CV hết hạn từ hàng đợi pgmq `cv_delete` (S6-T08).

Chạy hằng ngày bằng GitHub Actions (.github/workflows/cv-cleanup-daily.yml) với --enqueue:
tự gọi app.enqueue_expired_cvs() rồi rút sạch hàng đợi. Xem docs/deploy/cv-cleanup.md.

  uv run python scripts/run_cv_cleanup_worker.py --enqueue            # xóa thật
  uv run python scripts/run_cv_cleanup_worker.py --dry-run            # chỉ đếm, không xóa gì

Biến môi trường:
  DATABASE_URL              chuỗi Session pooler của Supabase (bắt buộc)
  SUPABASE_URL              URL dự án Supabase (gọi Storage API xóa object trong bucket `cvs`)
  SUPABASE_SERVICE_ROLE_KEY khóa service_role (chỉ ở secret, không lộ log)
  (--dry-run chỉ cần DATABASE_URL)

Mã thoát: 0 khi mọi message xử lý xong; 1 khi còn message lỗi (failed) hoặc phải thử lại
(retried, ví dụ Storage 5xx / sai khóa) để workflow báo đỏ; 2 khi thiếu biến môi trường.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from batch.cv_cleanup import (  # noqa: E402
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
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ đếm CV sẽ bị xóa (theo app.list_expired_cvs_for_cleanup), không đụng Storage/DB",
    )
    return p.parse_args(argv)


def dry_run(db_url: str, limit: int) -> int:
    """In số CV hết hạn sẽ bị xóa ở lượt tới (chỉ ID và ngày, không PII), rồi rollback."""
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "select cv_id::text, delete_after from app.list_expired_cvs_for_cleanup(%s)",
                (limit,),
            )
            rows = cur.fetchall()
            cur.execute(
                "select count(*) from app.cvs "
                " where owner_user_id is null and keep and delete_after < current_date"
            )
            kept = cur.fetchone()[0]
        conn.rollback()  # nhả khóa FOR UPDATE SKIP LOCKED, không ghi gì
    for cv_id, delete_after in rows:
        log.info("cv_cleanup_dry_run would_delete cv_id=%s delete_after=%s", cv_id, delete_after)
    log.info("cv_cleanup_dry_run would_delete=%s kept_by_hr=%s", len(rows), kept)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db_url = os.environ.get("DATABASE_URL")
    sb_url = os.environ.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if args.dry_run:
        if not db_url:
            log.error("Thiếu DATABASE_URL.")
            return 2
        return dry_run(db_url, args.enqueue_limit)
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
    if summary.failed or summary.retried:
        log.error(
            "cv_cleanup_incomplete failed=%s retried=%s (xem log từng msg_id phía trên)",
            summary.failed,
            summary.retried,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
