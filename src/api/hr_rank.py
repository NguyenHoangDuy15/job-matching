"""POST /match/hr-rank (S6-T04 → S6-D01, US-25): chấm toàn bộ CV đã parsed của một JD HR một lần,
bằng CÙNG engine phía ứng viên (K/E phân vị theo kho tin đang mở).

Dùng JWT của HR gọi:
  1. api.hr_get_rank_inputs(p_job_id) → JD (cột section + kỹ năng đã duyệt) + tối đa 50 CV parsed
     thuộc công ty HR (hồ sơ, đoạn + vector đã lưu).
  2. Kho tin trong RAM (`match_engine`, như /match/jobs) → ranking.hr_rank.rank_hr_candidates:
     JD chấm như JD dán ở /match/single-jd → cùng cặp CV–JD ra cùng điểm với phía ứng viên.
  3. api.hr_save_rank_results(...) → 1 app.match_requests(kind='hr_rank', corpus_size = số tin
     trong kho dùng tính phân vị) + app.match_results.
FE sau đó chỉ đọc api.v_hr_ranked_candidates (hoặc api.hr_ranked_top: Top N + lọc bằng SQL) và
không gọi lại API này khi đổi N / bộ lọc. Gọi lại mà JD, CV, engine và ngày kho tin không đổi → trả
lại lần chấm cũ (`cached: true`, S6-D02); `force: true` để chấm lại.
"""

from __future__ import annotations

import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.auth import User, current_user
from api.jd_input import analyzer as _analyzer
from api.match import _client, _ms, _taxonomy, limiter
from api.ratelimit import BUCKET_HR_RANK, aenforce
from api.settings import Settings, get_settings
from api.supabase import SupabaseError

log = logging.getLogger("api.hr_rank")
router = APIRouter()


class HrRankRequest(BaseModel):
    job_id: int = Field(gt=0)
    force: bool = False  # True: chấm lại dù đầu vào không đổi (S6-D02)


def _corpus_day(snapshot) -> str:
    """Ngày (giờ VN) dựng kho tin: một phần dấu vân tay, kết quả dùng lại tối đa trong ngày."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return (
        datetime.fromtimestamp(snapshot.built_at, ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
    )


def _rpc_error(e: SupabaseError, default: str) -> HTTPException:
    if e.code == "P0002":
        return HTTPException(
            404, {"error": "job_not_found", "message_vi": "Không tìm thấy JD của công ty bạn."}
        )
    if e.code == "42501" or e.status in (401, 403):
        return HTTPException(
            403, {"error": "forbidden", "message_vi": "Bạn không có quyền chấm JD này."}
        )
    return HTTPException(502, {"error": default})


def _run_hr_rank(
    request: Request, job_id: int, user: User, settings: Settings, force: bool = False
) -> tuple[dict, dict]:
    from ranking.components import load_ranker_config
    from ranking.hr_rank import (
        ENGINE_PREFIX,
        input_fingerprint,
        rank_hr_candidates,
        resolve_cv_vectors,
    )
    from ranking.rank import SignalsCache
    from ranking.single import prepare_hr_job
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    if user.role not in ("hr", "admin"):
        raise HTTPException(
            403,
            {
                "error": "forbidden",
                "message_vi": "Chỉ tài khoản nhà tuyển dụng được chấm xếp hạng ứng viên.",
            },
        )
    state = request.app.state
    holder = getattr(state, "match_engine", None)
    if holder is None:
        raise HTTPException(503, {"error": "matcher_not_configured"})
    snapshot = holder.peek()
    if snapshot is None:  # kho tin đang nạp: chưa có thang phân vị K/E
        raise HTTPException(
            503,
            {"error": "engine_warming", "message_vi": "Hệ thống đang nạp kho tin, thử lại sau."},
        )

    with _client(request, settings, user) as sb:
        t = time.perf_counter()
        try:
            payload = sb.rpc("hr_get_rank_inputs", {"p_job_id": job_id})
        except SupabaseError as e:
            raise _rpc_error(e, "supabase_error") from None
        timings["inputs"] = _ms(t)
        if not isinstance(payload, dict) or not payload.get("job"):
            raise HTTPException(404, {"error": "job_not_found"})
        candidates = payload.get("candidates") or []
        if not candidates:
            raise HTTPException(
                422,
                {
                    "error": "no_parsed_cvs",
                    "message_vi": "Chưa có CV nào xử lý xong (parsed) cho JD này để xếp hạng.",
                },
            )

        # S6-D02: JD, CV, engine và ngày kho tin không đổi → trả lại lần chấm cũ, không chấm lại
        engine_version = f"{ENGINE_PREFIX}+{load_ranker_config().version}"
        input_hash = input_fingerprint(payload["job"], candidates, engine_version,
                                       _corpus_day(snapshot))  # fmt: skip
        last = payload.get("last_rank") or {}
        if not force and last.get("request_id") and last.get("input_hash") == input_hash:
            timings["total"] = _ms(t0)
            log.info("hr_rank job_id=%s cached request_id=%s", job_id, last["request_id"])
            return timings, {
                "request_id": last["request_id"],
                "job_id": job_id,
                "ranked_count": last.get("ranked_count") or len(candidates),
                "engine_version": last.get("engine_version") or engine_version,
                "corpus_size": last.get("corpus_size"),
                "latency_ms": int(round(_ms(t0))),
                "cached": True,
                "ranked_at": last.get("ranked_at"),
            }

        tax = _taxonomy(SKILLS_YAML, load_taxonomy)
        t = time.perf_counter()
        jd = prepare_hr_job(payload["job"], tax, _analyzer(state))
        timings["jd_prepare"] = _ms(t)

        cache = getattr(state, "cv_vectors", None)  # CvVectorCache (Workers AI), None nếu tắt
        embedder = getattr(cache, "embedder", None)
        t = time.perf_counter()
        vectors, vstats = resolve_cv_vectors(
            candidates, getattr(cache, "model", None), embedder.embed if embedder else None
        )
        timings["cv_vectors"] = _ms(t)
        if getattr(state, "match_signals", None) is None:
            state.match_signals = SignalsCache()
        ranked, cfg = rank_hr_candidates(
            snapshot, jd, candidates, tax,
            vectors=vectors, vectors_model=getattr(cache, "model", None),
            embed=cache.vectors_for_texts if cache is not None else None,
            cache=state.match_signals, timings=timings,
        )  # fmt: skip
        latency_ms = int(round(_ms(t0)))

        results_payload = [
            {"cv_id": c.cv_id, "score_h": c.score_h, "k": c.k, "m": c.m, "e": c.e, "x": c.x,
             "gap": c.gap, "explanation": c.explanation}
            for c in ranked
        ]  # fmt: skip
        t = time.perf_counter()
        try:
            saved = sb.rpc(
                "hr_save_rank_results",
                {
                    "p_job_id": job_id,
                    "p_weights": cfg.weights,
                    "p_engine_version": engine_version,
                    "p_latency_ms": latency_ms,
                    "p_results": results_payload,
                    "p_corpus_size": snapshot.corpus_size,
                    "p_input_hash": input_hash,
                },
            )
        except SupabaseError as e:
            raise _rpc_error(e, "save_failed") from None
        timings["save"] = _ms(t)

    timings["total"] = _ms(t0)
    req_id = saved.get("request_id") if isinstance(saved, dict) else None
    ranked_count = (
        saved.get("ranked_count", len(ranked)) if isinstance(saved, dict) else len(ranked)
    )
    log.info("hr_rank job_id=%s request_id=%s count=%s corpus=%s vectors=%s timings=%s",
             job_id, req_id, ranked_count, snapshot.corpus_size, vstats, timings)  # fmt: skip
    return timings, {
        "request_id": req_id,
        "job_id": job_id,
        "ranked_count": ranked_count,
        "engine_version": engine_version,
        "corpus_size": snapshot.corpus_size,
        "latency_ms": latency_ms,
        "cached": False,
    }


@router.post("/match/hr-rank")
async def hr_rank_endpoint(
    body: HrRankRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    await aenforce(request, settings, user, limiter, BUCKET_HR_RANK, settings.rate_limit_per_minute)
    timings, payload = await run_in_threadpool(
        _run_hr_rank, request, body.job_id, user, settings, body.force
    )
    header = ", ".join(f"{k};dur={v}" for k, v in timings.items())
    return JSONResponse(payload, headers={"Server-Timing": header})
