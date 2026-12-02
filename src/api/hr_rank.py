"""POST /match/hr-rank (S6-T04, US-25): chấm toàn bộ CV đã parsed của một JD HR đúng một lần.

Dùng JWT của HR gọi:
  1. api.hr_get_rank_inputs(p_job_id) → JD + tối đa 50 CV parsed thuộc công ty HR.
  2. ranking.hr_rank.rank_hr_candidates(...) → điểm H, K/M/E/X, bảng 3 nhóm gap, tie-break ổn định.
  3. api.hr_save_rank_results(...) → lưu 1 app.match_requests(kind = 'hr_rank') + app.match_results.
FE sau đó chỉ đọc từ api.v_hr_ranked_candidates và cắt Top N ở client (không gọi lại API này).
"""

from __future__ import annotations

import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from api.auth import User, current_user
from api.match import _client, _ms, _taxonomy, limiter
from api.settings import Settings, get_settings
from api.supabase import SupabaseError
from ranking.hr_rank import ENGINE_PREFIX, rank_hr_candidates

log = logging.getLogger("api.hr_rank")
router = APIRouter()


class HrRankRequest(BaseModel):
    job_id: int = Field(gt=0)


def _run_hr_rank(request: Request, job_id: int, user: User, settings: Settings) -> dict:
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    t0 = time.perf_counter()
    if user.role not in ("hr", "admin"):
        raise HTTPException(
            403,
            {
                "error": "forbidden",
                "message_vi": "Chỉ tài khoản nhà tuyển dụng được chấm xếp hạng ứng viên.",
            },
        )

    with _client(request, settings, user) as sb:
        try:
            payload = sb.rpc("hr_get_rank_inputs", {"p_job_id": job_id})
        except SupabaseError as e:
            if e.code == "P0002":
                raise HTTPException(
                    404,
                    {"error": "job_not_found", "message_vi": "Không tìm thấy JD của công ty bạn."},
                ) from None
            if e.code == "42501" or e.status in (401, 403):
                raise HTTPException(
                    403,
                    {"error": "forbidden", "message_vi": "Bạn không có quyền chấm JD này."},
                ) from None
            raise HTTPException(502, {"error": "supabase_error"}) from None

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

        tax = _taxonomy(SKILLS_YAML, load_taxonomy)
        cv_cache = getattr(request.app.state, "cv_vectors", None)
        embedder = getattr(cv_cache, "_embedder", None) if cv_cache is not None else None
        embed_fn = embedder.embed if embedder is not None else None

        ranked, cfg = rank_hr_candidates(payload["job"], candidates, tax, embed_fn=embed_fn)
        latency_ms = int(round(_ms(t0)))
        engine_version = f"{ENGINE_PREFIX}+{cfg.version}"

        results_payload = [
            {
                "cv_id": c.cv_id,
                "score_h": c.score_h,
                "k": c.k,
                "m": c.m,
                "e": c.e,
                "x": c.x,
                "gap": c.gap,
                "explanation": c.explanation,
            }
            for c in ranked
        ]

        try:
            saved = sb.rpc(
                "hr_save_rank_results",
                {
                    "p_job_id": job_id,
                    "p_weights": cfg.weights,
                    "p_engine_version": engine_version,
                    "p_latency_ms": latency_ms,
                    "p_results": results_payload,
                },
            )
        except SupabaseError as e:
            if e.code == "P0002":
                raise HTTPException(404, {"error": "job_not_found"}) from None
            if e.code == "42501" or e.status in (401, 403):
                raise HTTPException(403, {"error": "forbidden"}) from None
            raise HTTPException(502, {"error": "save_failed"}) from None

    req_id = saved.get("request_id") if isinstance(saved, dict) else None
    ranked_count = (
        saved.get("ranked_count", len(ranked)) if isinstance(saved, dict) else len(ranked)
    )
    log.info(
        "hr_rank job_id=%s request_id=%s count=%s ms=%s",
        job_id,
        req_id,
        ranked_count,
        latency_ms,
    )
    return {
        "request_id": req_id,
        "job_id": job_id,
        "ranked_count": ranked_count,
        "engine_version": engine_version,
        "latency_ms": latency_ms,
    }


@router.post("/match/hr-rank")
async def hr_rank_endpoint(
    body: HrRankRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    if not limiter.check(user.id, settings.rate_limit_per_minute):
        raise HTTPException(429, {"error": "rate_limited"})
    return await run_in_threadpool(_run_hr_rank, request, body.job_id, user, settings)
