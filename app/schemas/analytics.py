"""Esquemas de respuesta para el módulo de analítica (procesamiento intensivo)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CpuTaskResponse(BaseModel):
    """Resultado de ``POST /api/analytics/cpu-task``."""

    status: str = Field(default="completed", description="Estado de la tarea")
    duration_requested_seconds: float = Field(gt=0)
    elapsed_seconds: float = Field(ge=0, description="Tiempo real medido dentro del hilo")
    request_seconds: float = Field(ge=0, description="Tiempo total percibido por la petición HTTP")
    iterations: int = Field(ge=0)
    primes_found: int = Field(ge=0)
    checksum: int = Field(ge=0)
    executed_in: str = Field(description="Dónde se ejecutó el cálculo")
    thread_name: str = Field(description="Nombre del hilo que ejecutó el cálculo")
