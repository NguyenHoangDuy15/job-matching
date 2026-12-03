"""Cache giải thích trong app.explanations + chi phí trong ops.llm_usage (S7-D02, migration 0043).

API dùng role matcher_ro (0043 cấp đúng app.explanations và ops.llm_* purpose explain). Một kết
nối dùng chung giữa các request, có khóa; lỗi DB chỉ ghi log rồi bỏ qua: không có cache thì vẫn
viết giải thích, không bao giờ làm hỏng request.

Khóa: (cv_hash, jd_hash, model, audience, table_hash)
  cv_hash    app.cvs.file_sha256 (xóa CV → trigger 0008 xóa cache)
  jd_hash    core.jobs.content_hash, hoặc sha256 nội dung tin (RPC api.get_explain_input)
  table_hash Explainer.key(): sha256(prompt_version | audience | bảng bằng chứng đã cắt)
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading

from skillkit.llm.gateway import UsageWriter

log = logging.getLogger("explain.store")
PURPOSE = "explain"


class ExplainDB(UsageWriter):
    def __init__(self, conninfo: str, connect_timeout: int = 5):
        self._conninfo = conninfo
        self._timeout = connect_timeout
        self._conn = None
        self._lock = threading.Lock()

    def _c(self):
        if self._conn is None or self._conn.closed:
            import psycopg

            self._conn = psycopg.connect(
                self._conninfo,
                autocommit=True,
                prepare_threshold=None,  # an toàn khi đi qua pooler Supavisor
                connect_timeout=self._timeout,
            )
        return self._conn

    def _run(self, sql: str, params: tuple, fetch: bool = False):
        with self._lock:
            try:
                cur = self._c().execute(sql, params)
                return cur.fetchone() if fetch else None
            except Exception as e:  # noqa: BLE001 — cache lỗi không chặn giải thích
                if self._missing_latency(e):
                    return False  # DB chưa chạy 0048: UsageWriter ghi lại không kèm cột
                log.warning("app.explanations lỗi: %s", type(e).__name__)
                with contextlib.suppress(Exception):
                    if self._conn is not None:
                        self._conn.close()
                self._conn = None
                return None

    def warm(self) -> None:
        with contextlib.suppress(Exception):
            self._run("select 1", (), fetch=True)

    def get(self, cv_hash: bytes, jd_hash: bytes, model: str, audience: str, table_hash: bytes):
        row = self._run(
            "select payload from app.explanations where cv_hash = %s and jd_hash = %s "
            "and model = %s and audience = %s and table_hash = %s",
            (cv_hash, jd_hash, model, audience, table_hash),
            fetch=True,
        )
        return row[0] if row and isinstance(row[0], dict) else None

    def put(self, cv_hash, jd_hash, model, audience, table_hash, prompt_version, payload: dict):
        from psycopg.types.json import Jsonb

        body = f"{payload.get('fit', '').strip()} {payload.get('improve', '').strip()}".strip()
        self._run(
            "insert into app.explanations (cv_hash, jd_hash, model, audience, table_hash, "
            "prompt_version, body, payload) values (%s, %s, %s, %s, %s, %s, %s, %s) "
            "on conflict do nothing",
            (cv_hash, jd_hash, model, audience, table_hash, prompt_version, body[:2000],
             Jsonb(json.loads(json.dumps(payload)))),
        )  # fmt: skip

    def usage(self, model: str, tokens_in: int, tokens_out: int, cost: float, hit: bool,
              latency_ms: int | None = None) -> None:  # fmt: skip
        self._write_usage(PURPOSE, model, tokens_in, tokens_out, cost, hit, latency_ms)


class RequestStore:
    """LlmStore (giao diện của Explainer) cho MỘT cặp CV–JD + người đọc."""

    def __init__(self, db, cv_hash: bytes, jd_hash: bytes, audience: str, prompt_version: str):
        self.db = db
        self.cv_hash, self.jd_hash = cv_hash, jd_hash
        self.audience, self.prompt_version = audience, prompt_version

    def get(self, key: bytes, model: str):
        return self.db.get(self.cv_hash, self.jd_hash, model, self.audience, key)

    def put(self, key: bytes, model: str, items) -> None:
        self.db.put(self.cv_hash, self.jd_hash, model, self.audience, key, self.prompt_version,
                    items)  # fmt: skip

    def usage(self, model, tokens_in, tokens_out, cost, hit, latency_ms=None) -> None:
        self.db.usage(model, tokens_in, tokens_out, cost, hit, latency_ms)


class MemoryExplainDB:
    """Thay ExplainDB cho test / máy không có MATCHER_DATABASE_URL."""

    def __init__(self) -> None:
        self.rows: dict[tuple, dict] = {}
        self.usage_rows: list[tuple] = []
        self.latencies: list[int | None] = []

    def warm(self) -> None:
        pass

    def get(self, cv_hash, jd_hash, model, audience, table_hash):
        return self.rows.get((cv_hash, jd_hash, model, audience, table_hash))

    def put(self, cv_hash, jd_hash, model, audience, table_hash, prompt_version, payload):
        self.rows.setdefault((cv_hash, jd_hash, model, audience, table_hash), payload)

    def usage(self, model, tokens_in, tokens_out, cost, hit, latency_ms=None):
        self.usage_rows.append((model, tokens_in, tokens_out, cost, hit))
        self.latencies.append(latency_ms)
