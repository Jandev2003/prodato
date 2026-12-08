"""Capa HTTP: routers y dependencias compartidas de FastAPI."""

from fastapi import APIRouter

from app.api import system
from app.api.v1 import router as v1_router

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(v1_router)

__all__ = ["api_router"]
