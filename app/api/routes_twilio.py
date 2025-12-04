"""Twilio WhatsApp webhook routes."""

import asyncio
import logging
import re
import xml.etree.ElementTree as ET
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Form, Header, Request, Response, status
from fastapi.responses import PlainTextResponse

from app.core.config import settings
from app.core.dependencies import get_orchestrator, get_rate_limiter, get_session_store
from app.core.log_utils import format_log_message, generate_request_id, get_logger, set_request_id
from app.core.session import append_message
from app.core.twilio_security import validate_twilio_signature
from app.llm.types import ChatMessage, Role

logger = get_logger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def normalize_phone_number(phone: str) -> str:
    """
    Normalize phone number from Twilio format to session ID.

    Removes 'whatsapp:' prefix if present.
    Example: 'whatsapp:+919876543210' -> '+919876543210'
    """
    if phone.startswith("whatsapp:"):
        return phone[len("whatsapp:") :]
    return phone


def extract_info_from_message(message: str) -> dict:
    """
    Pre-extract information from user message to help LLM.
    
    Returns dict with extracted values (if found):
    - party_size: int or None
    - city: str or None
    - time_hint: str or None (for date/time keywords)
    """
    message_lower = message.lower()
    extracted = {}
    
    # Extract party size patterns
    party_patterns = [
        r"table\s+for\s+(\d+)",
        r"for\s+(\d+)\s+people",
        r"(\d+)\s+people",
        r"party\s+of\s+(\d+)",
        r"booking\s+for\s+(\d+)",
    ]
    for pattern in party_patterns:
        match = re.search(pattern, message_lower)
        if match:
            try:
                extracted["party_size"] = int(match.group(1))
                break
            except:
                pass
    
    # Extract city patterns - be more strict to avoid false positives
    # Only extract if city name appears as a whole word or after prepositions
    cities = ["pune", "mumbai", "delhi", "bangalore", "bengaluru", "hyderabad", "chennai", "kolkata"]
    for city in cities:
        # Use word boundaries to avoid matching substrings
        # Check for city as whole word or after prepositions
        city_patterns = [
            rf'\b{re.escape(city)}\b',  # Whole word match
            rf'\bin\s+{re.escape(city)}\b',  # "in bangalore"
            rf'\bat\s+{re.escape(city)}\b',  # "at bangalore"
            rf'\b{re.escape(city)}\s+branch\b',  # "bangalore branch"
        ]
        
        for pattern in city_patterns:
            if re.search(pattern, message_lower):
                # Handle "pun" as "Pune" (but only if it's actually "pun" not part of another word)
                if city == "pune" and re.search(r'\bpun\b', message_lower):
                    extracted["city"] = "Pune"
                    break
                else:
                    extracted["city"] = city.capitalize()
                    break
        
        if "city" in extracted:
            break
    
    # Extract time/date - handle combined patterns like "tomorrow 9 pm"
    # First check for combined patterns
    combined_pattern = r"(today|tomorrow)\s+(\d+)\s*(pm|am)"
    combined_match = re.search(combined_pattern, message_lower)
    if combined_match:
        # Extract both date and time from combined pattern
        extracted["date_hint"] = combined_match.group(1)  # "today" or "tomorrow"
        hour = int(combined_match.group(2))
        period = combined_match.group(3).lower()
        if period == "pm" and hour < 12:
            hour += 12
        elif period == "am" and hour == 12:
            hour = 0
        extracted["time_hour"] = hour
        extracted["time_period"] = period
        extracted["time_hint"] = f"{hour}:00 {period.upper()}"
    else:
        # Extract separately
        # Extract date
        date_match = re.search(r"(today|tomorrow)", message_lower)
        if date_match:
            extracted["date_hint"] = date_match.group(1)
        
        # Extract time
        time_match = re.search(r"(\d+)\s*(pm|am)", message_lower)
        if time_match:
            hour = int(time_match.group(1))
            period = time_match.group(2).lower()
            if period == "pm" and hour < 12:
                hour += 12
            elif period == "am" and hour == 12:
                hour = 0
            extracted["time_hour"] = hour
            extracted["time_period"] = period
            extracted["time_hint"] = f"{hour}:00 {period.upper()}"
        
        # Extract time hints
        time_hint_match = re.search(r"(evening|night|lunch|dinner)", message_lower)
        if time_hint_match and "time_hint" not in extracted:
            extracted["time_hint"] = time_hint_match.group(1)
    
    return extracted


def _create_twiml_response(message: str, status_code: int = 200) -> PlainTextResponse:
    """Helper to create TwiML XML response."""
    root = ET.Element("Response")
    message_elem = ET.SubElement(root, "Message")
    message_elem.text = message
    xml_str = ET.tostring(root, encoding="unicode", method="xml")
    return PlainTextResponse(content=xml_str, media_type="application/xml", status_code=status_code)


async def _send_twilio_message_async(phone_number: str, message: str) -> None:
    """Send WhatsApp message asynchronously using Twilio API."""
    try:
        if not settings.TWILIO_ACCOUNT_SID or not settings.TWILIO_AUTH_TOKEN or not settings.TWILIO_WHATSAPP_NUMBER:
            logger.warning(format_log_message("Twilio credentials not configured, cannot send async message", phone_number=phone_number))
            return
        
        from twilio.rest import Client as TwilioClient
        
        client = TwilioClient(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.messages.create(
            body=message,
            from_=settings.TWILIO_WHATSAPP_NUMBER,
            to=phone_number
        )
        logger.info(format_log_message("Sent async WhatsApp message", phone_number=phone_number, message_preview=message[:50]))
    except Exception as e:
        logger.error(format_log_message("Error sending async WhatsApp message", phone_number=phone_number, error=str(e)), exc_info=True)


@router.post("/twilio/whatsapp")
async def twilio_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    From: str = Form(...),
    Body: str = Form(...),
    ProfileName: Optional[str] = Form(None),
    X_Twilio_Signature: Optional[str] = Header(None, alias="X-Twilio-Signature"),
) -> PlainTextResponse:
    """
    Twilio WhatsApp webhook endpoint.

    Receives incoming WhatsApp messages and responds via the orchestrator.

    Args:
        request: FastAPI request object
        From: Sender's WhatsApp number (e.g., "whatsapp:+919876543210")
        Body: Message text
        ProfileName: Optional profile name from Twilio
        X_Twilio_Signature: Twilio signature header

    Returns:
        TwiML XML response
    """
    # Generate request ID for tracing
    request_id = generate_request_id()
    set_request_id(request_id)

    try:
        # Normalize phone number to session ID
        session_id = normalize_phone_number(From)
        phone_number = session_id  # Same value, clearer name for tools

        logger.info(format_log_message("Received WhatsApp message", phone_number=phone_number, body_preview=Body[:50]))

        # Validate Twilio signature in production
        if settings.APP_ENV == "production" and settings.TWILIO_AUTH_TOKEN:
            if not X_Twilio_Signature:
                logger.warning(format_log_message("Missing Twilio signature header", phone_number=phone_number))
                return _create_twiml_response("Unauthorized request.", status_code=403)

            # Get form data as dict for signature validation
            form_data = await request.form()
            params = {key: value for key, value in form_data.items()}

            # Build full URL
            url = str(request.url)

            # Validate signature
            if not validate_twilio_signature(
                auth_token=settings.TWILIO_AUTH_TOKEN,
                url=url,
                params=params,
                signature=X_Twilio_Signature,
            ):
                logger.warning(format_log_message("Invalid Twilio signature", phone_number=phone_number))
                return _create_twiml_response("Unauthorized request.", status_code=403)
        else:
            logger.debug(format_log_message("Skipping Twilio signature validation (dev mode)"))

        # Rate limiting
        rate_limiter = get_rate_limiter()
        if not rate_limiter.allow(session_id):
            logger.warning(format_log_message("Rate limit exceeded", phone_number=phone_number))
            return _create_twiml_response("You're sending messages too quickly. Please wait a moment and try again.")

        # Get dependencies
        session_store = get_session_store()
        orchestrator = get_orchestrator()

        logger.info(format_log_message("Starting conversation handling", phone_number=phone_number))

        # Load or create session
        from app.core.session import SessionState
        from datetime import datetime, timedelta
        import pytz

        # Get current date/time context for date resolution
        ist = pytz.timezone('Asia/Kolkata')
        now = datetime.now(ist)
        tomorrow = now + timedelta(days=1)
        current_date_str = now.strftime("%A, %B %d, %Y")  # e.g., "Friday, November 28, 2025"
        tomorrow_date_str = tomorrow.strftime("%A, %B %d, %Y")  # e.g., "Saturday, November 29, 2025"
        current_time_str = now.strftime("%I:%M %p")  # e.g., "02:37 AM"
        current_iso = now.isoformat()  # Full ISO format

        session_state = session_store.get(session_id)
        
        # Compute booking state early (before creating system message) so we can include it
        from app.core.booking_state import (
            compute_booking_state,
            format_booking_state_for_prompt,
            get_missing_fields,
        )
        
        # Pre-extract info first to compute state
        extracted_info = extract_info_from_message(Body) if session_state else {}
        
        if session_state is None:
            # Create new session - booking state will be empty initially
            booking_state = compute_booking_state(
                SessionState(messages=[]),
                extracted_info or {},
                current_date_str,
                tomorrow_date_str,
            )
            missing_fields = get_missing_fields(booking_state)
            
            # Build system message with booking state
            booking_state_block = format_booking_state_for_prompt(booking_state, missing_fields)
            
            system_message = ChatMessage(
                role=Role.SYSTEM,
                content=f"""You are GoodFoods BrainBot, a friendly WhatsApp reservation assistant for a multi-branch restaurant chain.

Your job:
- Understand what the user wants
- Fill in missing details with 1–2 short questions
- Use the available tools to search, check availability, book tables or add to waitlists
- Keep the conversation short, clear and natural

GENERAL RULES
- Always read the FULL conversation history before replying.
- Trust [EXTRACTED: …] tags in messages – these are pre-parsed values from the system.
- NEVER ask for the user's phone number – you already know it as {phone_number}.
- Keep answers in 1–3 short sentences, WhatsApp-friendly.

INFORMATION STATE
The system provides you with CURRENT BOOKING STATE and MISSING FIELDS below.

Rules:
- Treat CURRENT BOOKING STATE as the source of truth.
- You may ONLY ask about fields that appear in MISSING FIELDS.
- You MUST NOT ask again about fields that are already filled in CURRENT BOOKING STATE.
- If MISSING FIELDS is empty (none) and city, party_size, time_iso are all known, you MUST call search_restaurants instead of asking more questions.

{booking_state_block}

DATE / TIME CONTEXT
- "today" means {current_date_str}
- "tomorrow" means {tomorrow_date_str}
- Convert relative dates/times to ISO 8601 with +05:30 offset when calling tools.

TOOLS (JSON tool call format)
When you need a tool, respond with PURE JSON only (no extra text, no markdown, no conversational text before the JSON):

1) search_restaurants
Use when city, party_size, and time_iso are all known (check CURRENT BOOKING STATE).
Arguments: {{"party_size": int, "time": string (ISO 8601), "city": string, "cuisine": string | null, "query_text": string | null, "phone_number": "{phone_number}"}}
CRITICAL: When calling a tool, your ENTIRE response must be ONLY the JSON object. Do NOT include any text like "Let me search..." before the JSON.

2) create_reservation
Use when user has picked a branch from search results.
Arguments: {{"branch_id": int, "party_size": int, "time": string (ISO 8601), "phone_number": "{phone_number}", "name": string | null, "special_requests": string | null, "channel": "WHATSAPP"}}

3) add_to_waitlist
Use when no tables available and user agrees to wait.
Arguments: {{"branch_id": int, "party_size": int, "time": string (ISO 8601), "phone_number": "{phone_number}"}}

FEW-SHOT EXAMPLES

Example 1 – greeting:
User: "hi"
Assistant: "Hi! I'm the GoodFoods reservation assistant. I'm here to help you book a table at any of our branches. How can I assist you today?"

Example 2 – tool call when all fields known:
CURRENT BOOKING STATE shows: city=Delhi, party_size=2, time_iso=2025-11-28T20:00:00+05:30, MISSING FIELDS: (none)
User: "find restaurants"
Assistant: {{"tool": "search_restaurants", "arguments": {{"party_size": 2, "time": "2025-11-28T20:00:00+05:30", "city": "Delhi", "phone_number": "{phone_number}"}}}}
""",
            )
            # Create initial state
            session_state = SessionState(messages=[system_message], metadata={"booking_state": booking_state.to_dict()})
            session_store.save(session_id, session_state)
        else:
            # Existing session - update booking state and system message
            # Recompute booking state with new extracted info
            booking_state = compute_booking_state(
                session_state,
                extracted_info or {},
                current_date_str,
                tomorrow_date_str,
            )
            missing_fields = get_missing_fields(booking_state)
            
            # Update system message with current booking state
            booking_state_block = format_booking_state_for_prompt(booking_state, missing_fields)
            
            # Find and update the system message
            system_message_updated = False
            for i, msg in enumerate(session_state.messages):
                if msg.role == Role.SYSTEM:
                    # Update system message with new booking state block
                    # Extract the base prompt (before booking state block)
                    old_content = msg.content
                    if "CURRENT BOOKING STATE" in old_content:
                        # Replace existing booking state block
                        import re
                        new_content = re.sub(
                            r"CURRENT BOOKING STATE.*?MISSING FIELDS:.*?\n",
                            booking_state_block + "\n",
                            old_content,
                            flags=re.DOTALL,
                        )
                    else:
                        # Insert booking state block before DATE / TIME or TOOLS section
                        if "DATE / TIME" in old_content:
                            new_content = old_content.replace(
                                "DATE / TIME",
                                booking_state_block + "\n\nDATE / TIME",
                            )
                        elif "TOOLS" in old_content:
                            new_content = old_content.replace(
                                "TOOLS",
                                booking_state_block + "\n\nTOOLS",
                            )
                        else:
                            # Append at end before examples
                            new_content = old_content + "\n\n" + booking_state_block
                    
                    session_state.messages[i] = ChatMessage(role=Role.SYSTEM, content=new_content)
                    system_message_updated = True
                    break
            
            # Store updated booking state in metadata
            session_state.metadata["booking_state"] = booking_state.to_dict()
            session_store.save(session_id, session_state)
            
            logger.debug(format_log_message("Booking state updated", phone_number=phone_number, state=booking_state.to_dict(), missing=missing_fields))

        # Pre-extract information from user message to help LLM
        # (Note: extracted_info is computed above if session_state was None, otherwise compute here)
        if session_state is not None:
            extracted_info = extract_info_from_message(Body)
        if extracted_info:
            logger.info(format_log_message("Pre-extracted info from message", phone_number=phone_number, extracted=extracted_info))
            # Format extracted info for LLM with clear values
            extraction_parts = []
            if "party_size" in extracted_info:
                extraction_parts.append(f"party_size={extracted_info['party_size']}")
            if "city" in extracted_info:
                extraction_parts.append(f"city='{extracted_info['city']}'")
            if "date_hint" in extracted_info:
                # Convert date hint to actual date for clarity
                if extracted_info["date_hint"] == "tomorrow":
                    extraction_parts.append(f"date='{tomorrow_date_str}' (tomorrow)")
                elif extracted_info["date_hint"] == "today":
                    extraction_parts.append(f"date='{current_date_str}' (today)")
            if "time_hour" in extracted_info:
                hour = extracted_info["time_hour"]
                period = extracted_info.get("time_period", "").upper()
                extraction_parts.append(f"time='{hour}:00 {period}'")
            if "time_hint" in extracted_info and "time_hour" not in extracted_info:
                extraction_parts.append(f"time_hint='{extracted_info['time_hint']}'")
            
            if extraction_parts:
                extraction_note = f" [EXTRACTED: {', '.join(extraction_parts)}]"
                enhanced_body = Body + extraction_note
            else:
                enhanced_body = Body
        else:
            enhanced_body = Body
        
        # Append user message with extraction hints
        user_message = ChatMessage(role=Role.USER, content=enhanced_body)
        session_state = append_message(session_store, session_id, user_message)
        
        # Booking state is already computed and stored above (before appending user message)
        # Reload to get the latest state
        session_state = session_store.get(session_id)
        booking_state_dict = session_state.metadata.get("booking_state", {}) if session_state else {}
        from app.core.booking_state import BookingState
        booking_state = BookingState(**booking_state_dict) if booking_state_dict else BookingState()
        missing_fields = get_missing_fields(booking_state)
        
        logger.debug(format_log_message("Booking state ready", phone_number=phone_number, state=booking_state.to_dict(), missing=missing_fields))

        # CRITICAL FIX: Twilio webhooks timeout after ~10-15 seconds
        # LLM calls take ~15 seconds, so we need to respond immediately and process async
        # Respond immediately with empty TwiML to prevent timeout
        immediate_response = _create_twiml_response("")  # Empty message - we'll send real response async
        
        # Process LLM in background task
        async def process_and_send_response():
            try:
                import time
                llm_start_time = time.time()
                
                # Reload session state (it may have changed)
                current_session_state = session_store.get(session_id)
                if not current_session_state:
                    logger.error(format_log_message("Session not found in background task", phone_number=phone_number))
                    return
                
                # Process conversation with orchestrator
                assistant_message = await orchestrator.handle_conversation(current_session_state.messages)
                
                llm_duration = time.time() - llm_start_time
                logger.info(format_log_message("LLM processing completed", phone_number=phone_number, duration_seconds=round(llm_duration, 2)))

                # Append assistant response to session
                append_message(session_store, session_id, assistant_message)
                
                # Reload session state
                current_session_state = session_store.get(session_id)
                
                # Prepare response text - remove any [EXTRACTED: ...] tags that might have leaked through
                response_text = assistant_message.content.strip() if assistant_message.content else ""
                if not response_text:
                    response_text = "Sorry, something went wrong. Please try again."
                
                # Remove [EXTRACTED: ...] tags from response (they should only be in user messages, not responses)
                import re
                response_text = re.sub(r'\s*\[EXTRACTED:.*?\]', '', response_text).strip()
                
                # Check for reservation
                reservation_created = False
                if current_session_state and current_session_state.messages:
                    for msg in reversed(current_session_state.messages[-10:]):
                        try:
                            role_value = msg.role.value if hasattr(msg.role, 'value') else str(msg.role)
                            if role_value == "tool" and hasattr(msg, 'tool_name') and msg.tool_name == "create_reservation":
                                import json
                                result = json.loads(msg.content)
                                if "reservation_id" in result and "error" not in result:
                                    reservation_created = True
                                    break
                        except Exception as e:
                            logger.debug(f"Error checking message for reservation: {e}")
                            continue
                
                if reservation_created:
                    response_text += "\n\nThank you for choosing GoodFoods! We look forward to serving you. Have a great day! 😊"
                    try:
                        session_store.clear(session_id)
                        logger.info(format_log_message("Reservation confirmed, session cleared", phone_number=phone_number))
                    except Exception as clear_error:
                        logger.warning(format_log_message("Error clearing session", phone_number=phone_number, error=str(clear_error)))
                
                # Send message via Twilio API (async)
                if settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_WHATSAPP_NUMBER:
                    try:
                        from twilio.rest import Client as TwilioClient
                        client = TwilioClient(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
                        # Ensure phone_number has whatsapp: prefix for WhatsApp channel
                        to_number = phone_number if phone_number.startswith("whatsapp:") else f"whatsapp:{phone_number}"
                        message = client.messages.create(
                            body=response_text,
                            from_=settings.TWILIO_WHATSAPP_NUMBER,
                            to=to_number
                        )
                        logger.info(format_log_message("Sent async WhatsApp message", phone_number=phone_number, message_preview=response_text[:50], message_sid=message.sid))
                    except ImportError:
                        logger.error(format_log_message("Twilio library not installed. Install with: pip install twilio", phone_number=phone_number))
                    except Exception as e:
                        logger.error(format_log_message("Error sending async WhatsApp message", phone_number=phone_number, error=str(e)), exc_info=True)
                else:
                    logger.warning(format_log_message("Twilio credentials not configured, cannot send async message", phone_number=phone_number))
                    
            except Exception as e:
                logger.error(format_log_message("Error in async response processing", phone_number=phone_number, error=str(e)), exc_info=True)
        
        # Schedule background task
        background_tasks.add_task(process_and_send_response)
        
        # Return immediate empty response to prevent Twilio timeout
        logger.info(format_log_message("Returning immediate empty response to prevent Twilio timeout", phone_number=phone_number))
        return immediate_response

    except Exception as e:
        logger.error(format_log_message("Error processing Twilio webhook", phone_number=phone_number, error=str(e)), exc_info=True)
        # Return generic error message to user (always return 200 with TwiML for Twilio)
        return _create_twiml_response("Sorry, something went wrong on our end. Please try again in a moment.")

