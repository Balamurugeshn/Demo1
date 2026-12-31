from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Travel Planning Multi-Agent API"
    environment: str = "development"
    cors_origins: list[str] = ["http://localhost:5173"]
    database_url: str | None = None
    huggingface_api_token: str | None = None
    huggingface_model_id: str = "Qwen/Qwen2.5-7B-Instruct"
    user_agent: str = "TravelPlanningMultiAgent/0.1 (local development)"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
