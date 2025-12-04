"""Gemini API client (temporary until Llama access is available)."""

import json
import logging
from typing import Optional

import httpx

from app.core.config import settings
from app.llm.types import ChatMessage, LLMResponse, Role, ToolCall, ToolDefinition

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Custom exception for LLM client errors."""
    pass


class GeminiClient:
    """Client for Google Gemini API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-2.5-flash",
        timeout: float = 30.0,
    ):
        """
        Initialize the Gemini client.

        Args:
            api_key: Gemini API key (defaults to settings.GEMINI_API_KEY)
            model: Model name (default: gemini-2.0-flash-exp)
            timeout: Request timeout in seconds
        """
        self.api_key = api_key or settings.GEMINI_API_KEY
        # Remove "models/" prefix if present
        self.model = model.replace("models/", "")
        self.timeout = timeout
        self.client = httpx.AsyncClient(timeout=timeout)
        # Use v1beta API (works with available models)
        self.api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"

    async def generate(
        self,
        messages: list[ChatMessage],
        tools: Optional[list[ToolDefinition]] = None,
    ) -> LLMResponse:
        """
        Generate a response from Gemini.

        Args:
            messages: List of chat messages
            tools: Optional list of available tools

        Returns:
            LLMResponse containing either a message or a tool call
        """
        # Convert messages to Gemini format
        contents = []
        for msg in messages:
            if msg.role == Role.SYSTEM:
                # Gemini doesn't have system role, prepend to first user message
                continue
            elif msg.role == Role.USER:
                contents.append({"role": "user", "parts": [{"text": msg.content}]})
            elif msg.role == Role.ASSISTANT:
                contents.append({"role": "model", "parts": [{"text": msg.content}]})
            elif msg.role == Role.TOOL:
                # Tool messages as text
                contents.append({"role": "user", "parts": [{"text": f"Tool result ({msg.tool_name}): {msg.content}"}]})

        # Add system instruction if present
        system_msg = next((m.content for m in messages if m.role == Role.SYSTEM), None)
        if system_msg:
            # Prepend system message to first user message
            if contents and contents[0]["role"] == "user":
                contents[0]["parts"][0]["text"] = f"{system_msg}\n\n{contents[0]['parts'][0]['text']}"

        # Add tool instructions if tools are provided
        if tools:
            tool_instruction = "\n\nYou have access to these tools. When you need to use one, respond with ONLY a JSON object: {\"tool\": \"<tool_name>\", \"arguments\": {...}}\n\nTools:\n"
            for tool in tools:
                tool_instruction += f"- {tool.name}: {tool.description}\n"
            tool_instruction += "\nIf you don't need a tool, respond normally."
            
            if contents and contents[0]["role"] == "user":
                contents[0]["parts"][0]["text"] = tool_instruction + "\n\n" + contents[0]["parts"][0]["text"]

        payload = {
            "contents": contents,
        }

        headers = {
            "Content-Type": "application/json",
        }

        try:
            response = await self.client.post(
                f"{self.api_url}?key={self.api_key}",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()

            result = response.json()
            
            # Extract text from Gemini response
            if "candidates" in result and len(result["candidates"]) > 0:
                candidate = result["candidates"][0]
                if "content" in candidate and "parts" in candidate["content"]:
                    generated_text = candidate["content"]["parts"][0].get("text", "")
                else:
                    generated_text = ""
            else:
                generated_text = ""

            # Try to parse as tool call
            tool_call = self._parse_tool_call(generated_text)
            if tool_call:
                return LLMResponse.from_tool_call(tool_call)

            return LLMResponse.from_message(generated_text.strip())

        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error from Gemini API: {e.response.status_code} - {e.response.text}")
            raise LLMError(f"HTTP error: {e.response.status_code}") from e
        except httpx.TimeoutException as e:
            logger.error(f"Timeout calling Gemini API: {e}")
            raise LLMError("Request timeout") from e
        except httpx.RequestError as e:
            logger.error(f"Request error calling Gemini API: {e}")
            raise LLMError(f"Request failed: {str(e)}") from e
        except Exception as e:
            logger.error(f"Unexpected error in Gemini client: {e}")
            raise LLMError(f"Unexpected error: {str(e)}") from e

    def _parse_tool_call(self, text: str) -> Optional[ToolCall]:
        """Parse text as a tool call JSON."""
        text = text.strip()
        start_idx = text.find("{")
        end_idx = text.rfind("}")

        if start_idx == -1 or end_idx == -1 or start_idx >= end_idx:
            return None

        json_str = text[start_idx : end_idx + 1]

        try:
            data = json.loads(json_str)
            if isinstance(data, dict) and "tool" in data and "arguments" in data:
                return ToolCall(tool=data["tool"], arguments=data["arguments"])
        except json.JSONDecodeError:
            pass

        return None

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()

