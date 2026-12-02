from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app.db.models import create_tables
from app.logging_config import SAFE_IDENTIFIER, configure_logging, safe_device_id
from app.routes.devices import router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError

logger = structlog.get_logger("netpulse.http")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    create_tables()
    yield


app = FastAPI(title="NetPulse", lifespan=lifespan)
app.include_router(router)


@app.middleware("http")
async def trace_request(request: Request, call_next):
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
        return response
    except Exception as error:
        logger.exception("request_failed", error_type=type(error).__name__)
        raise
    finally:
        route = request.scope.get("route")
        logger.info("request_completed", method=request.method,
                    path=getattr(route, "path", request.url.path), status_code=status_code,
                    duration_ms=round((perf_counter() - started) * 1000, 3))
        structlog.contextvars.clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(request: Request, error: DeviceAlreadyExistsError) -> JSONResponse:
    logger.warning("domain_error", error_type=type(error).__name__, device_id=safe_device_id(error.device_id))
    return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(request: Request, error: DeviceNotFoundError) -> JSONResponse:
    logger.warning("domain_error", error_type=type(error).__name__, device_id=safe_device_id(error.device_id))
    return JSONResponse(status_code=404, content={"detail": str(error)})


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, error: Exception) -> PlainTextResponse:
    return PlainTextResponse("Internal Server Error", status_code=500,
                             headers={"X-Request-ID": getattr(request.state, "request_id", None) or uuid4().hex})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}