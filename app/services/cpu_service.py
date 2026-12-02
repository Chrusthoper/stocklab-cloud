"""Tarea computacional intensiva ejecutada en un hilo secundario.

``cpu_intensive_task`` es una función **síncrona** que consume CPU de forma real
(aritmética entera modular + primalidad por divisiones sucesivas). No usa
``time.sleep``: el tiempo de ejecución se agota trabajando de verdad.

El resultado es determinista y verificable: ``verify_result`` reproduce el mismo
cálculo para un número de iteraciones dado y debe devolver idéntico checksum,
número de primos y estado final.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass

#: Iteraciones por bloque antes de comprobar el reloj (mantiene el coste del
#: ``perf_counter`` despreciable frente al del cálculo).
BATCH_SIZE = 2_000

#: Módulo del checksum acumulado (primo < 2**31).
_CHECKSUM_MOD = 2_147_483_647
_SQUARE_MOD = 1_000_003


@dataclass(frozen=True, slots=True)
class CpuTaskResult:
    """Resultado medible de la tarea intensiva."""

    duration_seconds: float
    elapsed_seconds: float
    iterations: int
    primes_found: int
    checksum: int
    #: Hilo que ejecutó realmente el cálculo (evidencia del uso de to_thread).
    thread_name: str


def _is_prime(n: int) -> bool:
    """Primalidad por divisiones sucesivas hasta ``sqrt(n)`` (coste real de CPU)."""
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    limit = math.isqrt(n)
    divisor = 3
    while divisor <= limit:
        if n % divisor == 0:
            return False
        divisor += 2
    return True


def _run_batch(n: int, checksum: int, primes: int, batch: int) -> tuple[int, int, int]:
    """Procesa ``batch`` enteros consecutivos. Única fuente de verdad del cálculo."""
    for _ in range(batch):
        n += 1
        checksum = (checksum * 31 + (n * n) % _SQUARE_MOD) % _CHECKSUM_MOD
        if _is_prime(n):
            primes += 1
    return n, checksum, primes


def cpu_intensive_task(duration_seconds: float) -> CpuTaskResult:
    """Trabajo CPU-bound real durante ``duration_seconds`` segundos.

    Se invoca desde el endpoint mediante ``await asyncio.to_thread(...)``, por lo
    que se ejecuta en un hilo del pool y no bloquea el event loop.
    """
    if duration_seconds <= 0:
        raise ValueError("duration_seconds debe ser mayor que cero")

    start = time.perf_counter()
    deadline = start + duration_seconds

    n = 1
    checksum = 0
    primes = 0
    iterations = 0

    while True:
        n, checksum, primes = _run_batch(n, checksum, primes, BATCH_SIZE)
        iterations += BATCH_SIZE
        if time.perf_counter() >= deadline:
            break

    elapsed = time.perf_counter() - start
    return CpuTaskResult(
        duration_seconds=duration_seconds,
        elapsed_seconds=round(elapsed, 4),
        iterations=iterations,
        primes_found=primes,
        checksum=checksum,
        thread_name=threading.current_thread().name,
    )


def verify_result(iterations: int) -> tuple[int, int, int]:
    """Recalcula el estado final para ``iterations`` iteraciones.

    Devuelve ``(n_final, checksum, primes_found)``. Sirve para comprobar que el
    resultado devuelto por :func:`cpu_intensive_task` es reproducible.
    """
    if iterations < 0:
        raise ValueError("iterations no puede ser negativo")
    n = 1
    checksum = 0
    primes = 0
    remaining = iterations
    while remaining:
        batch = min(BATCH_SIZE, remaining)
        n, checksum, primes = _run_batch(n, checksum, primes, batch)
        remaining -= batch
    return n, checksum, primes
