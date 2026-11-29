"""Sincronización offline-first del servidor (Sprint 02, criterios S2-01 a S2-07)."""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.core import context
from apps.incidents.models import Incident
from apps.licensing import services as licensing
from apps.licensing.models import Subscription, SubscriptionStatus
from apps.sync.models import ChangeLog, SyncEvent

from .conftest import api_as, make_member, make_staff

pytestmark = pytest.mark.django_db


def new_device(client, platform="android"):
    device_id = str(uuid.uuid4())
    r = client.post("/api/v1/devices/register", {"id": device_id, "platform": platform, "app_version": "0.1.0"}, format="json")
    assert r.status_code == 200, r.data
    return device_id


def incident_event(entity_id=None, op="create", base_version=None, **payload):
    return {
        "event_id": str(uuid.uuid4()),
        "entity": "incident",
        "entity_id": entity_id or str(uuid.uuid4()),
        "operation": op,
        "base_version": base_version,
        "schema_version": 1,
        "occurred_at": timezone.now().isoformat(),
        "payload": {
            "type": "MECANICA",
            "severity": "ALTA",
            "description": "Ruido en el freno delantero",
            "occurred_at": timezone.now().isoformat(),
            **payload,
        },
    }


def push(client, device_id, events, pending=0):
    r = client.post("/api/v1/sync/push", {"device_id": device_id, "pending_count": pending, "events": events}, format="json")
    assert r.status_code == 200, r.data
    return r.data["results"]


@pytest.fixture
def driver_ctx(tenant_a):
    driver = make_member(tenant_a, roles=("DRIVER",))
    client = api_as(driver, tenant_a)
    return driver, client, new_device(client)


def test_push_crea_y_ack(driver_ctx, tenant_a):
    driver, client, device = driver_ctx
    ev = incident_event()
    [res] = push(client, device, [ev], pending=1)
    assert res["status"] == "acked" and res["entity_version"] == 1
    with context.tenant_context(tenant_a.id):
        inc = Incident.objects.get(pk=ev["entity_id"])
        assert inc.reported_by == driver
        assert ChangeLog.objects.filter(entity_id=inc.pk).count() == 1


def test_ack_perdido_reintento_no_duplica(driver_ctx, tenant_a):
    _, client, device = driver_ctx
    ev = incident_event()
    first = push(client, device, [ev])
    again = push(client, device, [ev])  # el teléfono no recibió el ACK y reintenta
    assert first == again
    with context.tenant_context(tenant_a.id):
        assert Incident.objects.filter(pk=ev["entity_id"]).count() == 1
        assert SyncEvent.objects.filter(event_id=ev["event_id"]).count() == 1


def test_mismo_id_con_otro_contenido_se_rechaza(driver_ctx):
    _, client, device = driver_ctx
    ev = incident_event()
    push(client, device, [ev])
    tampered = {**ev, "payload": {**ev["payload"], "description": "Otro contenido distinto"}}
    [res] = push(client, device, [tampered])
    assert res["status"] == "rejected" and res["code"] == "payload_mismatch"


def test_errores_parciales_no_bloquean_el_lote(driver_ctx):
    _, client, device = driver_ctx
    good1, bad, good2 = incident_event(), incident_event(description="x"), incident_event()
    results = push(client, device, [good1, bad, good2])
    assert [r["status"] for r in results] == ["acked", "rejected", "acked"]
    assert results[1]["code"] == "validation_error"


def test_vehiculo_no_se_sincroniza_offline(driver_ctx):
    _, client, device = driver_ctx
    ev = {**incident_event(), "entity": "vehicle"}
    [res] = push(client, device, [ev])
    assert res["status"] == "rejected" and res["code"] == "not_syncable_offline"


def test_conflicto_de_version_devuelve_registro_del_servidor(driver_ctx):
    _, client, device = driver_ctx
    ev = incident_event()
    push(client, device, [ev])
    upd1 = incident_event(entity_id=ev["entity_id"], op="update", base_version=1, description="Primera corrección")
    upd2 = incident_event(entity_id=ev["entity_id"], op="update", base_version=1, description="Edición desde otro teléfono")
    r1, r2 = push(client, device, [upd1, upd2])
    assert r1["status"] == "acked" and r1["entity_version"] == 2
    assert r2["status"] == "conflict" and r2["server_version"] == 2
    assert r2["server_record"]["description"] == "Primera corrección"


def test_suspendida_retiene_y_al_reactivar_aplica_sin_duplicar(tenant_a, django_capture_on_commit_callbacks):
    driver = make_member(tenant_a, roles=("DRIVER",))
    client = api_as(driver, tenant_a)
    device = new_device(client)
    staff, _ = make_staff()
    with context.platform_context(user_id=staff.pk):
        sub = Subscription.objects.get(tenant=tenant_a)
        sub.status = SubscriptionStatus.SUSPENDED
        licensing.save_subscription(sub, actor=staff, reason="Mora")
    ev = incident_event()
    [res] = push(client, device, [ev])
    assert res["status"] == "held"
    with context.tenant_context(tenant_a.id):
        assert not Incident.objects.filter(pk=ev["entity_id"]).exists()
        assert SyncEvent.objects.get(event_id=ev["event_id"]).payload["description"] == "Ruido en el freno delantero"
    assert push(client, device, [ev])[0]["status"] == "held"  # reintento: sigue retenido, sin duplicar
    with context.platform_context(user_id=staff.pk), django_capture_on_commit_callbacks(execute=True):
        sub.status = SubscriptionStatus.ACTIVE
        licensing.save_subscription(sub, actor=staff, reason="Pago recibido")
    with context.tenant_context(tenant_a.id):
        assert Incident.objects.filter(pk=ev["entity_id"]).count() == 1
    r = client.post("/api/v1/sync/results", {"event_ids": [ev["event_id"]]}, format="json")
    assert r.data["results"][0]["status"] == "acked" and r.data["results"][0]["was_held"] is True


def test_pull_incremental_y_tombstone(driver_ctx):
    _, client, device = driver_ctx
    ev = incident_event()
    push(client, device, [ev])
    first = client.get("/api/v1/sync/pull").data
    assert [c["op"] for c in first["changes"]] == ["upsert"]
    assert first["entitlements"]["plan"] == "PROFESIONAL"
    again = client.get("/api/v1/sync/pull", {"cursor": first["cursor"]}).data
    assert again["changes"] == []
    push(client, device, [incident_event(entity_id=ev["entity_id"], op="delete", base_version=1)])
    third = client.get("/api/v1/sync/pull", {"cursor": first["cursor"]}).data
    assert [(c["id"], c["op"]) for c in third["changes"]] == [(ev["entity_id"], "delete")]


def test_pull_paginado(driver_ctx):
    _, client, device = driver_ctx
    push(client, device, [incident_event() for _ in range(5)])
    page1 = client.get("/api/v1/sync/pull", {"limit": 2}).data
    assert len(page1["changes"]) == 2 and page1["has_more"] is True
    page2 = client.get("/api/v1/sync/pull", {"limit": 2, "cursor": page1["cursor"]}).data
    page3 = client.get("/api/v1/sync/pull", {"limit": 2, "cursor": page2["cursor"]}).data
    ids = {c["id"] for p in (page1, page2, page3) for c in p["changes"]}
    assert len(ids) == 5 and page3["has_more"] is False


def test_conductor_solo_recibe_lo_suyo_y_supervisor_todo(tenant_a):
    d1 = make_member(tenant_a, roles=("DRIVER",))
    d2 = make_member(tenant_a, roles=("DRIVER",))
    disp = make_member(tenant_a, roles=("DISPATCHER",))
    c1, c2 = api_as(d1, tenant_a), api_as(d2, tenant_a)
    push(c1, new_device(c1), [incident_event()])
    push(c2, new_device(c2), [incident_event()])
    assert len(c1.get("/api/v1/sync/pull").data["changes"]) == 1
    assert len(api_as(disp, tenant_a).get("/api/v1/sync/pull").data["changes"]) == 2


def test_cursor_de_otra_empresa_o_alterado_se_rechaza(tenant_a, tenant_b):
    a = make_member(tenant_a)
    b = make_member(tenant_b)
    cursor_a = api_as(a, tenant_a).get("/api/v1/sync/pull").data["cursor"]
    r = api_as(b, tenant_b).get("/api/v1/sync/pull", {"cursor": cursor_a})
    assert r.status_code == 400 and r.data["code"] == "invalid_cursor"
    r = api_as(a, tenant_a).get("/api/v1/sync/pull", {"cursor": cursor_a[:-3] + "abc"})
    assert r.status_code == 400


def test_aislamiento_eventos_entre_empresas(tenant_a, tenant_b):
    a = make_member(tenant_a)
    b = make_member(tenant_b)
    ca, cb = api_as(a, tenant_a), api_as(b, tenant_b)
    ev = incident_event()
    push(ca, new_device(ca), [ev])
    # El mismo entity_id desde otra empresa no puede tocar el registro de A.
    upd = incident_event(entity_id=ev["entity_id"], op="update", base_version=1, description="Intento cruzado")
    [res] = push(cb, new_device(cb), [upd])
    assert res["status"] == "rejected" and res["code"] == "not_found"
    assert cb.get("/api/v1/sync/pull").data["changes"] == []


def test_bootstrap_paginado_con_cursor_consistente(driver_ctx):
    from apps.sync import services

    _, client, device = driver_ctx
    push(client, device, [incident_event() for _ in range(3)])
    original = services.bootstrap
    services.bootstrap = lambda ctx, page, page_size=2: original(ctx, page, page_size)
    try:
        p1 = client.get("/api/v1/sync/bootstrap").data
        assert len(p1["records"]) == 2 and p1["next"] and p1["cursor"] is None
        push(client, device, [incident_event()])  # cambio durante la descarga: llegará por pull
        page, pages = p1, [p1]
        while page["next"]:
            page = client.get("/api/v1/sync/bootstrap", {"page": page["next"]}).data
            pages.append(page)
        p2 = pages[-1]
    finally:
        services.bootstrap = original
    assert p2["next"] is None and p2["cursor"]
    assert len({r["id"] for p in pages for r in p["records"]}) >= 3
    after = client.get("/api/v1/sync/pull", {"cursor": p2["cursor"]}).data
    assert len(after["changes"]) >= 1


def test_dispositivo_revocado_no_sincroniza(tenant_a):
    owner = make_member(tenant_a, roles=("OWNER",))
    driver = make_member(tenant_a, roles=("DRIVER",))
    cd = api_as(driver, tenant_a)
    device = new_device(cd)
    from .conftest import add_totp

    add_totp(owner)
    r = api_as(owner, tenant_a).post(f"/api/v1/devices/{device}/revoke")
    assert r.status_code == 200
    r = cd.post("/api/v1/sync/push", {"device_id": device, "events": [incident_event()]}, format="json")
    assert r.status_code == 403 and r.data["code"] == "device_revoked"


def test_estado_reportado_del_dispositivo(driver_ctx, tenant_a):
    _, client, device = driver_ctx
    push(client, device, [incident_event()], pending=7)
    from apps.sync.models import Device

    with context.tenant_context(tenant_a.id):
        d = Device.objects.get(pk=device)
        assert d.reported_pending == 7 and d.last_sync_at is not None


def test_auditor_no_reporta_novedades(tenant_a):
    aud = make_member(tenant_a, roles=("AUDITOR",))
    c = api_as(aud, tenant_a)
    [res] = push(c, new_device(c), [incident_event()])
    assert res["status"] == "rejected" and res["code"] == "permission_denied"


def test_fecha_muy_futura_por_reloj_desfasado(driver_ctx):
    _, client, device = driver_ctx
    future = (timezone.now() + timedelta(days=3)).isoformat()
    [res] = push(client, device, [incident_event(occurred_at=future)])
    assert res["status"] == "rejected" and "futuro" in res["errors"][0]["message"]


def test_changelog_es_solo_insercion(driver_ctx, tenant_a):
    from django.db import DatabaseError, transaction

    _, client, device = driver_ctx
    push(client, device, [incident_event()])
    with context.tenant_context(tenant_a.id):
        log = ChangeLog.objects.first()
        try:
            with transaction.atomic():
                n = ChangeLog.objects.filter(pk=log.pk).update(version=99)
            assert n == 0
        except DatabaseError:
            pass
        assert ChangeLog.objects.get(pk=log.pk).version == 1


def test_panel_dispositivos_muestra_ultimo_estado_reportado(tenant_a):
    from django.test import Client

    from .conftest import PASSWORD, current_code

    owner = make_member(tenant_a, roles=("OWNER",))
    from .conftest import add_totp

    device_otp = add_totp(owner)
    driver = make_member(tenant_a, roles=("DRIVER",))
    cd = api_as(driver, tenant_a)
    dev = new_device(cd)
    push(cd, dev, [incident_event()], pending=4)
    c = Client()
    c.post("/app/ingresar/", {"email": owner.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(device_otp)})
    c.get("/app/empresa/")
    html = c.get("/app/dispositivos/").content.decode()
    assert driver.email in html and "último estado que reportó" in html and ">4" in html
    c.post("/app/dispositivos/", {"device_id": dev})
    r = cd.post("/api/v1/sync/push", {"device_id": dev, "events": [incident_event()]}, format="json")
    assert r.status_code == 403 and r.data["code"] == "device_revoked"


def test_conductor_no_ve_dispositivos_en_el_panel(tenant_a):
    from django.test import Client

    from .conftest import PASSWORD

    driver = make_member(tenant_a, roles=("DRIVER",))
    c = Client()
    c.post("/app/ingresar/", {"email": driver.email, "password": PASSWORD})
    c.get("/app/empresa/")
    assert c.get("/app/dispositivos/").status_code == 403
