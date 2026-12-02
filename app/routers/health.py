"""Endpoints de salud. ``/api/health`` no toca MongoDB a propósito.

Así la demostración de concurrencia mide la capacidad de respuesta del servidor
(no la latencia de la base de datos).
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from app.core.config import Settings
from app.db.mongodb import MongoConnectionError, MongoManager

router = APIRouter(prefix="/api/health", tags=["Salud"])


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    uptime_seconds: float
    timestamp: datetime


class DbHealthResponse(BaseModel):
    status: str
    database: str
    latency_ms: float
    timestamp: datetime


@router.get("", response_model=HealthResponse, summary="Salud del servidor (sin BD)")
async def health(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    started_at: float = getattr(request.app.state, "started_at", time.time())
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        uptime_seconds=round(time.time() - started_at, 3),
        timestamp=datetime.now(timezone.utc),
    )


@router.get(
    "/db",
    response_model=DbHealthResponse,
    summary="Salud de MongoDB",
    responses={503: {"description": "Base de datos no disponible"}},
)
async def health_db(request: Request, response: Response) -> DbHealthResponse:
    settings: Settings = request.app.state.settings
    manager: MongoManager | None = getattr(request.app.state, "mongo", None)
    if manager is None or not manager.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return DbHealthResponse(
            status="unavailable",
            database=settings.mongodb_database,
            latency_ms=-1.0,
            timestamp=datetime.now(timezone.utc),
        )

    try:
        latency = await asyncio.wait_for(manager.ping(), timeout=3.0)
    except (MongoConnectionError, asyncio.TimeoutError) as exc:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return DbHealthResponse(
            status="error",
            database=settings.mongodb_database,
            latency_ms=-1.0,
            timestamp=datetime.now(timezone.utc),
        )

    return DbHealthResponse(
        status="ok",
        database=settings.mongodb_database,
        latency_ms=latency,
        timestamp=datetime.now(timezone.utc),
    )
