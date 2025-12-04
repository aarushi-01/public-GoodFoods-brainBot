"""Core types for LLM chat and tool calling."""

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Role(str, Enum):
    """Chat message role enum."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ChatMessage(BaseModel):
    """Chat message model."""

    role: Role
    content: str
    tool_name: Optional[str] = Field(None, description="Tool name for tool messages")


class ToolDefinition(BaseModel):
    """MCP-style tool definition with JSON schema."""

    name: str = Field(..., description="Tool name/identifier")
    description: str = Field(..., description="Human-readable tool description")
    input_schema: dict = Field(..., description="JSON schema for tool input parameters")
    output_schema: Optional[dict] = Field(None, description="Optional JSON schema for tool output")


class ToolCall(BaseModel):
    """Tool call request from LLM."""

    tool: str = Field(..., description="Tool name to call")
    arguments: dict = Field(..., description="Tool arguments as a dictionary")


class LLMResponse(BaseModel):
    """LLM response - either a message or a tool call."""

    type: Literal["message", "tool_call"] = Field(..., description="Response type discriminator")
    message: Optional[str] = Field(None, description="Assistant message content (if type='message')")
    tool_call: Optional[ToolCall] = Field(None, description="Tool call request (if type='tool_call')")

    @classmethod
    def from_message(cls, message: str) -> "LLMResponse":
        """Create a message response."""
        return cls(type="message", message=message, tool_call=None)

    @classmethod
    def from_tool_call(cls, tool_call: ToolCall) -> "LLMResponse":
        """Create a tool call response."""
        return cls(type="tool_call", message=None, tool_call=tool_call)

