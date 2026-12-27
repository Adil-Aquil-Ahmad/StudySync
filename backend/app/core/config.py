from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://mentor:mentor@localhost:5432/mentor"
    # Where uploaded books and answer photos are kept. Empty means backend/data (dev);
    # the desktop app points it at the user's app-data folder.
    studysync_data_dir: str = ""
    # Desktop builds only, set by the shell from its setup wizard: every account created
    # on the machine starts with the study lock on, protected by the parent's PIN.
    studysync_desktop_pin_hash: str = ""
    studysync_default_minutes: int = 60
    # Desktop builds only: a secret the shell sets on each start. Requests that load a
    # content pack must carry it, so a page inside the app cannot load one itself.
    studysync_desktop_token: str = ""
    studysync_timezone: str = "UTC"

    jwt_secret_key: str = "change-me-in-.env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    gemini_api_key_2: str = ""
    gemini_api_key_3: str = ""
    llm_model: str = "gemini-3.6-flash"

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    # Any number of extra keys, comma-separated. Free keys run out daily, so the app
    # moves on to the next key (then the next provider) instead of switching AI off.
    gemini_api_keys: str = ""
    groq_api_keys: str = ""

    youtube_api_key: str = ""
    # More YouTube Data API keys, comma separated, tried in turn when one's daily quota
    # is used up (the desktop app passes the keys added in Settings this way).
    youtube_api_keys: str = ""

    # Local, offline inference. When set, it is preferred over any cloud provider.
    local_llm_base_url: str = ""
    local_llm_model: str = ""
    prefer_local_llm: bool = True
    # Upper bound on a single cloud model request before failing over to the next provider.
    llm_request_timeout_seconds: float = 60.0

    # CPU inference pays for every token in wall-clock time, so the sizes that drive
    # prompt length and output length are configurable per machine rather than fixed.
    # Defaults here are tuned for a ~2-3B model on CPU; raise them on better hardware.
    chapter_context_chars: int = 3000
    max_chapters_in_context: int = 2
    quiz_question_count: int = 5

    # Retrieval (RAG) over the student's own material. Keyword (BM25) scoring always
    # runs; embeddings are added when a provider is available. "auto" picks the local
    # server when one is configured and preferred, else Gemini, else keyword-only.
    embedding_provider: str = "auto"  # auto | local | gemini | none
    embedding_model: str = ""  # default: nomic-embed-text (local), gemini-embedding-001
    rag_top_k: int = 4
    rag_chunk_chars: int = 1200
    rag_chunk_overlap: int = 200
    rag_context_chars: int = 5000

    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def data_dir() -> "Path":
    """Root folder for uploaded files."""
    from pathlib import Path

    configured = get_settings().studysync_data_dir
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / "data"
