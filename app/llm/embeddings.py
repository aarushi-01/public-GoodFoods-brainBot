"""Embedding client for generating vector embeddings."""

import logging
from typing import Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Custom exception for embedding client errors."""

    pass


class EmbeddingClient:
    """Client for generating text embeddings via API."""

    def __init__(
        self,
        api_url: str,
        api_key: Optional[str] = None,
        dim: int = 384,
        timeout: float = 30.0,
    ):
        """
        Initialize the embedding client.

        Args:
            api_url: Embedding API URL
            api_key: API key (optional)
            dim: Expected embedding dimension
            timeout: Request timeout in seconds
        """
        self.api_url = api_url
        self.api_key = api_key
        self.dim = dim
        self.timeout = timeout
        self.client = httpx.AsyncClient(timeout=timeout)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for a list of texts.

        Args:
            texts: List of text strings to embed

        Returns:
            List of float vectors, each of dimension self.dim

        Raises:
            EmbeddingError: If the API call fails or dimensions don't match
        """
        if not texts:
            return []

        # Prepare payload for Hugging Face Inference API style endpoint
        # Adjust this based on your actual embedding API format
        payload = {
            "inputs": texts,
        }

        headers = {
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            response = await self.client.post(
                self.api_url,
                json=payload,
                headers=headers,
            )
            response.raise_for_status()

            # Parse response (Hugging Face Inference API returns list of embeddings)
            result = response.json()

            # Handle different response formats
            if isinstance(result, list):
                embeddings = result
            elif isinstance(result, dict) and "embeddings" in result:
                embeddings = result["embeddings"]
            elif isinstance(result, dict) and "data" in result:
                # Some APIs wrap in {"data": [...]}
                embeddings = [item.get("embedding", item) for item in result["data"]]
            else:
                raise EmbeddingError(f"Unexpected response format: {type(result)}")

            # Validate dimensions
            if not embeddings:
                raise EmbeddingError("Empty embeddings returned")

            first_dim = len(embeddings[0]) if isinstance(embeddings[0], list) else len(embeddings[0])
            if first_dim != self.dim:
                logger.error(f"Expected dimension {self.dim}, got {first_dim}")
                raise EmbeddingError(f"Embedding dimension mismatch: expected {self.dim}, got {first_dim}")

            # Ensure all embeddings are lists of floats
            validated_embeddings = []
            for i, emb in enumerate(embeddings):
                if not isinstance(emb, list):
                    raise EmbeddingError(f"Embedding {i} is not a list")
                if len(emb) != self.dim:
                    raise EmbeddingError(f"Embedding {i} has dimension {len(emb)}, expected {self.dim}")
                # Ensure all values are floats
                validated_embeddings.append([float(x) for x in emb])

            return validated_embeddings

        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error from embedding API: {e.response.status_code} - {e.response.text}")
            raise EmbeddingError(f"HTTP error: {e.response.status_code}") from e
        except httpx.TimeoutException as e:
            logger.error(f"Timeout calling embedding API: {e}")
            raise EmbeddingError("Request timeout") from e
        except httpx.RequestError as e:
            logger.error(f"Request error calling embedding API: {e}")
            raise EmbeddingError(f"Request failed: {str(e)}") from e
        except Exception as e:
            logger.error(f"Unexpected error in embedding client: {e}")
            raise EmbeddingError(f"Unexpected error: {str(e)}") from e

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()

