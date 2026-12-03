"""Unit test cho S7-T05: lọc PII/secret trên Sentry event, /healthz và /admin/debug-sentry."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from api.main import app
from api.observability import REDACTED, scrub_sentry_event, scrub_text
from api.settings import Settings, get_settings

URL = "https://test-ref.supabase.co"
KEY = ec.generate_private_key(ec.SECP256R1())


class _FakeJwks:
    def get_signing_key_from_jwt(self, _token):
        return type("K", (), {"key": KEY.public_key()})()


def _jwt(role: str, status: str = "active") -> str:
    claims = {
        "sub": "00000000-0000-0000-0000-00000000000d",
        "aud": "authenticated",
        "iss": f"{URL}/auth/v1",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        "user_role": role,
        "account_status": status,
    }
    return jwt.encode(claims, KEY, algorithm="ES256")


def test_scrub_text_removes_email_phone_jwt_and_signed_url_token() -> None:
    fake_jwt = ".".join(["eyJ" + "a" * 12, "b" * 12, "c" * 12])
    sample = (
        f"User nguyen.van.a@company.vn phone +84 912-345-678 Bearer {fake_jwt} "
        "url https://proj.supabase.co/storage/v1/object/sign/cvs/a.pdf?token=secret999&download=1"
    )
    cleaned = scrub_text(sample)
    assert "nguyen.van.a@company.vn" not in cleaned
    assert "912-345-678" not in cleaned
    assert fake_jwt not in cleaned
    assert "secret999" not in cleaned
    assert "download=1" in cleaned


def test_scrub_sentry_event_removes_headers_cookies_user_pii_and_cv_body() -> None:
    raw = {
        "message": "Failed for user@example.vn",
        "user": {"id": "uuid-123", "email": "user@example.vn", "ip_address": "203.0.113.1"},
        "request": {
            "url": "https://api.example/cv?token=abc123",
            "query_string": "token=abc123",
            "cookies": "sb-auth=secret",
            "headers": {
                "Authorization": "Bearer secret-jwt",
                "Cookie": "session=xyz",
                "apikey": "sb_secret",
                "User-Agent": "Mozilla/5.0",
            },
            "data": {
                "cv_id": "cv-1",
                "jd_text": "Nội dung JD nhạy cảm",
                "text_redacted": "Nội dung CV",
            },
        },
        "exception": {"values": [{"value": "Error for 0987654321"}]},
    }
    out = scrub_sentry_event(raw)
    assert out["user"] == {"id": "uuid-123"}
    assert out["request"]["headers"]["Authorization"] == REDACTED
    assert out["request"]["headers"]["Cookie"] == REDACTED
    assert out["request"]["headers"]["apikey"] == REDACTED
    assert out["request"]["headers"]["User-Agent"] == "Mozilla/5.0"
    assert out["request"]["cookies"] == REDACTED
    assert out["request"]["data"]["cv_id"] == "cv-1"
    assert out["request"]["data"]["jd_text"] == REDACTED
    assert out["request"]["data"]["text_redacted"] == REDACTED
    assert "user@example.vn" not in out["message"]
    assert "0987654321" not in out["exception"]["values"][0]["value"]
    assert "abc123" not in out["request"]["url"]


def test_healthz_is_lightweight_and_no_store() -> None:
    settings = Settings(
        supabase_url=URL,
        supabase_publishable_key="sb_publishable_test",
        sentry_environment="staging",
        sentry_release="sha-test123",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        res = client.get("/healthz")
        assert res.status_code == 200
        assert res.headers.get("cache-control") == "no-store"
        body = res.json()
        assert body["ok"] is True
        assert body["service"] == "api"
        assert body["environment"] == "staging"
        assert body["release"] == "sha-test123"
    finally:
        app.dependency_overrides.clear()


def test_debug_sentry_requires_active_admin() -> None:
    settings = Settings(supabase_url=URL, supabase_publishable_key="sb_publishable_test")
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.jwks = _FakeJwks()
    try:
        client = TestClient(app)
        r_seeker = client.post(
            "/admin/debug-sentry", headers={"Authorization": f"Bearer {_jwt('seeker')}"}
        )
        assert r_seeker.status_code == 403

        r_admin = client.post(
            "/admin/debug-sentry", headers={"Authorization": f"Bearer {_jwt('admin')}"}
        )
        assert r_admin.status_code == 200
        assert r_admin.json()["ok"] is True
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "jwks"):
            delattr(app.state, "jwks")
