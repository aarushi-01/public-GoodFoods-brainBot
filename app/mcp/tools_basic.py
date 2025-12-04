"""Basic tools for testing and demonstration."""

import json
import logging

from app.llm.types import ToolDefinition
from app.mcp.registry import tool_registry

logger = logging.getLogger(__name__)


def echo_tool(arguments: dict) -> dict:
    """
    Echo tool - returns the input text with a prefix.

    Args:
        arguments: Dict with "text" key

    Returns:
        Dict with "echoed_text" key
    """
    text = arguments.get("text", "")
    echoed = f"[Brain processed] {text}"
    return {"echoed_text": echoed}


def register_basic_tools() -> None:
    """Register basic tools in the global tool registry."""
    # Echo tool
    echo_definition = ToolDefinition(
        name="echo_tool",
        description="Echoes back the input text and annotates it as processed by the brain. Useful for testing tool calling.",
        input_schema={
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "The text to echo back",
                },
            },
            "required": ["text"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "echoed_text": {
                    "type": "string",
                    "description": "The echoed text with brain annotation",
                },
            },
        },
    )

    tool_registry.register_tool(echo_definition, echo_tool)
    logger.info("Registered basic tools: echo_tool")

