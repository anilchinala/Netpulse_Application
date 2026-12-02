import logging
import re
import sys
import traceback
from pathlib import Path
from typing import Any

import structlog


SENSITIVE_FIELDS = {"password", "token", "api_key", "authorization", "secret"}
SAFE_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


class SafeBoundLogger(structlog.stdlib.BoundLogger):
    def exception(self, event: str, *args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("exc_info", True)
        return self.error(event, *args, **kwargs)


def safe_device_id(device_id: str | None) -> str:
    if device_id is not None and SAFE_IDENTIFIER.fullmatch(device_id):
        return device_id
    return "[redacted]"


def redact_sensitive_fields(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    for key in event_dict:
        if isinstance(key, str) and key.lower() in SENSITIVE_FIELDS:
            event_dict[key] = "***"
    return event_dict


def safe_exception_trace(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    exc_info = event_dict.pop("exc_info", None)
    if exc_info:
        trace = exc_info[2] if isinstance(exc_info, tuple) else sys.exc_info()[2]
        event_dict["stack_trace"] = [
            {"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
            for frame in traceback.extract_tb(trace)
        ] if trace is not None else []
    return event_dict


def configure_logging() -> None:
    logger = logging.getLogger("netpulse")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not any(getattr(handler, "_netpulse_handler", False) for handler in logger.handlers):
        handler = logging.StreamHandler(sys.__stderr__)
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler._netpulse_handler = True
        logger.addHandler(handler)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            safe_exception_trace,
            redact_sensitive_fields,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=SafeBoundLogger,
        cache_logger_on_first_use=True,
    )