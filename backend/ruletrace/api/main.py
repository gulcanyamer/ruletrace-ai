"""FastAPI application factory."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ruletrace import __version__
from ruletrace.api.routers import analysis, documents, system
from ruletrace.api.static import ExportedFrontend
from ruletrace.config import Settings, get_settings
from ruletrace.errors import RuleTraceError
from ruletrace.logging_config import configure_logging, log_event
from ruletrace.services import RuleTraceService

logger = logging.getLogger("ruletrace.api")


def create_app(
    settings: Settings | None = None, service: RuleTraceService | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = service or RuleTraceService(settings)
        app.state.service.startup()
        yield

    app = FastAPI(
        title="RuleTrace AI API",
        version=__version__,
        description="Evidence-based document and policy analysis: hybrid retrieval, cited answers, "
        "policy conflict detection, version comparison and scenario checks.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        log_event(
            logger,
            "request",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            ms=round((time.perf_counter() - started) * 1000, 1),
        )
        return response

    @app.exception_handler(RuleTraceError)
    async def domain_error(_: Request, exc: RuleTraceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content={"error": exc.code, "message": exc.message}
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
        return JSONResponse(
            status_code=422, content={"error": "validation_failed", "message": "; ".join(details)}
        )

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={
                "error": "internal_error",
                "message": "An unexpected error occurred. See server logs.",
            },
        )

    app.include_router(system.router)
    app.include_router(documents.router)
    app.include_router(analysis.router)
    if settings.static_dir:  # mounted last so API routes and /docs take precedence
        app.mount("/", ExportedFrontend(directory=settings.static_dir, html=True), name="frontend")
    return app


app = create_app() if __name__ != "__main__" else None  # used by `uvicorn ruletrace.api.main:app`
