"""POST /jd/parse (S5-D03, US-23): HR dán / tải JD → kỹ năng bắt buộc / ưu tiên, số năm kinh
nghiệm, cấp bậc để chỉnh rồi lưu (S5-T05). Schema: docs/api/jd-parse.md.

  JSON {jd_text}       JD dán (200–20.000 ký tự)
  multipart {file}     JD PDF / DOCX ≤ 5 MB
Chỉ HR / admin đang hoạt động. Không ghi DB, không gọi mạng: AC "≤ 10 giây" (đo ~30 ms / JD).
Bộ gắn kỹ năng (~190 MB) nạp ở lượt gọi đầu (~1,3 giây), KHÔNG nạp lúc khởi động: Render 512 MB.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from api.auth import User, current_user
from api.jd_input import analyzer, err, file_text, labeler, read_upload
from api.match import _ms, _taxonomy, limiter
from api.ratelimit import BUCKET_JD_PARSE, aenforce
from api.settings import Settings, get_settings

router = APIRouter()
ROLES = ("hr", "admin")


class JdParseJson(BaseModel):
    jd_text: str


async def _read_body(request: Request, settings: Settings) -> dict:
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        form = await request.form()
        return await read_upload(form.get("file"), settings)
    try:
        body = JdParseJson.model_validate(json.loads(await request.body() or b"{}"))
    except (ValueError, ValidationError):
        raise err(400, "bad_input", "Cần dán nội dung JD (jd_text) hoặc tải file.") from None
    return {"jd_text": body.jd_text}


def _parse(request: Request, src: dict, settings: Settings) -> tuple[dict, dict]:
    from ranking.jd_parse import parse_jd
    from ranking.single import JdError
    from skillkit.levels.pipeline import SKILLS_YAML
    from skillkit.taxonomy import load_taxonomy

    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    if "file" in src:
        t = time.perf_counter()
        text = file_text(src["file"], src["filename"])
        timings["file"] = _ms(t)
    else:
        text = src["jd_text"]
    state = request.app.state
    lab = labeler(state, settings)
    tax = _taxonomy(SKILLS_YAML, load_taxonomy)
    t = time.perf_counter()
    try:
        result = parse_jd(text, lab, tax, analyzer(state))
    except JdError as e:
        raise err(422, e.code, e.message_vi) from None
    timings["parse"] = _ms(t)
    timings["total"] = _ms(t0)
    payload = {
        "source": "file" if "file" in src else "text",
        "filename": src.get("filename"),
        **result,
        "parser_version": lab.model_version,
        "latency_ms": timings["total"],
        "parsed_at": datetime.now(ZoneInfo(settings.timezone)).isoformat(timespec="seconds"),
    }
    return timings, payload


@router.post("/jd/parse")
async def jd_parse(
    request: Request,
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    if user.role not in ROLES:  # tài khoản bị khóa / chờ duyệt đã bị chặn ở verify_token
        raise err(403, "forbidden", "Chỉ tài khoản nhà tuyển dụng mới dùng được chức năng này.")
    await aenforce(
        request, settings, user, limiter, BUCKET_JD_PARSE, settings.match_rate_limit_per_minute
    )
    src = await _read_body(request, settings)
    timings, payload = await run_in_threadpool(_parse, request, src, settings)
    header = ", ".join(f"{k};dur={v}" for k, v in timings.items())
    return JSONResponse(payload, headers={"Server-Timing": header})
