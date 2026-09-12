from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://mentor:mentor@localhost:5432/mentor"

    jwt_secret_key: str = "change-me-in-.env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    gemini_api_key_2: str = ""
    llm_model: str = "gemini-3.6-flash"

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    youtube_api_key: str = ""

    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
