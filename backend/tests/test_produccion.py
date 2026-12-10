"""Configuración de producción: se niega a arrancar con secretos débiles y registra sin datos sensibles."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory

from apps.core.logging import AlertEmailHandler, JsonFormatter, RequestIdFilter, reset_request_id, set_request_id

BACKEND = Path(__file__).resolve().parent.parent
GOOD = {
    "DJANGO_SECRET_KEY": "k" * 10 + "9f8e7d6c5b4a3Z2Y1X0WvUtSrQpOnMlKjIhGfEdCbA-_qwerty",
    "DJANGO_ALLOWED_HOSTS": "piloto.fleetflow.test",
    "ADMIN_URL": "consola-prueba/",
    "EMAIL_HOST": "smtp.example.test",
    "DEFAULT_FROM_EMAIL": "no-responder@fleetflow.test",
    "FF_ALERT_EMAILS": "alertas@fleetflow.test",
    "REDIS_URL": "redis://127.0.0.1:6380/0",
    "S3_ENDPOINT_URL": "http://s3:8333",
    "S3_ACCESS_KEY": "clave-ficticia",
    "S3_SECRET_KEY": "secreto-ficticio",
    "S3_BUCKET": "fleetflow-piloto",
}


def load(**overrides):
    """Importa la configuración de producción en un proceso aparte con las variables dadas."""
    env = {**os.environ, **GOOD, **overrides, "DJANGO_SETTINGS_MODULE": "config.settings.production"}
    code = (
        "import json; from django.conf import settings as s; s.DEBUG; "
        "print(json.dumps({'debug': s.DEBUG, 'hosts': s.ALLOWED_HOSTS, 'csrf': s.CSRF_TRUSTED_ORIGINS, "
        "'ssl': s.SECURE_SSL_REDIRECT, 'cookie': s.SESSION_COOKIE_NAME, 'secure': s.SESSION_COOKIE_SECURE, "
        "'demo': s.DEMO_PASSWORD, 'eager': s.CELERY_TASK_ALWAYS_EAGER, 'email': s.EMAIL_BACKEND, "
        "'admins': s.ADMINS, 'hsts': s.SECURE_HSTS_SECONDS, 'bucket': s.STORAGES['default']['OPTIONS']['bucket_name']}))"
    )
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)


def test_produccion_valida_arranca_segura():
    r = load(DJANGO_DEBUG="True", FF_DEMO_PASSWORD="12345")
    assert r.returncode == 0, r.stderr
    s = json.loads(r.stdout.strip().splitlines()[-1])
    assert s["debug"] is False  # DJANGO_DEBUG=True no tiene efecto en producción
    assert s["demo"] == ""
    assert s["eager"] is False
    assert s["ssl"] is True and s["secure"] is True and s["hsts"] >= 31536000
    assert s["cookie"] == "__Host-sessionid"
    assert s["hosts"] == ["piloto.fleetflow.test"]
    assert s["csrf"] == ["https://piloto.fleetflow.test"]
    assert s["email"].endswith("smtp.EmailBackend")
    assert s["bucket"] == "fleetflow-piloto"
    assert s["admins"] == [["alertas@fleetflow.test", "alertas@fleetflow.test"]]


def test_prueba_por_ip_publica_sin_dominio_ni_correo():
    """VM de prueba sin dominio: la IP pública como host y el correo en el registro (docs/sprint-piloto/05)."""
    r = load(DJANGO_ALLOWED_HOSTS="20.30.40.50", EMAIL_MODE="consola", EMAIL_HOST="", FF_ALERT_EMAILS="")
    assert r.returncode == 0, r.stderr
    s = json.loads(r.stdout.strip().splitlines()[-1])
    assert s["hosts"] == ["20.30.40.50"]
    assert s["csrf"] == ["https://20.30.40.50"]
    assert s["ssl"] is True and s["cookie"] == "__Host-sessionid"
    assert s["email"].endswith("console.EmailBackend")
    assert s["admins"] == []


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"DJANGO_SECRET_KEY": "corta"}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_SECRET_KEY": "django-insecure-" + "a1b2c3d4e5" * 6}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_SECRET_KEY": "cambiar-" + "a1b2c3d4e5" * 6}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_ALLOWED_HOSTS": ""}, "DJANGO_ALLOWED_HOSTS"),
        ({"DJANGO_ALLOWED_HOSTS": "*"}, "DJANGO_ALLOWED_HOSTS"),
        ({"ADMIN_URL": "nt-admin/"}, "ADMIN_URL"),
        ({"ADMIN_URL": "admin/"}, "ADMIN_URL"),
        ({"S3_ENDPOINT_URL": ""}, "S3_ENDPOINT_URL"),
        ({"EMAIL_MODE": "otro"}, "EMAIL_MODE"),
    ],
)
def test_produccion_no_arranca_con_configuracion_insegura(overrides, message):
    r = load(**overrides)
    assert r.returncode != 0
    assert "ImproperlyConfigured" in r.stderr and message in r.stderr


def test_registro_json_con_identificador_de_solicitud():
    record = logging.LogRecord("apps.prueba", logging.WARNING, __file__, 1, "evento %s", ("uno",), None)
    token = set_request_id("abc123def456")
    try:
        RequestIdFilter().filter(record)
    finally:
        reset_request_id(token)
    data = json.loads(JsonFormatter().format(record))
    assert data["message"] == "evento uno"
    assert data["request_id"] == "abc123def456"
    assert data["level"] == "WARNING"


@pytest.fixture
def alert_settings(settings):
    settings.ADMINS = [("Alertas", "alertas@fleetflow.test")]
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()
    return settings


def test_alerta_por_correo_sin_datos_de_la_solicitud(alert_settings):
    request = RequestFactory().post(
        "/api/v1/gastos/?token=secreto-en-url", data={"password": "Clave-Secreta-1"}, HTTP_COOKIE="sessionid=galleta"
    )
    try:
        raise ValueError("fallo de prueba")
    except ValueError:
        record = logging.LogRecord("django.request", logging.ERROR, __file__, 10, "Error interno", (), sys.exc_info())
    record.request = request
    record.request_id = "req0000001"
    AlertEmailHandler().emit(record)
    assert len(mail.outbox) == 1
    body = mail.outbox[0].body
    assert "req0000001" in body and "POST /api/v1/gastos/" in body and "fallo de prueba" in body
    for secret in ("secreto-en-url", "Clave-Secreta-1", "galleta"):
        assert secret not in body


def test_el_mismo_error_avisa_una_sola_vez(alert_settings):
    record = logging.LogRecord("apps.prueba", logging.ERROR, __file__, 20, "falla repetida", (), None)
    handler = AlertEmailHandler(window=600)
    for _ in range(5):
        handler.emit(record)
    assert len(mail.outbox) == 1


def test_aviso_si_la_copia_de_seguridad_esta_atrasada(settings, tmp_path, caplog):
    from apps.core.tasks import check_backups

    settings.BACKUP_STATUS_DIR = str(tmp_path)
    with caplog.at_level(logging.ERROR, logger="apps.core.tasks"):
        assert check_backups()["age_hours"] is None
    assert "no hay ninguna copia" in caplog.text

    dump = tmp_path / "db-20261201-0200.dump"
    dump.write_bytes(b"copia")
    (tmp_path / "db-20261201-0200.dump.sha256").write_text("huella")
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="apps.core.tasks"):
        assert check_backups()["age_hours"] < 1
    assert caplog.text == ""

    old = dump.stat().st_mtime - 30 * 3600
    os.utime(dump, (old, old))
    with caplog.at_level(logging.ERROR, logger="apps.core.tasks"):
        assert check_backups()["age_hours"] >= 29
    assert "la última tiene 30 horas" in caplog.text


def test_sin_carpeta_de_copias_no_revisa(settings):
    from apps.core.tasks import check_backups

    settings.BACKUP_STATUS_DIR = ""
    assert check_backups() == {"skipped": True}
