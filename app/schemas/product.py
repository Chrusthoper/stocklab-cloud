"""Esquemas Pydantic v2 de entrada y salida para los productos.

- ``ProductCreate``: cuerpo de ``POST /api/products``.
- ``ProductUpdate``: cuerpo de ``PUT /api/products/{id}`` (parcial explícito).
- ``ProductOut``: representación pública (``_id`` → ``id`` como cadena).
- ``ProductListResponse``: página de resultados con metadatos.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

#: SKU normalizado: mayúsculas, empieza por letra o dígito, admite ``. _ -``.
SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{1,39}$")

MAX_NAME = 120
MAX_SKU = 40
MAX_DESCRIPTION = 500
MAX_QUANTITY = 1_000_000
MAX_DAILY_DEMAND = 100_000.0
MAX_UNIT_PRICE = 10_000_000.0


def normalize_sku(value: str) -> str:
    """Normaliza el SKU: recorta, colapsa espacios en ``-`` y pasa a mayúsculas."""
    raw = re.sub(r"\s+", "-", value.strip()).upper()
    if not SKU_PATTERN.match(raw):
        raise ValueError(
            "El SKU debe tener entre 2 y 40 caracteres, empezar por letra o dígito "
            "y contener solo A-Z, 0-9, '.', '_' o '-'."
        )
    return raw


def _clean_name(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) < 2:
        raise ValueError("El nombre debe tener al menos 2 caracteres visibles.")
    return cleaned


def _clean_description(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class ProductBase(BaseModel):
    """Campos comunes a la creación de un producto."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=MAX_NAME, description="Nombre comercial")
    sku: str = Field(min_length=2, max_length=MAX_SKU, description="Identificador único")
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION)
    quantity: int = Field(ge=0, le=MAX_QUANTITY, description="Existencias actuales")
    min_stock: int = Field(default=0, ge=0, le=MAX_QUANTITY, description="Umbral mínimo")
    daily_demand: float = Field(default=0.0, ge=0, le=MAX_DAILY_DEMAND)
    unit_price: float = Field(ge=0, le=MAX_UNIT_PRICE)

    @field_validator("name")
    @classmethod
    def _v_name(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("sku")
    @classmethod
    def _v_sku(cls, value: str) -> str:
        return normalize_sku(value)

    @field_validator("description")
    @classmethod
    def _v_description(cls, value: str | None) -> str | None:
        return _clean_description(value)


class ProductCreate(ProductBase):
    """Cuerpo de ``POST /api/products``."""


class ProductUpdate(BaseModel):
    """Cuerpo de ``PUT /api/products/{id}``: actualización parcial (al menos un campo)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=MAX_NAME)
    sku: str | None = Field(default=None, min_length=2, max_length=MAX_SKU)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION)
    quantity: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)
    min_stock: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)
    daily_demand: float | None = Field(default=None, ge=0, le=MAX_DAILY_DEMAND)
    unit_price: float | None = Field(default=None, ge=0, le=MAX_UNIT_PRICE)

    @field_validator("name")
    @classmethod
    def _v_name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_name(value)

    @field_validator("sku")
    @classmethod
    def _v_sku(cls, value: str | None) -> str | None:
        return None if value is None else normalize_sku(value)

    @field_validator("description")
    @classmethod
    def _v_description(cls, value: str | None) -> str | None:
        return _clean_description(value)

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> "ProductUpdate":
        if not self.model_fields_set:
            raise ValueError("Debes enviar al menos un campo para actualizar.")
        if not any(getattr(self, field) is not None for field in self.model_fields_set):
            raise ValueError("Los campos enviados no pueden ser todos nulos.")
        return self


def _as_utc(value: datetime) -> datetime:
    """Normaliza a UTC con zona horaria (Motor puede devolver naive si se guardó así)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class ProductOut(BaseModel):
    """Representación pública de un producto (JSON, sin tipos BSON)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    sku: str
    description: str | None = None
    quantity: int
    min_stock: int
    daily_demand: float
    unit_price: float
    total_value: float = Field(description="quantity * unit_price")
    low_stock: bool = Field(description="quantity <= min_stock")
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_document(cls, doc: dict[str, Any]) -> "ProductOut":
        """Convierte un documento de MongoDB (``_id`` ObjectId) en el esquema público."""
        quantity = int(doc.get("quantity", 0))
        unit_price = float(doc.get("unit_price", 0))
        return cls(
            id=str(doc["_id"]),
            name=doc["name"],
            sku=doc["sku"],
            description=doc.get("description"),
            quantity=quantity,
            min_stock=int(doc.get("min_stock", 0)),
            daily_demand=float(doc.get("daily_demand", 0)),
            unit_price=unit_price,
            total_value=round(quantity * unit_price, 2),
            low_stock=quantity <= int(doc.get("min_stock", 0)),
            created_at=_as_utc(doc["created_at"]),
            updated_at=_as_utc(doc["updated_at"]),
        )


class ProductListResponse(BaseModel):
    """Página de productos con metadatos de paginación."""

    items: list[ProductOut]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0, description="Total de páginas (0 si no hay productos)")
    low_stock_count: int = Field(ge=0, description="Productos bajo el umbral en toda la colección")
    inventory_value: float = Field(ge=0, description="Valor total del inventario visible en la página")

    @staticmethod
    def build_pages(total: int, page_size: int) -> int:
        return math.ceil(total / page_size) if page_size else 0


class InventorySummary(BaseModel):
    """Resumen agregado del inventario para el panel principal."""

    total_products: int = Field(ge=0)
    low_stock_products: int = Field(ge=0)
    total_units: int = Field(ge=0)
    inventory_value: float = Field(ge=0)
