"""Application configuration using pydantic-settings."""

from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # LLM Provider Selection
    llm_provider: Literal["azure", "ollama"] = "ollama"

    # Azure OpenAI Configuration (only needed if llm_provider="azure")
    azure_openai_endpoint: str = ""
    azure_openai_deployment_name: str = ""
    azure_openai_api_key: str = ""

    # Ollama Configuration (only needed if llm_provider="ollama")
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    # MCP Server Configuration
    mcp_endpoint_url: str = "http://localhost:32000/mcp"

    # RAG Vectorial Configuration
    rag_enabled: bool = False
    rag_base_url: str = "http://localhost:8100"
    rag_api_key: str = ""
    rag_top_k: int = 3
    rag_similarity_threshold: float = 0.2
    rag_request_timeout: int = 60

    # Generation limits (important for small CPU-only local models)
    llm_max_tokens: int = 400

    # Agent Server Configuration
    agent_port: int = 8000
    agent_host: str = "0.0.0.0"

    # Conversation Configuration
    max_conversation_history: int = 20
    request_timeout: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


# Global settings instance
settings = Settings()
