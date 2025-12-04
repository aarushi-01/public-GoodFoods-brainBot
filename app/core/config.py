"""Application configuration using Pydantic settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application environment
    APP_ENV: str = "development"

    # Database configuration
    DATABASE_URL: str = "postgresql://user:password@localhost:5432/goodfoods"

    # LLM configuration
    USE_LOCAL_LLM: bool = False  # If True, use local transformers instead of API
    LOCAL_LLM_MODEL: str = "mlx-community/Llama-3.3-70B-Instruct-8bit"  # Model name for local inference

    # Hugging Face API configuration (used if USE_LOCAL_LLM=False and GEMINI_API_KEY not set)
    HUGGINGFACE_API_URL: str = "https://api-inference.huggingface.co/models/meta-llama/Llama-3.1-8B-Instruct"
    HUGGINGFACE_API_KEY: str = ""  # HF_TOKEN for InferenceClient
    HUGGINGFACE_MODEL: str = "meta-llama/Llama-3.1-8B"  # Model name for InferenceClient
    HUGGINGFACE_PROVIDER: str = "featherless-ai"  # Provider for InferenceClient

    # Gemini API configuration (temporary until Llama access)
    GEMINI_API_KEY: str = ""

    # Embedding API configuration
    EMBEDDING_API_URL: str | None = None  # e.g., "https://api-inference.huggingface.co/models/sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_API_KEY: str | None = None
    EMBEDDING_MODEL_DIM: int = 384  # Must match pgvector column dimension

    # Twilio WhatsApp configuration
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_WHATSAPP_NUMBER: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",  # Ignore extra env vars
    )


# Global settings instance
settings = Settings()

