"""FastAPI application entrypoint with Swagger docs, CORS, and structured logging."""

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.db.seed import seed_reference_data
from app.db.session import get_session_factory

logger = logging.getLogger("aurum.http")

OPENAPI_TAGS = [
    {"name": "Health", "description": "Service and database readiness checks."},
    {"name": "Sources", "description": "External market, macro, news, and alert provider status."},
    {"name": "Market", "description": "International and Indian bullion prices and history."},
    {"name": "Predictions", "description": "Prediction audit ledger and latest forecasts."},
    {"name": "Macro", "description": "FED, RBI, CPI, PCE, yields, and economic occurrences."},
    {"name": "News", "description": "Source-verified news headlines and FinBERT sentiment."},
    {"name": "Models", "description": "Walk-forward backtesting and live accuracy metrics."},
    {"name": "Alerts", "description": "User-owned alert rules and Telegram notifications."},
    {"name": "Operations", "description": "Authenticated ingestion, forecasting & backtest runs."},
]


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize structured logging and seed reference metadata when DB is configured."""
    configure_logging()
    settings = get_settings()
    if settings.database_url:
        try:
            factory = get_session_factory()
            async with factory() as session:
                await seed_reference_data(session)
        except Exception as exc:
            logger.warning("Reference seed skipped on startup: %s", exc)
    yield


def create_app() -> FastAPI:
    """Build configured FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "AI-powered Gold and Silver Market Intelligence Platform supporting "
            "International and Indian markets."
        ),
        openapi_tags=OPENAPI_TAGS,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def structured_request_logging(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = req_id
        logger.info(
            "HTTP request completed",
            extra={
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    app.include_router(api_v1_router)
    return app


app = create_app()
