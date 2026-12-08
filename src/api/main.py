"""API đọc CV (S3-D05). Chạy: uvicorn api.main:app --host 0.0.0.0 --port $PORT

Khởi động: tạo nhóm tiến trình đọc CV và nạp sẵn mô hình (Presidio/spaCy, từ điển kỹ năng) để
request đầu không phải chờ. /health báo `warm` khi đã sẵn sàng.
"""

import logging
import threading
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated

import sentry_sdk
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.auth import User, current_user
from api.cv import router as cv_router
from api.cv_batch import router as cv_batch_router
from api.explain import router as explain_router
from api.hr_rank import router as hr_rank_router
from api.jd_parse import router as jd_parse_router
from api.match import router as match_router
from api.match_single import router as match_single_router
from api.metrics import MetricsMiddleware, MetricsRecorder
from api.observability import init_sentry, resolve_release
from api.settings import Settings, get_settings
from api.worker import ParsePool

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
init_sentry(get_settings())


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if not hasattr(app.state, "pool"):  # test có thể gắn sẵn pool riêng
        app.state.pool = ParsePool(settings.parse_workers, settings.parse_timeout_s)
    app.state.warm = False

    def warm() -> None:
        app.state.warm = app.state.pool.warm()

    threading.Thread(target=warm, daemon=True).start()  # không chặn cổng mở (Cloud Run/HF đợi)
    if not hasattr(app.state, "match_engine"):  # test có thể gắn sẵn kho tin giả
        setup_matcher(app, settings)
    if not hasattr(app.state, "explain_parts"):  # S7-D02: nạp từ điển + Guard, mở sẵn kết nối cache
        threading.Thread(target=warm_explain, args=(app, settings), daemon=True).start()
    if not hasattr(app.state, "metrics"):  # S4-T04; test gắn sẵn bộ ghi giả
        app.state.metrics = MetricsRecorder(settings.metrics_database_url)
    yield
    app.state.pool.close()
    app.state.metrics.close()


API_EMBED_TIMEOUT = 10.0
API_EMBED_RETRIES = 1


@lru_cache(maxsize=1)
def versions() -> dict:
    """Phiên bản công thức xếp hạng và prompt giải thích đang chạy (đọc config lúc khởi động):
    trước buổi UAT gọi /health là biết bản deploy đã có ranker/prompt mới chưa (S8)."""
    from explain.explainer import load_explain_config
    from ranking.components import load_ranker_config

    out = {"engine_version": None, "prompt_version": None}
    try:
        out["engine_version"] = load_ranker_config().version
    except Exception:  # noqa: BLE001 — /health không được lỗi vì config
        logging.getLogger("api").exception("đọc ranker_config lỗi")
    try:
        out["prompt_version"] = load_explain_config().get("prompt_version")
    except Exception:  # noqa: BLE001
        logging.getLogger("api").exception("đọc explain.yaml lỗi")
    return out


def setup_matcher(app: FastAPI, settings) -> None:
    """S4-D04: kho tin trong RAM (BM25 + ma trận vector) qua matcher_ro, nạp ở luồng nền ngay khi
    khởi động, dựng lại mỗi giờ. Chưa cấu hình MATCHER_DATABASE_URL thì /match/jobs trả 503."""
    if not settings.matcher_database_url:
        logging.getLogger("api").warning("chưa có MATCHER_DATABASE_URL: tắt /match/jobs")
        return
    from embedding.embedder import from_env
    from ranking.engine import MatcherDB
    from ranking.refresh import RefreshingIndex
    from ranking.semantic import CvVectorCache

    db = MatcherDB(settings.matcher_database_url)
    app.state.matcher_db = db
    from api.match import warm_rank

    def build():
        return warm_rank(db.build_snapshot())  # chỉ báo sẵn sàng sau khi đã làm nóng

    # S7-D04: mỗi giờ chỉ kiểm dấu vân tay kho (vài ms); dữ liệu không đổi thì không dựng lại
    app.state.match_engine = RefreshingIndex(build, settings.match_refresh_seconds,
                                             fingerprint=db.fingerprint)  # fmt: skip
    # Trong request: tệ nhất 2 lượt × 10 s + chờ 2 s ≈ 22 s, dưới timeout 30 s phía web (S8)
    embedder = from_env(timeout=API_EMBED_TIMEOUT, retries=API_EMBED_RETRIES)
    app.state.cv_vectors = CvVectorCache(embedder) if embedder is not None else None
    app.state.match_engine.peek()  # bắt đầu nạp ở luồng nền
    threading.Thread(target=db.warm, daemon=True).start()  # mở sẵn kết nối kiểm tin còn mở


def warm_explain(app: FastAPI, settings) -> None:
    from api.explain import parts

    try:
        parts(app.state, settings)[3].warm()
    except Exception:  # noqa: BLE001 — lượt /explain đầu tự nạp lại
        logging.getLogger("api").exception("nạp sẵn /explain lỗi")


app = FastAPI(title="Job Matching API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().origins,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Server-Timing"],  # web đọc thời gian từng bước (S4-H04, góp ý Demo 1)
)
app.add_middleware(MetricsMiddleware)  # thêm sau cùng = bọc ngoài cùng, đo cả thời gian CORS
app.include_router(cv_router)
app.include_router(match_router)
app.include_router(match_single_router)
app.include_router(hr_rank_router)
app.include_router(jd_parse_router)
app.include_router(cv_batch_router)
app.include_router(explain_router)


@app.exception_handler(HTTPException)
async def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    body = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


@app.get("/healthz")
def healthz(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> JSONResponse:
    """Health check nhẹ cho UptimeRobot / Better Stack (S7-T05): không gọi DB hay dịch vụ ngoài."""
    return JSONResponse(
        {
            "ok": True,
            "service": "api",
            "warm": bool(getattr(request.app.state, "warm", False)),
            "environment": settings.sentry_environment or "development",
            "release": resolve_release(settings),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/admin/debug-sentry")
def debug_sentry(
    user: Annotated[User, Depends(current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    """Phát lỗi thử có kiểm soát lên Sentry (S7-T05). Chỉ quản trị viên đang hoạt động được gọi."""
    if user.role != "admin" or user.account_status != "active":
        raise HTTPException(403, {"error": "forbidden"})
    event_id = sentry_sdk.capture_exception(RuntimeError("S7-T05 controlled API Sentry test error"))
    return {
        "ok": True,
        "sentry_enabled": bool(settings.sentry_dsn.strip()),
        "event_id": event_id,
        "release": resolve_release(settings),
    }


@app.get("/health")
def health(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    engine = getattr(request.app.state, "match_engine", None)
    snapshot = engine.peek() if engine is not None else None
    return {
        "status": "ok",
        "warm": bool(getattr(request.app.state, "warm", False)),
        **versions(),
        "release": resolve_release(settings),
        "matcher": None
        if engine is None
        else {
            "ready": snapshot is not None,
            "corpus_size": snapshot.corpus_size if snapshot else None,
            "load_seconds": round(snapshot.load_seconds, 1) if snapshot else None,
            "last_error": getattr(engine, "last_error", None),
            "refresh_skipped": getattr(engine, "skipped", 0),
        },
    }
