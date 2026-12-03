"""Request correlation and application logging.

The trace id lives in a ``ContextVar`` so concurrent async requests keep
separate correlation values.  Background jobs must explicitly restore the
value from their task payload before doing work.
"""

from __future__ import annotations

import json
import re
import sys
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

from loguru import logger

from .config import settings


TRACE_ID_HEADER = "X-Trace-ID"
_TRACE_ID = ContextVar("trace_id", default="")
_TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_configured = False


def new_trace_id() -> str:
    return uuid4().hex


def normalize_trace_id(trace_id: str | None) -> str | None:
    if trace_id is None:
        return None
    value = trace_id.strip()
    return value if _TRACE_ID_PATTERN.fullmatch(value) else None


def get_trace_id() -> str:
    """Return the current trace id, or ``-`` for logs outside a request."""
    return _TRACE_ID.get() or "-"


def ensure_trace_id(trace_id: str | None = None) -> str:
    """Return an existing id or create one for a top-level operation."""
    if trace_id is not None:
        value = normalize_trace_id(trace_id) or new_trace_id()
    else:
        value = normalize_trace_id(_TRACE_ID.get()) or new_trace_id()
    _TRACE_ID.set(value)
    return value


def compact_for_log(value: object, max_chars: int = 8000) -> str:
    """Serialize a debug payload without allowing it to flood the log file."""
    try:
        rendered = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        rendered = str(value)
    if len(rendered) <= max_chars:
        return rendered
    omitted = len(rendered) - max_chars
    return f"{rendered[:max_chars]}...[truncated {omitted} chars]"


class TraceContext:
    """Synchronous context manager for binding a trace id to one operation."""

    def __init__(self, trace_id: str | None = None) -> None:
        self.requested_trace_id = trace_id
        self._token = None
        self.trace_id = ""

    def __enter__(self) -> str:
        if self.requested_trace_id is not None:
            self.trace_id = normalize_trace_id(self.requested_trace_id) or new_trace_id()
        else:
            self.trace_id = normalize_trace_id(_TRACE_ID.get()) or new_trace_id()
        self._token = _TRACE_ID.set(self.trace_id)
        return self.trace_id

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        if self._token is not None:
            _TRACE_ID.reset(self._token)


def trace_context(trace_id: str | None = None) -> TraceContext:
    """Create a context manager that temporarily binds a trace id."""
    return TraceContext(trace_id)


def _patch_record(record: dict) -> None:
    record["extra"].setdefault("trace_id", get_trace_id())


def configure_logging() -> None:
    """Configure console and rolling file sinks once per process."""
    global _configured
    if _configured:
        return

    log_dir = Path(settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / settings.log_file
    log_format = (
        "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level:<8} | "
        "trace_id={extra[trace_id]} | process={process.id} | "
        "{name}:{function}:{line} - {message}"
    )

    logger.remove()
    logger.configure(patcher=_patch_record)
    logger.add(
        sys.stderr,
        level=settings.log_level,
        format=log_format,
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )
    logger.add(
        str(log_file),
        level=settings.log_level,
        format=log_format,
        rotation=settings.log_rotation,
        retention=settings.log_retention,
        compression=settings.log_compression or None,
        encoding="utf-8",
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )
    _configured = True


__all__ = [
    "TRACE_ID_HEADER",
    "TraceContext",
    "configure_logging",
    "compact_for_log",
    "ensure_trace_id",
    "get_trace_id",
    "logger",
    "new_trace_id",
    "normalize_trace_id",
    "trace_context",
]
