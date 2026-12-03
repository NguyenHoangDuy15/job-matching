"""Tích hợp Sentry cho FastAPI và bộ lọc xóa PII/secret trước khi gửi event (S7-T05).

Quy tắc bảo mật:
  - `send_default_pii=False` luôn bật.
  - `before_send` xóa header Authorization/Cookie/apikey, xóa email/SĐT/JWT/signed URL,
    và thay thế các trường chứa nội dung CV/JD/mật khẩu/token bằng `[REDACTED]`.
  - Không khởi tạo Sentry khi `SENTRY_DSN` trống (dev/test cục bộ).
  - Tỉ lệ lấy mẫu trace bị giới hạn tối đa 0.1 (10%).
"""

from __future__ import annotations

import os
import re
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration

from api.settings import Settings

SENSITIVE_HEADERS: frozenset[str] = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "apikey",
        "x-api-key",
        "x-supabase-auth",
        "proxy-authorization",
    }
)

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "confirm",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "apikey",
        "api_key",
        "cookie",
        "cookies",
        "authorization",
        "email",
        "phone",
        "phone_number",
        "signed_url",
        "signedurl",
        "text_redacted",
        "cv_text",
        "jd_text",
        "raw_text",
        "description",
        "description_html",
        "cf-turnstile-response",
    }
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,10}(?!\d)")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")
_SIGNED_URL_TOKEN_RE = re.compile(r"(?i)([?&](?:token|apikey|key|sig|signature)=)[^&\s]+")

REDACTED = "[REDACTED]"


def scrub_text(value: str) -> str:
    """Che email, SĐT, Bearer/JWT token và query token của signed URL trong chuỗi bất kỳ."""
    if not value:
        return value
    out = _BEARER_RE.sub(f"Bearer {REDACTED}", value)
    out = _JWT_RE.sub(REDACTED, out)
    out = _SIGNED_URL_TOKEN_RE.sub(rf"\1{REDACTED}", out)
    out = _EMAIL_RE.sub(REDACTED, out)
    out = _PHONE_RE.sub(REDACTED, out)
    return out


def _scrub_obj(obj: Any, *, depth: int = 0) -> Any:
    if depth > 6:
        return obj
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, list):
        return [_scrub_obj(item, depth=depth + 1) for item in obj]
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_lower = str(k).lower()
            if key_lower in SENSITIVE_KEYS:
                cleaned[k] = REDACTED
            else:
                cleaned[k] = _scrub_obj(v, depth=depth + 1)
        return cleaned
    return obj


def scrub_sentry_event(
    event: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Hook `before_send` của Sentry: loại bỏ PII, cookie, token và nội dung CV/JD."""
    req = event.get("request")
    if isinstance(req, dict):
        headers = req.get("headers")
        if isinstance(headers, dict):
            req["headers"] = {
                k: (REDACTED if str(k).lower() in SENSITIVE_HEADERS else scrub_text(str(v)))
                for k, v in headers.items()
            }
        if "cookies" in req:
            req["cookies"] = REDACTED
        if "env" in req:
            req["env"] = REDACTED
        if isinstance(req.get("query_string"), str):
            req["query_string"] = scrub_text(req["query_string"])
        if isinstance(req.get("url"), str):
            req["url"] = scrub_text(req["url"])
        if "data" in req:
            req["data"] = _scrub_obj(req["data"])

    user = event.get("user")
    if isinstance(user, dict):
        # Chỉ giữ user id ẩn danh (UUID), xóa email/username/ip_address
        safe_user: dict[str, Any] = {}
        if user.get("id"):
            safe_user["id"] = str(user["id"])
        event["user"] = safe_user

    exc = event.get("exception")
    if isinstance(exc, dict) and isinstance(exc.get("values"), list):
        for item in exc["values"]:
            if isinstance(item, dict) and isinstance(item.get("value"), str):
                item["value"] = scrub_text(item["value"])

    if isinstance(event.get("message"), str):
        event["message"] = scrub_text(event["message"])
    if isinstance(event.get("extra"), dict):
        event["extra"] = _scrub_obj(event["extra"])
    if isinstance(event.get("contexts"), dict):
        event["contexts"] = _scrub_obj(event["contexts"])

    crumbs = event.get("breadcrumbs")
    if isinstance(crumbs, dict) and isinstance(crumbs.get("values"), list):
        for crumb in crumbs["values"]:
            if isinstance(crumb, dict):
                if isinstance(crumb.get("message"), str):
                    crumb["message"] = scrub_text(crumb["message"])
                if isinstance(crumb.get("data"), dict):
                    crumb["data"] = _scrub_obj(crumb["data"])

    return event


def resolve_release(settings: Settings) -> str:
    """Lấy release tag từ SENTRY_RELEASE → RENDER_GIT_COMMIT → GITHUB_SHA."""
    return (
        settings.sentry_release.strip()
        or os.environ.get("RENDER_GIT_COMMIT", "").strip()
        or os.environ.get("GITHUB_SHA", "").strip()
        or "dev"
    )


def init_sentry(settings: Settings) -> bool:
    """Khởi tạo Sentry cho FastAPI nếu có SENTRY_DSN; trả True khi đã bật."""
    dsn = settings.sentry_dsn.strip()
    if not dsn:
        return False
    sample_rate = min(max(float(settings.sentry_traces_sample_rate), 0.0), 0.1)
    sentry_sdk.init(
        dsn=dsn,
        environment=settings.sentry_environment.strip() or "development",
        release=resolve_release(settings),
        traces_sample_rate=sample_rate,
        send_default_pii=False,
        integrations=[FastApiIntegration()],
        before_send=scrub_sentry_event,
    )
    return True
