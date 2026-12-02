"""Modelo de documento tal y como se almacena en MongoDB (colección ``products``).

Se mantiene separado de los esquemas de la API: aquí el identificador es un
``ObjectId`` y las fechas son ``datetime`` con zona horaria; los esquemas son la
representación pública en JSON.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field


class ProductDocument(BaseModel):
    """Documento persistido en la colección ``products``."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True)

    id: ObjectId | None = Field(default=None, alias="_id")
    name: str
    sku: str
    description: str | None = None
    quantity: int
    min_stock: int
    daily_demand: float
    unit_price: float
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_mongo(cls, doc: dict[str, Any]) -> "ProductDocument":
        """Construye el modelo a partir de un documento devuelto por Motor."""
        data = dict(doc)
        data.setdefault("description", None)
        return cls.model_validate(data)

    def to_mongo(self) -> dict[str, Any]:
        """Serializa a un diccionario listo para insertar/actualizar en MongoDB."""
        data = self.model_dump(by_alias=True, exclude_none=True)
        if self.id is None:
            data.pop("_id", None)
        return data
