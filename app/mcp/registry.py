"""MCP-style tool registry for managing available tools."""

import logging
from collections.abc import Callable
from typing import Optional

from app.llm.types import ToolDefinition

logger = logging.getLogger(__name__)

# Type alias for tool handler functions
ToolFn = Callable[[dict], dict]


class ToolRegistry:
    """Registry for MCP-style tools."""

    def __init__(self):
        """Initialize an empty tool registry."""
        # Internal storage: {tool_name: (ToolDefinition, ToolFn)}
        self._tools: dict[str, tuple[ToolDefinition, ToolFn]] = {}

    def register_tool(self, definition: ToolDefinition, handler: ToolFn) -> None:
        """
        Register a tool with its definition and handler.

        Args:
            definition: Tool definition with name, description, schemas
            handler: Callable that takes a dict of arguments and returns a dict result
        """
        if definition.name in self._tools:
            logger.warning(f"Tool '{definition.name}' is already registered. Overwriting.")

        self._tools[definition.name] = (definition, handler)
        logger.debug(f"Registered tool: {definition.name}")

    def get_definition(self, name: str) -> Optional[ToolDefinition]:
        """
        Get the definition for a tool by name.

        Args:
            name: Tool name

        Returns:
            ToolDefinition if found, None otherwise
        """
        if name in self._tools:
            return self._tools[name][0]
        return None

    def get_handler(self, name: str) -> Optional[ToolFn]:
        """
        Get the handler function for a tool by name.

        Args:
            name: Tool name

        Returns:
            Tool handler function if found, None otherwise
        """
        if name in self._tools:
            return self._tools[name][1]
        return None

    def list_definitions(self) -> list[ToolDefinition]:
        """
        Get a list of all registered tool definitions.

        Returns:
            List of ToolDefinition objects
        """
        return [definition for definition, _ in self._tools.values()]

    def has_tool(self, name: str) -> bool:
        """
        Check if a tool is registered.

        Args:
            name: Tool name

        Returns:
            True if tool exists, False otherwise
        """
        return name in self._tools


# Global tool registry instance
tool_registry = ToolRegistry()

