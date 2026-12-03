"""POST /explain (S7-D02, US-30): 2–3 câu "vì sao hợp + nên bổ sung gì" cho MỘT dòng kết quả đã
lưu (Top N, chấm 1 JD, HR xếp hạng). Lõi sinh + kiểm tra là S7-D01 (src/explain/).

    1. LRU trong RAM theo (người dùng, request_id, rank)          → trúng: trả ngay (lần 2)
    2. api.get_explain_input bằng JWT CỦA NGƯỜI GỌI (RPC tự kiểm quyền như RLS match_req_read):
       gap, điểm, số năm, cv_hash, jd_hash, audience (hr_rank → hr, còn lại → seeker)
    3. gap đã lưu → bảng bằng chứng (bỏ câu trích CV) → app.explanations (matcher_ro) → trúng: trả
    4. Explainer: Gemini → Guard → gọi lại → câu mẫu; chỉ câu LLM đạt mới vào cache

Người dùng chỉ gửi (request_id, rank), không gửi bảng hay gap: không xin được giải thích cho CV
người khác, không đầu độc được cache. Giới hạn lượt gọi Gemini (lượt trúng cache không tính):
mỗi người 10 / phút, cả server 12 / phút (gói miễn phí 15); vượt → câu mẫu, reason "busy".
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.auth import User, current_user
from api.cv import _RateLimiter
from api.match import _client
from api.ratelimit import BUCKET_EXPLAIN, check_limit
from api.settings import Settings, get_settings
from api.supabase import SupabaseError

log = logging.getLogger("api.explain")
router = APIRouter()

USER_LLM_PER_MIN = 10
SERVER_LLM_PER_MIN = 12
LRU_SIZE = 1024
LRU_TTL_S = 3600
user_limiter = _RateLimiter()
server_limiter = _RateLimiter()
request_limiter = _RateLimiter()
_LOCK = threading.Lock()


class ExplainIn(BaseModel):
    request_id: int = Field(gt=0)
    rank: int = Field(ge=1, le=200)
    # Đo cache DB (scripts/bench_explain.py): bỏ qua RAM, vẫn kiểm quyền qua RPC như thường
    bypass_memory: bool = False


class _Lru:
    def __init__(self, size: int = LRU_SIZE, ttl: float = LRU_TTL_S):
        self.size, self.ttl = size, ttl
        self._d: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._d.get(key)
            if hit is None:
                return None
            if time.monotonic() - hit[0] > self.ttl:
                del self._d[key]
                return None
            self._d.move_to_end(key)
            return hit[1]

    def put(self, key, value) -> None:
        with self._lock:
            self._d[key] = (time.monotonic(), value)
            self._d.move_to_end(key)
            while len(self._d) > self.size:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


lru = _Lru()


def _err(status: int, code: str, msg: str) -> HTTPException:
    return HTTPException(status, {"error": code, "message_vi": msg})


def parts(state, settings: Settings):
    """(tax, guard, gemini client | None, ExplainDB | MemoryExplainDB): nạp một lần."""
    with _LOCK:
        p = getattr(state, "explain_parts", None)
        if p is None:
            from explain.explainer import load_explain_config
            from explain.guard import Guard
            from explain.store import ExplainDB, MemoryExplainDB
            from skillkit.levels.pipeline import SKILLS_YAML
            from skillkit.llm.gateway import GeminiClient, load_llm_config
            from skillkit.matcher import SkillMatcher
            from skillkit.taxonomy import load_taxonomy

            tax = load_taxonomy(SKILLS_YAML)
            cfg = load_explain_config()
            llm = load_llm_config()
            client = (
                GeminiClient(settings.llm_api_key, llm.endpoint) if settings.llm_api_key else None
            )
            db = ExplainDB(settings.matcher_database_url) if settings.matcher_database_url else (
                MemoryExplainDB())  # fmt: skip
            p = state.explain_parts = (tax, Guard(SkillMatcher(tax), tax, cfg), client, db)
        return p


def _ms(t: float) -> float:
    return round((time.perf_counter() - t) * 1000, 1)


def _response(body: dict, timings: dict) -> JSONResponse:
    st = ", ".join(f"{k};dur={v}" for k, v in timings.items())
    return JSONResponse(body, headers={"Server-Timing": st})


@router.post("/explain")
def explain(
    body: ExplainIn,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    if user.role not in ("seeker", "hr", "admin"):
        raise _err(403, "forbidden", "Tài khoản không dùng được tính năng này.")
    retry = check_limit(
        request,
        settings,
        user,
        request_limiter,
        BUCKET_EXPLAIN,
        settings.match_rate_limit_per_minute * 3,
    )
    if retry is not None:
        exc = _err(429, "rate_limited", "Bạn xem giải thích quá nhanh, thử lại sau 1 phút.")
        exc.headers = {"Retry-After": str(retry)}
        raise exc

    key = (user.id, body.request_id, body.rank)
    hit = None if body.bypass_memory else lru.get(key)
    if hit is not None:
        timings["lru"] = timings["total"] = _ms(t0)
        return _response({**hit, "cached": True, "cache": "memory"}, timings)

    t = time.perf_counter()
    with _client(request, settings, user) as sb:
        try:
            inp = sb.rpc("get_explain_input", {"p_request_id": body.request_id,
                                               "p_rank": body.rank})  # fmt: skip
        except SupabaseError as e:
            if e.code == "P0002":
                raise _err(404, "not_found", "Không tìm thấy kết quả này.") from None
            if e.status in (401, 403) or e.code == "42501":
                raise _err(403, "forbidden", "Bạn không xem được kết quả này.") from None
            raise _err(502, "supabase_error", "Không đọc được kết quả, thử lại sau.") from None
    timings["rpc"] = _ms(t)
    if not isinstance(inp, dict) or inp.get("gap") is None:
        raise _err(409, "no_gap", "Kết quả này cũ, chưa có bảng kỹ năng để giải thích.")

    from explain.evidence import table_from_stored
    from explain.explainer import Explainer, load_explain_config
    from explain.store import RequestStore
    from ranking.components import load_ranker_config, required_years
    from skillkit.llm.gateway import load_llm_config

    tax, guard, client, db = parts(request.app.state, settings)
    cfg = load_explain_config()
    audience = "hr" if inp.get("audience") == "hr" else "seeker"
    need = required_years(_f(inp.get("years_exp_min")), inp.get("seniority"), load_ranker_config())
    table = table_from_stored(inp["gap"], job_title=inp.get("job_title") or "",
                              score=_f(inp.get("score")), cv_years=_f(inp.get("cv_years")),
                              required_years=need, tax=tax)  # fmt: skip
    store = RequestStore(db, bytes.fromhex(inp["cv_hash"]), bytes.fromhex(inp["jd_hash"]),
                         audience, cfg["prompt_version"])  # fmt: skip
    ex = Explainer(client, store, guard, cfg, load_llm_config())

    def may_call() -> bool:  # chỉ tính lượt khi thật sự gọi Gemini (trượt cache)
        return user_limiter.check(user.id, USER_LLM_PER_MIN) and server_limiter.check(
            "gemini", SERVER_LLM_PER_MIN
        )

    t = time.perf_counter()
    e = ex.explain(table, audience, allow_llm=may_call)
    timings["explain"] = _ms(t)
    out = {
        "request_id": body.request_id,
        "rank": body.rank,
        "audience": audience,
        "fit": e.fit,
        "improve": e.improve,
        "text": e.text,
        "source": e.source,
        "reason": e.reason,
        "model": e.model,
        "prompt_version": cfg["prompt_version"],
        "cached": e.source == "cache",
        "cache": "db" if e.source == "cache" else None,
    }
    if e.source in ("llm", "cache"):  # câu mẫu không nhớ: lần sau còn cơ hội có câu LLM
        lru.put(key, out)
    timings["total"] = _ms(t0)
    log.info("explain req=%s rank=%s audience=%s source=%s reason=%s ms=%s", body.request_id,
             body.rank, audience, e.source, e.reason, timings["total"])  # fmt: skip
    return _response(out, timings)


def _f(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None
