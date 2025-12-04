"""Seed restaurant branch embeddings."""

import asyncio
import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_embedding_client, init_embedding_client
from app.db.models import Branch, Restaurant, RestaurantEmbedding
from app.db.session import SessionLocal, init_db

logger = logging.getLogger(__name__)

# Batch size for embedding generation
BATCH_SIZE = 32


def build_branch_description(branch: Branch, restaurant: Restaurant) -> str:
    """
    Build a descriptive text for a branch to embed.

    Args:
        branch: Branch model
        restaurant: Restaurant model

    Returns:
        Descriptive text string
    """
    parts = [
        f"Restaurant: {restaurant.name}",
        f"Branch: {branch.name} in {branch.city}",
    ]

    if restaurant.cuisines:
        parts.append(f"Cuisines: {', '.join(restaurant.cuisines)}")

    if branch.features:
        feature_list = []
        if branch.features.get("has_bar"):
            feature_list.append("bar")
        if branch.features.get("outdoor"):
            feature_list.append("outdoor seating")
        if branch.features.get("family_friendly"):
            feature_list.append("family-friendly")
        if feature_list:
            parts.append(f"Features: {', '.join(feature_list)}")

    if branch.address:
        parts.append(f"Address: {branch.address}")

    return ". ".join(parts) + "."


async def seed_embeddings() -> None:
    """Seed embeddings for all active branches."""
    # Initialize embedding client
    init_embedding_client()
    embedding_client = get_embedding_client()

    if not embedding_client:
        logger.error("Embedding client not available. Set EMBEDDING_API_URL and EMBEDDING_API_KEY in .env")
        return

    db = SessionLocal()
    try:
        # Query all active branches with their restaurants
        branches = (
            db.query(Branch)
            .join(Restaurant)
            .filter(Restaurant.is_active == True)
            .all()
        )

        if not branches:
            logger.warning("No active branches found. Run seed_restaurants.py first.")
            return

        logger.info(f"Found {len(branches)} branches to embed")

        # Build descriptions and prepare for batch embedding
        branch_descriptions = []
        branch_data = []

        for branch in branches:
            restaurant = branch.restaurant
            description = build_branch_description(branch, restaurant)
            branch_descriptions.append(description)
            branch_data.append((branch.id, branch))

        # Generate embeddings in batches
        all_embeddings = []
        for i in range(0, len(branch_descriptions), BATCH_SIZE):
            batch = branch_descriptions[i : i + BATCH_SIZE]
            logger.info(f"Embedding batch {i // BATCH_SIZE + 1} ({len(batch)} branches)...")

            try:
                batch_embeddings = await embedding_client.embed(batch)
                all_embeddings.extend(batch_embeddings)
            except Exception as e:
                logger.error(f"Error embedding batch {i // BATCH_SIZE + 1}: {e}")
                # Fill with None for failed batches
                all_embeddings.extend([None] * len(batch))

        # Upsert embeddings into database
        embedded_count = 0
        for (branch_id, branch), embedding in zip(branch_data, all_embeddings):
            if embedding is None:
                logger.warning(f"Skipping branch {branch_id} due to embedding failure")
                continue

            # Check if embedding already exists
            existing = db.query(RestaurantEmbedding).filter(RestaurantEmbedding.branch_id == branch_id).first()

            if existing:
                # Update existing embedding
                existing.embedding = embedding
                logger.debug(f"Updated embedding for branch {branch_id}")
            else:
                # Create new embedding
                new_embedding = RestaurantEmbedding(branch_id=branch_id, embedding=embedding)
                db.add(new_embedding)
                logger.debug(f"Created embedding for branch {branch_id}")

            embedded_count += 1

        db.commit()
        logger.info(f"✓ Embedded {embedded_count} branches successfully")

    except Exception as e:
        db.rollback()
        logger.error(f"Error seeding embeddings: {e}", exc_info=True)
        raise
    finally:
        db.close()


async def main():
    """Main entry point for seeding embeddings."""
    logging.basicConfig(level=logging.INFO)
    logger.info("Starting embedding seed process...")

    # Initialize database
    init_db()

    # Seed embeddings
    await seed_embeddings()

    logger.info("Embedding seed process completed")


if __name__ == "__main__":
    asyncio.run(main())

