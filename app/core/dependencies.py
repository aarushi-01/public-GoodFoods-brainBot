"""Application-wide dependencies (singletons)."""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

from app.core.config import settings
from app.core.rate_limit import SimpleRateLimiter
from app.core.session import InMemorySessionStore, SessionStore
from app.llm.client import LlamaClient
from app.llm.client_gemini import GeminiClient
from app.llm.client_local import LocalLlamaClient
from app.llm.embeddings import EmbeddingClient
from app.llm.orchestrator import ConversationOrchestrator
from app.mcp.registry import tool_registry

# Global instances (initialized on startup)
_llm_client: Optional[LlamaClient | LocalLlamaClient | GeminiClient] = None
_orchestrator: Optional[ConversationOrchestrator] = None
_session_store: Optional[SessionStore] = None
_embedding_client: Optional[EmbeddingClient] = None
_rate_limiter: Optional[SimpleRateLimiter] = None


def get_llm_client() -> LlamaClient | LocalLlamaClient | GeminiClient:
    """Get the global LLM client instance."""
    if _llm_client is None:
        raise RuntimeError("LLM client not initialized. Call init_llm() first.")
    return _llm_client


def get_orchestrator() -> ConversationOrchestrator:
    """Get the global orchestrator instance."""
    if _orchestrator is None:
        raise RuntimeError("Orchestrator not initialized. Call init_llm() first.")
    return _orchestrator


def init_llm() -> None:
    """Initialize LLM client and orchestrator."""
    global _llm_client, _orchestrator

    if settings.GEMINI_API_KEY:
        logger.info("Initializing Gemini API client")
        _llm_client = GeminiClient()
    elif settings.USE_LOCAL_LLM:
        logger.info(f"Initializing local LLM: {settings.LOCAL_LLM_MODEL}")
        _llm_client = LocalLlamaClient(model_name=settings.LOCAL_LLM_MODEL)
    else:
        logger.info("Initializing Hugging Face API LLM client")
        _llm_client = LlamaClient()
    
    _orchestrator = ConversationOrchestrator(_llm_client, tool_registry)


def get_session_store() -> SessionStore:
    """Get the global session store instance."""
    if _session_store is None:
        raise RuntimeError("Session store not initialized. Call init_session_store() first.")
    return _session_store


def init_session_store() -> None:
    """Initialize session store."""
    global _session_store
    _session_store = InMemorySessionStore()


def get_embedding_client() -> Optional[EmbeddingClient]:
    """Get the global embedding client instance (may be None if not configured)."""
    return _embedding_client


def init_embedding_client() -> None:
    """Initialize embedding client if API URL and key are provided."""
    global _embedding_client

    if not settings.EMBEDDING_API_URL:
        logger.warning("EMBEDDING_API_URL not set - vector search will be unavailable")
        _embedding_client = None
        return

    try:
        _embedding_client = EmbeddingClient(
            api_url=settings.EMBEDDING_API_URL,
            api_key=settings.EMBEDDING_API_KEY,
            dim=settings.EMBEDDING_MODEL_DIM,
        )
        logger.info("Embedding client initialized")
    except Exception as e:
        logger.error(f"Failed to initialize embedding client: {e}")
        _embedding_client = None


def get_rate_limiter() -> SimpleRateLimiter:
    """Get the global rate limiter instance."""
    if _rate_limiter is None:
        raise RuntimeError("Rate limiter not initialized. Call init_rate_limiter() first.")
    return _rate_limiter


def init_rate_limiter() -> None:
    """Initialize rate limiter."""
    global _rate_limiter
    # 20 requests per 60 seconds per phone number
    _rate_limiter = SimpleRateLimiter(max_requests=20, window_seconds=60)


async def cleanup_llm() -> None:
    """Cleanup LLM resources on shutdown."""
    global _llm_client, _embedding_client
    if _llm_client:
        await _llm_client.close()
    if _embedding_client:
        await _embedding_client.close()

