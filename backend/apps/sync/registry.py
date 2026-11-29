"""Registro de entidades sincronizables. Cada entidad declara módulo, permisos, validación y forma."""

from __future__ import annotations

from dataclasses import dataclass, field


class SyncRejected(Exception):
    def __init__(self, code: str, message: str = "", errors=None):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.errors = errors or []


class SyncConflict(Exception):
    def __init__(self, server_record: dict, server_version: int, message="Otra persona o dispositivo cambió este registro."):
        super().__init__(message)
        self.server_record = server_record
        self.server_version = server_version
        self.message = message


@dataclass
class EntityHandler:
    """Contrato que implementa cada entidad sincronizable."""

    entity: str
    module: str = "CORE"
    operations: tuple[str, ...] = field(default=("create", "update", "delete"))

    # Se sobrescriben en cada manejador
    def apply(self, *, operation, entity_id, payload, base_version, ctx):  # pragma: no cover - interfaz
        raise NotImplementedError

    def visible_queryset(self, ctx):  # pragma: no cover - interfaz
        raise NotImplementedError

    def serialize(self, obj) -> dict:  # pragma: no cover - interfaz
        raise NotImplementedError

    def is_deleted(self, obj) -> bool:
        return getattr(obj, "deleted_at", None) is not None


_REGISTRY: dict[str, EntityHandler] = {}

# Entidades que consumen licencia o que solo se crean en línea (ADR-014): nunca desde el dispositivo.
NOT_SYNCABLE_OFFLINE = {"vehicle"}


def register(handler: EntityHandler) -> EntityHandler:
    _REGISTRY[handler.entity] = handler
    return handler


def get(entity: str) -> EntityHandler | None:
    return _REGISTRY.get(entity)


def all_handlers() -> dict[str, EntityHandler]:
    return dict(_REGISTRY)
