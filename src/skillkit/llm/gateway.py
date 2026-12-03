"""Tầng 3 của phễu gắn kỹ năng (S5-D04, EN-05): LLM khi Tầng 1 + 2 bắt < 3 kỹ năng.

    Tầng 1  từ điển + luật (skillkit.matcher)      → tìm kỹ năng
    Tầng 2  mô hình mức bắt buộc / ưu tiên (tier2)  → gắn mức
    Tầng 3  Gemini (file này)                       → chỉ khi Tầng 1+2 ra < min_skills kỹ năng

An toàn:
  - JSON schema: mảng {skill_id, level ∈ required/preferred, evidence}. `skill_id` giới hạn theo
    danh sách slug config/skills.yaml (ghi trong prompt). Gemini từ chối enum > ~120 giá trị ("too
    much branching", đo 01/12 với 381 slug) và enum bị cắt còn ép model chọn bừa (game_dev cho
    Golang) → chỉ dùng enum khi danh sách ≤ ENUM_MAX, còn lại kiểm slug ở bước hậu kiểm.
  - Hậu kiểm: bỏ slug lạ, bỏ kỹ năng mà câu trích (`evidence`) KHÔNG có nguyên văn trong JD (chống
    bịa), bỏ kỹ năng Tầng 1+2 đã gắn bắt buộc/ưu tiên; kỹ năng Tầng 1 chỉ "nhắc" ở mô tả thì LLM
    được nâng mức.
  - Cache theo SHA-256(prompt_version + văn bản JD) trong ops.llm_cache (purpose jd_extract): cùng
    JD không gọi lại. Mỗi lần gọi / trúng cache ghi một dòng ops.llm_usage (token, chi phí ước
    tính).
  - Lỗi / hết giờ / thiếu khóa / hết lượt: trả kết quả Tầng 1+2, không bao giờ làm hỏng request.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import httpx
import yaml

from skillkit.levels.cascade import JobSkill

log = logging.getLogger("skillkit.llm")
CONFIG = Path(__file__).resolve().parents[3] / "config" / "llm.yaml"
PURPOSE = "jd_extract"
LEVELS = ("required", "preferred")
ENUM_MAX = 100  # Gemini: enum lớn hơn ~120 giá trị → HTTP 400 "too much branching"


# ---- Cấu hình ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Profile:
    models: tuple[str, ...]
    timeout_s: float
    max_calls: int | None = None
    min_interval_s: float = 0.0  # cách tối thiểu giữa 2 lượt gọi (gói miễn phí trả 429 nếu dồn)


@dataclass(frozen=True)
class LlmConfig:
    endpoint: str
    prompt_version: str
    min_skills: int
    max_skills: int
    max_input_chars: int
    confidence: float
    api: Profile
    batch: Profile
    prices: dict = field(default_factory=dict)
    generation: dict = field(default_factory=dict)

    def cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        p = self.prices.get(model)
        if not p:
            return 0.0
        return round((tokens_in * p["input"] + tokens_out * p["output"]) / 1e6, 6)


@lru_cache(maxsize=4)
def load_llm_config(path: str | Path = CONFIG) -> LlmConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))

    def prof(d: dict) -> Profile:
        return Profile(tuple(d["models"]), float(d["timeout_s"]), d.get("max_calls"),
                       float(d.get("min_interval_s") or 0))  # fmt: skip

    return LlmConfig(
        endpoint=raw["endpoint"], prompt_version=raw["prompt_version"],
        min_skills=int(raw["min_skills"]), max_skills=int(raw["max_skills"]),
        max_input_chars=int(raw["max_input_chars"]), confidence=float(raw["confidence"]),
        api=prof(raw["api"]), batch=prof(raw["batch"]), prices=raw.get("prices") or {},
        generation=raw.get("generation") or {},
    )  # fmt: skip


# ---- Gọi Gemini ----------------------------------------------------------------------------
class LlmError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}"[:300])
        self.code = code


class GeminiClient:
    """REST generateContent (không thêm SDK). Khóa gửi qua header, không bao giờ ghi log."""

    def __init__(self, api_key: str, endpoint: str, http: httpx.Client | None = None):
        self._key = api_key
        self._endpoint = endpoint
        self._http = http or httpx.Client()

    def generate(self, model: str, prompt: str, schema: dict, gen: dict, timeout: float):
        """Tầng 3: mảng kỹ năng (khác mảng → [])."""
        items, usage = self.generate_json(model, prompt, schema, gen, timeout)
        return items if isinstance(items, list) else [], usage

    def generate_json(self, model: str, prompt: str, schema: dict, gen: dict, timeout: float):
        """→ (JSON model trả, đúng kiểu schema yêu cầu: mảng hay object; token vào/ra)."""
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {**gen, "responseMimeType": "application/json",
                                 "responseSchema": schema},
        }  # fmt: skip
        try:
            r = self._http.post(self._endpoint.format(model=model), json=body, timeout=timeout,
                                headers={"x-goog-api-key": self._key})  # fmt: skip
        except httpx.TimeoutException:
            raise LlmError("timeout") from None
        except httpx.HTTPError as e:
            raise LlmError("network", type(e).__name__) from None
        if r.status_code != 200:
            raise LlmError(f"http_{r.status_code}", r.text[:200])
        data = r.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            items = json.loads(text)
        except (KeyError, IndexError, ValueError, TypeError):
            raise LlmError("bad_json") from None
        u = data.get("usageMetadata") or {}
        out = int(u.get("candidatesTokenCount") or 0) + int(u.get("thoughtsTokenCount") or 0)
        usage = {"input": int(u.get("promptTokenCount") or 0), "output": out}
        return items, usage


# ---- Cache + chi phí -------------------------------------------------------------------------
class LlmStore(Protocol):
    def get(self, key: bytes, model: str) -> list | dict | None: ...
    def put(self, key: bytes, model: str, items: list | dict) -> None: ...
    def usage(
        self,
        model: str,
        tokens_in: int,
        tokens_out: int,
        cost: float,
        hit: bool,
        latency_ms: int | None = None,
    ) -> None: ...


_USAGE_COLS = "purpose, model, input_tokens, output_tokens, cost_usd, cache_hit"


class UsageWriter:
    """Ghi một dòng ops.llm_usage kèm latency_ms (migration 0048). DB chưa chạy 0048 thì lần đầu
    gặp UndefinedColumn sẽ nhớ lại và ghi như cũ (không mất dòng chi phí khi deploy lệch).
    Lớp dùng cần `_run(sql, params)` trả False khi lỗi là UndefinedColumn latency_ms."""

    _latency_col = True

    def _write_usage(self, purpose, model, tokens_in, tokens_out, cost, hit, latency_ms):
        base = (purpose, model, tokens_in, tokens_out, cost, hit)
        if self._latency_col:
            ok = self._run(f"insert into ops.llm_usage ({_USAGE_COLS}, latency_ms) "
                           "values (%s, %s, %s, %s, %s, %s, %s)", (*base, latency_ms))  # fmt: skip
            if ok is not False:
                return
        self._run(f"insert into ops.llm_usage ({_USAGE_COLS}) values (%s, %s, %s, %s, %s, %s)",
                  base)  # fmt: skip

    def _missing_latency(self, e: Exception) -> bool:
        if type(e).__name__ == "UndefinedColumn" and "latency_ms" in str(e):
            self._latency_col = False
            return True
        return False


class MemoryStore:
    """Cho test / script không có DB."""

    def __init__(self) -> None:
        self.cache: dict[tuple[bytes, str], list] = {}
        self.rows: list[tuple] = []
        self.latencies: list[int | None] = []

    def get(self, key, model):
        return self.cache.get((key, model))

    def put(self, key, model, items):
        self.cache[(key, model)] = items

    def usage(self, model, tokens_in, tokens_out, cost, hit, latency_ms=None):
        self.rows.append((model, tokens_in, tokens_out, cost, hit))
        self.latencies.append(latency_ms)


class PgStore(UsageWriter):
    """ops.llm_cache / ops.llm_usage. API dùng role matcher_ro (migration 0026 cấp đúng 2 bảng
    này); bước crawl dùng kết nối sẵn có. Lỗi DB: ghi log, bỏ qua (không chặn kết quả)."""

    def __init__(self, conninfo: str | None = None, conn=None, purpose: str = PURPOSE):
        self.purpose = purpose  # jd_extract (Tầng 3) | explain (giải thích S7-D01)
        self._conninfo = conninfo
        self._conn = conn
        self._own = conn is None
        self._lock = threading.Lock()

    def _c(self):
        if self._conn is None or self._conn.closed:
            import psycopg

            self._conn = psycopg.connect(self._conninfo, autocommit=True, prepare_threshold=None,
                                         connect_timeout=5)  # fmt: skip
        return self._conn

    def _run(self, sql: str, params: tuple, fetch: bool = False):
        with self._lock:
            try:
                c = self._c()
                if self._own:
                    cur = c.execute(sql, params)
                    return cur.fetchone() if fetch else None
                with c.transaction():  # savepoint trong giao dịch của bước crawl
                    cur = c.execute(sql, params)
                    return cur.fetchone() if fetch else None
            except Exception as e:  # noqa: BLE001
                if self._missing_latency(e):
                    return False  # DB chưa chạy 0048: UsageWriter ghi lại không kèm cột
                log.warning("ops.llm_* lỗi: %s", type(e).__name__)
                if self._own and self._conn is not None:
                    with contextlib.suppress(Exception):
                        self._conn.close()
                    self._conn = None
                return None

    def get(self, key, model):
        sql = ("select response_json from ops.llm_cache "
               "where content_hash = %s and purpose = %s and model = %s")  # fmt: skip
        row = self._run(sql, (key, self.purpose, model), fetch=True)
        return row[0] if row else None

    def put(self, key, model, items):
        from psycopg.types.json import Jsonb

        self._run("insert into ops.llm_cache (content_hash, purpose, model, response_json) "
                  "values (%s, %s, %s, %s) on conflict do nothing",
                  (key, self.purpose, model, Jsonb(items)))  # fmt: skip

    def usage(self, model, tokens_in, tokens_out, cost, hit, latency_ms=None):
        self._write_usage(self.purpose, model, tokens_in, tokens_out, cost, hit, latency_ms)


# ---- Prompt, schema, hậu kiểm -----------------------------------------------------------------
def _norm(s: str) -> str:
    return " ".join(s.replace("…", " ").strip(" \"'“”.,;:-").split()).casefold()


@lru_cache(maxsize=4)
def _catalog(tax) -> tuple[tuple[str, ...], str]:
    """(slug hợp lệ, danh sách 'slug: Tên' cho prompt). Bỏ nút nhóm (group_*)."""
    slugs, lines = [], []
    for slug in sorted(tax._by_id):
        if slug.startswith("group_"):
            continue
        slugs.append(slug)
        lines.append(f"{slug}: {tax.get(slug).name}")
    return tuple(slugs), "\n".join(lines)


def build_prompt(text: str, catalog: str, max_skills: int) -> str:
    return (
        "Bạn trích kỹ năng tuyển dụng từ một tin tuyển dụng (JD) tiếng Việt hoặc tiếng Anh.\n"
        "Quy tắc:\n"
        "- Chỉ chọn skill_id có trong DANH SÁCH bên dưới; kỹ năng ngoài danh sách thì bỏ.\n"
        "- level = required nếu JD yêu cầu / bắt buộc; preferred nếu là ưu tiên, lợi thế, "
        "nice to have.\n"
        "- evidence = cụm chữ trích NGUYÊN VĂN từ JD (≤ 120 ký tự) có nhắc kỹ năng; "
        "không viết lại.\n"
        "- Không suy đoán kỹ năng JD không nhắc. Tối đa "
        f"{max_skills} kỹ năng.\n\nDANH SÁCH (skill_id: tên):\n{catalog}\n\nJD:\n<<<\n{text}\n>>>"
    )


def response_schema(slugs: tuple[str, ...]) -> dict:
    sid = ({"type": "STRING", "enum": list(slugs)} if len(slugs) <= ENUM_MAX else
           {"type": "STRING", "description": "skill_id đúng như trong DANH SÁCH"})  # fmt: skip
    return {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "skill_id": sid,
        "level": {"type": "STRING", "enum": list(LEVELS)},
        "evidence": {"type": "STRING"},
    }, "required": ["skill_id", "level", "evidence"]}}  # fmt: skip


def validate(items: list, text: str, slugs, have: set[str], jd_id: str, conf: float,
             limit: int) -> list[JobSkill]:  # fmt: skip
    """Hậu kiểm từng kỹ năng LLM trả: slug trong từ điển, mức hợp lệ, câu trích có thật trong JD,
    chưa có ở Tầng 1+2. → JobSkill(source='llm'), evidence = dòng JD chứa câu trích."""
    valid = set(slugs)
    body = _norm(text)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    out: dict[str, JobSkill] = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        slug, level, ev = it.get("skill_id"), it.get("level"), str(it.get("evidence") or "")
        if slug not in valid or level not in LEVELS or slug in have or slug in out:
            continue
        key = _norm(ev)
        if len(key) < 2 or key not in body:
            continue  # câu trích không có trong JD: LLM bịa → bỏ
        line = next((ln.strip() for ln in lines if key in _norm(ln)), ev.strip())
        out[slug] = JobSkill(jd_id=jd_id, skill_id=slug, level=level, confidence=conf,
                             source="llm", section="REQ" if level == "required" else "PREF",
                             evidence=line[:500], mention_count=1)  # fmt: skip
        if len(out) >= limit:
            break
    return list(out.values())


# ---- Tầng 3 ---------------------------------------------------------------------------------
@dataclass
class Tier3:
    client: GeminiClient | None
    store: LlmStore
    tax: object
    profile: Profile
    config: LlmConfig = field(default_factory=load_llm_config)
    calls: int = 0
    _last: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def needed(self, rows: list[JobSkill]) -> bool:
        return sum(1 for r in rows if r.level in LEVELS) < self.config.min_skills

    def extract(self, jd_id: str, text: str, rows: list[JobSkill]) -> tuple[list[JobSkill], dict]:
        """→ (kỹ năng LLM thêm, thông tin). status: not_needed · cache · called · unavailable ·
        over_budget · off."""
        t0 = time.perf_counter()
        if not self.needed(rows):
            return [], {"status": "not_needed"}
        if self.client is None:
            return [], {"status": "off"}
        cfg = self.config
        text = (text or "")[: cfg.max_input_chars]
        slugs, catalog = _catalog(self.tax)
        key = hashlib.sha256(f"{cfg.prompt_version}\n{text}".encode()).digest()
        # Kỹ năng Tầng 1+2 đã gắn bắt buộc/ưu tiên: giữ. Chỉ "mentioned" (nhắc ở mô tả, luật
        # rule_desc hạng 0): LLM được nâng mức nếu có câu trích (llm hạng 2 trong SOURCE_RANK).
        have = {r.skill_id for r in rows if r.level in LEVELS}

        def done(items, model, status, **extra):
            added = validate(items, text, slugs, have, jd_id, cfg.confidence, cfg.max_skills)
            return added, {"status": status, "model": model, "added": len(added),
                           "returned": len(items), "ms": round((time.perf_counter() - t0) * 1000),
                           **extra}  # fmt: skip

        for model in self.profile.models:
            hit = self.store.get(key, model)
            if hit is not None:
                self.store.usage(model, 0, 0, 0.0, True, round((time.perf_counter() - t0) * 1000))
                return done(hit, model, "cache")
        with self._lock:
            if self.profile.max_calls is not None and self.calls >= self.profile.max_calls:
                return [], {"status": "over_budget"}
            self.calls += 1
            wait = self._last + self.profile.min_interval_s - time.monotonic()
            if wait > 0:  # chạy nền: giãn lượt gọi cho vừa giới hạn mỗi phút của gói miễn phí
                time.sleep(wait)
            self._last = time.monotonic()
        prompt = build_prompt(text, catalog, cfg.max_skills)
        schema = response_schema(slugs)
        errors = []
        for model in self.profile.models:
            gen = cfg.generation.get(model) or {}
            t_call = time.perf_counter()
            try:
                items, u = self.client.generate(model, prompt, schema, gen, self.profile.timeout_s)
            except LlmError as e:
                errors.append(f"{model}:{e.code}")
                log.warning("Tầng 3 %s lỗi %s", model, e.code)
                continue
            self.store.put(key, model, items)
            self.store.usage(model, u["input"], u["output"],
                             cfg.cost(model, u["input"], u["output"]), False,
                             round((time.perf_counter() - t_call) * 1000))  # fmt: skip
            return done(items, model, "called", tokens=u)
        return [], {"status": "unavailable", "errors": errors,
                    "ms": round((time.perf_counter() - t0) * 1000)}  # fmt: skip


def from_env(tax, mode: str = "api", *, api_key: str | None = None, conninfo: str | None = None,
             conn=None, store: LlmStore | None = None) -> Tier3 | None:  # fmt: skip
    """Tầng 3 nếu có khóa (api_key hoặc LLM_API_KEY), không thì None (phễu dừng ở Tầng 2).
    mode: api (model nhanh, hết giờ ngắn) | batch (có model dự phòng, giới hạn lượt gọi)."""
    key = (api_key or os.environ.get("LLM_API_KEY", "")).strip()
    if not key:
        return None
    cfg = load_llm_config()
    if store is None:
        store = PgStore(conninfo=conninfo, conn=conn) if (conninfo or conn) else MemoryStore()
    profile = cfg.api if mode == "api" else cfg.batch
    return Tier3(GeminiClient(key, cfg.endpoint), store, tax, profile, cfg)
