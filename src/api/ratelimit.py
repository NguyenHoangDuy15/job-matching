"""Rate limit dùng chung nhiều instance cho API (S7-T04, US-33).

Lớp 1 (mỗi instance, không tốn mạng): bộ đếm trong RAM `_RateLimiter` như trước.
Lớp 2 (chia sẻ): RPC `api.rate_limit_hit` (migration 0047) đếm theo cửa sổ cố định trong
Postgres, khóa theo user ID lấy từ JWT (DB bỏ qua mọi subject do client gửi) nên hai instance
cùng thấy một bộ đếm.

- Bật bằng SHARED_RATE_LIMIT_ENABLED=true (mặc định tắt để dev/test không gọi thêm DB).
- Lỗi mạng/DB/migration chưa chạy: mở (fail open) về kết quả lớp 1, chỉ log mã lỗi, không log token.
- Trả 429 kèm `Retry-After`; thân phản hồi giữ nguyên `{"error": "rate_limited"}`,
  không lộ khóa hay luật nội bộ.
"""

from __future__ import annotations

import logging
import math
from typing import Any

from fastapi import HTTPException, Request

from api.auth import User
from api.settings import Settings
from api.supabase import SupabaseError

log = logging.getLogger("api.ratelimit")

WINDOW_SECONDS = 60

# Bucket cho phép gọi DB (khớp danh sách trong migration 0047)
BUCKET_CV_PARSE = "cv_parse"
BUCKET_CV_BATCH = "cv_batch"
BUCKET_MATCH = "match"
BUCKET_JD_PARSE = "jd_parse"
BUCKET_HR_RANK = "hr_rank"
BUCKET_EXPLAIN = "explain"


def _retry_after(raw: Any, default: int = WINDOW_SECONDS) -> int:
    try:
        value = math.ceil(float(raw))
    except (TypeError, ValueError):
        return default
    return max(1, min(value, 3600))


def shared_retry_after(
    request: Request, settings: Settings, user: User, bucket: str, limit: int
) -> int | None:
    """Số giây phải chờ nếu bộ đếm dùng chung đã vượt ngưỡng; None nếu được phép (hoặc tắt/lỗi)."""
    if not settings.shared_rate_limit_enabled:
        return None
    from api.match import _client  # nhập muộn tránh vòng nhập giữa các module router

    try:
        with _client(request, settings, user) as sb:
            out = sb.rpc(
                "rate_limit_hit",
                {
                    "p_bucket": bucket,
                    "p_subject": user.id,
                    "p_limit": int(limit),
                    "p_window_s": WINDOW_SECONDS,
                },
            )
    except SupabaseError as exc:
        log.warning(
            "shared_rate_limit_unavailable bucket=%s status=%s code=%s",
            bucket,
            exc.status,
            exc.code,
        )
        return None
    except Exception as exc:  # mạng/timeout: không chặn người dùng vì lỗi hạ tầng phụ
        log.warning("shared_rate_limit_error bucket=%s type=%s", bucket, type(exc).__name__)
        return None

    if isinstance(out, list):
        out = out[0] if out else None
    if isinstance(out, dict) and out.get("allowed") is False:
        return _retry_after(out.get("retry_after_s"))
    return None


def check_limit(
    request: Request,
    settings: Settings,
    user: User,
    limiter: Any,
    bucket: str,
    limit: int,
) -> int | None:
    """Trả số giây `Retry-After` khi bị chặn, None khi được phép (gọi được từ sync/threadpool)."""
    if not limiter.check(user.id, limit):
        return WINDOW_SECONDS
    return shared_retry_after(request, settings, user, bucket, limit)


def too_many_requests(retry_after: int) -> HTTPException:
    return HTTPException(
        429,
        {"error": "rate_limited"},
        headers={"Retry-After": str(max(1, int(retry_after)))},
    )


def enforce(
    request: Request,
    settings: Settings,
    user: User,
    limiter: Any,
    bucket: str,
    limit: int,
) -> None:
    retry = check_limit(request, settings, user, limiter, bucket, limit)
    if retry is not None:
        raise too_many_requests(retry)


async def aenforce(
    request: Request,
    settings: Settings,
    user: User,
    limiter: Any,
    bucket: str,
    limit: int,
) -> None:
    """Bản async: phần gọi DB chạy trong threadpool để không chặn event loop."""
    from fastapi.concurrency import run_in_threadpool

    retry = await run_in_threadpool(check_limit, request, settings, user, limiter, bucket, limit)
    if retry is not None:
        raise too_many_requests(retry)
