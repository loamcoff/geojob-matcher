"""Application settings — loaded from .env file."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM — use Anthropic Claude or OpenAI GPT-4o (set one)
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""

    # Company data source
    GOOGLE_PLACES_API_KEY: str = ""

    # Which LLM provider to use: "anthropic" | "openai"
    LLM_PROVIDER: str = "anthropic"

    # Scraper limits
    SCRAPER_TIMEOUT_S: float = 10.0
    SCRAPER_MAX_PAGES_PER_COMPANY: int = 5


settings = Settings()
