"""Local LLM client using transformers (supports MLX for Apple Silicon)."""

import json
import logging
from typing import Optional

from app.llm.types import ChatMessage, LLMResponse, Role, ToolCall, ToolDefinition

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Custom exception for LLM client errors."""

    pass


class LocalLlamaClient:
    """Local LLM client using transformers library (supports MLX models)."""

    def __init__(
        self,
        model_name: str = "mlx-community/Llama-3.3-70B-Instruct-8bit",
        use_mlx: bool = True,
        device: str = "auto",
    ):
        """
        Initialize the local LLM client.

        Args:
            model_name: Hugging Face model name (MLX models for Apple Silicon)
            use_mlx: Whether to use MLX (Apple Silicon optimized) or regular transformers
            device: Device to run on ("auto", "cpu", "mps" for Apple Silicon)
        """
        self.model_name = model_name
        self.use_mlx = use_mlx
        self.device = device
        self.pipe = None
        self._load_model()

    def _load_model(self):
        """Load the model (lazy loading on first use)."""
        try:
            import transformers
            logger.info(f"Loading local model: {self.model_name}")
            
            # For MLX models, we can use transformers with special handling
            # MLX models are typically loaded via mlx-lm library, but transformers can work too
            # Check if MLX is available and model is MLX format
            is_mlx_model = "mlx" in self.model_name.lower() or "mlx-community" in self.model_name
            
            if is_mlx_model:
                try:
                    # Try to use mlx-lm for better performance on Apple Silicon
                    from mlx_lm import load, generate
                    logger.info("Using MLX-LM for optimized inference")
                    # MLX-LM has different API, we'll handle it in generate()
                    self.mlx_model, self.mlx_tokenizer = load(self.model_name)
                    self.pipe = None  # Use MLX directly
                    logger.info("MLX model loaded successfully")
                    return
                except ImportError:
                    logger.info("MLX-LM not available, falling back to transformers")
                    # Fall through to transformers
                except Exception as e:
                    logger.warning(f"MLX-LM load failed: {e}, falling back to transformers")
                    # Fall through to transformers
            
            # Use standard transformers pipeline
            self.pipe = transformers.pipeline(
                "text-generation",
                model=self.model_name,
                device_map=self.device,
                model_kwargs={"torch_dtype": "auto"} if self.device != "cpu" else {},
            )
            self.mlx_model = None
            self.mlx_tokenizer = None
            logger.info("Transformers model loaded successfully")
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            raise LLMError(f"Failed to load model: {str(e)}") from e

    async def generate(
        self,
        messages: list[ChatMessage],
        tools: Optional[list[ToolDefinition]] = None,
    ) -> LLMResponse:
        """
        Generate a response from the local LLM.

        Args:
            messages: List of chat messages (system, user, assistant, tool)
            tools: Optional list of available tools

        Returns:
            LLMResponse containing either a message or a tool call
        """
        if self.pipe is None:
            self._load_model()

        # Build the prompt with tool instructions
        prompt = self._build_prompt(messages, tools)

        try:
            import asyncio

            # Generate text (synchronous call in async context)
            if self.mlx_model is not None:
                # Use MLX-LM for generation
                from mlx_lm import generate as mlx_generate
                # MLX-LM generate signature: generate(model, tokenizer, prompt, max_tokens=100, temp=0.0, verbose=False)
                result = await asyncio.to_thread(
                    mlx_generate,
                    self.mlx_model,
                    self.mlx_tokenizer,
                    prompt,
                    max_tokens=512,
                    temp=0.7,
                )
                generated_text = result
            else:
                # Use transformers pipeline
                result = await asyncio.to_thread(
                    self.pipe,
                    prompt,
                    max_new_tokens=512,
                    temperature=0.7,
                    return_full_text=False,
                    do_sample=True,
                )

                # Parse the response
                if isinstance(result, list) and len(result) > 0:
                    generated_text = result[0].get("generated_text", "")
                elif isinstance(result, dict):
                    generated_text = result.get("generated_text", "")
                else:
                    generated_text = str(result)

            # Try to parse as tool call
            tool_call = self._parse_tool_call(generated_text)
            if tool_call:
                return LLMResponse.from_tool_call(tool_call)

            # Otherwise, return as normal message
            return LLMResponse.from_message(generated_text.strip())

        except Exception as e:
            logger.error(f"Error generating text: {e}")
            raise LLMError(f"Generation failed: {str(e)}") from e

    def _build_prompt(self, messages: list[ChatMessage], tools: Optional[list[ToolDefinition]]) -> str:
        """
        Build a text prompt from messages and tools.

        Converts chat messages into a format suitable for the LLM,
        including tool definitions in the system message.
        """
        prompt_parts = []

        # Add system message with tool instructions
        system_parts = [
            "You are an intelligent restaurant reservation assistant for GoodFoods.",
            "You help customers make reservations, check availability, and get restaurant recommendations.",
        ]

        if tools:
            system_parts.append("\nYou have access to the following tools:")
            for tool in tools:
                system_parts.append(f"\n- {tool.name}: {tool.description}")
                system_parts.append(f"  Input schema: {json.dumps(tool.input_schema, indent=2)}")

            system_parts.append(
                "\nWhen you need to use a tool, respond with ONLY a JSON object in this exact format:"
            )
            system_parts.append('{"tool": "<tool_name>", "arguments": {...}}')
            system_parts.append(
                "If you do NOT need a tool, respond with natural language as usual."
            )

        prompt_parts.append("System: " + " ".join(system_parts))

        # Add conversation messages
        for msg in messages:
            if msg.role == Role.SYSTEM:
                continue  # Already handled above
            elif msg.role == Role.USER:
                prompt_parts.append(f"User: {msg.content}")
            elif msg.role == Role.ASSISTANT:
                prompt_parts.append(f"Assistant: {msg.content}")
            elif msg.role == Role.TOOL:
                prompt_parts.append(f"Tool ({msg.tool_name or 'unknown'}): {msg.content}")

        prompt_parts.append("Assistant:")

        return "\n".join(prompt_parts)

    def _parse_tool_call(self, text: str) -> Optional[ToolCall]:
        """
        Attempt to parse text as a tool call JSON.

        Returns ToolCall if valid, None otherwise.
        """
        text = text.strip()

        # Try to extract JSON from the text (might have extra text before/after)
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
        """Cleanup resources (models stay loaded in memory)."""
        # For local models, we typically keep them loaded
        # Could add cleanup logic here if needed
        pass

