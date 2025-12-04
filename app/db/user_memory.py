"""User preference memory and embedding management."""

import asyncio
import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.core.dependencies import get_embedding_client
from app.db.models import User, UserMemoryEmbedding, UserVisitStats

logger = logging.getLogger(__name__)


def build_user_preference_summary(user: User, visit_stats: list[UserVisitStats]) -> str:
    """
    Build a concise text summary of the user's preferences and habits.

    Args:
        user: User model
        visit_stats: List of UserVisitStats for this user

    Returns:
        Human-readable summary string
    """
    parts = []

    # Preferred cuisines
    if user.preferred_cuisines:
        parts.append(f"likes {', '.join(user.preferred_cuisines)}")

    # Preferred branches (by name if we can resolve IDs)
    if user.preferred_branch_ids:
        branch_ids_str = ", ".join(str(bid) for bid in user.preferred_branch_ids[:3])  # Limit to 3
        if len(user.preferred_branch_ids) > 3:
            branch_ids_str += "..."
        parts.append(f"prefers branches [{branch_ids_str}]")

    # Notes/preferences
    if user.notes:
        note_parts = []
        if user.notes.get("veg"):
            note_parts.append("vegetarian")
        if user.notes.get("seating"):
            note_parts.append(f"prefers {user.notes.get('seating')} seating")
        if note_parts:
            parts.append(", ".join(note_parts))

    # Visit patterns from stats
    if visit_stats:
        # Find most visited branch
        most_visited = max(visit_stats, key=lambda s: s.visits_count, default=None)
        if most_visited and most_visited.visits_count > 0:
            parts.append(f"frequently visits branch {most_visited.branch_id}")

    # Build final summary
    if parts:
        summary = f"User {', '.join(parts)}."
    else:
        summary = "User with basic profile."

    return summary


def update_user_memory_embedding(db: Session, user: User) -> None:
    """
    Build/update the UserMemoryEmbedding row for a user.

    - Build summary text via build_user_preference_summary()
    - Call EmbeddingClient to embed summary
    - Upsert into UserMemoryEmbedding

    Args:
        db: Database session
        user: User model
    """
    # Fetch visit stats for this user
    visit_stats = db.query(UserVisitStats).filter(UserVisitStats.user_id == user.id).all()

    # Build summary text
    summary_text = build_user_preference_summary(user, visit_stats)

    # Get embedding client
    embedding_client = get_embedding_client()

    if not embedding_client:
        logger.warning(f"Embedding client not available - skipping memory embedding for user {user.id}")
        return

    try:
        # Generate embedding
        embeddings = asyncio.run(embedding_client.embed([summary_text]))
        embedding_vector = embeddings[0]

        # Upsert UserMemoryEmbedding
        existing = db.query(UserMemoryEmbedding).filter(UserMemoryEmbedding.user_id == user.id).first()

        if existing:
            # Update existing
            existing.summary_text = summary_text
            existing.embedding = embedding_vector
            logger.debug(f"Updated memory embedding for user {user.id}")
        else:
            # Create new
            new_memory = UserMemoryEmbedding(
                user_id=user.id,
                summary_text=summary_text,
                embedding=embedding_vector,
            )
            db.add(new_memory)
            logger.debug(f"Created memory embedding for user {user.id}")

        db.flush()

    except Exception as e:
        # Log error but don't break the tool
        logger.error(f"Error updating memory embedding for user {user.id}: {e}", exc_info=True)
        # Continue without embedding - tool should still work

