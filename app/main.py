from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.database import dispose_engine
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    """Gestiona el ciclo de vida de la aplicación y libera el pool al cerrar."""
    logger.info("application_startup")
    try:
        yield
    finally:
        await dispose_engine()
        logger.info("application_shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construye y configura la instancia principal de FastAPI."""
    resolved_settings = settings or get_settings()
    configure_logging(
        env=resolved_settings.ENV,
        debug=resolved_settings.DEBUG,
        sql_echo=resolved_settings.SQL_ECHO,
    )

    application = FastAPI(
        title="Prodato API",
        debug=resolved_settings.DEBUG,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/")
    async def root() -> dict[str, str]:
        return {"message": "Welcome to the API!!!"}

    @application.get("/health", tags=["health"])
    async def health() -> HealthResponse:
        # Solo liveness: no consulta PostgreSQL para evitar despertar Neon (capa free).
        return HealthResponse()

    return application


app = create_app()
