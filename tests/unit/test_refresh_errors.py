"""S4-D09 (góp ý Demo 1): nạp kho tin lỗi phải hiện nguyên nhân (đã che mật khẩu), web đọc được
Server-Timing qua CORS."""

import time

from fastapi.testclient import TestClient

from ranking.refresh import RefreshingIndex, safe_error


def _wait(cond, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("hết thời gian chờ")


def test_safe_error_masks_passwords():
    e = RuntimeError(
        'connection to "postgresql://matcher_ro.abc:S3cr3t!@host:5432/postgres" failed; '
        "password=hunter2 sslmode=require"
    )
    msg = safe_error(e)
    assert "S3cr3t" not in msg and "hunter2" not in msg
    assert "matcher_ro.abc:***@host" in msg and "password=***" in msg
    assert msg.startswith("RuntimeError: ")


def test_last_error_set_then_cleared(caplog):
    calls = {"n": 0}

    def build():
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("password authentication failed for user matcher_ro")
        return "index"

    now = [0.0]
    holder = RefreshingIndex(build, refresh_seconds=10, clock=lambda: now[0])
    with caplog.at_level("ERROR", logger="ranking.refresh"):
        assert holder.peek() is None
        _wait(lambda: holder.last_error is not None and not holder._building)
    assert "password authentication failed" in holder.last_error
    assert any("dựng lại index lỗi" in r.message for r in caplog.records)
    now[0] = 11  # lần sau thử lại và thành công
    holder.peek()
    _wait(lambda: holder.ready and not holder._building)
    assert holder.last_error is None


def test_health_reports_last_error_and_cors_exposes_server_timing():
    from api.main import app

    class Failing:
        last_error = "OperationalError: password authentication failed"

        def peek(self):
            return None

    app.state.match_engine = Failing()
    try:
        client = TestClient(app)
        body = client.get("/health").json()
        assert body["matcher"] == {
            "ready": False,
            "corpus_size": None,
            "load_seconds": None,
            "last_error": "OperationalError: password authentication failed",
            "refresh_skipped": 0,
        }
        r = client.get("/health", headers={"Origin": "http://localhost:3000"})
        assert "server-timing" in r.headers["access-control-expose-headers"].lower()
    finally:
        del app.state.match_engine
