import pytest

from portal import settings


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(settings, "load_dotenv", lambda path: None)
    for name in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL", "OPENAI_EMBEDDING_MODEL", "OLLAMA_URL", "OLLAMA_MODEL", "OLLAMA_EMBEDDING_MODEL", "LOCAL_SEARCH"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_no_key_means_everything_runs_on_this_computer(env):
    loaded = settings.load()
    assert (loaded.provider, loaded.embedding_model, loaded.local_search) == ("ollama", "bge-m3", True)
    assert loaded.base_url == loaded.search_url == "http://127.0.0.1:11434/v1"


def test_key_means_the_cloud_does_both(env):
    env.setenv("OPENAI_API_KEY", "test")
    loaded = settings.load()
    assert (loaded.provider, loaded.embedding_model, loaded.local_search) == ("openai", "text-embedding-3-small", False)
    assert loaded.search_url == loaded.base_url


def test_local_search_keeps_the_key_away_from_ollama(env):
    env.setenv("OPENAI_API_KEY", "test")
    env.setenv("LOCAL_SEARCH", "yes")
    loaded = settings.load()
    assert (loaded.provider, loaded.embedding_model) == ("openai", "bge-m3")
    assert loaded.search_key == "ollama"
