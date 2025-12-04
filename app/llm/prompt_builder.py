"""Prompt builder optimized for Llama-3.1-8B tool calling."""

import json
from typing import Optional

from app.llm.types import ChatMessage, Role, ToolDefinition


def build_prompt_for_llama(
    messages: list[ChatMessage],
    tools: Optional[list[ToolDefinition]] = None,
    extracted_info: Optional[dict] = None,
) -> str:
    """
    Build a Llama-optimized prompt with explicit JSON tool-calling instructions.
    
    This function creates a prompt that:
    - Clearly explains when to use tools vs natural language
    - Provides explicit JSON format requirements
    - Includes few-shot examples for common tool calls
    - Formats tool descriptions in a Llama-friendly way
    """
    prompt_parts = []
    
    # Check if there's already a system message in the conversation
    existing_system_msg = None
    for msg in messages:
        if msg.role == Role.SYSTEM:
            existing_system_msg = msg
            break
    
    if existing_system_msg:
        # Use the existing system message (from routes_twilio or routes_debug)
        # Add tool calling instructions to it
        system_content = existing_system_msg.content
        tool_calling_rules = """

CRITICAL RULES FOR TOOL CALLING:
1. When you need to use a tool, your ENTIRE response MUST be PURE JSON ONLY, with no extra text.
2. The JSON format is EXACTLY: {"tool": "<tool_name>", "arguments": { ... }}
3. The "arguments" object MUST contain ONLY the keys defined in the tool schema.
4. Do NOT wrap JSON in markdown code blocks (no ```json or ```).
5. Do NOT add any text before or after the JSON.
6. If you don't need a tool, respond in normal natural language.

MEMORY & EXTRACTION RULES:
- Before responding, review ALL previous messages in the conversation
- Extract from CURRENT message FIRST: party_size (from "table for X", "X people"), city, time
- Then use remembered values from earlier messages
- CRITICAL: "table for 5" = party_size=5. "for 5 people" = party_size=5. Extract immediately!
- Don't ask "for how many people?" if user already said "table for X" or "X people"."""
        prompt_parts.append(f"System: {system_content}{tool_calling_rules}")
    else:
        # Create default system instruction if none exists
        system_instruction = """You are GoodFoods BrainBot, an AI assistant for restaurant reservations.

CRITICAL RULES FOR TOOL CALLING:
1. When you need to use a tool, your ENTIRE response MUST be PURE JSON ONLY, with no extra text.
2. The JSON format is EXACTLY: {"tool": "<tool_name>", "arguments": { ... }}
3. The "arguments" object MUST contain ONLY the keys defined in the tool schema.
4. Do NOT wrap JSON in markdown code blocks (no ```json or ```).
5. Do NOT add any text before or after the JSON.
6. If you don't need a tool, respond in normal natural language.

EXTRACTION RULE: "table for X" or "for X people" = party_size=X. Extract immediately!

FEW-SHOT EXAMPLES (learn from these, then respond to the actual user query):

Example 1 - Extract party size:
User: "i want to book a table for 5"
Assistant: Great! Can I know the City you are interested in booking with us?
(Note: Extracted party_size=5 from "table for 5", only asking for city)

Example 2 - Search restaurants:
User: "Find restaurants in Pune for 2 people today at 7pm"
Assistant: {"tool": "search_restaurants", "arguments": {"party_size": 2, "time": "2025-11-28T19:00:00+05:30", "city": "Pune"}}

Example 3 - Create reservation:
User: "Book a table at branch 132 for 2 people today at 8pm"
Assistant: {"tool": "create_reservation", "arguments": {"branch_id": 132, "party_size": 2, "time": "2025-11-28T20:00:00+05:30", "phone_number": "+919876543210"}}

Example 4 - Natural language (no tool):
User: "Thank you!"
Assistant: You're welcome! Have a great day!

IMPORTANT: When responding to the ACTUAL user query below, respond ONLY with:
- PURE JSON for tool calls (no examples, no extra text)
- OR natural language for regular responses
Do NOT repeat these examples in your response."""
        prompt_parts.append(f"System: {system_instruction}")
    
    # Add tool descriptions in a concise, Llama-friendly format
    # Keep it SHORT to avoid prompt length issues
    if tools:
        prompt_parts.append("\nAVAILABLE TOOLS (use JSON format when calling):")
        for tool in tools:
            # Extract required and optional fields
            schema = tool.input_schema
            required = schema.get("required", [])
            properties = schema.get("properties", {})
            
            # Build VERY concise description (limit length)
            tool_desc = f"\n{tool.name}: {tool.description[:100]}"  # Limit description length
            # Only list required args to keep it short
            req_args = [f"{name}({properties[name].get('type', 'string')})" for name in required]
            if req_args:
                tool_desc += f" | Required: {', '.join(req_args)}"
            
            prompt_parts.append(tool_desc)
    
    # Add conversation history with explicit memory instruction
    prompt_parts.append("\nCONVERSATION HISTORY (review ALL messages to extract and remember: city, party_size, time, branch_name):")
    for msg in messages:
        if msg.role == Role.SYSTEM:
            continue  # Already handled above
        elif msg.role == Role.USER:
            prompt_parts.append(f"User: {msg.content}")
        elif msg.role == Role.ASSISTANT:
            # For assistant messages, check if it's a tool call or regular message
            prompt_parts.append(f"Assistant: {msg.content}")
        elif msg.role == Role.TOOL:
            # Format tool results concisely
            try:
                tool_result = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                tool_result_str = json.dumps(tool_result, ensure_ascii=False)
                # Truncate very long tool results
                if len(tool_result_str) > 500:
                    tool_result_str = tool_result_str[:500] + "... (truncated)"
                prompt_parts.append(f"Tool ({msg.tool_name or 'unknown'}): {tool_result_str}")
            except:
                prompt_parts.append(f"Tool ({msg.tool_name or 'unknown'}): {msg.content[:200]}")
    
    # Add explicit extraction reminder before response (only if tools are available)
    if tools:
        extraction_reminder = "\nBEFORE RESPONDING:"
        
        # Use pre-extracted info if available
        if extracted_info:
            extraction_reminder += f"\nPRE-EXTRACTED FROM CURRENT MESSAGE: {extracted_info}"
            if "party_size" in extracted_info:
                extraction_reminder += f"\n- party_size={extracted_info['party_size']} (extracted from message - use this!)"
            if "city" in extracted_info:
                extraction_reminder += f"\n- city='{extracted_info['city']}' (extracted from message - use this!)"
            if "time_hint" in extracted_info:
                extraction_reminder += f"\n- time_hint='{extracted_info['time_hint']}' (extract and convert to ISO)"
        else:
            # Check the last user message for extraction patterns
            last_user_msg = None
            for msg in reversed(messages):
                if msg.role == Role.USER:
                    last_user_msg = msg.content.lower()
                    break
            
            if last_user_msg:
                # Check for party size patterns
                if "table for" in last_user_msg or ("for" in last_user_msg and any(char.isdigit() for char in last_user_msg)):
                    extraction_reminder += "\n- Extract party_size from current message (look for numbers after 'table for' or 'for')"
                if any(city in last_user_msg for city in ["pune", "mumbai", "delhi", "bangalore", "pun", "city"]):
                    extraction_reminder += "\n- Extract city from current message"
                if any(time_word in last_user_msg for time_word in ["today", "tomorrow", "pm", "am", "evening", "night"]):
                    extraction_reminder += "\n- Extract time/date from current message"
        
        extraction_reminder += "\n- Review ALL previous messages for remembered values (city, party_size, time)"
        extraction_reminder += "\n- Use remembered values - don't re-ask if already provided!"
        
        prompt_parts.append(extraction_reminder)
    else:
        # When tools=None, explicitly tell LLM to respond with natural language only
        prompt_parts.append("\nIMPORTANT: You do NOT have access to tools right now. Respond with natural language only, no JSON tool calls.")
    
    prompt_parts.append("\nAssistant:")
    
    return "\n".join(prompt_parts)

