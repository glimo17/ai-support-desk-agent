"""Application configuration using pydantic-settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Azure OpenAI Configuration
    azure_openai_endpoint: str
    azure_openai_deployment_name: str
    azure_openai_api_key: str

    # MCP Server Configuration
    mcp_endpoint_url: str = "http://localhost:32000/mcp"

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
