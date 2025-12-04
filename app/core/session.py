"""Session memory abstraction for conversational context."""

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

from typing import Any

from app.llm.types import ChatMessage
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class SessionState(BaseModel):
    """Session state containing conversation messages."""

    messages: list[ChatMessage]
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    metadata: dict[str, Any] = {}  # For storing booking state and other metadata


class SessionStore(ABC):
    """Abstract interface for session storage."""

    @abstractmethod
    def get(self, session_id: str) -> Optional[SessionState]:
        """Get session state by session ID."""
        pass

    @abstractmethod
    def save(self, session_id: str, state: SessionState) -> None:
        """Save session state."""
        pass

    @abstractmethod
    def clear(self, session_id: str) -> None:
        """Clear session state."""
        pass


class InMemorySessionStore(SessionStore):
    """In-memory implementation of session store."""

    def __init__(self):
        """Initialize empty in-memory store."""
        self._sessions: dict[str, SessionState] = {}

    def get(self, session_id: str) -> Optional[SessionState]:
        """Get session state by session ID."""
        return self._sessions.get(session_id)

    def save(self, session_id: str, state: SessionState) -> None:
        """Save session state."""
        # Update timestamp
        if state.created_at is None:
            state.created_at = datetime.utcnow()
        state.updated_at = datetime.utcnow()

        self._sessions[session_id] = state
        logger.debug(f"Saved session: {session_id} ({len(state.messages)} messages)")

    def clear(self, session_id: str) -> None:
        """Clear session state."""
        if session_id in self._sessions:
            del self._sessions[session_id]
            logger.debug(f"Cleared session: {session_id}")

    def count(self) -> int:
        """Get total number of active sessions (for debugging)."""
        return len(self._sessions)


def append_message(
    session_store: SessionStore,
    session_id: str,
    message: ChatMessage,
    max_history: int = 12,
) -> SessionState:
    """
    Append a message to a session, trimming to max_history.

    Args:
        session_store: Session store instance
        session_id: Session identifier
        message: Message to append
        max_history: Maximum number of messages to keep (default 12)

    Returns:
        Updated SessionState
    """
    # Load existing state or create new one
    state = session_store.get(session_id)
    if state is None:
        state = SessionState(messages=[])

    # Append new message
    state.messages.append(message)

    # Trim to last max_history messages
    if len(state.messages) > max_history:
        # Keep system message if present, then last (max_history - 1) messages
        system_messages = [m for m in state.messages if m.role.value == "system"]
        other_messages = [m for m in state.messages if m.role.value != "system"]

        # Keep system messages + last (max_history - len(system_messages)) other messages
        keep_count = max_history - len(system_messages)
        if keep_count > 0:
            trimmed_other = other_messages[-keep_count:]
            state.messages = system_messages + trimmed_other
        else:
            # If system messages exceed max_history, just keep them
            state.messages = system_messages[:max_history]

    # Save updated state
    session_store.save(session_id, state)

    return state

