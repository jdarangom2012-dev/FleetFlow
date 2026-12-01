"""Adaptadores de voz y lectura (ADR-009 y ADR-028). Cambiar de motor es configuración: AI_STT_PROVIDER y AI_OCR_PROVIDER.

`null` (por defecto) no procesa nada; `local` usa motores propios y gratuitos; `fake` es solo para pruebas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from django.conf import settings


class ProviderUnavailable(Exception):
    """El motor no está instalado o no responde: se reintenta."""


class UnreadableFile(Exception):
    """El archivo no se puede leer: no se reintenta."""


@dataclass(frozen=True)
class Transcript:
    text: str
    seconds: float
    numbers_ok: bool = True  # False: las cifras se oyeron con poca seguridad; se ofrecen, no se proponen


class SpeechToText(Protocol):
    name: str

    def transcribe(self, data: bytes) -> Transcript: ...


class ReceiptOCR(Protocol):
    name: str

    def read(self, data: bytes) -> str: ...


class NullProvider:
    name = "null"

    def transcribe(self, data: bytes) -> Transcript:
        raise ProviderUnavailable("Sin motor de voz configurado.")

    def read(self, data: bytes) -> str:
        raise ProviderUnavailable("Sin motor de lectura configurado.")


class FakeProvider:
    """Solo pruebas: devuelve lo que la prueba indique en `FakeProvider.next`."""

    name = "fake"
    next: object = None

    def _out(self):
        out = type(self).next
        if isinstance(out, Exception):
            raise out
        return out

    def transcribe(self, data: bytes) -> Transcript:
        return self._out()

    def read(self, data: bytes) -> str:
        return self._out()


def _build(name: str, kind: str):
    if name == "local":
        from . import local

        return local.LocalSpeech() if kind == "stt" else local.LocalOCR()
    if name == "fake" and settings.FF_ENVIRONMENT != "production":
        return FakeProvider()
    return NullProvider()


def speech() -> SpeechToText:
    return _build(settings.AI_STT_PROVIDER, "stt")


def ocr() -> ReceiptOCR:
    return _build(settings.AI_OCR_PROVIDER, "ocr")
