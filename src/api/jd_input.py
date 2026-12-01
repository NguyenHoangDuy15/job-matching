"""Đọc JD dùng chung cho /match/single-jd (S5-D01) và /jd/parse (S5-D03): lỗi có message_vi, file
PDF / DOCX ≤ 5 MB → chữ, bộ gắn kỹ năng và bộ tách từ nạp một lần cho cả tiến trình."""

from __future__ import annotations

import threading

from fastapi import HTTPException

from api.settings import Settings

_LOCK = threading.Lock()


def err(status: int, code: str, message_vi: str | None = None) -> HTTPException:
    body = {"error": code}
    if message_vi:
        body["message_vi"] = message_vi
    return HTTPException(status, body)


async def read_upload(upload, settings: Settings) -> dict:
    """UploadFile của form → {"file": bytes, "filename"}; > 5 MB → 413."""
    if upload is None or not hasattr(upload, "read"):
        raise err(400, "bad_input", "Chưa chọn file JD.")
    data = await upload.read(settings.max_cv_bytes + 1)
    if len(data) > settings.max_cv_bytes:
        raise err(413, "file_too_large", "File JD vượt quá 5 MB.")
    return {"file": data, "filename": upload.filename or "jd"}


def file_text(data: bytes, filename: str) -> str:
    from cvparser.extract import extract_document
    from cvparser.extract.errors import MESSAGES_VI, ErrorCode

    res = extract_document(data, filename=filename)
    if res.status == "failed":
        code = res.error.code
        msg = MESSAGES_VI.get(ErrorCode(code), "Không đọc được file JD.")
        msg = msg.replace("file CV", "file JD").replace("CV có vẻ", "File có vẻ")
        status = 413 if code == "too_large" else 422
        raise err(status, code, msg)
    return res.text


def labeler(state, settings: Settings | None = None):
    """SkillLabeler dùng chung (cùng bộ gắn nhãn khi crawl), nạp một lần. Có LLM_API_KEY thì gắn
    Tầng 3 (S5-D04, chế độ api: model nhanh, hết giờ 6 giây); cache / chi phí ghi qua matcher_ro."""
    with _LOCK:
        lab = getattr(state, "single_labeler", None)
        if lab is None:
            from skillkit.levels.pipeline import SkillLabeler

            lab = SkillLabeler.default()
            if settings is not None and settings.llm_api_key:
                from skillkit.llm.gateway import from_env

                lab.tier3 = from_env(lab.taxonomy, "api", api_key=settings.llm_api_key,
                                     conninfo=settings.matcher_database_url or None)  # fmt: skip
            state.single_labeler = lab
        return lab


def analyzer(state):
    with _LOCK:
        a = getattr(state, "single_analyzer", None)
        if a is None:
            from retrieval.text import Analyzer

            a = state.single_analyzer = Analyzer()
        return a
