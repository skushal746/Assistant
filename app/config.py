from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # RDBMS (source of truth). Use mysql+pymysql://... in real runs; sqlite:// works for quick tests.
    database_url: str = "mysql+pymysql://dealer:dealer@127.0.0.1:3306/dealership"

    # Vector DB (ChromaDB, embedded and persisted to disk).
    chroma_path: str = "./data/chroma"
    chroma_collection: str = "vehicle_inventory"

    # Embeddings: "fastembed" (local ONNX model) or "hash" (deterministic, offline, for tests only).
    embedding_provider: str = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"

    # LLM
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    retrieval_top_k: int = 5

    # Speech
    whisper_model: str = "base.en"
    tts_lang: str = "en"


@lru_cache
def get_settings() -> Settings:
    return Settings()
