from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

POOL_RECYCLE_SECONDS = 300


def build_connect_args(env: str) -> dict[str, Any]:
    """Devuelve los argumentos de conexión para asyncpg según el entorno.

    Neon exige TLS y el dialecto asyncpg de SQLAlchemy no admite parámetros
    libpq como ``sslmode`` o ``channel_binding`` en la URL; con ``ssl=True``
    asyncpg usa los certificados CA del sistema y valida el hostname.
    """
    return {"ssl": True} if env == "prod" else {}


@lru_cache
def get_engine() -> AsyncEngine:
    """Crea y cachea el engine asíncrono de SQLAlchemy de forma diferida."""
    settings = get_settings()
    return create_async_engine(
        url=str(settings.DATABASE_URL),
        connect_args=build_connect_args(settings.ENV),
        # El logging SQL se controla vía structlog/logging (sqlalchemy.engine)
        # para evitar el StreamHandler duplicado que añade echo=True.
        echo=False,
        # Neon (capa free) suspende el compute tras inactividad (scale-to-zero).
        pool_pre_ping=True,
        pool_recycle=POOL_RECYCLE_SECONDS,
    )


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Devuelve la fábrica de sesiones asíncronas asociada al engine."""
    return async_sessionmaker(bind=get_engine(), expire_on_commit=False)


async def dispose_engine() -> None:
    """Cierra el pool de conexiones solo si el engine llegó a inicializarse."""
    if get_engine.cache_info().currsize > 0:
        await get_engine().dispose()
        get_session_factory.cache_clear()
        get_engine.cache_clear()


async def get_db() -> AsyncGenerator[AsyncSession]:
    """Entrega una sesión asíncrona de base de datos por petición."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session
