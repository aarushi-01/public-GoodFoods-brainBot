"""Logging configuration for the application."""

import logging
import sys
from typing import Optional

from app.core.config import settings
from app.core.log_utils import RequestContextFilter


def setup_logging(log_level: Optional[str] = None) -> None:
    """
    Configure application-wide logging.
    
    Sets up structured logging with level, message, and module information.
    Log level can be overridden via parameter, otherwise uses APP_ENV to determine.
    """
    # Determine log level
    if log_level:
        level = getattr(logging, log_level.upper(), logging.INFO)
    elif settings.APP_ENV == "production":
        level = logging.WARNING
    elif settings.APP_ENV == "development":
        level = logging.DEBUG
    else:
        level = logging.INFO

    # Configure root logger with request ID filter
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestContextFilter())

    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - [req_id=%(request_id)s] - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[handler],
        force=True,  # Override any existing configuration
    )

    # Set specific logger levels
    logging.getLogger("uvicorn").setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

