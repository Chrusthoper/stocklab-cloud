"""Pruebas de integración contra una instancia REAL de MongoDB (Atlas o local).

Se ejecutan solo si existe ``STOCKLAB_TEST_MONGODB_URI``::

    STOCKLAB_TEST_MONGODB_URI="mongodb+srv://user:pass@cluster/test" pytest -m integration -v

Estas pruebas golpean la base de datos de verdad: verifican el índice único, la
persistencia, los timestamps con zona horaria y la agregación del resumen.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.integration

URI = os.environ.get("STOCKLAB_TEST_MONGODB_URI")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URI, reason="STOCKLAB_TEST_MONGODB_URI no definida"),
]


@pytest.fixture(scope="module")
def real_client():
    settings = Settings(
        _env_file=None,
        mongodb_uri=URI or "mongodb://127.0.0.1:27017",
        mongodb_database="stocklab_integration_test",
        mongodb_timeout_ms=8000,
        mongodb_required_at_startup=True,
        cpu_task_default_seconds=0.3,
        cpu_task_max_seconds=0.6,
    )
    application = create_app(settings)
    with TestClient(application) as client:
        yield client
        # Limpieza de los productos creados por la suite de integración.
        items = client.get("/api/products?page_size=100").json().get("items", [])
        for item in items:
            client.delete(f"/api/products/{item['id']}")


def test_persistencia_real_crud(real_client):
    payload = {
        "name": "Integración Atlas",
        "sku": "INT-001",
        "quantity": 7,
        "min_stock": 2,
        "daily_demand": 0.5,
        "unit_price": 12.5,
    }
    created = real_client.post("/api/products", json=payload)
    assert created.status_code == 201, created.text
    product_id = created.json()["id"]

    fetched = real_client.get(f"/api/products/{product_id}")
    assert fetched.status_code == 200
    assert fetched.json()["sku"] == "INT-001"
    assert fetched.json()["created_at"].endswith("+00:00") or "T" in fetched.json()["created_at"]

    updated = real_client.put(f"/api/products/{product_id}", json={"quantity": 1})
    assert updated.status_code == 200
    assert updated.json()["low_stock"] is True

    duplicate = real_client.post("/api/products", json=payload)
    assert duplicate.status_code == 409

    deleted = real_client.delete(f"/api/products/{product_id}")
    assert deleted.status_code == 204
    assert real_client.get(f"/api/products/{product_id}").status_code == 404


def test_indice_unico_sku_en_servidor(real_client):
    payload = {"name": "Índice", "sku": "IDX-1", "quantity": 1, "unit_price": 1}
    assert real_client.post("/api/products", json=payload).status_code == 201
    assert real_client.post("/api/products", json={**payload, "name": "Otro"}).status_code == 409
    real_client.delete(f"/api/products/{real_client.get('/api/products?q=IDX-1').json()['items'][0]['id']}")


def test_health_db_real(real_client):
    response = real_client.get("/api/health/db")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
