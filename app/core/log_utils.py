"""Logging utilities for structured logging and request correlation."""

import logging
import uuid
from contextvars import ContextVar
from typing import Optional

# Context variable for request ID (thread-safe)
_request_id: ContextVar[Optional[str]] = ContextVar("request_id", default=None)


def generate_request_id() -> str:
    """Generate a unique request ID (UUID4)."""
    return str(uuid.uuid4())


def set_request_id(request_id: str) -> None:
    """Set the current request ID in context."""
    _request_id.set(request_id)


def get_request_id() -> Optional[str]:
    """Get the current request ID from context."""
    return _request_id.get()


def get_logger(name: str) -> logging.Logger:
    """
    Get a module-level logger with request ID context.

    Args:
        name: Logger name (typically __name__)

    Returns:
        Logger instance
    """
    return logging.getLogger(name)


class RequestContextFilter(logging.Filter):
    """Logging filter that adds request_id to log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Add request_id to log record if available."""
        record.request_id = get_request_id() or "N/A"
        return True


def format_log_message(message: str, **context: str) -> str:
    """
    Format a log message with context fields.

    Args:
        message: Base log message
        **context: Additional context fields (e.g., phone_number, tool_name)

    Returns:
        Formatted message string
    """
    request_id = get_request_id() or "N/A"
    parts = [f"[req_id={request_id}]"]

    for key, value in context.items():
        if value:
            parts.append(f"{key}={value}")

    parts.append(message)
    return " ".join(parts)

