"""Pruebas del CRUD de productos sobre un cliente Motor en memoria."""

from __future__ import annotations

from datetime import datetime

from bson import ObjectId

from app.schemas.product import ProductCreate, normalize_sku


def test_health_no_depende_de_mongodb(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["uptime_seconds"] >= 0


def test_health_db_ok(client):
    response = client.get("/api/health/db")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["latency_ms"] >= 0


def test_crear_producto_devuelve_201_y_id_string(client, product_payload):
    response = client.post("/api/products", json=product_payload)
    assert response.status_code == 201, response.text
    body = response.json()

    assert isinstance(body["id"], str) and ObjectId.is_valid(body["id"])
    assert body["sku"] == "KB-001"
    assert body["quantity"] == 25
    assert body["total_value"] == 2247.5
    assert body["low_stock"] is False
    assert body["created_at"] and body["updated_at"]


def test_crear_normaliza_sku(client, product_payload):
    payload = {**product_payload, "sku": "  kb 002 ", "name": "  Mouse   óptico "}
    response = client.post("/api/products", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["sku"] == "KB-002"
    assert body["name"] == "Mouse óptico"


def test_sku_normaliza_espacios_a_guion():
    assert normalize_sku("kb 001") == "KB-001"
    assert normalize_sku("  ab.cd-1 ") == "AB.CD-1"


def test_sku_duplicado_devuelve_409(client, create_product):
    create_product()
    response = client.post(
        "/api/products",
        json={
            "name": "Otro teclado",
            "sku": "kb-001",  # se normaliza a KB-001
            "quantity": 1,
            "unit_price": 10,
        },
    )
    assert response.status_code == 409
    assert "KB-001" in response.json()["detail"]


def test_obtener_producto(client, create_product):
    created = create_product()
    response = client.get(f"/api/products/{created['id']}")
    assert response.status_code == 200
    assert response.json()["sku"] == created["sku"]


def test_obtener_producto_inexistente_devuelve_404(client):
    response = client.get(f"/api/products/{ObjectId()}")
    assert response.status_code == 404


def test_id_malformado_devuelve_400(client):
    response = client.get("/api/products/no-es-un-objectid")
    assert response.status_code == 400
    assert "inválido" in response.json()["detail"].lower()


def test_listar_con_paginacion(client, create_product):
    for index in range(12):
        create_product(sku=f"SKU-{index:03d}", name=f"Producto {index}")

    response = client.get("/api/products?page=1&page_size=5")
    assert response.status_code == 200
    body = response.json()

    assert body["total"] == 12
    assert body["page"] == 1
    assert body["page_size"] == 5
    assert body["pages"] == 3
    assert len(body["items"]) == 5

    last = client.get("/api/products?page=3&page_size=5").json()
    assert len(last["items"]) == 2


def test_page_size_por_encima_del_maximo_devuelve_422(client):
    assert client.get("/api/products?page_size=1000").status_code == 422
    assert client.get("/api/products?page=0").status_code == 422


def test_busqueda_por_nombre_y_sku(client, create_product):
    create_product(sku="KB-001", name="Teclado mecánico")
    create_product(sku="MS-001", name="Mouse óptico")

    by_name = client.get("/api/products?q=teclado").json()
    assert by_name["total"] == 1
    assert by_name["items"][0]["sku"] == "KB-001"

    by_sku = client.get("/api/products?q=MS-").json()
    assert by_sku["total"] == 1
    assert by_sku["items"][0]["name"] == "Mouse óptico"


def test_filtro_stock_bajo(client, create_product):
    create_product(sku="LOW-1", quantity=1, min_stock=10)
    create_product(sku="OK-1", quantity=50, min_stock=10)

    body = client.get("/api/products?low_stock_only=true").json()
    assert body["total"] == 1
    assert body["items"][0]["sku"] == "LOW-1"
    assert body["items"][0]["low_stock"] is True
    assert body["low_stock_count"] == 1


def test_resumen_inventario(client, create_product):
    create_product(sku="A-1", quantity=10, min_stock=2, unit_price=5)
    create_product(sku="A-2", quantity=1, min_stock=5, unit_price=100.5)

    body = client.get("/api/products/summary").json()
    assert body["total_products"] == 2
    assert body["total_units"] == 11
    assert body["low_stock_products"] == 1
    assert body["inventory_value"] == 150.5  # 50 + 100.5


def test_resumen_vacio(client):
    body = client.get("/api/products/summary").json()
    assert body == {
        "total_products": 0,
        "low_stock_products": 0,
        "total_units": 0,
        "inventory_value": 0.0,
    }


def test_actualizar_producto(client, create_product):
    created = create_product()
    response = client.put(
        f"/api/products/{created['id']}",
        json={"quantity": 3, "unit_price": 100},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["quantity"] == 3
    assert body["low_stock"] is True
    assert body["unit_price"] == 100
    # Las fechas deben ser UTC-aware y created_at no cambia con la actualización.
    created_at = datetime.fromisoformat(created["created_at"].replace("Z", "+00:00"))
    updated_at = datetime.fromisoformat(body["created_at"].replace("Z", "+00:00"))
    new_updated = datetime.fromisoformat(body["updated_at"].replace("Z", "+00:00"))
    assert created_at.tzinfo is not None
    assert abs((updated_at - created_at).total_seconds()) < 1
    assert new_updated >= created_at


def test_actualizar_a_sku_existente_devuelve_409(client, create_product):
    create_product(sku="AAA-1")
    second = create_product(sku="BBB-2")
    response = client.put(f"/api/products/{second['id']}", json={"sku": "aaa-1"})
    assert response.status_code == 409


def test_actualizar_producto_inexistente_devuelve_404(client):
    response = client.put(f"/api/products/{ObjectId()}", json={"quantity": 10})
    assert response.status_code == 404


def test_eliminar_producto_devuelve_204(client, create_product):
    created = create_product()
    response = client.delete(f"/api/products/{created['id']}")
    assert response.status_code == 204
    assert response.content == b""

    assert client.get(f"/api/products/{created['id']}").status_code == 404
    assert client.get("/api/products").json()["total"] == 0


def test_eliminar_producto_inexistente_devuelve_404(client):
    assert client.delete(f"/api/products/{ObjectId()}").status_code == 404


def test_eliminar_id_malformado_devuelve_400(client):
    assert client.delete("/api/products/123").status_code == 400


def test_documento_persistido_tiene_campos_requeridos(client, create_product):
    created = create_product()
    product = ProductCreate(
        name=created["name"],
        sku=created["sku"],
        quantity=created["quantity"],
        unit_price=created["unit_price"],
    )
    assert product.sku == "KB-001"
    assert set(created) >= {
        "id",
        "name",
        "sku",
        "description",
        "quantity",
        "min_stock",
        "daily_demand",
        "unit_price",
        "created_at",
        "updated_at",
    }
