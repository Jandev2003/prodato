from typing import Literal

from pydantic import BaseModel


class RootResponse(BaseModel):
    """Respuesta informativa de la ruta raíz de la API."""

    message: str


class HealthResponse(BaseModel):
    """Respuesta de estado de liveness del servicio."""

    status: Literal["ok"] = "ok"
