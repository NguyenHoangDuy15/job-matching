"""S6-D06: POST /hr/cv-batches/{id}/process kích hoạt workflow GitHub Actions đọc lô CV; worker
`--skip-if-empty` thoát ngay khi hàng đợi rỗng. Supabase và GitHub giả (httpx MockTransport)."""

from __future__ import annotations

import json

import httpx
import pytest

from api import cv_batch
from api.main import app
from api.settings import Settings, get_settings
from tests.unit import test_api_match as _m
from tests.unit.test_api_cv import token

make_client = _m.make_client  # fixture dùng chung
BATCH = "b1000000-0000-0000-0000-000000000001"


class BatchFake(_m.FakeSupabase):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows
        self.reads = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/rest/v1/v_hr_cv_batches"):
            self.reads.append(dict(request.url.params))
            assert request.headers["accept-profile"] == "api"
            assert request.headers["authorization"].startswith("Bearer ")  # JWT của HR (RLS)
            return httpx.Response(200, json=self.rows)
        return super().handler(request)


class GitHub:
    def __init__(self, status=204):
        self.status, self.calls = status, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return httpx.Response(self.status)


@pytest.fixture
def setup(make_client):
    def _make(rows, gh_status=204, dispatch_token="ghp-test-token"):
        fake = BatchFake(rows)
        client, _ = make_client(fake=fake)
        settings = app.dependency_overrides[get_settings]()
        s2 = Settings(**{**settings.model_dump(), "github_dispatch_token": dispatch_token})
        app.dependency_overrides[get_settings] = lambda: s2
        gh = GitHub(gh_status)
        app.state.github_transport = httpx.MockTransport(gh.handler)
        cv_batch._last_dispatch["t"] = 0.0
        return client, fake, gh

    yield _make
    if hasattr(app.state, "github_transport"):
        delattr(app.state, "github_transport")


def _hr():
    return {"Authorization": f"Bearer {token(user_role='hr', org_id='org-a')}"}


def _post(client, headers=None, batch=BATCH):
    return client.post(f"/hr/cv-batches/{batch}/process", headers=headers or _hr())


def test_dispatches_workflow_with_hr_jwt_and_hides_token(setup):
    client, fake, gh = setup([{"batch_id": BATCH, "queued_count": 50, "parsing_count": 0}])
    r = _post(client)
    assert r.status_code == 200 and r.json() == {"batch_id": BATCH, "dispatched": True,
                                                 "queued": 50}  # fmt: skip
    assert fake.reads[0]["batch_id"] == f"eq.{BATCH}"
    (call,) = gh.calls
    assert call.url.path == "/repos/NguyenHoangDuy15/job-matching/actions/workflows/" \
                            "cv-parse-worker.yml/dispatches"  # fmt: skip
    assert call.headers["authorization"] == "Bearer ghp-test-token"
    body = json.loads(call.content)
    assert body == {"ref": "main", "inputs": {"reason": f"batch {BATCH}"}}
    assert "ghp-test-token" not in r.text


def test_second_call_within_debounce_is_skipped(setup):
    client, _, gh = setup([{"batch_id": BATCH, "queued_count": 3, "parsing_count": 0}])
    assert _post(client).json()["dispatched"] is True
    again = _post(client).json()
    assert again["dispatched"] is False and again["reason"] == "recently_dispatched"
    assert len(gh.calls) == 1  # worker rút sạch cả hàng đợi: một lượt là đủ


def test_nothing_queued_or_not_configured_does_not_dispatch(setup):
    client, _, gh = setup([{"batch_id": BATCH, "queued_count": 0, "parsing_count": 2}])
    assert _post(client).json()["reason"] == "nothing_queued"
    client, _, gh2 = setup([{"batch_id": BATCH, "queued_count": 5, "parsing_count": 0}],
                           dispatch_token="")  # fmt: skip
    r = _post(client).json()
    assert r["dispatched"] is False and r["reason"] == "not_configured" and r["queued"] == 5
    assert gh.calls == [] and gh2.calls == []


def test_batch_of_other_company_is_404(setup):
    client, _, gh = setup([])  # RLS: lô công ty khác không đọc được
    r = _post(client)
    assert r.status_code == 404 and r.json()["error"] == "batch_not_found" and gh.calls == []


def test_roles_and_bad_id(setup):
    client, _, gh = setup([{"batch_id": BATCH, "queued_count": 5, "parsing_count": 0}])
    seeker = {"Authorization": f"Bearer {token()}"}
    assert _post(client, seeker).status_code == 403
    assert client.post(f"/hr/cv-batches/{BATCH}/process").status_code == 401
    assert _post(client, batch="khong-phai-uuid").status_code == 422
    assert gh.calls == []


def test_github_error_is_502_and_next_call_retries(setup):
    client, _, gh = setup([{"batch_id": BATCH, "queued_count": 5, "parsing_count": 0}],
                          gh_status=401)  # fmt: skip
    r = _post(client)
    assert r.status_code == 502 and r.json()["error"] == "dispatch_failed"
    gh.status = 204
    assert _post(client).json()["dispatched"] is True  # lỗi không giữ khóa chống gọi trùng


def test_worker_skip_if_empty_exits_before_loading_models(monkeypatch):
    import scripts.run_cv_parse_worker as w

    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k")
    real_queue_size = w.queue_size
    monkeypatch.setattr(w, "queue_size", lambda dsn, q: 0)

    def boom(*a, **k):
        raise AssertionError("không được nạp mô hình khi hàng đợi rỗng")

    monkeypatch.setattr(w, "ParsePool", boom)
    assert w.main(["--once", "--skip-if-empty"]) == 0
    with pytest.raises(ValueError):
        real_queue_size("postgresql://x", "cv_parse; drop table x")  # tên hàng đợi lạ: chặn
