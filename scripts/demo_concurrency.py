"""Demostración verificable de concurrencia (HTTP real contra el servidor).

Lanza ``POST /api/analytics/cpu-task`` y, mientras esa petición sigue pendiente,
sondea ``GET /api/health`` repetidamente. Si el servidor sigue respondiendo con
latencias pequeñas *antes* de que el cálculo termine, el event loop no está
bloqueado.

Uso::

    python scripts/demo_concurrency.py
    python scripts/demo_concurrency.py --base-url http://127.0.0.1:8000 --duration 4
    python scripts/demo_concurrency.py --duration 8 --interval 0.25

Código de salida: 0 si se demuestra la concurrencia, 1 en caso contrario.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time

import httpx

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"


def stamp() -> str:
    return f"{time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}"


def log(message: str) -> None:
    print(f"[{stamp()}] {message}", flush=True)


async def cpu_request(client: httpx.AsyncClient, base_url: str, duration: float) -> dict:
    log(f"{CYAN}→ POST {base_url}/api/analytics/cpu-task?duration_seconds={duration}{RESET}")
    started = time.perf_counter()
    response = await client.post(
        f"{base_url}/api/analytics/cpu-task", params={"duration_seconds": duration}
    )
    elapsed = time.perf_counter() - started
    if response.status_code != 200:
        log(f"{RED}✗ El endpoint de cálculo respondió {response.status_code}: {response.text[:200]}{RESET}")
        sys.exit(1)
    payload = response.json()
    payload["_client_elapsed"] = elapsed
    return payload


async def main() -> int:
    parser = argparse.ArgumentParser(description="Demostración de concurrencia de StockLab")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="URL del servidor")
    parser.add_argument("--duration", type=float, default=4.0, help="Duración del cálculo (s)")
    parser.add_argument("--interval", type=float, default=0.25, help="Intervalo entre sondeos (s)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Timeout HTTP (s)")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    timeout = httpx.Timeout(args.timeout, connect=5.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        print(f"{BOLD}StockLab — demostración de concurrencia{RESET}")
        print(f"Servidor: {base_url}   cálculo: {args.duration}s   sondeo: cada {args.interval}s")
        print("-" * 78)

        try:
            health = await client.get(f"{base_url}/api/health")
            health.raise_for_status()
        except httpx.HTTPError as exc:
            print(f"{RED}✗ No se pudo contactar con {base_url}: {exc}{RESET}")
            print("  Arranca el servidor con: uvicorn app.main:app")
            return 1

        log(f"{GREEN}✓ Servidor en línea{RESET} (versión {health.json().get('version')})")

        # 1) Lanzar el cálculo sin esperar a que termine.
        cpu_task = asyncio.create_task(cpu_request(client, base_url, args.duration))
        await asyncio.sleep(args.interval)
        log(f"   Cálculo en curso: {not cpu_task.done()}")

        # 2) Sondear /api/health mientras el cálculo sigue pendiente.
        latencies: list[float] = []
        health_oks = 0
        health_before_end = 0

        while not cpu_task.done():
            probe_start = time.perf_counter()
            try:
                probe = await client.get(f"{base_url}/api/health")
                latency_ms = (time.perf_counter() - probe_start) * 1000
                ok = probe.status_code == 200
            except httpx.HTTPError:
                latency_ms = (time.perf_counter() - probe_start) * 1000
                ok = False

            still_running = not cpu_task.done()
            latencies.append(latency_ms)
            health_oks += int(ok)
            health_before_end += int(ok and still_running)

            log(
                f"   GET /api/health → {GREEN if ok else RED}{'200' if ok else 'ERROR'}{RESET} "
                f"en {latency_ms:6.1f} ms   | cálculo {'sigue en curso' if still_running else 'terminado'}"
            )
            await asyncio.sleep(args.interval)

        # 3) Recoger el resultado del cálculo.
        result = await cpu_task
        wall = result["_client_elapsed"]

        print("-" * 78)
        log(f"{GREEN}✓ Cálculo finalizado{RESET}: "
            f"{result['iterations']:,} iteraciones, {result['primes_found']:,} primos, "
            f"checksum {result['checksum']}")
        print(f"   Tiempo medido dentro del hilo : {result['elapsed_seconds']:.3f} s")
        print(f"   Tiempo total de la petición   : {wall:.3f} s")
        print(f"   Hilo de ejecución             : {result['thread_name']} ({result['executed_in']})")
        print()
        print(f"{BOLD}Peticiones /api/health durante el cálculo{RESET}: {len(latencies)}")
        if latencies:
            print(f"   atendidas con 200 mientras el cálculo seguía pendiente: {health_before_end}")
            print(f"   latencia mínima / mediana / máxima: "
                  f"{min(latencies):.1f} / {statistics.median(latencies):.1f} / {max(latencies):.1f} ms")

        # 4) Evidencia: al menos una petición de salud terminó ANTES del cálculo.
        evidence = health_before_end >= 1
        print()
        if evidence:
            print(f"{GREEN}{BOLD}EVIDENCIA: el servidor atendió "
                  f"{health_before_end} peticiones de salud mientras el cálculo "
                  f"({result['elapsed_seconds']:.2f}s) seguía en ejecución.{RESET}")
            print("El event loop permaneció libre: el cálculo se ejecutó en un hilo")
            print("secundario mediante asyncio.to_thread().")
            return 0

        print(f"{YELLOW}No se registró ninguna petición de salud completada antes del "
              f"final del cálculo.{RESET}")
        print("Aumenta --duration o reduce --interval para obtener más muestras.")
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario.")
        raise SystemExit(130)
