"""POST /hr/cv-batches/{batch_id}/process (S6-D06, US-24): HR tải xong lô CV → chạy worker ngay.

Worker đọc lô CV (`scripts/run_cv_parse_worker.py`) chạy bằng GitHub Actions (workflow
`cv-parse-worker.yml`), như crawl và dọn CV: nhóm không dùng GCP. Lịch chạy định kỳ tối thiểu 5 phút
và hay trễ, không đạt "50 CV ≤ 60 giây", nên web gọi route này khi HR tải xong lô (và khi HR bấm
"Thử lại" file lỗi) để kích hoạt workflow qua GitHub API.

1. JWT của HR (`account_status` active); lô phải thuộc công ty HR: đọc `api.v_hr_cv_batches` bằng
   CHÍNH JWT đó, RLS cô lập theo công ty (lô công ty khác → 404).
2. Không còn CV `queued` → không gọi.
3. Gọi `POST /repos/{repo}/actions/workflows/{file}/dispatches` bằng token fine-grained chỉ quyền
   Actions của repo này (`GITHUB_DISPATCH_TOKEN`, chỉ ở server). Worker rút sạch CẢ hàng đợi, nên
   nhiều lô gần nhau chỉ cần một lượt: gọi lại trong 15 giây được bỏ qua; workflow còn có
   `concurrency` để không chạy chồng.
Token không bao giờ trả về client hay ghi log.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request

from api.auth import User, current_user
from api.match import _client, limiter
from api.ratelimit import BUCKET_CV_BATCH, enforce
from api.settings import Settings, get_settings
from api.supabase import SupabaseError

log = logging.getLogger("api.cv_batch")
router = APIRouter()

DEBOUNCE_S = 15.0
GITHUB_API = "https://api.github.com"
_lock = threading.Lock()
_last_dispatch = {"t": 0.0}


def _forbidden() -> HTTPException:
    return HTTPException(
        403, {"error": "forbidden", "message_vi": "Chỉ tài khoản nhà tuyển dụng được xử lý lô CV."}
    )


def dispatch_workflow(settings: Settings, batch_id: str, transport=None) -> None:
    """Gọi GitHub API chạy workflow đọc lô CV. Lỗi → HTTPException 502 (không lộ chi tiết token)."""
    url = (f"{GITHUB_API}/repos/{settings.cv_parse_repo}/actions/workflows/"
           f"{settings.cv_parse_workflow}/dispatches")  # fmt: skip
    headers = {
        "Authorization": f"Bearer {settings.github_dispatch_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    body = {"ref": settings.cv_parse_ref, "inputs": {"reason": f"batch {batch_id}"}}
    try:
        with httpx.Client(timeout=10.0, transport=transport) as http:
            r = http.post(url, json=body, headers=headers)
    except httpx.HTTPError:
        log.warning("cv_parse_dispatch network_error batch=%s", batch_id)
        raise HTTPException(502, {"error": "dispatch_failed"}) from None
    if r.status_code != 204:
        log.warning("cv_parse_dispatch status=%s batch=%s", r.status_code, batch_id)
        raise HTTPException(502, {"error": "dispatch_failed"})


@router.post("/hr/cv-batches/{batch_id}/process")
def process_batch(
    batch_id: uuid.UUID,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    if user.role != "hr":
        raise _forbidden()
    enforce(request, settings, user, limiter, BUCKET_CV_BATCH, settings.rate_limit_per_minute)

    with _client(request, settings, user) as sb:
        try:
            rows = sb.select("v_hr_cv_batches", {
                "batch_id": f"eq.{batch_id}",
                "select": "batch_id,queued_count,parsing_count",
            })  # fmt: skip
        except SupabaseError as e:
            if e.status in (401, 403) or e.code == "42501":
                raise _forbidden() from None
            raise HTTPException(502, {"error": "supabase_error"}) from None
    if not rows:  # không tồn tại hoặc thuộc công ty khác (RLS)
        raise HTTPException(
            404, {"error": "batch_not_found", "message_vi": "Không tìm thấy lô CV của công ty bạn."}
        )
    queued = int(rows[0].get("queued_count") or 0)
    if queued == 0:
        return {"batch_id": str(batch_id), "dispatched": False, "reason": "nothing_queued",
                "queued": 0}  # fmt: skip
    if not settings.github_dispatch_token:
        # Chưa cấu hình: CV vẫn an toàn trong hàng đợi, lượt chạy định kỳ sẽ xử lý
        return {"batch_id": str(batch_id), "dispatched": False, "reason": "not_configured",
                "queued": queued}  # fmt: skip

    with _lock:
        now = time.monotonic()
        if now - _last_dispatch["t"] < DEBOUNCE_S:
            return {"batch_id": str(batch_id), "dispatched": False,
                    "reason": "recently_dispatched", "queued": queued}  # fmt: skip
        _last_dispatch["t"] = now
    try:
        dispatch_workflow(settings, str(batch_id), getattr(request.app.state, "github_transport",
                                                           None))  # fmt: skip
    except HTTPException:
        with _lock:
            _last_dispatch["t"] = 0.0  # lần sau được thử lại ngay
        raise
    log.info("cv_parse_dispatch batch=%s queued=%s", batch_id, queued)
    return {"batch_id": str(batch_id), "dispatched": True, "queued": queued}
