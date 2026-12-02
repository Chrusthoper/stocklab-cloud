"""CRUD de productos sobre MongoDB (Motor) con errores HTTP semánticos."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Annotated, Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings, get_settings
from app.db.mongodb import MongoManager
from app.models.product import ProductDocument
from app.schemas.product import (
    InventorySummary,
    ProductCreate,
    ProductListResponse,
    ProductOut,
    ProductUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/products", tags=["Productos"])


# ---------------------------------------------------------------------------
# Dependencias
# ---------------------------------------------------------------------------
def get_mongo(request: Request) -> MongoManager:
    """Devuelve el gestor de MongoDB guardado en ``app.state`` (nunca global)."""
    manager: MongoManager | None = getattr(request.app.state, "mongo", None)
    if manager is None or not manager.ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La base de datos no está disponible en este momento.",
        )
    return manager


MongoDep = Annotated[MongoManager, Depends(get_mongo)]


def parse_object_id(product_id: str) -> ObjectId:
    """Valida el identificador de ruta y lo convierte a ``ObjectId``."""
    if not ObjectId.is_valid(product_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Identificador de producto inválido: se esperaba un ObjectId hexadecimal de 24 caracteres.",
        )
    return ObjectId(product_id)


def _now() -> datetime:
    """Instante actual en UTC con precisión de milisegundos.

    MongoDB almacena las fechas con precisión de milisegundos; truncar aquí hace
    que la respuesta del POST coincida exactamente con lo que devuelve un GET.
    """
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def _db_failure(exc: PyMongoError) -> HTTPException:
    logger.error("Error de MongoDB en /api/products: %s", type(exc).__name__)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Error de comunicación con la base de datos.",
    )


def _build_filter(q: str | None, low_stock_only: bool) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if q:
        pattern = re.escape(q.strip())
        query["$or"] = [
            {"name": {"$regex": pattern, "$options": "i"}},
            {"sku": {"$regex": pattern, "$options": "i"}},
        ]
    if low_stock_only:
        query["$expr"] = {"$lte": ["$quantity", "$min_stock"]}
    return query


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get(
    "",
    response_model=ProductListResponse,
    summary="Listar productos (paginado)",
)
async def list_products(
    manager: MongoDep,
    settings: Annotated[Settings, Depends(get_settings)],
    page: Annotated[int, Query(ge=1, description="Página (1-indexada)")] = 1,
    page_size: Annotated[int | None, Query(ge=1, le=100, description="Elementos por página")] = None,
    q: Annotated[str | None, Query(max_length=80, description="Búsqueda por nombre o SKU")] = None,
    low_stock_only: Annotated[bool, Query(description="Solo productos bajo el umbral")] = False,
) -> ProductListResponse:
    size = min(page_size or settings.products_default_page_size, settings.products_max_page_size)
    collection = manager.products
    query = _build_filter(q, low_stock_only)

    try:
        total = await collection.count_documents(query)
    except PyMongoError as exc:
        raise _db_failure(exc) from exc

    if total == 0:
        # Sin documentos no hay nada que paginar ni productos en stock bajo.
        return ProductListResponse(
            items=[],
            total=0,
            page=page,
            page_size=size,
            pages=0,
            low_stock_count=0,
            inventory_value=0.0,
        )

    try:
        cursor = (
            collection.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .skip((page - 1) * size)
            .limit(size)
        )
        documents = [doc async for doc in cursor]
        low_stock_total = await collection.count_documents(
            {"$expr": {"$lte": ["$quantity", "$min_stock"]}}
        )
    except PyMongoError as exc:
        raise _db_failure(exc) from exc

    items = [ProductOut.from_document(doc) for doc in documents]
    return ProductListResponse(
        items=items,
        total=total,
        page=page,
        page_size=size,
        pages=ProductListResponse.build_pages(total, size),
        low_stock_count=low_stock_total,
        inventory_value=round(sum(item.total_value for item in items), 2),
    )


@router.get(
    "/summary",
    response_model=InventorySummary,
    summary="Resumen agregado del inventario",
)
async def inventory_summary(manager: MongoDep) -> InventorySummary:
    """Agregación en MongoDB: productos, unidades, valor total y stock bajo.

    Se declara antes de ``/{product_id}`` para evitar que "summary" se
    interprete como un identificador.
    """
    pipeline = [
        {
            "$group": {
                "_id": None,
                "total_products": {"$sum": 1},
                "total_units": {"$sum": "$quantity"},
                "inventory_value": {"$sum": {"$multiply": ["$quantity", "$unit_price"]}},
                "low_stock_products": {
                    "$sum": {"$cond": [{"$lte": ["$quantity", "$min_stock"]}, 1, 0]}
                },
            }
        }
    ]
    try:
        rows = [row async for row in manager.products.aggregate(pipeline)]
    except PyMongoError as exc:
        raise _db_failure(exc) from exc

    if not rows:
        return InventorySummary(
            total_products=0, low_stock_products=0, total_units=0, inventory_value=0.0
        )

    row = rows[0]
    return InventorySummary(
        total_products=int(row.get("total_products", 0)),
        low_stock_products=int(row.get("low_stock_products", 0)),
        total_units=int(row.get("total_units", 0)),
        inventory_value=round(float(row.get("inventory_value", 0.0)), 2),
    )


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear producto",
    responses={409: {"description": "SKU duplicado"}},
)
async def create_product(payload: ProductCreate, manager: MongoDep) -> ProductOut:
    now = _now()
    document = ProductDocument(
        name=payload.name,
        sku=payload.sku,
        description=payload.description,
        quantity=payload.quantity,
        min_stock=payload.min_stock,
        daily_demand=payload.daily_demand,
        unit_price=payload.unit_price,
        created_at=now,
        updated_at=now,
    ).to_mongo()

    try:
        result = await manager.products.insert_one(document)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un producto con el SKU '{payload.sku}'.",
        ) from exc
    except PyMongoError as exc:
        raise _db_failure(exc) from exc

    document["_id"] = result.inserted_id
    return ProductOut.from_document(document)


@router.get(
    "/{product_id}",
    response_model=ProductOut,
    summary="Consultar producto por id",
)
async def get_product(product_id: str, manager: MongoDep) -> ProductOut:
    oid = parse_object_id(product_id)
    try:
        document = await manager.products.find_one({"_id": oid})
    except PyMongoError as exc:
        raise _db_failure(exc) from exc
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe ningún producto con id '{product_id}'.",
        )
    return ProductOut.from_document(document)


@router.put(
    "/{product_id}",
    response_model=ProductOut,
    summary="Actualizar producto (parcial)",
    responses={404: {"description": "Producto inexistente"}, 409: {"description": "SKU duplicado"}},
)
async def update_product(
    product_id: str, payload: ProductUpdate, manager: MongoDep
) -> ProductOut:
    oid = parse_object_id(product_id)
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Debes enviar al menos un campo con valor no nulo.",
        )
    updates["updated_at"] = _now()

    try:
        document = await manager.products.find_one_and_update(
            {"_id": oid},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError as exc:
        sku = updates.get("sku", "")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe otro producto con el SKU '{sku}'.",
        ) from exc
    except PyMongoError as exc:
        raise _db_failure(exc) from exc

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe ningún producto con id '{product_id}'.",
        )
    return ProductOut.from_document(document)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar producto",
    response_class=Response,
)
async def delete_product(product_id: str, manager: MongoDep) -> Response:
    oid = parse_object_id(product_id)
    try:
        result = await manager.products.delete_one({"_id": oid})
    except PyMongoError as exc:
        raise _db_failure(exc) from exc
    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe ningún producto con id '{product_id}'.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
