"""FastAPI application entrypoint."""

import logging

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

import xml.etree.ElementTree as ET

from app.api.routes_debug import router as debug_router
from app.api.routes_twilio import router as twilio_router
from app.core.config import settings
from app.core.dependencies import cleanup_llm, init_embedding_client, init_llm, init_rate_limiter, init_session_store
from app.core.logging import setup_logging
from app.core.log_utils import format_log_message, get_logger
from app.db.session import get_db, init_db
from app.mcp.tools_basic import register_basic_tools
from app.mcp.tools_restaurants import register_restaurant_tools

# Initialize logging before creating the app
setup_logging()
logger = get_logger(__name__)

# Create FastAPI app instance
app = FastAPI(
    title="GoodFoods WhatsApp Reservation Agent",
    description="Intelligent reservation agent for multi-branch restaurants",
    version="0.1.0",
)

# Wire up routers
app.include_router(debug_router)
app.include_router(twilio_router)


@app.on_event("startup")
async def startup_event():
    """Initialize application on startup."""
    logger.info("Starting application...")

    # Initialize database
    try:
        init_db()
        logger.info("Database initialization completed")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        if settings.APP_ENV == "production":
            raise

    # Register MCP tools
    try:
        register_basic_tools()
        register_restaurant_tools()
        logger.info("MCP tools registered (basic + restaurant tools)")
    except Exception as e:
        logger.error(f"Tool registration failed: {e}")
        if settings.APP_ENV == "production":
            raise

    # Initialize session store
    try:
        init_session_store()
        logger.info("Session store initialized")
    except Exception as e:
        logger.error(f"Session store initialization failed: {e}")
        if settings.APP_ENV == "production":
            raise

    # Initialize rate limiter
    try:
        init_rate_limiter()
        logger.info("Rate limiter initialized")
    except Exception as e:
        logger.error(f"Rate limiter initialization failed: {e}")
        if settings.APP_ENV == "production":
            raise

    # Initialize embedding client
    try:
        init_embedding_client()
        logger.info("Embedding client initialization completed")
    except Exception as e:
        logger.error(f"Embedding client initialization failed: {e}")
        if settings.APP_ENV == "production":
            raise

    # Initialize LLM client and orchestrator
    try:
        init_llm()
        logger.info("LLM client and orchestrator initialized")
    except Exception as e:
        logger.error(f"LLM initialization failed: {e}")
        if settings.APP_ENV == "production":
            raise


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on application shutdown."""
    logger.info("Shutting down application...")
    await cleanup_llm()
    logger.info("Cleanup completed")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok"}


@app.get("/health/db")
async def health_check_db(db: Session = Depends(get_db)):
    """
    Database health check endpoint.
    
    Executes a simple query to verify database connectivity.
    """
    try:
        result = db.execute(text("SELECT 1"))
        result.fetchone()
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        raise HTTPException(status_code=503, detail=f"Database connection failed: {str(e)}")


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTP exceptions (let FastAPI handle normally, but log)."""
    logger.warning(format_log_message(f"HTTP {exc.status_code}", path=request.url.path, detail=exc.detail))
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle request validation errors."""
    logger.warning(format_log_message("Validation error", path=request.url.path, errors=str(exc.errors())))
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": exc.errors()},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for unexpected errors."""
    logger.error(format_log_message("Unhandled exception", path=request.url.path, error=str(exc)), exc_info=True)

    # Check if this is a Twilio webhook (by path)
    if "/webhooks/twilio" in request.url.path:
        # Return TwiML for Twilio
        root = ET.Element("Response")
        message_elem = ET.SubElement(root, "Message")
        message_elem.text = "Sorry, something went wrong on our end. Please try again in a moment."
        xml_str = ET.tostring(root, encoding="unicode", method="xml")
        return PlainTextResponse(content=xml_str, media_type="application/xml", status_code=200)
    else:
        # Return JSON for other endpoints
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error"},
        )

