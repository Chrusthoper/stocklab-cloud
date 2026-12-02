"""Gestión del ciclo de vida de la conexión asíncrona con MongoDB.

La aplicación crea **una única** instancia de ``AsyncIOMotorClient`` durante el
arranque (lifespan), la guarda en ``app.state`` y la cierra al apagar. No existe
ninguna conexión global creada en tiempo de importación.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection, AsyncIOMotorDatabase

from app.core.config import Settings

logger = logging.getLogger(__name__)

_CREDENTIALS_RE = re.compile(r"://[^/@\s]+@")

PRODUCTS_COLLECTION = "products"


class MongoConnectionError(RuntimeError):
    """Error controlado de conexión con MongoDB (mensaje sin credenciales)."""


def redact(text: str) -> str:
    """Elimina ``usuario:password@`` de cualquier texto antes de exponerlo."""
    return _CREDENTIALS_RE.sub("://***:***@", text)


class MongoManager:
    """Dueño del cliente Motor y de la base de datos de la aplicación."""

    def __init__(
        self,
        settings: Settings,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._settings = settings
        #: Permite inyectar un cliente falso en las pruebas.
        self._client_factory = client_factory or self._build_client
        self._client: Any | None = None
        self._db: AsyncIOMotorDatabase | None = None
        self._connected = False

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    def _build_client(self) -> AsyncIOMotorClient:
        return AsyncIOMotorClient(
            self._settings.mongodb_uri,
            serverSelectionTimeoutMS=self._settings.mongodb_timeout_ms,
            connectTimeoutMS=self._settings.mongodb_timeout_ms,
            tz_aware=True,
            appname="stocklab-cloud",
        )

    async def connect(self) -> None:
        """Crea el cliente, comprueba la conexión y prepara los índices."""
        if self._client is not None:
            return

        client = self._client_factory()
        try:
            # Verificación real: un ping al servidor antes de dar por válida la conexión.
            await client.admin.command("ping")
        except Exception as exc:  # noqa: BLE001 - se re-lanza tipado y sin secretos
            try:
                client.close()
            except Exception:  # pragma: no cover - cierre defensivo
                pass
            raise MongoConnectionError(
                "No se pudo contactar con MongoDB en "
                f"'{self._settings.safe_mongodb_uri}' "
                f"({type(exc).__name__}: {redact(str(exc))}). "
                "Revisa MONGODB_URI, las credenciales y la lista de IP permitidas en Atlas."
            ) from exc

        self._client = client
        self._db = client[self._settings.mongodb_database]
        await self._ensure_indexes()
        self._connected = True
        logger.info(
            "Conectado a MongoDB (base de datos '%s')", self._settings.mongodb_database
        )

    async def _ensure_indexes(self) -> None:
        """Crea los índices de integridad (idempotente)."""
        products = self.database[PRODUCTS_COLLECTION]
        await products.create_index("sku", unique=True, name="uniq_sku")
        await products.create_index([("created_at", -1)], name="idx_created_at")
        await products.create_index([("name", 1)], name="idx_name")

    async def close(self) -> None:
        """Cierra el cliente y libera el estado."""
        if self._client is not None:
            self._client.close()
            logger.info("Conexión con MongoDB cerrada")
        self._client = None
        self._db = None
        self._connected = False

    # ------------------------------------------------------------------
    # Acceso
    # ------------------------------------------------------------------
    @property
    def client(self) -> Any:
        if self._client is None:
            raise MongoConnectionError("El cliente de MongoDB no está inicializado.")
        return self._client

    @property
    def database(self) -> AsyncIOMotorDatabase:
        if self._db is None:
            raise MongoConnectionError("La base de datos de MongoDB no está inicializada.")
        return self._db

    @property
    def products(self) -> AsyncIOMotorCollection:
        return self.database[PRODUCTS_COLLECTION]

    @property
    def ready(self) -> bool:
        return self._connected

    async def ping(self) -> float:
        """Ping con latencia en milisegundos. Lanza ``MongoConnectionError`` si falla."""
        import time

        start = time.perf_counter()
        try:
            await self.client.admin.command("ping")
        except Exception as exc:  # noqa: BLE001
            raise MongoConnectionError(
                f"MongoDB no responde ({type(exc).__name__}: {redact(str(exc))})"
            ) from exc
        return round((time.perf_counter() - start) * 1000, 2)
