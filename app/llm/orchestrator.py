"""Conversation orchestrator - coordinates LLM and tool calls."""

import json
import logging
from typing import Optional

from app.core.log_utils import format_log_message, get_logger
from app.llm.client import LlamaClient
from app.llm.types import ChatMessage, LLMResponse, Role
from app.mcp.registry import ToolRegistry

logger = get_logger(__name__)


class ConversationOrchestrator:
    """Orchestrates conversations between users and the LLM with tool support."""

    def __init__(self, llm_client: LlamaClient, tool_registry: ToolRegistry):
        """
        Initialize the orchestrator.

        Args:
            llm_client: LLM client instance
            tool_registry: Tool registry instance
        """
        self.llm_client = llm_client
        self.tool_registry = tool_registry

    async def handle_conversation(
        self,
        messages: list[ChatMessage],
    ) -> ChatMessage:
        """
        Handle a conversation turn with optional tool calling.

        Takes messages (system+user+assistant+tool), calls LLM,
        optionally runs tool(s), and returns the final assistant message.

        For now, supports a single tool call cycle:
        1. Call LLM with messages and available tools
        2. If tool call: execute tool, add tool message, call LLM again for final answer
        3. If message: return it directly

        Args:
            messages: List of chat messages (conversation history)

        Returns:
            Final assistant ChatMessage
        """
        # Get available tool definitions
        tool_definitions = self.tool_registry.list_definitions()

        # First LLM call
        logger.info(format_log_message("Calling LLM", tool_count=len(tool_definitions)))
        response = await self.llm_client.generate(messages, tools=tool_definitions if tool_definitions else None)

        # Log response type
        if response.type == "tool_call":
            logger.info(format_log_message("LLM returned tool call", tool_name=response.tool_call.tool if response.tool_call else "unknown"))
        else:
            logger.info(format_log_message("LLM returned message", message_length=len(response.message or "")))

        # If it's a tool call, execute it and get final response
        if response.type == "tool_call" and response.tool_call:
            tool_call = response.tool_call
            # Log tool call with argument keys (not values for privacy)
            arg_keys = list(tool_call.arguments.keys()) if tool_call.arguments else []
            logger.info(format_log_message("Executing tool", tool_name=tool_call.tool, arg_keys=",".join(arg_keys)))

            # Get tool handler
            handler = self.tool_registry.get_handler(tool_call.tool)
            if not handler:
                logger.error(format_log_message(f"Tool '{tool_call.tool}' not found in registry"))
                return ChatMessage(
                    role=Role.ASSISTANT,
                    content="Sorry, I had an internal issue processing your request. The requested tool is not available.",
                )

            # Execute tool
            try:
                tool_result = handler(tool_call.arguments)
                tool_result_json = json.dumps(tool_result, ensure_ascii=False)
                logger.info(format_log_message("Tool executed successfully", tool_name=tool_call.tool))

                # Add tool message to conversation
                tool_message = ChatMessage(
                    role=Role.TOOL,
                    content=tool_result_json,
                    tool_name=tool_call.tool,
                )
                messages.append(tool_message)

                # Call LLM again with tool result to generate final user-facing message
                # Don't pass tools to avoid second tool call attempts - just generate a message
                # This prevents the LLM from trying to call additional tools
                logger.info(format_log_message("Calling LLM with tool result (no tools)"))
                final_response = await self.llm_client.generate(messages, tools=None)

                if final_response.type == "tool_call":
                    # If it still tries to call a tool (shouldn't happen with tools=None), handle gracefully
                    logger.warning("LLM attempted tool call even with tools=None - generating response from tool result")
                    
                    # Try to extract a meaningful response from the tool result
                    try:
                        result_data = json.loads(tool_result_json)
                        
                        # Handle search_restaurants result - format as a friendly message
                        if tool_call.tool == "search_restaurants":
                            if "error" in result_data:
                                return ChatMessage(
                                    role=Role.ASSISTANT,
                                    content=f"Sorry, I encountered an issue: {result_data.get('error', 'Unknown error')}",
                                )
                            
                            branches = result_data.get("results", [])
                            if branches:
                                branch_list = []
                                for branch in branches[:5]:  # Show top 5
                                    name = branch.get("branch_name", "Unknown")
                                    rating = branch.get("rating")
                                    city = branch.get("city", "")
                                    occupancy = branch.get("estimated_occupancy", 0)
                                    wait_minutes = branch.get("estimated_wait_minutes")
                                    
                                    # Format branch entry with rating
                                    branch_entry = f"• {name}"
                                    if city:
                                        branch_entry += f" ({city})"
                                    if rating:
                                        branch_entry += f" ⭐ {rating:.1f}"
                                    if occupancy > 0.8:
                                        branch_entry += " (Busy)"
                                    elif wait_minutes and wait_minutes > 0:
                                        branch_entry += f" (~{wait_minutes} min wait)"
                                    
                                    branch_list.append(branch_entry)
                                
                                response_text = "Here are some available options:\n" + "\n".join(branch_list)
                                response_text += "\n\nWhich branch would you like to book?"
                                return ChatMessage(role=Role.ASSISTANT, content=response_text)
                            else:
                                return ChatMessage(
                                    role=Role.ASSISTANT,
                                    content="Sorry, I couldn't find any available restaurants matching your criteria. Would you like to try different options?",
                                )
                        
                        # For create_reservation, generate a friendly confirmation
                        elif tool_call.tool == "create_reservation":
                            if "reservation_id" in result_data and "error" not in result_data:
                                branch_name = result_data.get("branch_name", "the restaurant")
                                city = result_data.get("city", "")
                                date = result_data.get("date", "")
                                time = result_data.get("time", "")
                                num_guests = result_data.get("num_guests", result_data.get("party_size", ""))
                                reservation_id = result_data.get("reservation_id", "")
                                
                                confirmation = f"✅ Your reservation for {num_guests} people at GoodFoods {branch_name}"
                                if city:
                                    confirmation += f" in {city}"
                                if date:
                                    confirmation += f" on {date}"
                                if time:
                                    confirmation += f" at {time}"
                                confirmation += f" has been confirmed! Your reservation ID is: {reservation_id}"
                                
                                return ChatMessage(role=Role.ASSISTANT, content=confirmation)
                    except Exception as e:
                        logger.warning(f"Error generating response from tool result: {e}")
                    
                    # Fallback: try to extract message from the tool call attempt
                    # Sometimes the LLM includes a message along with the tool call
                    if hasattr(final_response, 'tool_call') and final_response.tool_call:
                        # Check if there's any text before the JSON in the raw output
                        # For now, return a generic but helpful message
                        return ChatMessage(
                            role=Role.ASSISTANT,
                            content="I've processed your request. How can I help you further?",
                        )

                # Extract message content, handling empty responses
                message_content = final_response.message or ""
                if not message_content.strip():
                    # If message is empty, try to generate something from the tool result
                    try:
                        result_data = json.loads(tool_result_json)
                        if tool_call.tool == "search_restaurants":
                            branches = result_data.get("results", [])
                            if branches:
                                branch_list = []
                                for branch in branches[:5]:
                                    name = branch.get("branch_name", "Unknown")
                                    rating = branch.get("rating")
                                    city = branch.get("city", "")
                                    occupancy = branch.get("estimated_occupancy", 0)
                                    wait_minutes = branch.get("estimated_wait_minutes")
                                    
                                    branch_entry = f"• {name}"
                                    if city:
                                        branch_entry += f" ({city})"
                                    if rating:
                                        branch_entry += f" ⭐ {rating:.1f}"
                                    if occupancy > 0.8:
                                        branch_entry += " (Busy)"
                                    elif wait_minutes and wait_minutes > 0:
                                        branch_entry += f" (~{wait_minutes} min wait)"
                                    
                                    branch_list.append(branch_entry)
                                message_content = "Here are some available options:\n" + "\n".join(branch_list) + "\n\nWhich branch would you like to book?"
                            else:
                                message_content = "Sorry, I couldn't find any available restaurants matching your criteria. Would you like to try different options?"
                        else:
                            message_content = "I've processed your request. How can I help you further?"
                    except:
                        message_content = "How can I help you with your reservation?"
                
                return ChatMessage(role=Role.ASSISTANT, content=message_content)

            except Exception as e:
                logger.error(format_log_message(f"Error executing tool '{tool_call.tool}'", error=str(e)), exc_info=True)
                return ChatMessage(
                    role=Role.ASSISTANT,
                    content=f"Sorry, I encountered an error while processing your request: {str(e)}",
                )

        # If it's a normal message, return it
        return ChatMessage(role=Role.ASSISTANT, content=response.message or "")

