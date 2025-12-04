"""Restaurant and reservation tools for the MCP tool registry."""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional, Tuple

from sqlalchemy import and_, func, or_, text
from sqlalchemy.orm import Session

from app.core.dependencies import get_embedding_client
from app.db.models import (
    Branch,
    BranchHourlyStats,
    Reservation,
    ReservationStatus,
    Restaurant,
    RestaurantEmbedding,
    Table,
    User,
    WaitlistEntry,
    WaitlistStatus,
)
from app.db.session import SessionLocal
from app.db.user_memory import update_user_memory_embedding
from app.llm.types import ToolDefinition
from app.mcp.registry import tool_registry

logger = logging.getLogger(__name__)


def _get_or_create_user(db: Session, phone_number: str) -> User:
    """Get existing user or create a new one."""
    user = db.query(User).filter(User.phone_number == phone_number).first()
    if not user:
        user = User(phone_number=phone_number)
        db.add(user)
        db.flush()
    return user


def _calculate_occupancy(
    db: Session, branch_id: int, time: datetime, party_size: int
) -> Tuple[float, int]:
    """
    Calculate occupancy ratio and estimated wait minutes for a branch at a given time.

    Returns:
        (occupancy_ratio: float 0-1, estimated_wait_minutes: int)
    """
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        return 0.0, 0

    # Find overlapping reservations
    overlapping_reservations = (
        db.query(Reservation)
        .filter(
            Reservation.branch_id == branch_id,
            Reservation.status.in_([ReservationStatus.CONFIRMED.value, ReservationStatus.PENDING.value]),
            Reservation.start_time <= time,
            Reservation.end_time > time,
        )
        .all()
    )

    # Sum party sizes
    reserved_party_size = sum(r.party_size for r in overlapping_reservations)
    occupancy_ratio = min(reserved_party_size / branch.max_capacity if branch.max_capacity > 0 else 1.0, 1.0)

    # Try to get wait time from BranchHourlyStats
    day_of_week = time.weekday()  # 0 = Monday
    hour = time.hour

    stats = (
        db.query(BranchHourlyStats)
        .filter(
            BranchHourlyStats.branch_id == branch_id,
            BranchHourlyStats.day_of_week == day_of_week,
            BranchHourlyStats.hour == hour,
        )
        .first()
    )

    if stats and stats.avg_wait_minutes is not None:
        estimated_wait_minutes = stats.avg_wait_minutes
    else:
        # Simple heuristic
        if occupancy_ratio < 0.7:
            estimated_wait_minutes = 0
        elif occupancy_ratio < 0.9:
            estimated_wait_minutes = 15
        else:
            estimated_wait_minutes = 30

    return occupancy_ratio, estimated_wait_minutes


def search_restaurants(arguments: dict) -> dict:
    """
    Search for restaurant branches with availability info.

    Supports both SQL-only filtering and vector similarity search when query_text is provided.

    Args:
        arguments: {
            "party_size": int (required),
            "time": str (ISO 8601, required),
            "city": str (optional),
            "cuisine": str (optional),
            "query_text": str (optional) - natural language description for vector search,
            "max_results": int (optional, default 10)
        }

    Returns:
        {
            "results": [
                {
                    "branch_id": int,
                    "restaurant_name": str,
                    "branch_name": str,
                    "city": str,
                    "cuisines": list[str],
                    "max_capacity": int,
                    "estimated_occupancy": float,
                    "estimated_wait_minutes": int | null,
                    "rating": float | null,
                    "score": float
                }
            ]
        }
    """
    db = SessionLocal()
    try:
        party_size = arguments["party_size"]
        time_str = arguments["time"]
        city = arguments.get("city")
        cuisine = arguments.get("cuisine")
        query_text = arguments.get("query_text")
        phone_number = arguments.get("phone_number")
        max_results = arguments.get("max_results", 10)

        # Parse time
        time = datetime.fromisoformat(time_str.replace("Z", "+00:00"))

        # Load user preferences if phone_number provided
        user = None
        user_preferred_cuisines = []
        user_preferred_branch_ids = []
        if phone_number:
            user = db.query(User).filter(User.phone_number == phone_number).first()
            if user:
                user_preferred_cuisines = user.preferred_cuisines or []
                user_preferred_branch_ids = user.preferred_branch_ids or []

        # Check if we should use vector search
        embedding_client = get_embedding_client()
        use_vector_search = query_text and embedding_client is not None

        if use_vector_search:
            # Vector similarity search path
            try:
                # Generate query embedding
                query_embeddings = asyncio.run(embedding_client.embed([query_text]))
                query_embedding = query_embeddings[0]

                # Build base query with filters
                base_query = (
                    db.query(Branch.id, Branch.max_capacity)
                    .join(Restaurant)
                    .filter(Branch.max_capacity >= party_size)
                )

                if city:
                    base_query = base_query.filter(Branch.city.ilike(f"%{city}%"))

                # Get candidate branch IDs from base query
                candidate_branches = base_query.all()
                candidate_branch_ids = [b.id for b in candidate_branches]

                if not candidate_branch_ids:
                    return {"results": []}

                # Vector similarity search using pgvector
                # Use <-> operator for cosine distance (smaller = more similar)
                # Format embedding as PostgreSQL array string
                embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"
                
                vector_query = text("""
                    SELECT 
                        re.branch_id,
                        re.embedding <-> :query_embedding::vector AS distance
                    FROM restaurant_embeddings re
                    WHERE re.branch_id = ANY(:branch_ids)
                    ORDER BY re.embedding <-> :query_embedding::vector
                    LIMIT :k
                """)

                # Execute vector search
                k = min(30, len(candidate_branch_ids))  # Get top 30 candidates
                result = db.execute(
                    vector_query,
                    {
                        "query_embedding": embedding_str,
                        "branch_ids": candidate_branch_ids,
                        "k": k,
                    },
                )

                # Get branch IDs ordered by similarity (distance ascending = more similar)
                vector_results = result.fetchall()
                branch_id_to_distance = {row[0]: row[1] for row in vector_results}
                vector_ranked_branch_ids = [row[0] for row in vector_results]

                # Fetch full branch objects
                branches = db.query(Branch).filter(Branch.id.in_(vector_ranked_branch_ids)).all()
                # Sort branches to match vector ranking order
                branch_dict = {b.id: b for b in branches}
                branches = [branch_dict[bid] for bid in vector_ranked_branch_ids if bid in branch_dict]

            except Exception as e:
                logger.warning(f"Vector search failed, falling back to SQL-only: {e}")
                use_vector_search = False

        if not use_vector_search:
            # Fallback to SQL-only path (original logic)
            query = db.query(Branch).join(Restaurant).filter(Branch.max_capacity >= party_size)

            if city:
                query = query.filter(Branch.city.ilike(f"%{city}%"))

            branches = query.all()

            # Filter by cuisine if provided
            if cuisine:
                branches = [
                    b
                    for b in branches
                    if any(cuisine.lower() in c.lower() for c in b.restaurant.cuisines)
                ]

            branch_id_to_distance = {}  # No distance info in SQL-only mode

        # Compute results with occupancy and scoring
        results = []
        max_distance = max(branch_id_to_distance.values()) if branch_id_to_distance else 1.0

        for idx, branch in enumerate(branches):
            # Filter by cuisine if not already filtered
            if not use_vector_search and cuisine:
                if not any(cuisine.lower() in c.lower() for c in branch.restaurant.cuisines):
                    continue

            # Calculate occupancy
            occupancy_ratio, estimated_wait_minutes = _calculate_occupancy(db, branch.id, time, party_size)

            # Calculate preference bonus
            pref_bonus = 0.0
            if user:
                # Bonus for preferred branch
                if branch.id in user_preferred_branch_ids:
                    pref_bonus += 0.2
                # Bonus for preferred cuisine match
                if user_preferred_cuisines:
                    branch_cuisines = [c.lower() for c in branch.restaurant.cuisines]
                    user_cuisines = [c.lower() for c in user_preferred_cuisines]
                    if any(uc in bc for uc in user_cuisines for bc in branch_cuisines):
                        pref_bonus += 0.2
                # Cap preference bonus
                pref_bonus = min(pref_bonus, 0.3)

            # Calculate rating bonus (normalize 0-5 to 0-1 scale)
            # Rating is stored in branch.features["rating"]
            rating_bonus = 0.0
            branch_rating = None
            if branch.features and isinstance(branch.features, dict):
                branch_rating = branch.features.get("rating")
            if branch_rating is not None:
                rating_bonus = branch_rating / 5.0  # Normalize to 0-1
            
            # Check if user wants "best rated" - boost rating weight
            wants_best_rated = query_text and any(phrase in query_text.lower() for phrase in ["best rated", "highest rated", "top rated", "highly rated"])
            rating_weight = 0.3 if wants_best_rated else 0.1  # Higher weight if explicitly asking for best rated

            # Calculate score
            if use_vector_search and branch.id in branch_id_to_distance:
                # Combine vector similarity with occupancy, rating, and preferences
                distance = branch_id_to_distance[branch.id]
                # Normalize distance to 0-1 (1 = best similarity, 0 = worst)
                # Assuming cosine distance, smaller is better
                normalized_similarity = 1.0 - min(distance / max_distance if max_distance > 0 else 1.0, 1.0)
                # Combined score: similarity, availability, rating, preference bonus
                # Adjust weights based on whether user wants best rated
                if wants_best_rated:
                    score = 0.3 * normalized_similarity + 0.3 * (1 - occupancy_ratio) + rating_weight * rating_bonus + pref_bonus
                else:
                    score = 0.5 * normalized_similarity + 0.4 * (1 - occupancy_ratio) + rating_weight * rating_bonus + pref_bonus
            else:
                # SQL-only scoring (original logic) + rating + preferences
                has_matching_cuisine = True
                if cuisine:
                    has_matching_cuisine = any(cuisine.lower() in c.lower() for c in branch.restaurant.cuisines)
                if wants_best_rated:
                    # Prioritize rating when user asks for best rated
                    score = 0.3 * (1 - occupancy_ratio) + rating_weight * rating_bonus
                    if has_matching_cuisine:
                        score += 0.2
                    score += pref_bonus
                else:
                    score = (1 - occupancy_ratio) * 0.6
                    if has_matching_cuisine:
                        score += 0.3
                    score += rating_weight * rating_bonus + pref_bonus

            results.append(
                {
                    "branch_id": branch.id,
                    "restaurant_name": branch.restaurant.name,
                    "branch_name": branch.name,
                    "city": branch.city,
                    "cuisines": branch.restaurant.cuisines,
                    "max_capacity": branch.max_capacity,
                    "estimated_occupancy": round(occupancy_ratio, 2),
                    "estimated_wait_minutes": estimated_wait_minutes,
                    "rating": branch_rating,  # Include rating in results (from features)
                    "score": round(score, 2),
                }
            )

        # Sort by score DESC and limit
        results.sort(key=lambda x: x["score"], reverse=True)
        results = results[:max_results]

        return {"results": results}

    except Exception as e:
        logger.error(f"Error in search_restaurants: {e}", exc_info=True)
        return {"error": str(e), "results": []}
    finally:
        db.close()


def check_availability(arguments: dict) -> dict:
    """
    Check availability for a specific branch.

    Args:
        arguments: {
            "branch_id": int (required),
            "party_size": int (required),
            "time": str (ISO 8601, required)
        }

    Returns:
        {
            "is_available": bool,
            "estimated_wait_minutes": int | null,
            "occupancy_ratio": float,
            "can_overbook_safely": bool
        }
    """
    db = SessionLocal()
    try:
        branch_id = arguments["branch_id"]
        party_size = arguments["party_size"]
        time_str = arguments["time"]

        time = datetime.fromisoformat(time_str.replace("Z", "+00:00"))

        occupancy_ratio, estimated_wait_minutes = _calculate_occupancy(db, branch_id, time, party_size)

        # Determine availability
        if occupancy_ratio <= 0.8:
            is_available = True
            estimated_wait_minutes = 0
        elif occupancy_ratio <= 1.0:
            is_available = False
            if estimated_wait_minutes == 0:
                estimated_wait_minutes = 15
        else:  # > 1.0 (overbooked)
            is_available = False
            estimated_wait_minutes = 30

        can_overbook_safely = occupancy_ratio < 0.9

        return {
            "is_available": is_available,
            "estimated_wait_minutes": estimated_wait_minutes,
            "occupancy_ratio": round(occupancy_ratio, 2),
            "can_overbook_safely": can_overbook_safely,
        }

    except Exception as e:
        logger.error(f"Error in check_availability: {e}")
        return {"error": str(e), "is_available": False}
    finally:
        db.close()


def create_reservation(arguments: dict) -> dict:
    """
    Create a reservation.

    Args:
        arguments: {
            "branch_id": int (required),
            "party_size": int (required),
            "time": str (ISO 8601, required),
            "phone_number": str (required),
            "name": str (optional),
            "special_requests": str (optional),
            "channel": str (optional, default "WHATSAPP")
        }

    Returns:
        {
            "reservation_id": int,
            "status": str,
            "branch_id": int,
            "branch_name": str,
            "city": str,
            "start_time": str (ISO),
            "end_time": str (ISO),
            "date": str (formatted, e.g., "September 28, 2023"),
            "time": str (formatted, e.g., "05:00 PM"),
            "party_size": int,
            "num_guests": int,
            "table_id": int | null
        }
    """
    db = SessionLocal()
    try:
        branch_id = arguments["branch_id"]
        party_size = arguments["party_size"]
        time_str = arguments["time"]
        phone_number = arguments["phone_number"]
        name = arguments.get("name")
        special_requests = arguments.get("special_requests")
        channel = arguments.get("channel", "WHATSAPP")

        # Parse time
        start_time = datetime.fromisoformat(time_str.replace("Z", "+00:00"))

        # Get or create user
        user = _get_or_create_user(db, phone_number)
        if name and not user.name:
            user.name = name
        db.flush()

        # Get branch
        branch = db.query(Branch).filter(Branch.id == branch_id).first()
        if not branch:
            return {"error": f"Branch {branch_id} not found"}

        # Calculate end time
        end_time = start_time + timedelta(minutes=branch.avg_turnover_minutes)

        # Simple table assignment
        table = (
            db.query(Table)
            .filter(Table.branch_id == branch_id, Table.capacity >= party_size)
            .order_by(Table.capacity.asc())
            .first()
        )

        # Create reservation
        reservation = Reservation(
            branch_id=branch_id,
            table_id=table.id if table else None,
            user_id=user.id,
            party_size=party_size,
            start_time=start_time,
            end_time=end_time,
            status=ReservationStatus.CONFIRMED.value,
            channel=channel,
            special_requests=special_requests,
            no_show_probability=None,
        )

        db.add(reservation)
        db.commit()

        # Format user-friendly response
        date_str = start_time.strftime("%B %d, %Y")  # e.g., "September 28, 2023"
        time_str = start_time.strftime("%I:%M %p")  # e.g., "05:00 PM"
        
        return {
            "reservation_id": reservation.id,
            "status": reservation.status,
            "branch_id": reservation.branch_id,
            "branch_name": branch.name,
            "city": branch.city,
            "start_time": reservation.start_time.isoformat(),
            "end_time": reservation.end_time.isoformat(),
            "date": date_str,
            "time": time_str,
            "party_size": party_size,
            "num_guests": party_size,  # Alias for user-friendly display
            "table_id": reservation.table_id,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Error in create_reservation: {e}")
        return {"error": str(e)}
    finally:
        db.close()


def add_to_waitlist(arguments: dict) -> dict:
    """
    Add a user to the waitlist for a branch.

    Args:
        arguments: {
            "branch_id": int (required),
            "party_size": int (required),
            "time": str (ISO 8601, required),
            "phone_number": str (required)
        }

    Returns:
        {
            "waitlist_id": int,
            "position": int,
            "estimated_wait_minutes": int
        }
    """
    db = SessionLocal()
    try:
        branch_id = arguments["branch_id"]
        party_size = arguments["party_size"]
        time_str = arguments["time"]
        phone_number = arguments["phone_number"]

        # Parse time
        requested_time = datetime.fromisoformat(time_str.replace("Z", "+00:00"))

        # Get or create user
        user = _get_or_create_user(db, phone_number)
        db.flush()

        # Count existing waiting entries
        waiting_count = (
            db.query(WaitlistEntry)
            .filter(
                WaitlistEntry.branch_id == branch_id,
                WaitlistEntry.status == WaitlistStatus.WAITING.value,
            )
            .count()
        )

        position = waiting_count + 1

        # Estimate wait time
        day_of_week = requested_time.weekday()
        hour = requested_time.hour

        stats = (
            db.query(BranchHourlyStats)
            .filter(
                BranchHourlyStats.branch_id == branch_id,
                BranchHourlyStats.day_of_week == day_of_week,
                BranchHourlyStats.hour == hour,
            )
            .first()
        )

        if stats and stats.avg_wait_minutes is not None:
            estimated_wait_minutes = stats.avg_wait_minutes
        else:
            estimated_wait_minutes = 25  # Default

        # Create waitlist entry
        waitlist_entry = WaitlistEntry(
            branch_id=branch_id,
            user_id=user.id,
            party_size=party_size,
            requested_time=requested_time,
            status=WaitlistStatus.WAITING.value,
            position_when_added=position,
            estimated_wait_minutes=estimated_wait_minutes,
        )

        db.add(waitlist_entry)
        db.commit()

        return {
            "waitlist_id": waitlist_entry.id,
            "position": position,
            "estimated_wait_minutes": estimated_wait_minutes,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Error in add_to_waitlist: {e}")
        return {"error": str(e)}
    finally:
        db.close()


def get_user_profile(arguments: dict) -> dict:
    """
    Get user profile by phone number.

    Args:
        arguments: {
            "phone_number": str (required)
        }

    Returns:
        {
            "exists": bool,
            "user_id": int | null,
            "name": str | null,
            "preferred_cuisines": list,
            "preferred_branch_ids": list,
            "notes": dict
        }
    """
    db = SessionLocal()
    try:
        phone_number = arguments["phone_number"]

        user = db.query(User).filter(User.phone_number == phone_number).first()

        if not user:
            return {
                "exists": False,
                "user_id": None,
                "name": None,
                "preferred_cuisines": [],
                "preferred_branch_ids": [],
                "notes": {},
            }

        return {
            "exists": True,
            "user_id": user.id,
            "name": user.name,
            "preferred_cuisines": user.preferred_cuisines or [],
            "preferred_branch_ids": user.preferred_branch_ids or [],
            "notes": user.notes or {},
        }

    except Exception as e:
        logger.error(f"Error in get_user_profile: {e}")
        return {"error": str(e), "exists": False}
    finally:
        db.close()


def get_user_preferences(arguments: dict) -> dict:
    """
    Get user preferences with a human-readable summary.

    Args:
        arguments: {
            "phone_number": str (required)
        }

    Returns:
        {
            "exists": bool,
            "user_id": int | null,
            "preferred_cuisines": list,
            "preferred_branch_ids": list,
            "notes": dict,
            "summary": str
        }
    """
    db = SessionLocal()
    try:
        from app.db.user_memory import build_user_preference_summary

        phone_number = arguments["phone_number"]

        user = db.query(User).filter(User.phone_number == phone_number).first()

        if not user:
            return {
                "exists": False,
                "user_id": None,
                "preferred_cuisines": [],
                "preferred_branch_ids": [],
                "notes": {},
                "summary": "User not found",
            }

        # Get visit stats for summary
        visit_stats = db.query(UserVisitStats).filter(UserVisitStats.user_id == user.id).all()

        # Build summary
        summary = build_user_preference_summary(user, visit_stats)

        return {
            "exists": True,
            "user_id": user.id,
            "preferred_cuisines": user.preferred_cuisines or [],
            "preferred_branch_ids": user.preferred_branch_ids or [],
            "notes": user.notes or {},
            "summary": summary,
        }

    except Exception as e:
        logger.error(f"Error in get_user_preferences: {e}")
        return {"error": str(e), "exists": False}
    finally:
        db.close()


def update_user_profile(arguments: dict) -> dict:
    """
    Update user profile and maintain long-term preference memory.

    Args:
        arguments: {
            "phone_number": str (required),
            "name": str (optional),
            "preferred_cuisines": list (optional),
            "preferred_branch_ids": list[int] (optional),
            "notes": dict (optional)
        }

    Returns:
        {
            "user_id": int,
            "updated": bool
        }
    """
    db = SessionLocal()
    try:
        phone_number = arguments["phone_number"]

        user = _get_or_create_user(db, phone_number)

        # Update provided fields
        if "name" in arguments:
            user.name = arguments["name"]
        if "preferred_cuisines" in arguments:
            user.preferred_cuisines = arguments["preferred_cuisines"]
        if "preferred_branch_ids" in arguments:
            user.preferred_branch_ids = arguments["preferred_branch_ids"]
        if "notes" in arguments:
            user.notes = arguments["notes"]

        db.flush()

        # Update memory embedding (non-blocking - errors are logged but don't break the tool)
        try:
            update_user_memory_embedding(db, user)
        except Exception as e:
            logger.warning(f"Failed to update memory embedding for user {user.id}: {e}")

        db.commit()

        return {"user_id": user.id, "updated": True}

    except Exception as e:
        db.rollback()
        logger.error(f"Error in update_user_profile: {e}")
        return {"error": str(e), "updated": False}
    finally:
        db.close()


def get_peak_times(arguments: dict) -> dict:
    """
    Get peak times for a branch.

    Args:
        arguments: {
            "branch_id": int (required)
        }

    Returns:
        {
            "peak_hours": [
                {
                    "day_of_week": int,
                    "hour": int,
                    "avg_occupancy": float,
                    "avg_wait_minutes": int | null
                }
            ]
        }
    """
    db = SessionLocal()
    try:
        branch_id = arguments["branch_id"]

        stats = (
            db.query(BranchHourlyStats)
            .filter(BranchHourlyStats.branch_id == branch_id)
            .order_by(BranchHourlyStats.avg_occupancy.desc())
            .limit(5)
            .all()
        )

        peak_hours = [
            {
                "day_of_week": s.day_of_week,
                "hour": s.hour,
                "avg_occupancy": round(s.avg_occupancy, 2),
                "avg_wait_minutes": s.avg_wait_minutes,
            }
            for s in stats
        ]

        return {"peak_hours": peak_hours}

    except Exception as e:
        logger.error(f"Error in get_peak_times: {e}")
        return {"error": str(e), "peak_hours": []}
    finally:
        db.close()


def register_restaurant_tools() -> None:
    """Register all restaurant tools in the global tool registry."""
    # search_restaurants
    search_restaurants_def = ToolDefinition(
        name="search_restaurants",
        description="Search for restaurant branches with availability info. Use this when the user wants to find a place to eat. IMPORTANT: Always extract the city name from the user's message if mentioned (e.g., 'in Pune', 'in Bangalore', 'in Mumbai'). The city parameter is critical for accurate results. Supports natural language queries for better matching (e.g., 'cozy veg place', 'family-friendly Italian'). If recommending for the current user, include their phone_number for personalized results.",
        input_schema={
            "type": "object",
            "properties": {
                "party_size": {"type": "integer", "description": "Number of people"},
                "time": {"type": "string", "description": "ISO 8601 datetime string (e.g., 2024-01-15T20:00:00+05:30)"},
                "city": {"type": "string", "description": "City name - ALWAYS extract from user message if mentioned (e.g., 'Pune', 'Bangalore', 'Mumbai', 'Delhi'). This is critical for accurate search results."},
                "cuisine": {"type": "string", "description": "Cuisine type (optional, e.g., 'North Indian', 'Italian')"},
                "query_text": {"type": "string", "description": "Natural language description of desired restaurant (optional, e.g., 'cozy veg place for date night', 'family-friendly with outdoor seating', 'best rated')"},
                "phone_number": {"type": "string", "description": "User's phone number for personalized results (optional)"},
                "max_results": {"type": "integer", "description": "Maximum number of results (default 10)"},
            },
            "required": ["party_size", "time"],
        },
    )

    # check_availability
    check_availability_def = ToolDefinition(
        name="check_availability",
        description="Check if a specific branch has availability for a given time and party size.",
        input_schema={
            "type": "object",
            "properties": {
                "branch_id": {"type": "integer", "description": "Branch ID"},
                "party_size": {"type": "integer", "description": "Number of people"},
                "time": {"type": "string", "description": "ISO 8601 datetime string"},
            },
            "required": ["branch_id", "party_size", "time"],
        },
    )

    # create_reservation
    create_reservation_def = ToolDefinition(
        name="create_reservation",
        description="Create a reservation at a branch. Use this when the user wants to book a table.",
        input_schema={
            "type": "object",
            "properties": {
                "branch_id": {"type": "integer", "description": "Branch ID"},
                "party_size": {"type": "integer", "description": "Number of people"},
                "time": {"type": "string", "description": "ISO 8601 datetime string"},
                "phone_number": {"type": "string", "description": "User's phone number"},
                "name": {"type": "string", "description": "User's name (optional)"},
                "special_requests": {"type": "string", "description": "Special requests (optional)"},
                "channel": {"type": "string", "description": "Channel (optional, default WHATSAPP)"},
            },
            "required": ["branch_id", "party_size", "time", "phone_number"],
        },
    )

    # add_to_waitlist
    add_to_waitlist_def = ToolDefinition(
        name="add_to_waitlist",
        description="Add a user to the waitlist for a branch when no tables are available.",
        input_schema={
            "type": "object",
            "properties": {
                "branch_id": {"type": "integer", "description": "Branch ID"},
                "party_size": {"type": "integer", "description": "Number of people"},
                "time": {"type": "string", "description": "ISO 8601 datetime string"},
                "phone_number": {"type": "string", "description": "User's phone number"},
            },
            "required": ["branch_id", "party_size", "time", "phone_number"],
        },
    )

    # get_user_profile
    get_user_profile_def = ToolDefinition(
        name="get_user_profile",
        description="Get user profile information by phone number.",
        input_schema={
            "type": "object",
            "properties": {
                "phone_number": {"type": "string", "description": "User's phone number"},
            },
            "required": ["phone_number"],
        },
    )

    # update_user_profile
    update_user_profile_def = ToolDefinition(
        name="update_user_profile",
        description="Update user profile preferences (cuisines, preferred branches, notes, etc.).",
        input_schema={
            "type": "object",
            "properties": {
                "phone_number": {"type": "string", "description": "User's phone number"},
                "name": {"type": "string", "description": "User's name (optional)"},
                "preferred_cuisines": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of preferred cuisines (optional)",
                },
                "preferred_branch_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "List of preferred branch IDs (optional)",
                },
                "notes": {"type": "object", "description": "User notes/preferences as JSON object (optional)"},
            },
            "required": ["phone_number"],
        },
    )

    # get_user_preferences
    get_user_preferences_def = ToolDefinition(
        name="get_user_preferences",
        description="Get user preferences with a human-readable summary of their habits and preferences.",
        input_schema={
            "type": "object",
            "properties": {
                "phone_number": {"type": "string", "description": "User's phone number"},
            },
            "required": ["phone_number"],
        },
    )

    # get_peak_times
    get_peak_times_def = ToolDefinition(
        name="get_peak_times",
        description="Get peak/busy hours for a branch to help users plan their visit.",
        input_schema={
            "type": "object",
            "properties": {
                "branch_id": {"type": "integer", "description": "Branch ID"},
            },
            "required": ["branch_id"],
        },
    )

    # Register all tools
    tool_registry.register_tool(search_restaurants_def, search_restaurants)
    tool_registry.register_tool(check_availability_def, check_availability)
    tool_registry.register_tool(create_reservation_def, create_reservation)
    tool_registry.register_tool(add_to_waitlist_def, add_to_waitlist)
    tool_registry.register_tool(get_user_profile_def, get_user_profile)
    tool_registry.register_tool(update_user_profile_def, update_user_profile)
    tool_registry.register_tool(get_user_preferences_def, get_user_preferences)
    tool_registry.register_tool(get_peak_times_def, get_peak_times)

    logger.info("Registered restaurant tools: search_restaurants, check_availability, create_reservation, add_to_waitlist, get_user_profile, update_user_profile, get_user_preferences, get_peak_times")

