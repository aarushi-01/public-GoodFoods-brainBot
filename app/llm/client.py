"""LLM client for Hugging Face Inference API (Llama 3.1 8B)."""

import json
import logging
from typing import Optional

import httpx
from huggingface_hub import InferenceClient

from app.core.config import settings
from app.llm.prompt_builder import build_prompt_for_llama
from app.llm.types import ChatMessage, LLMResponse, Role, ToolCall, ToolDefinition

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Custom exception for LLM client errors."""

    pass


class LlamaClient:
    """Client for Llama 3.1 8B via Hugging Face InferenceClient."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        timeout: float = 30.0,
    ):
        """
        Initialize the LLM client using Hugging Face InferenceClient.

        Args:
            api_key: Hugging Face API key (defaults to settings.HUGGINGFACE_API_KEY)
            model: Model name (defaults to settings.HUGGINGFACE_MODEL)
            provider: Provider name (defaults to settings.HUGGINGFACE_PROVIDER)
            timeout: Request timeout in seconds
        """
        self.api_key = api_key or settings.HUGGINGFACE_API_KEY
        self.model = model or settings.HUGGINGFACE_MODEL
        self.provider = provider or settings.HUGGINGFACE_PROVIDER
        self.timeout = timeout
        
        # Initialize InferenceClient
        if not self.api_key:
            raise ValueError("HUGGINGFACE_API_KEY (HF_TOKEN) is required")
        
        self.client = InferenceClient(
            provider=self.provider,
            api_key=self.api_key,
        )
        logger.info(f"Initialized Hugging Face InferenceClient with model: {self.model}, provider: {self.provider}")

    async def generate(
        self,
        messages: list[ChatMessage],
        tools: Optional[list[ToolDefinition]] = None,
    ) -> LLMResponse:
        """
        Generate a response from the LLM using Hugging Face InferenceClient.

        Args:
            messages: List of chat messages (system, user, assistant, tool)
            tools: Optional list of available tools

        Returns:
            LLMResponse containing either a message or a tool call

        Raises:
            LLMError: If the API call fails
        """
        # Build the prompt with tool instructions
        prompt = self._build_prompt(messages, tools)

        try:
            import asyncio
            
            # InferenceClient.text_generation is synchronous, so we run it in a thread
            def _generate():
                try:
                    logger.debug(f"Calling InferenceClient.text_generation with model={self.model}, prompt_length={len(prompt)}")
                    result = self.client.text_generation(
                        prompt,
                        model=self.model,
                        max_new_tokens=512,  # Moderate for natural responses
                        temperature=0.2,  # Lower for more deterministic tool calls
                        top_p=0.9,
                    )
                    logger.debug(f"InferenceClient returned: type={type(result)}, length={len(result) if result else 0}, value_preview={str(result)[:200] if result else 'EMPTY'}")
                    if not result:
                        logger.error(f"InferenceClient returned empty! Prompt length: {len(prompt)}, model: {self.model}")
                    return result or ""
                except Exception as e:
                    logger.error(f"InferenceClient.text_generation error: {e}", exc_info=True)
                    raise
            
            # Run in async context
            generated_text = await asyncio.to_thread(_generate)
            
            # Log raw output for debugging
            if generated_text:
                logger.debug(f"Raw LLM output (first 500 chars): {generated_text[:500]}")
            else:
                logger.warning(f"LLM returned empty response! Prompt length: {len(prompt)}")
                logger.debug(f"Prompt preview (first 1000 chars): {prompt[:1000]}")

            # First, try to parse as tool call (JSON with "tool" and "arguments" keys)
            # Check the FULL text for tool calls, even if there's text before it
            tool_call = self._parse_tool_call(generated_text)
            if tool_call:
                logger.info(f"Parsed tool call: {tool_call.tool}")
                return LLMResponse.from_tool_call(tool_call)

            # Otherwise, return as normal message
            # Don't use fallback - raise error if empty so we can debug
            if not generated_text or not generated_text.strip():
                logger.error(f"LLM generated empty response! Prompt length: {len(prompt)}, model: {self.model}")
                raise LLMError("LLM returned empty response - check prompt length and API status")
            
            # Extract only the first response (stop at next "User:" or "Assistant:" marker)
            # BUT: if we see "Assistant:" followed by JSON, that's likely a tool call - try parsing it
            response_text = generated_text.strip()
            
            # Check if there's a tool call after "Assistant:" marker
            if "Assistant:" in response_text:
                # Try to extract the part after "Assistant:" which might contain a tool call
                assistant_parts = response_text.split("Assistant:", 1)
                if len(assistant_parts) > 1:
                    after_assistant = assistant_parts[1].strip()
                    # Try parsing this part as a tool call
                    tool_call_after = self._parse_tool_call(after_assistant)
                    if tool_call_after:
                        logger.info(f"Parsed tool call after 'Assistant:' marker: {tool_call_after.tool}")
                        return LLMResponse.from_tool_call(tool_call_after)
            
            # Find where the actual response ends (before any continuation)
            # Look for conversation markers that indicate the LLM is continuing the format
            lines = response_text.split('\n')
            first_response = []
            found_marker = False
            
            for line in lines:
                line_stripped = line.strip()
                # Stop if we see conversation markers (LLM continuing the format)
                # BUT: if the line after "Assistant:" looks like JSON, don't stop - it might be a tool call
                if line_stripped.startswith('User:'):
                    found_marker = True
                    break
                elif line_stripped.startswith('Assistant:'):
                    # Check if the next line or rest of this line contains JSON
                    line_after = line_stripped[len("Assistant:"):].strip()
                    if line_after and '{' in line_after:
                        # Might be a tool call, try parsing
                        tool_call_in_line = self._parse_tool_call(line_after)
                        if tool_call_in_line:
                            logger.info(f"Parsed tool call in 'Assistant:' line: {tool_call_in_line.tool}")
                            return LLMResponse.from_tool_call(tool_call_in_line)
                    found_marker = True
                    break
                # Add non-empty lines
                if line_stripped:
                    first_response.append(line_stripped)
            
            # Join lines, but preserve natural line breaks for readability
            if first_response:
                # If we have multiple lines, join with spaces (for natural flow)
                # But if it's clearly a list or structured, keep newlines
                if len(first_response) == 1 or all(len(line) < 50 for line in first_response):
                    final_response = ' '.join(first_response).strip()
                else:
                    final_response = '\n'.join(first_response).strip()
            else:
                # Fallback: take first line or first 500 chars
                final_response = response_text.split('\n')[0].strip()
                if not final_response:
                    final_response = response_text[:500].strip()
            
            # Clean up: remove any trailing reminder text and extraction tags
            if '(Remember:' in final_response:
                final_response = final_response.split('(Remember:')[0].strip()
            
            # Remove [EXTRACTED: ...] tags that might have been copied from conversation history
            import re
            final_response = re.sub(r'\s*\[EXTRACTED:.*?\]', '', final_response).strip()
            
            logger.debug(f"Extracted response (length={len(final_response)}): {final_response[:200]}")
            return LLMResponse.from_message(final_response)

        except Exception as e:
            logger.error(f"Error calling Hugging Face InferenceClient: {e}", exc_info=True)
            raise LLMError(f"Request failed: {str(e)}") from e

    def _build_prompt(self, messages: list[ChatMessage], tools: Optional[list[ToolDefinition]]) -> str:
        """
        Build a Llama-optimized prompt with explicit tool-calling instructions and few-shot examples.
        """
        return build_prompt_for_llama(messages, tools)

    def _parse_tool_call(self, text: str) -> Optional[ToolCall]:
        """
        Attempt to parse text as a tool call JSON.
        
        Handles various formats:
        - Pure JSON: {"tool": "...", "arguments": {...}}
        - JSON with markdown: ```json {...} ```
        - JSON with extra text: Some text {"tool": "...", "arguments": {...}} more text
        
        Returns ToolCall if valid, None otherwise.
        """
        text = text.strip()
        
        # Remove markdown code blocks if present
        if "```json" in text:
            start = text.find("```json") + 7
            end = text.find("```", start)
            if end != -1:
                text = text[start:end].strip()
        elif "```" in text:
            start = text.find("```") + 3
            end = text.find("```", start)
            if end != -1:
                text = text[start:end].strip()

        # Try to extract JSON from the text (might have extra text before/after)
        # Look for {...} pattern
        start_idx = text.find("{")
        end_idx = text.rfind("}")

        if start_idx == -1 or end_idx == -1 or start_idx >= end_idx:
            return None

        json_str = text[start_idx : end_idx + 1]

        try:
            data = json.loads(json_str)
            if isinstance(data, dict) and "tool" in data and "arguments" in data:
                # Validate that arguments is a dict
                if isinstance(data["arguments"], dict):
                    return ToolCall(tool=data["tool"], arguments=data["arguments"])
        except json.JSONDecodeError as e:
            logger.debug(f"Failed to parse JSON tool call: {e}, text: {json_str[:100]}")
            pass

        return None

    async def close(self):
        """Close the client (InferenceClient doesn't need explicit closing)."""
        # InferenceClient doesn't have an async close method
        pass

