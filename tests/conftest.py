"""Fixtures compartidas.

Las pruebas unitarias usan ``mongomock-motor`` (cliente Motor en memoria): no
necesitan credenciales ni una instancia real de MongoDB. Las pruebas de
integración viven en ``test_integration_mongo.py`` y se activan con la variable
``STOCKLAB_TEST_MONGODB_URI``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # permite ejecutar pytest desde cualquier cwd
    sys.path.insert(0, str(ROOT))

from app.core.config import Settings  # noqa: E402
from app.db.mongodb import MongoManager  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def settings() -> Settings:
    """Configuración aislada de pruebas (no lee el ``.env`` del repositorio)."""
    return Settings(
        _env_file=None,
        mongodb_uri="mongodb://localhost:27017",
        mongodb_database="stocklab_test",
        cpu_task_default_seconds=0.3,
        cpu_task_max_seconds=2.0,
        products_default_page_size=10,
        products_max_page_size=100,
    )


@pytest.fixture
def mongo_manager(settings: Settings) -> MongoManager:
    """Gestor respaldado por un cliente Motor en memoria."""
    return MongoManager(settings, client_factory=lambda: AsyncMongoMockClient())


@pytest.fixture
def app(settings: Settings, mongo_manager: MongoManager):
    application = create_app(settings)
    application.state.mongo = mongo_manager
    return application


@pytest.fixture
def client(app):
    """Cliente HTTP síncrono con lifespan activo (conexión simulada)."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def product_payload() -> dict:
    return {
        "name": "Teclado mecánico",
        "sku": "KB-001",
        "description": "Teclado 75% con switches lineales",
        "quantity": 25,
        "min_stock": 5,
        "daily_demand": 1.5,
        "unit_price": 89.9,
    }


@pytest.fixture
def create_product(client, product_payload):
    def _create(**overrides) -> dict:
        payload = {**product_payload, **overrides}
        response = client.post("/api/products", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return _create


@pytest.fixture(scope="session")
def integration_uri() -> str | None:
    return os.environ.get("STOCKLAB_TEST_MONGODB_URI")
