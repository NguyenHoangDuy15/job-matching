"""Unit test cho S7-T02: crawler đọc ops.sources.is_enabled và tái dùng ops.crawl_runs queued."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest

from ingestion import crawl
from ingestion.store import PgStore


class FakeResult:
    def __init__(self, row: tuple[Any, ...] | None) -> None:
        self._row = row

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._row


class FakeConn:
    def __init__(self, responses: list[tuple[Any, ...] | None]) -> None:
        self.responses = list(responses)
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self.commits = 0

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> FakeResult:
        self.executed.append((sql.strip(), params))
        row = self.responses.pop(0) if self.responses else None
        return FakeResult(row)

    def commit(self) -> None:
        self.commits += 1

    @contextmanager
    def transaction(self):
        yield


def _bare_pg_store(conn: FakeConn) -> PgStore:
    store = PgStore.__new__(PgStore)
    store.conn = conn
    return store


def test_pg_store_is_source_enabled_reads_db_flag() -> None:
    conn = FakeConn([(True,), (False,), None])
    store = _bare_pg_store(conn)
    assert store.is_source_enabled("itviec") is True
    assert store.is_source_enabled("topcv") is False
    assert store.is_source_enabled("missing") is False


def test_pg_store_start_run_adopts_precreated_queued_run_id() -> None:
    conn = FakeConn([(77,), None])
    store = _bare_pg_store(conn)

    adopted = store.start_run("itviec", 2, "manual", run_id=77)
    assert adopted == 77
    first_sql, first_params = conn.executed[0]
    assert first_sql.lower().startswith("update ops.crawl_runs")
    assert first_params == ("manual", 77, 2)
    # Không chèn thêm dòng trùng khi đã có run_id
    assert not any("insert into ops.crawl_runs" in sql.lower() for sql, _ in conn.executed)


def test_pg_store_start_run_inserts_new_row_when_no_run_id() -> None:
    conn = FakeConn([(88,), None])
    store = _bare_pg_store(conn)

    created = store.start_run("itviec", 2, "daily")
    assert created == 88
    first_sql, first_params = conn.executed[0]
    assert first_sql.lower().startswith("insert into ops.crawl_runs")
    assert first_params == (2, "daily")


def test_crawl_main_skips_disabled_source_and_fails_manual_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failed_runs: list[tuple[int, str]] = []
    crawled: list[str] = []

    class DummyStore:
        salary_v2 = True

        def __init__(self, _dsn: str) -> None:
            pass

        def sync_fx(self, _today):
            raise AssertionError("skip_fx phải tắt bước sync_fx")

        def is_source_enabled(self, code: str) -> bool:
            return False

        def fail_run(self, run_id: int, reason: str) -> None:
            failed_runs.append((run_id, reason))

        def close(self) -> None:
            pass

    monkeypatch.setattr(crawl, "_database_url", lambda: "postgresql://test")
    monkeypatch.setattr(crawl, "PgStore", DummyStore)
    monkeypatch.setattr(crawl, "crawl_source", lambda cfg, *a, **kw: crawled.append(cfg.name))

    rc = crawl.main(
        [
            "run",
            "--source",
            "itviec",
            "--run-id",
            "99",
            "--skip-fx",
            "--skip-dedup",
            "--skip-skills",
            "--skip-embed",
        ]
    )

    assert rc == 1
    assert crawled == []
    assert failed_runs == [(99, "source_disabled")]
