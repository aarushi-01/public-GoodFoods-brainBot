"""Booking state tracking for reservation conversations."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel

from app.core.session import SessionState
from app.llm.types import ChatMessage, Role


class BookingState(BaseModel):
    """Tracks known booking information across conversation turns."""

    city: Optional[str] = None
    party_size: Optional[int] = None
    time_iso: Optional[str] = None  # ISO 8601 datetime string
    branch_id: Optional[int] = None
    cuisine: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dict for easy formatting."""
        return {
            "city": self.city,
            "party_size": self.party_size,
            "time_iso": self.time_iso,
            "branch_id": self.branch_id,
            "cuisine": self.cuisine,
        }


def compute_booking_state(
    session_state: SessionState,
    extracted: dict[str, Any],
    current_date_str: str,
    tomorrow_date_str: str,
) -> BookingState:
    """
    Compute current booking state from session history and newly extracted values.
    
    Args:
        session_state: Current session state with message history
        extracted: Newly extracted values from current message
        current_date_str: Current date string for "today" resolution
        tomorrow_date_str: Tomorrow date string for "tomorrow" resolution
    
    Returns:
        BookingState with merged values
    """
    state = BookingState()
    
    # First, try to load from session metadata if available
    if hasattr(session_state, "metadata") and session_state.metadata:
        prev_state = session_state.metadata.get("booking_state")
        if prev_state:
            state = BookingState(**prev_state)
    
    # Overlay newly extracted values
    if "city" in extracted and extracted["city"]:
        state.city = extracted["city"]
    
    if "party_size" in extracted and extracted["party_size"]:
        state.party_size = extracted["party_size"]
    
    # Handle date/time extraction
    if "date_hint" in extracted:
        date_hint = extracted["date_hint"]
        if date_hint == "today":
            date_str = current_date_str
        elif date_hint == "tomorrow":
            date_str = tomorrow_date_str
        else:
            date_str = None
        
        if date_str and "time_hour" in extracted:
            # Build ISO datetime string - convert date_str (e.g., "Friday, November 28, 2025") to ISO format
            try:
                parsed_date = datetime.strptime(date_str, "%A, %B %d, %Y")
                date_iso = parsed_date.strftime("%Y-%m-%d")
                hour = extracted["time_hour"]
                time_iso = f"{date_iso}T{hour:02d}:00:00+05:30"
                state.time_iso = time_iso
            except Exception:
                # Fallback: try to parse from current_date_str or tomorrow_date_str
                try:
                    if "tomorrow" in date_str.lower():
                        parsed_date = datetime.strptime(tomorrow_date_str, "%A, %B %d, %Y")
                    else:
                        parsed_date = datetime.strptime(current_date_str, "%A, %B %d, %Y")
                    date_iso = parsed_date.strftime("%Y-%m-%d")
                    hour = extracted["time_hour"]
                    time_iso = f"{date_iso}T{hour:02d}:00:00+05:30"
                    state.time_iso = time_iso
                except Exception:
                    pass
        elif "time_hour" in extracted:
            # Time but no date - use today as default
            try:
                parsed_date = datetime.strptime(current_date_str, "%A, %B %d, %Y")
                date_iso = parsed_date.strftime("%Y-%m-%d")
                hour = extracted["time_hour"]
                time_iso = f"{date_iso}T{hour:02d}:00:00+05:30"
                state.time_iso = time_iso
            except Exception:
                pass
    
    if "cuisine" in extracted and extracted["cuisine"]:
        state.cuisine = extracted["cuisine"]
    
    # Also scan conversation history for any previously mentioned values
    # This helps recover state if metadata wasn't saved
    if not state.city or not state.party_size or not state.time_iso:
        for msg in session_state.messages:
            if msg.role == Role.USER:
                content = msg.content
                # Look for [EXTRACTED: ...] tags
                if "[EXTRACTED:" in content:
                    import re
                    # Extract city
                    city_match = re.search(r"city='([^']+)'", content)
                    if city_match and not state.city:
                        state.city = city_match.group(1)
                    
                    # Extract party_size
                    party_match = re.search(r"party_size=(\d+)", content)
                    if party_match and not state.party_size:
                        state.party_size = int(party_match.group(1))
                    
                    # Extract time_iso from date/time hints
                    date_match = re.search(r"date='([^']+)'", content)
                    time_match = re.search(r"time='(\d+):00", content)
                    if date_match and time_match and not state.time_iso:
                        date_part = date_match.group(1)
                        hour = int(time_match.group(1))
                        # Convert date string to ISO format (simplified)
                        # For now, if we have date and time, construct ISO
                        # This is a simplified approach - in production you'd parse the date properly
                        if "tomorrow" in date_part.lower():
                            date_str = tomorrow_date_str
                        elif "today" in date_part.lower():
                            date_str = current_date_str
                        else:
                            date_str = date_part
                        
                        if date_str:
                            state.time_iso = f"{date_str}T{hour:02d}:00:00+05:30"
    
    return state


def get_missing_fields(state: BookingState) -> list[str]:
    """
    Get list of missing mandatory fields for search_restaurants.
    
    For MVP, mandatory fields are: city, party_size, time_iso
    
    Returns:
        List of field names that are missing (e.g., ["time_iso"])
    """
    missing = []
    
    if not state.city:
        missing.append("city")
    
    if not state.party_size:
        missing.append("party_size")
    
    if not state.time_iso:
        missing.append("time_iso")
    
    return missing


def format_booking_state_for_prompt(state: BookingState, missing_fields: list[str]) -> str:
    """
    Format booking state as a short block for the system prompt.
    
    Returns:
        Formatted string like:
        CURRENT BOOKING STATE
        city: Delhi
        party_size: 2
        time_iso: UNKNOWN
        MISSING FIELDS: time_iso
    """
    lines = ["CURRENT BOOKING STATE"]
    lines.append(f"city: {state.city or 'UNKNOWN'}")
    lines.append(f"party_size: {state.party_size or 'UNKNOWN'}")
    lines.append(f"time_iso: {state.time_iso or 'UNKNOWN'}")
    
    if missing_fields:
        lines.append(f"MISSING FIELDS: {', '.join(missing_fields)}")
    else:
        lines.append("MISSING FIELDS: (none)")
    
    return "\n".join(lines)

