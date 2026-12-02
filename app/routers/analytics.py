"""Endpoint de procesamiento intensivo con ``asyncio.to_thread()``."""

from __future__ import annotations

import asyncio
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.schemas.analytics import CpuTaskResponse
from app.services.cpu_service import cpu_intensive_task

router = APIRouter(prefix="/api/analytics", tags=["Analítica"])


@router.post(
    "/cpu-task",
    response_model=CpuTaskResponse,
    status_code=status.HTTP_200_OK,
    summary="Ejecutar cálculo intensivo sin bloquear el event loop",
    responses={422: {"description": "Parámetros fuera de rango"}},
)
async def run_cpu_task(
    request: Request,
    duration_seconds: Annotated[
        float | None,
        Query(
            gt=0,
            description=(
                "Duración objetivo del cálculo en segundos. Si se omite se usa "
                "CPU_TASK_DEFAULT_SECONDS; el máximo lo fija CPU_TASK_MAX_SECONDS."
            ),
        ),
    ] = None,
) -> CpuTaskResponse:
    """Delega el cálculo CPU-bound en un hilo del pool con ``asyncio.to_thread``.

    Mientras el hilo trabaja, el event loop queda libre para atender otras
    peticiones (por ejemplo ``GET /api/health``).
    """
    settings = request.app.state.settings
    requested = (
        settings.cpu_task_default_seconds if duration_seconds is None else duration_seconds
    )

    if requested <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="duration_seconds debe ser mayor que cero.",
        )
    if requested > settings.cpu_task_max_seconds:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"duration_seconds no puede superar {settings.cpu_task_max_seconds} "
                "segundos (límite configurable en CPU_TASK_MAX_SECONDS)."
            ),
        )

    request_started = time.perf_counter()
    try:
        # Requisito central: el cálculo síncrono se ejecuta FUERA del event loop.
        result = await asyncio.to_thread(cpu_intensive_task, requested)
    except ValueError as exc:  # defensa adicional ante parámetros imposibles
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    request_elapsed = time.perf_counter() - request_started

    return CpuTaskResponse(
        status="completed",
        duration_requested_seconds=result.duration_seconds,
        elapsed_seconds=result.elapsed_seconds,
        request_seconds=round(request_elapsed, 4),
        iterations=result.iterations,
        primes_found=result.primes_found,
        checksum=result.checksum,
        executed_in="asyncio.to_thread",
        thread_name=result.thread_name,
    )
