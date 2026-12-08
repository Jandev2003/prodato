from fastapi import APIRouter

from app.schemas.system import HealthResponse, RootResponse

router = APIRouter()


@router.get("/", tags=["system"])
async def root() -> RootResponse:
    return RootResponse(message="Welcome to the API!!!")


@router.get("/health", tags=["health"])
async def health() -> HealthResponse:
    # Solo liveness: no consulta PostgreSQL para evitar despertar Neon (capa free).
    return HealthResponse()
