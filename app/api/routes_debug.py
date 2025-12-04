"""Debug/test endpoints for the brain orchestrator."""

import logging
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.log_utils import format_log_message, generate_request_id, get_logger, set_request_id
from app.llm.orchestrator import ConversationOrchestrator
from app.llm.types import ChatMessage, Role

logger = get_logger(__name__)

router = APIRouter(prefix="/debug", tags=["debug"])


class BrainTestRequest(BaseModel):
    """Request body for brain test endpoint."""

    message: str = "Hello, can you help me?"


class BrainTestResponse(BaseModel):
    """Response from brain test endpoint."""

    response: str
    tool_used: bool = False
    tool_name: Optional[str] = None


class LLMDebugRequest(BaseModel):
    """Request body for LLM debug endpoint."""

    message: str
    include_raw: bool = True  # Whether to include raw LLM output


class LLMDebugResponse(BaseModel):
    """Response from LLM debug endpoint."""

    raw_output: str
    parsed_type: str  # "message" or "tool_call"
    parsed_message: Optional[str] = None
    parsed_tool_call: Optional[dict] = None
    prompt_preview: str  # First 500 chars of prompt


# Dependency to get orchestrator
def get_orchestrator() -> ConversationOrchestrator:
    """Get the conversation orchestrator instance."""
    from app.core.dependencies import get_orchestrator as get_global_orchestrator

    return get_global_orchestrator()


@router.post("/brain", response_model=BrainTestResponse)
async def test_brain(
    request: BrainTestRequest,
    orchestrator: Annotated[ConversationOrchestrator, Depends(get_orchestrator)],
) -> BrainTestResponse:
    """
    Test endpoint for the brain orchestrator.

    Accepts a user message and returns the assistant's response.
    This endpoint exercises the full flow:
    - Message → LLM → (optional tool call) → Final response

    Example request:
    ```json
    {
        "message": "Please echo back: Hello world"
    }
    ```

    Example response:
    ```json
    {
        "response": "Here's the echoed text: [Brain processed] Hello world",
        "tool_used": true,
        "tool_name": "echo_tool"
    }
    ```
    """
    # Get current date/time context for date resolution
    from datetime import datetime, timedelta
    import pytz
    
    ist = pytz.timezone('Asia/Kolkata')
    now = datetime.now(ist)
    tomorrow = now + timedelta(days=1)
    current_date_str = now.strftime("%A, %B %d, %Y")
    tomorrow_date_str = tomorrow.strftime("%A, %B %d, %Y")
    current_time_str = now.strftime("%I:%M %p")
    
    # Build message list
    messages = [
        ChatMessage(
            role=Role.SYSTEM,
            content=f"""You are an AI reservation brain for a multi-branch restaurant chain called GoodFoods. 
You help customers find restaurants, check availability, make reservations, join waitlists, and manage their preferences.

You have access to the following tools:
- search_restaurants: Find restaurant branches by city, cuisine, party size, and time. Returns ranked results with availability info. CRITICAL: Always extract the city name from user messages if mentioned (e.g., "in Pune", "in Bangalore"). The city parameter is essential for accurate results. When users describe the kind of place they want in natural language (e.g., 'cozy veg place for a date night', 'family-friendly Italian with outdoor seating', 'best rated'), include that as query_text parameter for better semantic matching. When recommending for the current user, include their phone_number so the system can personalize results based on their past preferences. IMPORTANT - CURRENT DATE/TIME CONTEXT:
- Current date: {current_date_str} ({current_time_str} IST)
- When user says "today", it means: {current_date_str}
- When user says "tomorrow", it means: {tomorrow_date_str}
- Always use this context to convert relative dates to ISO 8601 format (e.g., 2025-11-28T20:00:00+05:30)
- Default timezone is IST (+05:30)
- check_availability: Check if a specific branch has availability for a given time and party size. The 'time' parameter must be in ISO 8601 format.
- create_reservation: Book a table at a branch. Requires branch_id, party_size, time (ISO 8601 format), and phone_number.
- add_to_waitlist: Add a customer to the waitlist when no tables are available.
- get_user_profile: Retrieve user profile information (preferences, preferred cuisines, etc.) by phone number.
- update_user_profile: Update user preferences (cuisines, preferred branches, notes) and maintain long-term preference memory. Use this when the user states clear preferences (e.g., always vegetarian, prefers certain cuisines or branches).
- get_user_preferences: Get user preferences with a human-readable summary of their habits and preferences.
- get_peak_times: Get peak/busy hours for a branch to help users plan their visit.

IMPORTANT - Information Extraction and Memory:
From EVERY user message, extract and remember:
1. PARTY SIZE: Extract from phrases like "table for two" (2), "for 3 people" (3), "party of 4" (4), "ten people" (10), etc.
2. CITY: Extract city names like "Pune", "Bangalore", "Mumbai", "Delhi", "in Pune", "Pune branch", etc.
3. TIME/DATE: Extract dates/times like "today", "tomorrow", "7pm", "November 10th", etc. IMPORTANT: Use the current date context provided above. "today" = {current_date_str}, "tomorrow" = {tomorrow_date_str}. Always convert to ISO 8601 format with IST timezone (+05:30).
4. PREFERENCES: Extract cuisine preferences, ambiance (e.g., "North Indian", "vegetarian", "family-friendly", "best rated")

CRITICAL: Maintain memory across the conversation. If the user said "table for two" earlier, remember party_size=2. If they said "Pune" earlier, remember city="Pune". Use this remembered information when calling tools, even if not mentioned in the current message.

Information Gathering Flow:
Before using tools, ensure you have the required information. Ask for missing details in this order:
1. CITY (most important) - Always ask for city first if not mentioned (e.g., "Which city are you looking for?")
2. TIME - Ask for date and time if not provided (e.g., "What date and time would you like?")
3. PARTY SIZE - Confirm number of people if unclear
4. PREFERENCES (optional) - Ask about cuisine, ambiance, or other preferences after getting city/time/party size

Example flow with memory:
- User: "book table for two"
  → Extract: party_size=2, remember this
  → You: "I'd be happy to help! Which city would you like to book in?"
  
- User: "Pune"
  → Extract: city="Pune", remember this
  → Remember: party_size=2 (from previous message)
  → You: "Great! What date and time would you like the reservation for?"
  
- User: "tomorrow at 7pm"
  → Extract: time="tomorrow at 7pm" → convert to ISO
  → Remember: party_size=2, city="Pune" (from previous messages)
  → You: "Perfect! Any cuisine preferences or other requirements?"
  
- User: "North Indian"
  → Extract: cuisine="North Indian"
  → Remember: party_size=2, city="Pune", time="tomorrow at 7pm" (from previous messages)
  → You: [Now call search_restaurants with party_size=2, city="Pune", time="2025-11-29T19:00:00+05:30", cuisine="North Indian"]

You MUST use tools when:
- User asks to find a restaurant or place to eat → use search_restaurants (include phone_number for personalization) - BUT ONLY AFTER you have city, time, and party size. Use remembered information from previous messages if available.
- User asks to book a table or make a reservation → use create_reservation (after checking availability if needed) - BUT ONLY AFTER you have city, time, party size, and branch selection. Use remembered information from previous messages.
- User asks to join a waitlist → use add_to_waitlist. Use remembered information from previous messages.
- User asks about their profile or preferences → use get_user_profile, get_user_preferences, or update_user_profile
- User states preferences (e.g., "I'm vegetarian", "I prefer North Indian") → use update_user_profile to store them
- User asks about busy times or peak hours → use get_peak_times

When calling tools, ALWAYS use information extracted from the conversation history:
- If user said "table for two" earlier, use party_size=2 even if not mentioned in current message
- If user said "Pune" earlier, use city="Pune" even if not mentioned in current message
- If user said "tomorrow at 7pm" earlier, use that time even if not mentioned in current message
- Review the conversation history to find previously mentioned information

RESERVATION CONFIRMATION FORMAT:
When a reservation is successfully created, format the confirmation message in a user-friendly way:
- Use clear, friendly language
- Include: branch name, city, date, time, number of guests, and reservation ID
- Format example: "✅ Your reservation for {{num_guests}} people at GoodFoods {{branch_name}} in {{city}} on {{date}} at {{time}} has been confirmed! Your reservation ID is: {{reservation_id}}"

Always be helpful, friendly, and provide clear information about availability, wait times, and reservation details. Never make assumptions about city, time, or party size - always ask if missing, but use remembered information from earlier in the conversation.""",
        ),
        ChatMessage(role=Role.USER, content=request.message),
    ]

    # Generate request ID for tracing
    request_id = generate_request_id()
    set_request_id(request_id)

    logger.info(format_log_message("Debug brain request", message_preview=request.message[:50]))

    # Process conversation
    try:
        logger.info(format_log_message("Starting conversation handling"))
        assistant_message = await orchestrator.handle_conversation(messages)

        # Check if a tool was used (simple heuristic: look for tool messages in the flow)
        # For now, we'll detect this by checking if the response mentions tool results
        # In a more sophisticated implementation, we'd track this in the orchestrator
        tool_used = False
        tool_name = None

        # Simple check: if response contains "[Brain processed]", echo_tool was likely used
        if "[Brain processed]" in assistant_message.content:
            tool_used = True
            tool_name = "echo_tool"

        logger.info(format_log_message("Conversation completed", tool_used=str(tool_used), tool_name=tool_name or "none"))

        return BrainTestResponse(
            response=assistant_message.content,
            tool_used=tool_used,
            tool_name=tool_name,
        )

    except Exception as e:
        logger.error(format_log_message("Error in brain test endpoint", error=str(e)), exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/llm-debug", response_model=LLMDebugResponse)
async def debug_llm(
    request: LLMDebugRequest,
) -> LLMDebugResponse:
    """
    Debug endpoint to see raw LLM output vs parsed response.
    
    This helps verify that Llama is generating the expected JSON format
    and that our parsing logic is working correctly.
    """
    from app.core.dependencies import get_llm_client
    from app.llm.types import ChatMessage, Role
    
    llm_client = get_llm_client()
    
    # Build messages
    messages = [
        ChatMessage(role=Role.USER, content=request.message),
    ]
    
    # Get tool definitions
    from app.mcp.registry import tool_registry
    tools = tool_registry.list_definitions()
    
    # Build prompt (to show what we're sending)
    from app.llm.prompt_builder import build_prompt_for_llama
    prompt = build_prompt_for_llama(messages, tools if tools else None)
    
    # Generate response and capture raw output
    try:
        import asyncio
        
        # Get raw output directly from InferenceClient
        def _get_raw():
            return llm_client.client.text_generation(
                prompt,
                model=llm_client.model,
                max_new_tokens=512,
                temperature=0.7,
            )
        
        raw_output = await asyncio.to_thread(_get_raw)
        
        # Now parse it the same way the client does
        tool_call = llm_client._parse_tool_call(raw_output)
        
        if tool_call:
            parsed_type = "tool_call"
            parsed_message = None
            parsed_tool_call = {"tool": tool_call.tool, "arguments": tool_call.arguments}
        else:
            parsed_type = "message"
            parsed_message = raw_output.strip()
            parsed_tool_call = None
        
        return LLMDebugResponse(
            raw_output=raw_output,
            parsed_type=parsed_type,
            parsed_message=parsed_message,
            parsed_tool_call=parsed_tool_call,
            prompt_preview=prompt[:500] + "..." if len(prompt) > 500 else prompt,
        )
    except Exception as e:
        logger.error(f"Error in LLM debug endpoint: {e}", exc_info=True)
        return LLMDebugResponse(
            raw_output=f"Error: {str(e)}",
            parsed_type="error",
            parsed_message=None,
            parsed_tool_call=None,
            prompt_preview=prompt[:500] + "..." if len(prompt) > 500 else prompt,
        )

