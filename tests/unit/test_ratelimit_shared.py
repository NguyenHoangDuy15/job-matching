"""S7-T04: rate limit dùng chung nhiều instance (api.rate_limit_hit) và Retry-After."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from api.auth import User
from api.cv import _RateLimiter
from api.ratelimit import (
    BUCKET_MATCH,
    check_limit,
    enforce,
    shared_retry_after,
    too_many_requests,
)
from api.settings import Settings

URL = "https://test-ref.supabase.co"
USER = User(id="00000000-0000-0000-0000-00000000000a", token="jwt-secret", role="seeker")


def _request(handler) -> SimpleNamespace:
    state = SimpleNamespace(supabase_transport=httpx.MockTransport(handler))
    return SimpleNamespace(app=SimpleNamespace(state=state))


def _settings(**kw) -> Settings:
    return Settings(supabase_url=URL, supabase_publishable_key="sb_publishable_test", **kw)


def test_disabled_by_default_makes_no_http_call():
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        return httpx.Response(200, json={"allowed": False, "retry_after_s": 30})

    assert shared_retry_after(_request(handler), _settings(), USER, BUCKET_MATCH, 5) is None
    assert calls == []


def test_two_instances_share_one_counter_via_db():
    """Hai instance (2 limiter RAM riêng) dùng chung 1 RPC: lượt 3 bị chặn dù RAM còn trống."""
    counter = {"n": 0}
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/rest/v1/rpc/rate_limit_hit"
        assert (
            req.headers["authorization"] == "Bearer jwt-secret"
        )  # JWT người dùng, không key đặc quyền
        body = json.loads(req.content)
        seen.append(body)
        counter["n"] += 1
        allowed = counter["n"] <= 2
        return httpx.Response(
            200, json={"allowed": allowed, "retry_after_s": 0 if allowed else 41.2}
        )

    settings = _settings(shared_rate_limit_enabled=True)
    instance_a, instance_b = _RateLimiter(), _RateLimiter()
    req = _request(handler)

    assert check_limit(req, settings, USER, instance_a, BUCKET_MATCH, 2) is None
    assert check_limit(req, settings, USER, instance_b, BUCKET_MATCH, 2) is None
    assert check_limit(req, settings, USER, instance_a, BUCKET_MATCH, 2) == 42
    assert seen[0] == {"p_bucket": "match", "p_subject": USER.id, "p_limit": 2, "p_window_s": 60}


def test_local_limiter_still_blocks_first_without_calling_db():
    calls: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json={"allowed": True})

    settings = _settings(shared_rate_limit_enabled=True)
    local = _RateLimiter()
    req = _request(handler)
    assert check_limit(req, settings, USER, local, BUCKET_MATCH, 1) is None
    assert check_limit(req, settings, USER, local, BUCKET_MATCH, 1) == 60
    assert len(calls) == 1  # lượt bị chặn ở lớp RAM không tốn thêm lượt gọi DB


@pytest.mark.parametrize("status", [404, 500])
def test_db_errors_fail_open(status):
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"code": "PGRST202", "message": "x"})

    settings = _settings(shared_rate_limit_enabled=True)
    assert shared_retry_after(_request(handler), settings, USER, BUCKET_MATCH, 5) is None


def test_network_error_fails_open():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    settings = _settings(shared_rate_limit_enabled=True)
    assert shared_retry_after(_request(handler), settings, USER, BUCKET_MATCH, 5) is None


def test_enforce_raises_429_with_retry_after_and_generic_body():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"allowed": False, "retry_after_s": 17})

    settings = _settings(shared_rate_limit_enabled=True)
    with pytest.raises(HTTPException) as info:
        enforce(_request(handler), settings, USER, _RateLimiter(), BUCKET_MATCH, 3)
    exc = info.value
    assert exc.status_code == 429
    assert exc.detail == {"error": "rate_limited"}  # không lộ khóa hay luật nội bộ
    assert exc.headers == {"Retry-After": "17"}

    assert too_many_requests(0).headers == {"Retry-After": "1"}
