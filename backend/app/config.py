from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Eden Travel Assistant API"
    environment: str = "development"
    cors_origins: list[str] = ["http://localhost:5173"]
    database_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model_id: str = "gemini-2.5-flash"
    gemini_web_search_enabled: bool = False
    gemini_web_search_model_id: str | None = None
    user_agent: str = "TravelPlanningMultiAgent/0.1 (local development)"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
