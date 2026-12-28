import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parent.parent
VECTOR_SIZE = 1024


@dataclass(frozen=True)
class Settings:
    database_url: str
    admin: tuple[str, str]
    public: tuple[str, str]
    provider: str
    base_url: str
    api_key: str
    model: str
    local_search: bool
    search_url: str
    search_key: str
    embedding_model: str


def load() -> Settings:
    load_dotenv(ROOT / ".env")
    env = os.environ.get
    ollama_url = (env("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/") + "/v1"
    if env("OPENAI_API_KEY"):
        ai = {
            "provider": "openai",
            "base_url": env("OPENAI_BASE_URL") or "https://api.openai.com/v1",
            "api_key": env("OPENAI_API_KEY"),
            "model": env("OPENAI_MODEL") or "gpt-6-luna",
        }
    else:
        ai = {
            "provider": "ollama",
            "base_url": ollama_url,
            "api_key": "ollama",
            "model": env("OLLAMA_MODEL") or "qwen3.5:4b",
        }
    local_search = ai["provider"] == "ollama" or (env("LOCAL_SEARCH") or "no").strip().lower() == "yes"
    if local_search:
        search = {"search_url": ollama_url, "search_key": "ollama", "embedding_model": env("OLLAMA_EMBEDDING_MODEL") or "bge-m3"}
    else:
        search = {
            "search_url": ai["base_url"],
            "search_key": ai["api_key"],
            "embedding_model": env("OPENAI_EMBEDDING_MODEL") or "text-embedding-3-small",
        }
    database_url = make_conninfo(
        host=env("DB_HOST", "127.0.0.1"),
        port=env("DB_PORT", "5437"),
        dbname=env("DB_NAME", "portal"),
        user="portal",
        password=env("POSTGRES_PASSWORD", ""),
    )
    return Settings(
        database_url=database_url,
        admin=(env("ADMIN_USERNAME", ""), env("ADMIN_PASSWORD", "")),
        public=(env("PUBLIC_USERNAME", ""), env("PUBLIC_PASSWORD", "")),
        local_search=local_search,
        **ai,
        **search,
    )
