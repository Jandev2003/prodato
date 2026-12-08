from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import Settings, get_settings
from app.core.database import dispose_engine
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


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

    application.include_router(api_router)

    return application


app = create_app()
