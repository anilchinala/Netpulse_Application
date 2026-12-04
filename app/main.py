"""FastAPI application setup, request tracing, and HTTP error handlers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from app.config import cors_origins
from app.db.models import create_tables
from app.logging_config import SAFE_IDENTIFIER, configure_logging, safe_device_id
from app.routes.auth import router as auth_router
from app.routes.devices import router
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DuplicateIPAddressError,
)

logger = structlog.get_logger("netpulse.http")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Configure logging and create database tables during application startup."""
    configure_logging()
    create_tables()
    yield


app = FastAPI(title="NetPulse", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
app.include_router(auth_router)
app.include_router(router)


@app.middleware("http")
async def trace_request(request: Request, call_next):
    """Trace each HTTP request, preserve a request ID, and log completion."""
    started = perf_counter()
    structlog.contextvars.clear_contextvars()
    supplied_id = request.headers.get("X-Request-ID", "")
    request_id = supplied_id if SAFE_IDENTIFIER.fullmatch(supplied_id) else uuid4().hex
    request.state.request_id = request_id
    structlog.contextvars.bind_contextvars(request_id=request_id)
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response
    except Exception as error:
        logger.exception("request_failed", error_type=type(error).__name__)
        raise
    finally:
        route = request.scope.get("route")
        logger.info(
            "request_completed",
            method=request.method,
            path=getattr(route, "path", request.url.path),
            status_code=status_code,
            duration_ms=round((perf_counter() - started) * 1000, 3),
        )
        structlog.contextvars.clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(
    request: Request, error: DeviceAlreadyExistsError
) -> JSONResponse:
    """Convert a duplicate-device domain error into a 409 response."""
    logger.warning(
        "domain_error",
        error_type=type(error).__name__,
        device_id=safe_device_id(error.device_id),
    )
    return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def request_validation_handler(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    """Return field-specific validation errors without echoing submitted values."""
    details = [
        {"loc": list(item["loc"]), "msg": item["msg"]} for item in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.exception_handler(DuplicateIPAddressError)
async def duplicate_ip_address_handler(
    request: Request, error: DuplicateIPAddressError
) -> JSONResponse:
    """Convert a duplicate-IP domain error into a 409 response."""
    logger.warning(
        "domain_error", error_type=type(error).__name__, ip_address=error.ip_address
    )
    return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(
    request: Request, error: DeviceNotFoundError
) -> JSONResponse:
    """Convert an unknown-device domain error into a 404 response."""
    logger.warning(
        "domain_error",
        error_type=type(error).__name__,
        device_id=safe_device_id(error.device_id),
    )
    return JSONResponse(status_code=404, content={"detail": str(error)})


@app.exception_handler(Exception)
async def unexpected_error_handler(
    request: Request, error: Exception
) -> PlainTextResponse:
    """Return a sanitized 500 response for unexpected application failures."""
    return PlainTextResponse(
        "Internal Server Error",
        status_code=500,
        headers={
            "X-Request-ID": getattr(request.state, "request_id", None) or uuid4().hex,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
        },
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Return a simple status payload for application health checks."""
    return {"status": "ok"}
