"""Errores de la API con forma RFC 7807 (`application/problem+json`)."""

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.views import exception_handler

PROBLEM_BASE = "https://fleetflow.example/errors/"


class BusinessError(exceptions.APIException):
    """Error de negocio con `code` estable y datos extra para la interfaz."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "business_error"
    title = "No se pudo completar la operación"

    def __init__(self, detail=None, code=None, title=None, status_code=None, **extra):
        super().__init__(detail=detail or title or self.title, code=code or self.default_code)
        if status_code:
            self.status_code = status_code
        self.code = code or self.default_code
        self.title = title or self.title
        self.extra = extra


class ModuleNotInPlan(BusinessError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "module_not_in_plan"
    title = "Esta función no está incluida en tu plan."


class SubscriptionSuspended(BusinessError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "subscription_suspended"
    title = "La suscripción está suspendida: puedes consultar y exportar; tus datos se conservan."


class SubscriptionExpired(BusinessError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "subscription_expired"
    title = "La suscripción está vencida: puedes consultar y exportar; tus datos se conservan."


class QuotaExceeded(BusinessError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "quota_exceeded"
    title = "Se agotó la cuota de este mes. El registro manual sigue disponible."


class LicenseLimitReached(BusinessError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "license_limit_reached"
    title = "Límite de licencias alcanzado"


class TenantAccessDenied(BusinessError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "tenant_access_denied"
    title = "No tienes acceso a esta empresa."


def problem_exception_handler(exc, ctx):
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()
    response = exception_handler(exc, ctx)
    if response is None:
        return None
    request = ctx.get("request")
    request_id = getattr(request, "request_id", "") if request else ""
    if isinstance(exc, BusinessError):
        body = {
            "type": PROBLEM_BASE + exc.code.replace("_", "-"),
            "title": exc.title,
            "status": exc.status_code,
            "code": exc.code,
            **exc.extra,
        }
    else:
        code = getattr(exc, "default_code", "error")
        body = {
            "type": PROBLEM_BASE + str(code).replace("_", "-"),
            "title": _title_for(exc),
            "status": response.status_code,
            "code": "validation_error" if isinstance(exc, exceptions.ValidationError) else code,
        }
        if isinstance(exc, exceptions.ValidationError):
            body["errors"] = list(_flatten(exc.detail))
        elif isinstance(exc, exceptions.Throttled) and exc.wait:
            response["Retry-After"] = str(int(exc.wait))
    body["request_id"] = request_id
    response.data = body
    response.content_type = "application/problem+json"
    return response


def _title_for(exc):
    if isinstance(exc, exceptions.ValidationError):
        return "Datos inválidos"
    if isinstance(exc, exceptions.NotAuthenticated):
        return "Debes iniciar sesión"
    if isinstance(exc, exceptions.AuthenticationFailed):
        return "Credenciales no válidas"
    if isinstance(exc, exceptions.PermissionDenied):
        return "No tienes permiso para esta acción"
    if isinstance(exc, exceptions.NotFound):
        return "No encontrado"
    if isinstance(exc, exceptions.Throttled):
        return "Demasiadas solicitudes; intenta más tarde"
    return str(getattr(exc, "detail", "Error"))


def _flatten(detail, prefix=""):
    if isinstance(detail, dict):
        for key, value in detail.items():
            field = f"{prefix}.{key}" if prefix else str(key)
            yield from _flatten(value, field)
    elif isinstance(detail, list):
        for item in detail:
            yield from _flatten(item, prefix)
    else:
        yield {"field": prefix or None, "code": getattr(detail, "code", "invalid"), "message": str(detail)}


def problem_response(request, status_code: int, code: str, title: str, **extra):
    """Respuesta RFC 7807 SIN lanzar excepción: así ATOMIC_REQUESTS no revierte lo que deba
    quedar registrado (auditoría de intentos fallidos, revocación de sesiones)."""
    from rest_framework.response import Response

    body = {"type": PROBLEM_BASE + code.replace("_", "-"), "title": title, "status": status_code, "code": code, **extra}
    body["request_id"] = getattr(request, "request_id", "")
    resp = Response(body, status=status_code, content_type="application/problem+json")
    if status_code == 401:
        resp["WWW-Authenticate"] = 'Bearer realm="api"'
    return resp
