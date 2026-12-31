from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Travel Planning Multi-Agent API"
    environment: str = "development"
    cors_origins: list[str] = ["http://localhost:5173"]
    database_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model_id: str = "gemini-2.5-flash"
    user_agent: str = "TravelPlanningMultiAgent/0.1 (local development)"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
