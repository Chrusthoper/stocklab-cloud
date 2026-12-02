"""Configuración centralizada de la aplicación (variables de entorno).

Todas las variables se leen del entorno o de un archivo ``.env`` situado en la
raíz del repositorio. Ningún valor sensible se registra en logs ni se devuelve
en las respuestas HTTP.
"""

from __future__ import annotations

import re
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_CREDENTIALS_RE = re.compile(r"://[^/@\s]+@")
"""Coincide con ``usuario:password@`` dentro de una URI de conexión."""


class Settings(BaseSettings):
    """Configuración tipada de StockLab."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Aplicación -----------------------------------------------------
    app_name: str = "StockLab — Gestor de Inventario Cloud"
    app_version: str = "1.0.0"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)

    # --- MongoDB --------------------------------------------------------
    mongodb_uri: str = Field(
        default="mongodb://127.0.0.1:27017/",
        description="URI de conexión (Atlas o local). Nunca se registra en logs.",
    )
    mongodb_database: str = Field(default="stocklab", min_length=1, max_length=63)
    mongodb_timeout_ms: int = Field(default=5000, ge=500, le=60000)
    #: Si es True el arranque falla cuando MongoDB no responde. Si es False la
    #: API arranca en modo degradado (health y analytics siguen operativos).
    mongodb_required_at_startup: bool = False

    # --- Productos ------------------------------------------------------
    products_max_page_size: int = Field(default=100, ge=1, le=500)
    products_default_page_size: int = Field(default=20, ge=1, le=500)

    # --- Procesamiento intensivo ---------------------------------------
    cpu_task_default_seconds: float = Field(default=4.0, gt=0, le=60)
    cpu_task_max_seconds: float = Field(default=8.0, gt=0, le=60)

    @model_validator(mode="after")
    def _check_consistency(self) -> "Settings":
        if self.products_default_page_size > self.products_max_page_size:
            raise ValueError(
                "PRODUCTS_DEFAULT_PAGE_SIZE no puede superar a PRODUCTS_MAX_PAGE_SIZE"
            )
        if self.cpu_task_default_seconds > self.cpu_task_max_seconds:
            raise ValueError(
                "CPU_TASK_DEFAULT_SECONDS no puede superar a CPU_TASK_MAX_SECONDS"
            )
        if not self.mongodb_uri.startswith(("mongodb://", "mongodb+srv://")):
            raise ValueError("MONGODB_URI debe comenzar por mongodb:// o mongodb+srv://")
        return self

    @property
    def safe_mongodb_uri(self) -> str:
        """URI con las credenciales enmascaradas, apta para logs y diagnósticos."""
        return _CREDENTIALS_RE.sub("://***:***@", self.mongodb_uri)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la configuración (cacheada) leída del entorno/``.env``."""
    return Settings()
