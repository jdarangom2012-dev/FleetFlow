"""Registros de producción: una línea JSON por evento, con el identificador de la solicitud.

Nunca se registran cuerpos de solicitudes, contraseñas, códigos ni coordenadas: solo lo que ya escribe cada módulo.
"""

from __future__ import annotations

import contextvars
import json
import logging
from datetime import UTC, datetime

_request_id: contextvars.ContextVar[str] = contextvars.ContextVar("fleetflow_request_id", default="")


def set_request_id(value: str) -> contextvars.Token:
    return _request_id.set(value)


def reset_request_id(token: contextvars.Token) -> None:
    _request_id.reset(token)


def current_request_id() -> str:
    return _request_id.get()


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id.get()
        return True


class AlertEmailHandler(logging.Handler):
    """Alerta por correo a NautilusTech (ADMINS) con lo mínimo para investigar.

    A diferencia del manejador de Django, no envía encabezados, cookies, parámetros ni cuerpo de la solicitud:
    solo método, ruta sin parámetros, identificador de solicitud y la traza. El mismo error se avisa una vez cada
    `window` segundos para no inundar el correo.
    """

    def __init__(self, window: int = 600):
        super().__init__(level=logging.ERROR)
        self.window = window

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from django.core import mail
            from django.core.cache import cache

            signature = f"ff-alert:{record.name}:{record.pathname}:{record.lineno}"
            if not cache.add(signature, 1, self.window):
                return
            request = getattr(record, "request", None)
            lines = [
                f"Nivel: {record.levelname}",
                f"Módulo: {record.name}",
                f"Mensaje: {record.getMessage()}",
                f"Solicitud: {getattr(record, 'request_id', '') or current_request_id() or '-'}",
            ]
            if request is not None:
                lines.append(f"Ruta: {request.method} {request.path}")
            if record.exc_info:
                lines += ["", JsonFormatter().formatException(record.exc_info)]
            mail.mail_admins(f"{record.levelname}: {record.getMessage()[:80]}", "\n".join(lines), fail_silently=True)
        except Exception:  # noqa: BLE001 - una alerta nunca debe tumbar la solicitud
            self.handleError(record)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "time": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", "")
        if request_id:
            data["request_id"] = request_id
        status = getattr(record, "status_code", None)
        if status:
            data["status"] = status
        if record.exc_info:
            data["error"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False)
