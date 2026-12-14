import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, PostgresDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]

CLOUD_TASKS_MIN_DEADLINE_SECONDS = 15
CLOUD_TASKS_MAX_DEADLINE_SECONDS = 1800
CLOUD_TASKS_DEFAULT_DEADLINE_SECONDS = 900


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

    # Google GenAI en modo Enterprise / Vertex AI con ADC. Usan validation_alias para
    # leerse sin el prefijo APP_ y coincidir con las variables estándar de google-genai.
    GOOGLE_GENAI_USE_ENTERPRISE: bool = Field(
        default=True,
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

    # Modelos del pipeline de imágenes y extracción de etiquetas en Google Gemini (Vertex AI)
    GEMINI_CLASSIFIER_MODEL: str = "gemini-decision-1"
    GEMINI_IMAGE_MODEL: str = "gemini-nano-banana-3"
    GEMINI_EXTRACTOR_MODEL: str = "gemini-3.8-flash"

    # Despacho asíncrono de borradores de imagen (local en dev, HTTP opcional o Google Cloud Tasks)
    TASK_DISPATCHER: Literal["local", "http", "cloud_tasks"] = "local"
    WORKER_BASE_URL: str | None = None
    # Ubicación regional de la cola en Cloud Tasks (distinta a GOOGLE_CLOUD_LOCATION=global de Vertex AI)
    CLOUD_TASKS_LOCATION: str | None = None
    CLOUD_TASKS_QUEUE: str | None = None
    CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL: str | None = None
    CLOUD_TASKS_DISPATCH_DEADLINE_SECONDS: int = Field(
        default=CLOUD_TASKS_DEFAULT_DEADLINE_SECONDS,
        ge=CLOUD_TASKS_MIN_DEADLINE_SECONDS,
        le=CLOUD_TASKS_MAX_DEADLINE_SECONDS,
    )

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / f".env.{os.getenv('APP_ENV', 'dev')}",
        env_file_encoding="utf-8",
        extra="ignore",
        env_prefix="APP_",  # APP_DATABASE_URL, APP_DEBUG, ...
    )

    @model_validator(mode="after")
    def validate_task_dispatcher_settings(self) -> Self:
        """Valida las variables obligatorias según el modo configurado en TASK_DISPATCHER."""
        if self.TASK_DISPATCHER == "local":
            return self

        if self.TASK_DISPATCHER == "http":
            if not (self.WORKER_BASE_URL and self.WORKER_BASE_URL.strip()):
                raise ValueError(
                    "APP_WORKER_BASE_URL es obligatorio cuando APP_TASK_DISPATCHER='http'."
                )
            return self

        required_cloud_tasks_fields = (
            ("GOOGLE_CLOUD_PROJECT", self.GOOGLE_CLOUD_PROJECT),
            ("APP_CLOUD_TASKS_LOCATION", self.CLOUD_TASKS_LOCATION),
            ("APP_CLOUD_TASKS_QUEUE", self.CLOUD_TASKS_QUEUE),
            ("APP_WORKER_BASE_URL", self.WORKER_BASE_URL),
            (
                "APP_CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
                self.CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL,
            ),
        )
        missing_fields = [
            env_name
            for env_name, value in required_cloud_tasks_fields
            if not (value and value.strip())
        ]
        if missing_fields:
            missing_list = ", ".join(missing_fields)
            raise ValueError(
                "Faltan variables obligatorias cuando APP_TASK_DISPATCHER='cloud_tasks': "
                f"{missing_list}."
            )

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
