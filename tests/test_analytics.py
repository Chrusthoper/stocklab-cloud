"""Pruebas del procesamiento intensivo y de la delegación a ``asyncio.to_thread``."""

from __future__ import annotations

import asyncio
import threading
import time

import httpx
import pytest

from app.services.cpu_service import (
    cpu_intensive_task,
    verify_result,
)


# --- Función pura ----------------------------------------------------------
def test_cpu_task_produce_resultado_verificable():
    result = cpu_intensive_task(0.2)

    assert result.iterations > 0
    assert result.primes_found > 0
    assert result.checksum > 0
    assert result.elapsed_seconds >= 0.2

    n_final, checksum, primes = verify_result(result.iterations)
    assert checksum == result.checksum
    assert primes == result.primes_found
    assert n_final == result.iterations + 1


def test_cpu_task_consumo_real_de_cpu():
    """No es un sleep: el proceso consume CPU durante la ejecución."""
    t0 = time.process_time()
    cpu_intensive_task(0.3)
    consumed = time.process_time() - t0
    assert consumed >= 0.25, f"consumo de CPU insuficiente: {consumed:.3f}s"


def test_cpu_task_rechaza_duracion_no_positiva():
    with pytest.raises(ValueError):
        cpu_intensive_task(0)


# --- Endpoint --------------------------------------------------------------
def test_endpoint_usa_asyncio_to_thread(client, monkeypatch):
    calls: list[str] = []
    real_to_thread = asyncio.to_thread

    async def spy(func, *args, **kwargs):
        calls.append(getattr(func, "__name__", repr(func)))
        return await real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", spy)

    response = client.post("/api/analytics/cpu-task?duration_seconds=0.2")
    assert response.status_code == 200, response.text
    assert calls == ["cpu_intensive_task"]

    body = response.json()
    assert body["executed_in"] == "asyncio.to_thread"
    assert body["status"] == "completed"


def test_endpoint_ejecuta_en_hilo_secundario(client):
    response = client.post("/api/analytics/cpu-task?duration_seconds=0.15")
    assert response.status_code == 200
    body = response.json()

    # El cálculo se ejecuta en un hilo del pool, no en el hilo del event loop.
    assert body["thread_name"] != threading.main_thread().name
    assert body["thread_name"].startswith(("asyncio_", "ThreadPoolExecutor", "AnyIO"))
    assert body["iterations"] > 0
    assert body["elapsed_seconds"] >= 0.15
    assert body["request_seconds"] >= body["elapsed_seconds"] >= 0.15


def test_endpoint_duracion_por_defecto(client, settings):
    response = client.post("/api/analytics/cpu-task")
    assert response.status_code == 200
    assert response.json()["duration_requested_seconds"] == settings.cpu_task_default_seconds


@pytest.mark.parametrize("duration", [0, -1, 9999, 100])
def test_endpoint_limites_de_duracion(client, duration):
    response = client.post(f"/api/analytics/cpu-task?duration_seconds={duration}")
    assert response.status_code == 422


def test_endpoint_parametro_no_numerico(client):
    assert client.post("/api/analytics/cpu-task?duration_seconds=abc").status_code == 422


# --- Concurrencia en proceso ----------------------------------------------
async def test_health_responde_mientras_cpu_task_sigue_en_curso(app):
    """Prueba in-process: el event loop atiende /api/health durante el cálculo."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            cpu_call = asyncio.create_task(
                client.post("/api/analytics/cpu-task?duration_seconds=1.2")
            )
            await asyncio.sleep(0.25)

            latencies: list[float] = []
            while not cpu_call.done() and len(latencies) < 50:
                t0 = time.perf_counter()
                health = await client.get("/api/health")
                latencies.append((time.perf_counter() - t0) * 1000)
                assert health.status_code == 200
                assert not cpu_call.done(), "el cálculo terminó demasiado pronto para la prueba"
                await asyncio.sleep(0.05)

            result = await cpu_call

    assert result.status_code == 200
    assert result.json()["elapsed_seconds"] >= 1.2
    assert len(latencies) >= 3
    # Evidencia: todas las peticiones de salud se completaron mientras el
    # cálculo seguía pendiente, con latencias muy inferiores a la duración del cálculo.
    assert max(latencies) < 1000, f"latencia máxima anómala: {max(latencies):.1f} ms"
