"""Archivos privados: tipo real por firma, tamaño y SHA-256 antes de guardar (ADR-023)."""

from __future__ import annotations

import hashlib
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from .errors import BusinessError

MAGIC = [(b"\xff\xd8\xff", "image/jpeg", "jpg"), (b"\x89PNG\r\n\x1a\n", "image/png", "png"), (b"%PDF-", "application/pdf", "pdf")]


def sniff(data: bytes) -> tuple[str, str] | None:
    for sig, mime, ext in MAGIC:
        if data.startswith(sig):
            return mime, ext
    return None


def check(data: bytes, *, max_bytes: int, declared_sha256: str = "", images_only: bool = False) -> tuple[str, str, str]:
    """Devuelve (sha256, mime, extensión) o rechaza con un motivo claro."""
    if not data:
        raise BusinessError(status_code=422, code="empty_file", title="El archivo está vacío.")
    if len(data) > max_bytes:
        raise BusinessError(status_code=413, code="file_too_large", title=f"El archivo supera {max_bytes // (1024 * 1024)} MB.")
    kind = sniff(data)
    if kind is None or (images_only and not kind[0].startswith("image/")):
        accepted = "fotos JPEG o PNG" if images_only else "fotos JPEG o PNG y archivos PDF"
        raise BusinessError(status_code=415, code="unsupported_file", title=f"Solo se aceptan {accepted}.")
    digest = hashlib.sha256(data).hexdigest()
    if declared_sha256 and declared_sha256.lower() != digest:
        raise BusinessError(status_code=422, code="checksum_mismatch", title="El archivo llegó incompleto o dañado. La app lo reintentará.")
    return digest, kind[0], kind[1]


def save(tenant_id, folder: str, data: bytes, ext: str) -> str:
    return default_storage.save(f"tenants/{tenant_id}/{folder}/{uuid.uuid4().hex}.{ext}", ContentFile(data))
