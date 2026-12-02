"""Punto de entrada de StockLab.

- Crea la aplicación FastAPI con ``lifespan`` (apertura/cierre de la conexión).
- Registra los routers de la API.
- Sirve el frontend estático (HTML/CSS/JS) con ``StaticFiles``.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError

from app.core.config import Settings, get_settings
from app.db.mongodb import MongoConnectionError, MongoManager
from app.routers import analytics, health, products

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger("stocklab")

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ciclo de vida: una única conexión a MongoDB por proceso."""
    settings: Settings = app.state.settings
    manager: MongoManager | None = getattr(app.state, "mongo", None)

    if manager is None:
        manager = MongoManager(settings)
        app.state.mongo = manager

    if not manager.ready:
        try:
            await manager.connect()
        except MongoConnectionError as exc:
            if settings.mongodb_required_at_startup:
                logger.critical("Arranque abortado: %s", exc)
                raise
            logger.error(
                "MongoDB no disponible en el arranque; la API arranca en modo "
                "degradado (CRUD deshabilitado hasta reiniciar). Detalle: %s",
                exc,
            )

    app.state.started_at = time.time()
    logger.info("StockLab %s listo", settings.app_version)
    try:
        yield
    finally:
        await manager.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fábrica de la aplicación (facilita inyectar configuración en pruebas)."""
    resolved = settings or get_settings()
    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        description="Gestor de inventario cloud con FastAPI + MongoDB Atlas + Motor.",
        lifespan=lifespan,
    )
    app.state.settings = resolved

    app.include_router(products.router)
    app.include_router(analytics.router)
    app.include_router(health.router)

    # --- Frontend estático ------------------------------------------------
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> FileResponse:
        return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")

    # --- Manejo controlado de errores -------------------------------------
    @app.exception_handler(PyMongoError)
    async def _pymongo_handler(request: Request, exc: PyMongoError) -> JSONResponse:
        logger.error("Error de MongoDB en %s: %s", request.url.path, type(exc).__name__)
        return JSONResponse(
            status_code=503, content={"detail": "Error de comunicación con la base de datos."}
        )

    @app.exception_handler(MongoConnectionError)
    async def _mongo_conn_handler(request: Request, exc: MongoConnectionError) -> JSONResponse:
        logger.error("MongoDB no disponible en %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=503, content={"detail": "La base de datos no está disponible."}
        )

    return app


app = create_app()

if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    _settings = get_settings()
    uvicorn.run("app.main:app", host=_settings.app_host, port=_settings.app_port, reload=True)
