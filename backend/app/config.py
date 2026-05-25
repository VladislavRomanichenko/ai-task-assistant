from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = Field(default="development", alias="APP_ENV")
    tz: str = Field(default="Europe/Moscow", alias="TZ")

    backend_host: str = Field(default="0.0.0.0", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")

    sqlite_path: str = Field(default="./data/app.db", alias="SQLITE_PATH")

    qdrant_host: str = Field(default="localhost", alias="QDRANT_HOST")
    qdrant_port: int = Field(default=6333, alias="QDRANT_PORT")
    qdrant_collection: str = Field(default="knowledge_base", alias="QDRANT_COLLECTION")

    llm_mode: str = Field(default="local", alias="LLM_MODE")
    llm_enable_fallback: bool = Field(default=True, alias="LLM_ENABLE_FALLBACK")

    llm_api_base_url: str = Field(default="https://api.openai.com/v1", alias="LLM_API_BASE_URL")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_api_model: str = Field(default="gpt-4o-mini", alias="LLM_API_MODEL")

    llm_local_base_url: str = Field(default="http://localhost:11434/v1", alias="LLM_LOCAL_BASE_URL")
    llm_local_model: str = Field(default="qwen2.5:7b", alias="LLM_LOCAL_MODEL")
    kb_embed_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2", alias="KB_EMBED_MODEL")
    kb_chunk_size: int = Field(default=450, alias="KB_CHUNK_SIZE")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
