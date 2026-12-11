import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    ENV: Literal["prod", "dev", "test"] = "dev"
    DEBUG: bool = False
    SQL_ECHO: bool = False
    DATABASE_URL: (
        PostgresDsn  # verifica que la URL sea una conexión válida para PostgreSQL
    )
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000"]

    # Almacenamiento de imágenes en Google Cloud Storage (dos buckets: público y privado)
    GCS_PUBLIC_BUCKET_NAME: str | None = None
    GCS_PRIVATE_BUCKET_NAME: str | None = None
    GCS_PUBLIC_BASE_URL: str | None = None
    GCS_SIGNED_URL_EXPIRE_SECONDS: int = Field(default=600, gt=0)

    # Generación de imágenes de productos con fondo transparente mediante OpenAI API
    OPENAI_API_KEY: SecretStr | None = None
    OPENAI_IMAGE_MODEL: str = "gpt-image-1.5"

    # Google GenAI en modo Enterprise / Vertex AI. Usan validation_alias para
    # leerse sin el prefijo APP_ y coincidir con las variables estándar de google-genai.
    GOOGLE_GENAI_USE_ENTERPRISE: bool = Field(
        default=False,
        validation_alias="GOOGLE_GENAI_USE_ENTERPRISE",
    )
    GOOGLE_CLOUD_PROJECT: str | None = Field(
        default=None,
        validation_alias="GOOGLE_CLOUD_PROJECT",
    )
    GOOGLE_CLOUD_LOCATION: str | None = Field(
        default=None,
        validation_alias="GOOGLE_CLOUD_LOCATION",
    )

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / f".env.{os.getenv('APP_ENV', 'dev')}",
        env_file_encoding="utf-8",
        extra="ignore",
        env_prefix="APP_",  # APP_DATABASE_URL, APP_DEBUG, ...
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
