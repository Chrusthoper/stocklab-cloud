"""Pruebas de validación (Pydantic v2) a nivel de esquema y de API."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.product import ProductCreate, ProductUpdate, normalize_sku


def base_payload(**overrides) -> dict:
    payload = {
        "name": "Monitor 27\"",
        "sku": "MON-27",
        "quantity": 4,
        "min_stock": 1,
        "daily_demand": 0.4,
        "unit_price": 249.99,
    }
    payload.update(overrides)
    return payload


# --- Esquema ---------------------------------------------------------------
def test_campos_obligatorios():
    with pytest.raises(ValidationError) as excinfo:
        ProductCreate.model_validate({"name": "Solo nombre"})
    missing = {error["loc"][0] for error in excinfo.value.errors()}
    assert {"sku", "quantity", "unit_price"} <= missing


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", -1),
        ("min_stock", -10),
        ("daily_demand", -0.5),
        ("unit_price", -0.01),
    ],
)
def test_valores_negativos_rechazados(field, value):
    with pytest.raises(ValidationError):
        ProductCreate.model_validate(base_payload(**{field: value}))


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "a"),                       # demasiado corto
        ("name", "x" * 121),                 # demasiado largo
        ("sku", "A"),                        # demasiado corto
        ("sku", "X" * 41),                   # demasiado largo
        ("description", "d" * 501),          # demasiado largo
        ("quantity", 1_000_001),             # fuera de rango
        ("unit_price", 10_000_001),          # fuera de rango
        ("daily_demand", 100_001),           # fuera de rango
    ],
)
def test_limites_de_longitud_y_rango(field, value):
    with pytest.raises(ValidationError):
        ProductCreate.model_validate(base_payload(**{field: value}))


@pytest.mark.parametrize("sku", ["KB 001", "kb-001", "  kb_002  ", "AB.CD-1"])
def test_normalizacion_de_sku(sku):
    expected = normalize_sku(sku)
    product = ProductCreate.model_validate(base_payload(sku=sku))
    assert product.sku == expected
    assert product.sku == product.sku.upper()


@pytest.mark.parametrize("sku", ["-ABC", ".ABC", "A/B", "ÑANDU", "AB@1", "   "])
def test_sku_invalido_rechazado(sku):
    with pytest.raises(ValidationError):
        ProductCreate.model_validate(base_payload(sku=sku))


def test_campos_desconocidos_rechazados():
    with pytest.raises(ValidationError):
        ProductCreate.model_validate(base_payload(precio_oculto=1))


def test_nombre_solo_espacios_rechazado():
    with pytest.raises(ValidationError):
        ProductCreate.model_validate(base_payload(name="     "))


def test_descripcion_vacia_se_convierte_en_none():
    assert ProductCreate.model_validate(base_payload(description="   ")).description is None


def test_actualizacion_vacia_rechazada():
    with pytest.raises(ValidationError):
        ProductUpdate.model_validate({})


def test_actualizacion_todo_nulo_rechazada():
    with pytest.raises(ValidationError):
        ProductUpdate.model_validate({"quantity": None})


# --- API -------------------------------------------------------------------
@pytest.mark.parametrize(
    "payload",
    [
        {},                                                    # sin campos
        {"name": "Solo nombre"},                               # obligatorios ausentes
        {**base_payload(), "quantity": -5},                    # cantidad negativa
        {**base_payload(), "unit_price": -1},                  # precio negativo
        {**base_payload(), "sku": "??"},                       # SKU inválido
        {**base_payload(), "name": "y" * 200},                 # nombre largo
        {**base_payload(), "description": "z" * 600},          # descripción larga
        {**base_payload(), "extra": "no permitido"},           # campo extra
        {**base_payload(), "quantity": "muchos"},              # tipo incorrecto
    ],
)
def test_api_rechaza_payloads_invalidos(client, payload):
    response = client.post("/api/products", json=payload)
    assert response.status_code == 422
    assert "detail" in response.json()


def test_api_actualizacion_vacia_devuelve_422(client, create_product):
    created = create_product()
    assert client.put(f"/api/products/{created['id']}", json={}).status_code == 422


def test_api_no_expone_traza_interna(client, create_product):
    created = create_product()
    response = client.put(f"/api/products/{created['id']}", json={"quantity": -1})
    body = response.text.lower()
    assert response.status_code == 422
    assert "traceback" not in body
    assert "mongomock" not in body
