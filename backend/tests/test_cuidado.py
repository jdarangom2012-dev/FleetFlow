"""Sprint 08: documentos, mantenimiento e incidentes."""

import hashlib
import threading
import uuid
from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, IntegrityError, connections, transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.core import context
from apps.core.errors import BusinessError
from apps.dispatch import services as dispatch
from apps.documents import services as docs
from apps.documents.models import Document
from apps.fleet.models import Driver, Vehicle
from apps.incidents import services as incidents
from apps.incidents.models import Incident, IncidentPhoto, IncidentUpdate
from apps.licensing.models import Subscription
from apps.maintenance import services as maint
from apps.maintenance.models import MaintenanceOrder, MaintenancePlan
from apps.sync import services as sync
from apps.sync.models import Device
from apps.tenancy.models import TenantSettings

from .conftest import api_as, make_member, make_tenant
from .test_comercial import panel_client
from .test_flota_servicios import new_service, setup_tenant

pytestmark = pytest.mark.django_db
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
PDF = b"%PDF-1.7 ficticio"
D = date(2026, 12, 1)


class World:
    def __init__(self):
        self.t, self.owner, self.du, self.v, self.d, self.c = setup_tenant()

    def ctx(self, user=None):
        return context.tenant_context(self.t.id, user_id=(user or self.owner).pk)

    def doc(self, type="SOAT", days=100, **kw):
        kw = kw or {"vehicle": self.v}
        return docs.create(tenant_id=self.t.id, actor=self.owner, type=type, expires_at=docs.today(self.t.id) + timedelta(days=days), **kw)

    def plan(self, **kw):
        return maint.create_plan(tenant_id=self.t.id, actor=self.owner, vehicle=self.v, **{"name": "Aceite", "every_km": 5000, **kw})

    def order(self, **kw):
        return maint.create_order(tenant_id=self.t.id, actor=self.owner, vehicle=self.v, **{"title": "Frenos", **kw})


@pytest.fixture
def w():
    world = World()
    with world.ctx():
        yield world


def code(fn, *a, **kw):
    with pytest.raises(BusinessError) as e:
        fn(*a, **kw)
    return e.value.code


# -------------------------------------------------------------- documentos


@pytest.mark.parametrize(
    ("left", "expected", "level", "text"),
    [
        (-1, "VENCIDO", 3, "Vencido hace 1 día"),
        (-5, "VENCIDO", 3, "Vencido hace 5 días"),
        (0, "POR_VENCER", 2, "Vence hoy"),
        (1, "POR_VENCER", 2, "Vence en 1 día"),
        (7, "POR_VENCER", 2, "Vence en 7 días"),
        (8, "POR_VENCER", 1, "Vence en 8 días"),
        (30, "POR_VENCER", 1, "Vence en 30 días"),
        (31, "AL_DIA", 0, "Al día"),
    ],
)
def test_estado_en_los_limites(left, expected, level, text):
    st = docs.state(D + timedelta(days=left), D, [30, 15, 7])
    assert (st["code"], st["level"], st["text"]) == (expected, level, text)


def test_hoy_es_la_fecha_de_la_empresa(w, monkeypatch):
    # 1 dic 03:00 UTC = 30 nov 22:00 en Colombia
    monkeypatch.setattr(docs.timezone, "now", lambda: timezone.datetime(2026, 12, 1, 3, 0, tzinfo=timezone.get_fixed_timezone(0)))
    assert docs.today(w.t.id) == date(2026, 11, 30)


def test_renovar_conserva_el_anterior_y_anular_lo_restaura(w):
    a = w.doc(days=5)
    b = w.doc(days=370)
    a.refresh_from_db()
    assert a.status == "REEMPLAZADO" and b.replaces_id == a.pk
    assert code(docs.void, b, actor=w.owner, reason=" ") == "reason_required"
    docs.void(b, actor=w.owner, reason="Fecha mal escrita")
    a.refresh_from_db()
    assert a.status == "VIGENTE"
    assert code(docs.void, b, actor=w.owner, reason="x") == "not_current"


def test_renovacion_que_no_avanza_se_rechaza(w):
    w.doc(days=100)
    assert code(w.doc, days=100) == "not_later"
    assert code(w.doc, days=50) == "not_later"


def test_dueno_y_tipo_coherentes(w):
    assert code(w.doc, "SOAT", driver=w.d) == "subject_mismatch"
    assert code(w.doc, "LICENCIA", vehicle=w.v) == "subject_mismatch"
    assert code(w.doc, "OTRO", vehicle=w.v) == "name_required"
    assert code(w.doc, "SOAT", vehicle=w.v, driver=w.d) == "subject_required"
    assert code(w.doc, "PASAPORTE", vehicle=w.v) == "invalid_type"
    w.doc("OTRO", vehicle=w.v, name="Permiso A")
    w.doc("OTRO", vehicle=w.v, name="Permiso B")  # los «otros» conviven


def test_la_base_impide_dos_actuales_y_dos_duenos(w):
    a = w.doc()
    base = dict(tenant_id=w.t.id, type="SOAT", expires_at=D, created_by=w.owner)
    with pytest.raises(IntegrityError), transaction.atomic():
        Document.objects.create(vehicle=w.v, **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        Document.objects.create(vehicle=w.v, driver=w.d, status="ANULADO", **base)
    assert Document.objects.get().pk == a.pk


def test_licencia_actualiza_la_ficha_y_no_duplica_la_alerta(w):
    w.d.license_expiry = docs.today(w.t.id) + timedelta(days=3)
    w.d.save()
    assert [a["label"] for a in docs.alerts(w.t.id)] == ["Licencia de conducción"]
    first = w.doc("LICENCIA", days=10, driver=w.d)
    w.d.refresh_from_db()
    assert w.d.license_expiry == first.expires_at
    assert len(docs.alerts(w.t.id)) == 1
    docs.void(first, actor=w.owner, reason="error")
    w.d.refresh_from_db()
    assert w.d.license_expiry is None


def test_alertas_ordenadas_y_sin_vehiculos_inactivos(w):
    w.doc("RTM", days=20)
    w.doc("SOAT", days=2)
    w.doc("POLIZA", days=300)
    assert [a["label"] for a in docs.alerts(w.t.id)] == ["SOAT", "Revisión técnico-mecánica"]
    Vehicle.objects.filter(pk=w.v.pk).update(status="INACTIVO")
    assert docs.alerts(w.t.id) == []


def test_vencido_avisa_al_asignar_pero_no_bloquea(w):
    Document.objects.create(
        tenant_id=w.t.id, vehicle=w.v, type="SOAT", expires_at=docs.today(w.t.id) - timedelta(days=1), created_by=w.owner
    )
    s = new_service(w.t, w.owner, w.c)
    with w.ctx():
        assert any("SOAT" in m for m in docs.warnings_for(w.t.id, vehicle=w.v, driver=w.d))
        dispatch.assign(s, driver=w.d, vehicle=w.v, actor=w.owner)
    c = panel_client(w.owner, w.t)
    r = c.post(f"/app/servicios/{s.pk}/", {"action": "assign", "driver": w.d.pk, "vehicle": w.v.pk}, follow=True)
    assert "SOAT vence el" in r.content.decode()


def test_archivo_verificado_por_contenido(w):
    d = w.doc(vehicle=w.v, data=PDF)
    assert d.mime == "application/pdf" and d.sha256 == hashlib.sha256(PDF).hexdigest()
    assert code(w.doc, "RTM", vehicle=w.v, data=b"<html>") == "unsupported_file"
    assert code(w.doc, "RTM", vehicle=w.v, data=b"") == "empty_file"
    assert not Document.objects.filter(type="RTM").exists()


def test_dias_de_aviso_configurables_y_tolerantes(w):
    TenantSettings.objects.filter(tenant_id=w.t.id).update(doc_alert_days=[60, "x", -3, True])
    assert docs.alert_days(w.t.id)[0] == 60
    TenantSettings.objects.filter(tenant_id=w.t.id).update(doc_alert_days=[])
    assert docs.alert_days(w.t.id) == [30, 15, 7]


# ------------------------------------------------------------ mantenimiento


@pytest.mark.parametrize(
    ("km", "days", "odo", "day", "expected"),
    [
        (5000, None, 5499, 0, "AL_DIA"),  # faltan 501
        (5000, None, 5500, 0, "POR_VENCER"),
        (5000, None, 5999, 0, "POR_VENCER"),
        (5000, None, 6000, 0, "VENCIDO"),
        (None, 180, 1000, 164, "AL_DIA"),
        (None, 180, 1000, 165, "POR_VENCER"),
        (None, 180, 1000, 180, "POR_VENCER"),  # vence ese día
        (None, 180, 1000, 181, "VENCIDO"),
        (5000, 180, 1000, 181, "VENCIDO"),  # lo que ocurra primero
        (5000, 180, 6000, 0, "VENCIDO"),
    ],
)
def test_estado_del_plan(w, km, days, odo, day, expected):
    p = MaintenancePlan(vehicle=w.v, name="x", every_km=km, every_days=days, last_km=1000, last_date=D)
    w.v.odometer_km = odo
    assert maint.plan_state(p, D + timedelta(days=day))["code"] == expected


def test_reglas_del_plan(w):
    assert code(w.plan, every_km=None) == "interval_required"
    assert code(w.plan, every_km=50) == "interval_too_small"
    assert code(w.plan, last_km=5000) == "odometer_higher"
    assert code(w.plan, last_date=docs.today(w.t.id) + timedelta(days=1)) == "future_date"
    w.plan()
    assert code(w.plan) == "duplicate_plan"


def test_ciclo_completo_taller_y_reinicio_del_plan(w):
    p = w.plan()
    o = w.order(plan=p)
    assert o.kind == "PREVENTIVO" and code(w.order, plan=p) == "open_order"
    assert code(maint.deactivate_plan, p, actor=w.owner) == "open_order"
    o = maint.start(o, actor=w.owner)
    w.v.refresh_from_db()
    assert w.v.status == "TALLER" and w.v.uses_license
    assert code(maint.start, o, actor=w.owner) == "invalid_transition"
    assert code(maint.close, o, actor=w.owner, odometer_km=999) == "odometer_lower"
    assert code(maint.close, o, actor=w.owner, odometer_km=99_000) == "odometer_jump"
    assert code(maint.close, o, actor=w.owner, odometer_km=1200, cost_cop=-1) == "invalid_amount"
    maint.close(o, actor=w.owner, odometer_km=1200, cost_cop=180_000)
    w.v.refresh_from_db()
    p.refresh_from_db()
    assert (w.v.status, w.v.odometer_km, p.last_km, p.last_date) == ("ACTIVO", 1200, 1200, docs.today(w.t.id))
    assert code(maint.close, o, actor=w.owner, odometer_km=1300) == "invalid_transition"
    maint.deactivate_plan(p, actor=w.owner)
    assert maint.plans_with_state(w.t.id) == []


def test_no_entra_al_taller_en_pleno_servicio_y_en_taller_no_se_asigna(w):
    s = new_service(w.t, w.owner, w.c)
    with w.ctx():
        dispatch.assign(s, driver=w.d, vehicle=w.v, actor=w.owner)
        s.refresh_from_db()
        type(s).objects.filter(pk=s.pk).update(status="EN_CAMINO")
        o = w.order()
        assert code(maint.start, o, actor=w.owner) == "vehicle_in_service"
        type(s).objects.filter(pk=s.pk).update(status="FINALIZADO")
        maint.start(o, actor=w.owner)
        s2 = new_service(w.t, w.owner, w.c, start=timezone.now() + timedelta(days=2))
    with w.ctx():
        w.v.refresh_from_db()
        assert code(dispatch.assign, s2, driver=w.d, vehicle=w.v, actor=w.owner) == "vehicle_unavailable"


def test_dos_ordenes_el_vehiculo_vuelve_al_cerrar_la_ultima(w):
    a, b = maint.start(w.order(), actor=w.owner), maint.start(w.order(title="Llantas"), actor=w.owner)
    maint.close(a, actor=w.owner, odometer_km=1000)
    w.v.refresh_from_db()
    assert w.v.status == "TALLER"
    maint.cancel(b, actor=w.owner, reason="No hizo falta")
    w.v.refresh_from_db()
    assert w.v.status == "ACTIVO"


def test_no_activa_un_vehiculo_que_el_dueno_dejo_en_taller(w):
    Vehicle.objects.filter(pk=w.v.pk).update(status="TALLER")
    w.v.refresh_from_db()
    o = maint.start(w.order(), actor=w.owner)
    maint.close(o, actor=w.owner, odometer_km=1000)
    w.v.refresh_from_db()
    assert w.v.status == "TALLER"


def test_cerrar_con_la_flota_al_limite_no_pide_otro_cupo(w):
    o = maint.start(w.order(), actor=w.owner)
    with context.system_context():
        Subscription.objects.filter(tenant=w.t).update(max_vehicles=1)
    with w.ctx():
        maint.close(o, actor=w.owner, odometer_km=1000)
        w.v.refresh_from_db()
        assert w.v.status == "ACTIVO"


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_cierres_simultaneos_solo_uno_gana():
    world = World()
    with world.ctx():
        o = maint.start(world.order(), actor=world.owner)
    out = []

    def run():
        try:
            with world.ctx():
                maint.close(o, actor=world.owner, odometer_km=1100)
            out.append("ok")
        except BusinessError as e:
            out.append(e.code)
        finally:
            connections.close_all()

    ts = [threading.Thread(target=run) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(out) == ["invalid_transition"] * 3 + ["ok"]


# --------------------------------------------------------------- incidentes


def incident(w, **kw):
    return incidents.report(
        tenant_id=w.t.id,
        actor=w.owner,
        **{"type": "MECANICA", "severity": "ALTA", "description": "Ruido en el freno", "occurred_at": timezone.now(), **kw},
    )


def test_gestion_con_historial_cierre_y_reapertura(w):
    i = incident(w, vehicle=w.v)
    assert code(incidents.manage, i, actor=w.owner, note=" ") == "note_required"
    incidents.manage(i, actor=w.owner, note="Se llamó al taller", to="EN_GESTION")
    i = incidents.manage(i, actor=w.owner, note="Reparado", to="CERRADA")
    assert i.closed_at is not None
    assert code(incidents.manage, i, actor=w.owner, note="x", to="ABIERTA") == "invalid_transition"
    i = incidents.manage(i, actor=w.owner, note="Volvió el ruido", to="EN_GESTION")
    assert i.closed_at is None and IncidentUpdate.objects.count() == 3
    assert AuditEvent.objects.filter(action="Incidente gestionado").count() == 3


def push(w, payload, **ev):
    with context.tenant_context(w.t.id, user_id=w.du.pk):
        dev = Device.objects.filter(user=w.du).first() or Device.objects.create(user=w.du, platform="android")
    body = {
        "device_id": str(dev.pk),
        "events": [
            {
                "event_id": str(uuid.uuid4()),
                "entity": "incident",
                "entity_id": str(uuid.uuid4()),
                "operation": "create",
                "base_version": None,
                "schema_version": 1,
                "occurred_at": timezone.now().isoformat(),
                "payload": payload,
                **ev,
            }
        ],
    }
    r = api_as(w.du, w.t).post("/api/v1/sync/push", body, format="json")
    assert r.status_code == 200, r.content
    return r.json()["results"][0]


BASE = {"type": "VIA", "severity": "BAJA", "description": "Derrumbe", "occurred_at": "2026-11-20T10:00:00-05:00"}


def test_desde_la_app_con_su_servicio_toma_el_vehiculo():
    w = World()
    s = new_service(w.t, w.owner, w.c)
    with w.ctx():
        dispatch.assign(s, driver=w.d, vehicle=w.v, actor=w.owner)
    assert push(w, {**BASE, "service_id": str(s.pk)})["status"] == "acked"
    with w.ctx():
        i = Incident.objects.get()
        assert (i.service_id, i.vehicle_id) == (s.pk, w.v.pk)


def test_servicio_ajeno_no_se_vincula_y_la_novedad_no_se_pierde():
    w = World()
    s = new_service(w.t, w.owner, w.c)  # sin asignar a este conductor
    assert push(w, {**BASE, "service_id": str(s.pk)})["status"] == "acked"
    with w.ctx():
        assert Incident.objects.get().service_id is None


def test_el_conductor_recibe_el_cierre_y_ya_no_puede_editar():
    w = World()
    eid = str(uuid.uuid4())
    push(w, BASE, entity_id=eid)
    with w.ctx():
        i = Incident.objects.get()
        incidents.manage(i, actor=w.owner, note="Listo", to="CERRADA")
    rows = api_as(w.du, w.t).get("/api/v1/sync/pull").json()["changes"]
    assert any(c["id"] == eid and c["data"]["status"] == "CERRADA" for c in rows if c["op"] == "upsert")
    r = push(w, {"description": "Otra cosa"}, entity_id=eid, operation="update", base_version=2)
    assert r["status"] == "rejected"


def upload(user, t, inc_id, data=PNG, sha=None, pid=None):
    return api_as(user, t).post(
        "/api/v1/incidents/photos",
        {
            "photo_id": pid or str(uuid.uuid4()),
            "incident_id": str(inc_id),
            "sha256": sha or hashlib.sha256(data).hexdigest(),
            "file": SimpleUploadedFile("f.png", data, content_type="image/png"),
        },
        format="multipart",
    )


def test_fotos_idempotentes_solo_imagen_y_maximo_cinco():
    w = World()
    with w.ctx():
        i = incident(w)
    a, b = upload(w.owner, w.t, i.pk), upload(w.owner, w.t, i.pk)
    assert a.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert upload(w.owner, w.t, i.pk, PDF).status_code == 415
    assert upload(w.owner, w.t, i.pk, PNG + b"1", sha="0" * 64).status_code == 422
    for n in range(4):
        assert upload(w.owner, w.t, i.pk, PNG + bytes([n])).status_code == 201
    assert upload(w.owner, w.t, i.pk, PNG + b"zz").json()["code"] == "too_many_photos"


def test_foto_de_otro_conductor_ni_se_sube_ni_se_ve():
    w = World()
    other = make_member(w.t, roles=("DRIVER",))
    with w.ctx():
        i = incident(w)
        p = incidents.add_photo(i, actor=w.owner, data=PNG)
    assert upload(other, w.t, i.pk, PNG + b"x").status_code == 404
    assert api_as(other, w.t).get(f"/api/v1/incidents/photos/{p.pk}").status_code == 404
    assert api_as(w.owner, w.t).get(f"/api/v1/incidents/photos/{p.pk}").status_code == 200


# ------------------------------------------- roles, planes, aislamiento, sync

PAGES = {
    "/app/documentos/": {"OWNER", "ADMIN", "DISPATCHER", "AUDITOR"},
    "/app/mantenimiento/": {"OWNER", "ADMIN", "DISPATCHER", "FINANCE", "AUDITOR"},
    "/app/incidentes/": {"OWNER", "ADMIN", "DISPATCHER", "AUDITOR"},
}


@pytest.mark.parametrize("plan", ["ESENCIAL", "PROFESIONAL"])
@pytest.mark.parametrize("role", ["OWNER", "ADMIN", "DISPATCHER", "FINANCE", "AUDITOR", "DRIVER"])
def test_paginas_por_rol_en_todos_los_planes(role, plan):
    t = make_tenant(plan=plan)
    c = panel_client(make_member(t, roles=(role,)), t)
    for url, allowed in PAGES.items():
        assert c.get(url).status_code == (200 if role in allowed else 403), (url, role)


@pytest.mark.parametrize("role", ["DISPATCHER", "AUDITOR"])
def test_ver_no_permite_escribir(role):
    w = World()
    with w.ctx():
        o, i = w.order(), incident(w)
        d = w.doc()
    c = panel_client(make_member(w.t, roles=(role,)), w.t)
    when = (date.today() + timedelta(days=90)).isoformat()
    c.post("/app/documentos/", {"subject": f"v:{w.v.pk}", "type": "RTM", "expires_at": when})
    c.post("/app/documentos/", {"action": "void", "document": d.pk, "reason": "x"})
    c.post("/app/mantenimiento/", {"action": "plan", "p-vehicle": w.v.pk, "p-name": "x", "p-every_km": 5000})
    c.post(f"/app/mantenimiento/ordenes/{o.pk}/", {"action": "start"})
    if role == "AUDITOR":
        c.post(f"/app/incidentes/{i.pk}/", {"note": "x", "to": "CERRADA"})
    with w.ctx():
        o.refresh_from_db()
        i.refresh_from_db()
        assert Document.objects.filter(status="VIGENTE").count() == 1 and MaintenancePlan.objects.count() == 0
        assert o.status == "PROGRAMADA" and i.status == "ABIERTA"


def test_el_despachador_no_ve_costos():
    w = World()
    with w.ctx():
        o = maint.close(w.order(), actor=w.owner, odometer_km=1000, cost_cop=987_654)
    for role, sees in (("DISPATCHER", False), ("FINANCE", True)):
        c = panel_client(make_member(w.t, roles=(role,)), w.t)
        for url in ("/app/mantenimiento/", f"/app/mantenimiento/ordenes/{o.pk}/"):
            assert ("987.654" in c.get(url).content.decode()) is sees, (role, url)


def test_panel_de_punta_a_punta(w):
    c = panel_client(w.owner, w.t)
    when = (date.today() + timedelta(days=90)).isoformat()
    f = SimpleUploadedFile("soat.pdf", PDF, content_type="application/pdf")
    assert c.post("/app/documentos/", {"subject": f"v:{w.v.pk}", "type": "SOAT", "expires_at": when, "file": f}).status_code == 302
    with w.ctx():
        d = Document.objects.get()
    r = c.get(f"/app/documentos/{d.pk}/archivo/")
    assert r.status_code == 200 and r["Cache-Control"] == "private, no-store" and b"".join(r.streaming_content) == PDF
    assert c.post("/app/mantenimiento/", {"action": "plan", "p-vehicle": w.v.pk, "p-name": "Aceite", "p-every_km": 5000}).status_code == 302
    with w.ctx():
        p = MaintenancePlan.objects.get()
    c.post("/app/mantenimiento/", {"action": "order_from_plan", "plan": p.pk})
    with w.ctx():
        o = MaintenanceOrder.objects.get()
    url = f"/app/mantenimiento/ordenes/{o.pk}/"
    c.post(url, {"action": "start"})
    c.post(url, {"action": "close", "odometer_km": 1500, "cost_cop": 100000})
    with w.ctx():
        o.refresh_from_db()
        assert o.status == "CERRADA"
    r = c.post("/app/incidentes/", {"type": "MECANICA", "severity": "ALTA", "vehicle": w.v.pk, "description": "Falla de frenos"})
    assert r.status_code == 302
    c.post(r["Location"], {"action": "order"})
    with w.ctx():
        assert MaintenanceOrder.objects.filter(incident__isnull=False, kind="CORRECTIVO").count() == 1


def test_el_texto_de_las_personas_no_se_ejecuta(w):
    with w.ctx():
        i = incident(w, description="<script>alert(1)</script>")
    html = panel_client(w.owner, w.t).get(f"/app/incidentes/{i.pk}/").content.decode()
    assert "<script>alert(1)" not in html


@pytest.mark.parametrize("status", ["SUSPENDIDA", "VENCIDA"])
def test_cuenta_inactiva_solo_lectura(status):
    w = World()
    with w.ctx():
        w.doc()
    with context.system_context():
        Subscription.objects.filter(tenant=w.t).update(status=status)
    c = panel_client(w.owner, w.t)
    assert "SOAT" in c.get("/app/documentos/").content.decode()
    when = (date.today() + timedelta(days=90)).isoformat()
    c.post("/app/documentos/", {"subject": f"v:{w.v.pk}", "type": "RTM", "expires_at": when})
    c.post("/app/mantenimiento/", {"action": "order", "o-vehicle": w.v.pk, "o-title": "x"})
    c.post("/app/incidentes/", {"type": "MECANICA", "severity": "ALTA", "description": "abc"})
    with w.ctx():
        assert (Document.objects.count(), MaintenanceOrder.objects.count(), Incident.objects.count()) == (1, 0, 0)


def test_otra_empresa_no_ve_ni_toca_nada():
    w, b = World(), World()
    with w.ctx():
        d = w.doc(vehicle=w.v, data=PNG)
        o, i = w.order(), incident(w)
        p = incidents.add_photo(i, actor=w.owner, data=PNG)
    c = panel_client(b.owner, b.t)
    for url in (
        f"/app/documentos/{d.pk}/archivo/",
        f"/app/mantenimiento/ordenes/{o.pk}/",
        f"/app/incidentes/{i.pk}/",
        f"/app/incidentes/fotos/{p.pk}/",
    ):
        assert c.get(url).status_code == 404, url
    api = api_as(b.owner, b.t)
    assert api.get("/api/v1/documents").json()["results"] == []
    assert api.get(f"/api/v1/incidents/photos/{p.pk}").status_code == 404
    assert upload(b.owner, b.t, i.pk, PNG + b"b").status_code == 404
    with b.ctx():
        for m in (Document, MaintenanceOrder, Incident, IncidentPhoto):
            assert not m.all_objects.exists()  # RLS, sin el filtro del manager
    when = (date.today() + timedelta(days=90)).isoformat()
    assert (
        c.post("/app/documentos/", {"subject": f"v:{w.v.pk}", "type": "RTM", "expires_at": when}).status_code == 200
    )  # opción inexistente


def test_la_base_rechaza_mezclar_empresas():
    w, b = World(), World()
    with pytest.raises(DatabaseError), transaction.atomic(), context.system_context():
        Document.all_objects.create(tenant=b.t, vehicle=w.v, type="SOAT", expires_at=D, created_by=b.owner)
    with pytest.raises(DatabaseError), transaction.atomic(), context.system_context():
        MaintenancePlan.all_objects.create(tenant=b.t, vehicle=w.v, name="x", every_km=500, last_km=0, last_date=D, created_by=b.owner)


def test_el_telefono_recibe_sus_documentos_y_los_del_vehiculo_asignado():
    w = World()
    s = new_service(w.t, w.owner, w.c)
    with w.ctx():
        dispatch.assign(s, driver=w.d, vehicle=w.v, actor=w.owner)
        w.doc("LICENCIA", driver=w.d)
        other = Driver.objects.create(full_name="Otro")
        w.doc("LICENCIA", driver=other)
    api = api_as(w.du, w.t)
    boot = api.get("/api/v1/sync/bootstrap").json()
    assert len([r for r in boot["records"] if r["entity"] == "document"]) == 1
    cursor = boot["cursor"]
    with w.ctx():
        w.doc("SOAT", vehicle=w.v)
    changes = api.get("/api/v1/sync/pull", {"cursor": cursor}).json()["changes"]
    svc = next(c for c in changes if c["entity"] == "service")
    assert svc["data"]["vehicle"]["documents"][0]["label"] == "SOAT"


def test_al_anular_el_documento_desaparece_del_telefono():
    w = World()
    with w.ctx():
        d = w.doc("LICENCIA", driver=w.d)
    api = api_as(w.du, w.t)
    cursor = api.get("/api/v1/sync/bootstrap").json()["cursor"]
    with w.ctx():
        docs.void(d, actor=w.owner, reason="error")
    changes = api.get("/api/v1/sync/pull", {"cursor": cursor}).json()["changes"]
    assert [(c["entity"], c["op"]) for c in changes if c["id"] == str(d.pk)] == [("document", "delete")]


def test_contacto_de_emergencia_y_dias_llegan_a_la_app(w):
    c = panel_client(w.owner, w.t)
    data = {
        "gps_moving_seconds": 30,
        "gps_stopped_seconds": 120,
        "offline_login_hours": 72,
        "gps_retention_days": 90,
        "cost_allocation_method": "KM",
        "alert_days": "45, 10",
        "emergency_name": "Coordinación",
    }
    r = c.post("/app/ajustes/", {**data, "emergency_phone": "llámame"})
    assert r.status_code == 200 and "solo números" in r.content.decode()
    assert c.post("/app/ajustes/", {**data, "alert_days": "0", "emergency_phone": "123"}).status_code == 200
    assert c.post("/app/ajustes/", {**data, "emergency_phone": "+57 300 000 0000"}).status_code == 302
    with w.ctx():
        ent = sync.entitlements_payload(w.t.id)
    assert ent["emergency"] == {"name": "Coordinación", "phone": "+57 300 000 0000"} and ent["doc_alert_days"] == [45, 10]


def test_api_de_documentos_y_planes(w):
    w.doc(days=5)
    w.plan()
    api = api_as(w.owner, w.t)
    assert api.get("/api/v1/documents").json()["results"][0]["state"] == "POR_VENCER"
    assert api.get("/api/v1/maintenance-plans").json()["results"][0]["next_km"] == 6000
    driver = api_as(w.du, w.t)
    assert driver.get("/api/v1/documents").status_code == 403 and driver.get("/api/v1/maintenance-plans").status_code == 403
