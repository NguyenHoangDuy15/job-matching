"""POST /match/single-jd (S5-D01, US-20): chấm độ khớp một CV với MỘT JD. Schema:
docs/api/match-single-jd.md.

Ba cách nhập (body do web S5-H01 dựng sẵn):
  JSON {cv_id, job_public_id}   tin có trên JobMatch → cùng đường Top N, cùng điểm
  JSON {cv_id, jd_text}         JD dán
  multipart {cv_id, file}       JD PDF / DOCX ≤ 5 MB (đọc chữ bằng cvparser.extract)
Kết quả ghi app.match_requests kind = seeker_single (api.save_single_match, migration 0022);
JD dán lưu thành tin user_paste chỉ người dán xem được.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from api.auth import User, current_user
from api.match import (
    NOTE,
    _client,
    _ms,
    _taxonomy,
    build_cv_input,
    cv_vectors,
    limiter,
    read_cv,
)
from api.settings import Settings, get_settings
from api.supabase import SupabaseError

log = logging.getLogger("api.match_single")
router = APIRouter()
_LOCK = threading.Lock()


class SingleJdJson(BaseModel):
    cv_id: uuid.UUID
    job_public_id: uuid.UUID | None = None
    jd_text: str | None = None


def _err(status: int, code: str, message_vi: str | None = None) -> HTTPException:
    body = {"error": code}
    if message_vi:
        body["message_vi"] = message_vi
    return HTTPException(status, body)


async def _read_body(request: Request, settings: Settings) -> tuple[uuid.UUID, dict]:
    """→ (cv_id, {"job_public_id"} | {"jd_text"} | {"file": bytes, "filename"})."""
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        try:
            cv_id = uuid.UUID(str(form.get("cv_id")))
        except ValueError:
            raise _err(400, "bad_input", "Thiếu hoặc sai cv_id.") from None
        if upload is None or not hasattr(upload, "read"):
            raise _err(400, "bad_input", "Chưa chọn file JD.")
        data = await upload.read(settings.max_cv_bytes + 1)
        if len(data) > settings.max_cv_bytes:
            raise _err(413, "file_too_large", "File JD vượt quá 5 MB.")
        return cv_id, {"file": data, "filename": upload.filename or "jd"}
    try:
        body = SingleJdJson.model_validate(json.loads(await request.body() or b"{}"))
    except (ValueError, ValidationError):
        raise _err(400, "bad_input", "Dữ liệu gửi lên không hợp lệ.") from None
    given = [k for k in ("job_public_id", "jd_text") if getattr(body, k)]
    if len(given) != 1:
        raise _err(400, "bad_input", "Cần đúng một trong: chọn tin, dán JD hoặc tải file.")
    if body.job_public_id:
        return body.cv_id, {"job_public_id": str(body.job_public_id)}
    return body.cv_id, {"jd_text": body.jd_text}


def _file_text(data: bytes, filename: str) -> str:
    from cvparser.extract import extract_document
    from cvparser.extract.errors import MESSAGES_VI, ErrorCode

    res = extract_document(data, filename=filename)
    if res.status == "failed":
        code = res.error.code
        msg = MESSAGES_VI.get(ErrorCode(code), "Không đọc được file JD.")
        msg = msg.replace("file CV", "file JD").replace("CV có vẻ", "File có vẻ")
        status = 413 if code == "too_large" else 422
        raise _err(status, code, msg)
    return res.text


def _labeler(state):
    """SkillLabeler dùng chung (cùng bộ gắn nhãn khi crawl), nạp một lần."""
    with _LOCK:
        lab = getattr(state, "single_labeler", None)
        if lab is None:
            from skillkit.levels.pipeline import SkillLabeler

            lab = state.single_labeler = SkillLabeler.default()
        return lab


def _analyzer(state):
    with _LOCK:
        a = getattr(state, "single_analyzer", None)
        if a is None:
            from retrieval.text import Analyzer

            a = state.single_analyzer = Analyzer()
        return a


def _single(request: Request, cv_id: uuid.UUID, src: dict, user: User, settings: Settings):
    from ranking.components import load_ranker_config
    from ranking.gap import build_gap
    from ranking.rank import SignalsCache, job_skill_names, signals, skill_rows
    from ranking.single import (
        JdError,
        _warn,
        prepare_jd,
        score_external,
        score_in_corpus,
        warnings_for,
    )
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    state = request.app.state
    holder = getattr(state, "match_engine", None)
    if holder is None:
        raise HTTPException(503, {"error": "matcher_not_configured"})
    snapshot = holder.peek()
    if snapshot is None:
        raise HTTPException(503, {"error": "engine_warming"})

    jd_raw, job_meta_row, in_corpus_id = None, None, None
    if "file" in src:
        t = time.perf_counter()
        jd_raw = _file_text(src["file"], src["filename"])
        timings["file"] = _ms(t)
    elif "jd_text" in src:
        jd_raw = src["jd_text"]
    else:
        pid = src["job_public_id"]
        in_corpus_id = next((j.id for j in snapshot.jobs.values() if j.public_id == pid), None)
        if in_corpus_id is None:  # tin đã đóng / hết hạn / chưa vào kho: chấm theo nội dung
            db = getattr(state, "matcher_db", None)
            lookup = getattr(db, "job_text", None)
            job_meta_row = lookup(pid) if lookup is not None else None
            if job_meta_row is None:
                raise HTTPException(404, {"error": "job_not_found"})
            from ranking.single import text_from_columns

            r = job_meta_row
            jd_raw = text_from_columns(r["title"], r["description"], r["requirements"],
                                       r["preferred"], r["jd_text"])  # fmt: skip

    with _client(request, settings, user) as sb:
        t = time.perf_counter()
        cache = getattr(state, "cv_vectors", None)
        try:
            cv = read_cv(sb, str(cv_id), getattr(cache, "model", None))
        except SupabaseError as e:
            if e.code == "P0002":
                raise HTTPException(404, {"error": "cv_not_found"}) from None
            if e.status in (401, 403) or e.code == "42501":
                raise HTTPException(401, {"error": "unauthorized"}) from None
            raise HTTPException(502, {"error": "supabase_error"}) from None
        timings["cv_read"] = _ms(t)
        if not cv or cv.get("parse_status") != "parsed":
            raise HTTPException(409, {"error": "cv_not_parsed"})
        try:
            vectors = cv_vectors(sb, cv, cache, timings)
        except Exception:  # Workers AI lỗi: vẫn chấm, E không xác định (như /match/jobs)
            log.exception("vector CV lỗi cv_id=%s", cv_id)
            vectors = None

        cfg = load_ranker_config()
        cv_input = build_cv_input(cv, vectors, cache)
        if getattr(state, "match_signals", None) is None:
            state.match_signals = SignalsCache()
        tax = _taxonomy(SKILLS_YAML, load_taxonomy)
        t = time.perf_counter()
        kw, sem = signals(snapshot, cv_input, state.match_signals)  # cùng cache với Top N
        timings["signals"] = _ms(t)

        jd = None
        t = time.perf_counter()
        if in_corpus_id is not None:
            scored = score_in_corpus(snapshot, in_corpus_id, cv_input, kw, sem, tax, cfg)
            job = snapshot.jobs[in_corpus_id]
        else:
            try:
                jd = prepare_jd(jd_raw or "", _labeler(state), tax, _analyzer(state))
            except JdError as e:
                raise _err(422, e.code, e.message_vi) from None
            timings["jd_prepare"] = _ms(t)
            embed = cache.vectors_for_texts if (cache is not None and vectors is not None) else None
            t = time.perf_counter()
            scored, _raw = score_external(snapshot, jd, cv_input, kw, sem, tax, cfg, embed)
            timings["jd_score"] = _ms(t)
            job = jd.as_meta()

        names = {**job_skill_names([job]), **cv_input.skill_names}
        t = time.perf_counter()
        if jd is not None:
            jd_evidence = jd.evidence
        else:
            lookup = getattr(state.matcher_db, "job_skill_evidence", None) if hasattr(
                state, "matcher_db") else None  # fmt: skip
            try:
                jd_evidence = lookup(job.id) if lookup else {}
            except Exception:  # noqa: BLE001 — thiếu đoạn trích JD không chặn kết quả
                log.exception("đọc đoạn trích JD lỗi job_id=%s", job.id)
                jd_evidence = {}
        g = build_gap(
            scored.match if scored else None,
            jd_evidence=jd_evidence,
            cv_skills=cv.get("skills") or [],
            cv_sections=cv.get("sections") or {},
            family_id=job.family_id,
            market=snapshot.market,
            tax=tax,
            names=names,
        )
        timings["gap"] = _ms(t)
        matched, missing = skill_rows(scored.match if scored else None, names)
        warns = warnings_for(jd, scored, bool(cv.get("profile_confirmed_at")))
        if job_meta_row is not None:
            warns.insert(0, _warn("job_closed"))
        comps = scored.combined.components if scored else {"K": None, "M": None, "E": None,
                                                           "X": None}  # fmt: skip
        result = {
            "score": scored.score if scored else 0.0,
            "components": {k: None if v is None else round(v, 4) for k, v in comps.items()},
            "weights_used": {k: round(v, 4) for k, v in scored.combined.weights_used.items()}
            if scored
            else {},
            "explanation": scored.explanation if scored else "Không đủ thông tin để chấm.",
            "skills_matched": matched,
            "skills_missing": missing,
            "gap": g,
        }
        latency_ms = int((time.perf_counter() - t0) * 1000)

        saved = None
        t = time.perf_counter()
        try:
            jd_payload = None
            if jd is not None:
                jd_payload = {
                    "title": jd.title, "text": jd.text, "sha256": jd.sha256,
                    "years_exp_min": jd.years_exp_min, "seniority": jd.seniority,
                    "work_mode": jd.work_mode, **{k: v for k, v in jd.sections.items() if v},
                }  # fmt: skip
            corpus_job = in_corpus_id or (job_meta_row or {}).get("id")
            saved = sb.rpc("save_single_match", {
                "p_cv_id": str(cv_id),
                "p_job_id": corpus_job if jd is None or job_meta_row else None,
                "p_jd": None if (jd is None or job_meta_row) else jd_payload,
                "p_weights": cfg.weights, "p_engine_version": cfg.version,
                "p_corpus_size": snapshot.corpus_size, "p_latency_ms": latency_ms,
                "p_result": {"score": result["score"], "k": comps["K"], "m": comps["M"],
                             "e": comps["E"], "x": comps["X"], "gap": g,
                             "explanation": result["explanation"]},
            })  # fmt: skip
        except SupabaseError as e:  # không ghi được lịch sử: vẫn trả kết quả
            log.warning("save_single_match lỗi cv_id=%s code=%s", cv_id, e.code)
        timings["save"] = _ms(t)

    meta = snapshot.jobs.get(in_corpus_id) if in_corpus_id else None
    source = "job" if (in_corpus_id or job_meta_row) else ("file" if "file" in src else "text")
    timings["total"] = _ms(t0)
    log.info("single cv_id=%s source=%s score=%s latency_ms=%s timings=%s",
             cv_id, source, result["score"], latency_ms, timings)  # fmt: skip
    return timings, {
        "request_id": (saved or {}).get("request_id"),
        "cv_id": str(cv_id),
        "source": source,
        "job": {
            "public_id": (saved or {}).get("job_public_id")
            or (meta.public_id if meta else None)
            or (job_meta_row or {}).get("public_id"),
            "origin": "crawled" if source == "job" else "user_paste",
            "title": job_meta_row["title"] if job_meta_row else job.title,
            "company": meta.company if meta else (job_meta_row or {}).get("company"),
            "provinces": list(meta.province_names) if meta else [],
            "work_mode": job.work_mode,
            "seniority": job.seniority,
            "years_exp_min": job.years_exp_min,
            "valid_through": (
                meta.valid_through.isoformat() if meta and meta.valid_through else None
            ),  # fmt: skip
            "apply_url": meta.apply_url if meta else (job_meta_row or {}).get("apply_url"),
            "in_corpus": in_corpus_id is not None,
        },
        **result,
        "warnings": warns,
        "engine_version": cfg.version,
        "corpus_size": snapshot.corpus_size,
        "latency_ms": latency_ms,
        "scored_at": datetime.now(ZoneInfo(settings.timezone)).isoformat(timespec="seconds"),
        "note": NOTE,
    }


@router.post("/match/single-jd")
async def match_single_jd(
    request: Request,
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    if not limiter.check(user.id, settings.match_rate_limit_per_minute):
        raise HTTPException(429, {"error": "rate_limited"})
    cv_id, src = await _read_body(request, settings)
    timings, payload = await run_in_threadpool(_single, request, cv_id, src, user, settings)
    header = ", ".join(f"{k};dur={v}" for k, v in timings.items())
    return JSONResponse(payload, headers={"Server-Timing": header})
