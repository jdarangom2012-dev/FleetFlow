"""GPS, geocercas, velocidad y tiempo real (Sprint 07). Coordenadas ficticias del Valle de Aburrá."""

import asyncio
import math
import threading
import uuid
from datetime import date, timedelta

import pytest
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.db import DatabaseError, connection, connections, transaction
from django.utils import timezone
from psycopg.types.range import TimestamptzRange

from apps.audit.models import AuditEvent
from apps.core import context
from apps.core.errors import BusinessError
from apps.dispatch.models import Assignment, Service, Trip
from apps.fleet.models import Customer, Driver, Vehicle
from apps.sync.models import Device
from apps.tenancy.models import TenantSettings
from apps.tracking import realtime, services
from apps.tracking.models import Geofence, GeofenceEvent, GPSPoint, LatestPosition, SpeedAlert

from .conftest import api_as, make_member, make_tenant
from .test_comercial import panel_client, subscription

pytestmark = pytest.mark.django_db
LAT, LON = 6.2000, -75.5700
M = 1 / 111_320  # grados por metro (latitud)


class World:
    def __init__(self, tenant, plate="AAA111"):
        self.t = tenant
        self.now = timezone.now().replace(microsecond=0)
        with context.tenant_context(tenant.id):
            self.user = make_member(tenant, roles=("DRIVER",))
        with context.tenant_context(tenant.id):
            self.owner = make_member(tenant, roles=("OWNER",))
        with context.tenant_context(tenant.id, user_id=self.user.pk):
            self.driver = Driver.objects.create(full_name="Conductor Ficticio", user=self.user)
            self.vehicle = Vehicle.objects.create(plate=plate, type="VAN", capacity=8)
            self.device = Device.objects.create(user=self.user, platform="android")
            self.service, self.trip = self.make_trip(self.now - timedelta(hours=2))

    def make_trip(self, start, status="EN_CAMINO", open_=True):
        s = Service.objects.create(
            customer=Customer.objects.create(name="Cliente Ficticio"),
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=1),
            status=status,
            created_by=self.user,
        )
        a = Assignment.objects.create(
            service=s,
            driver=self.driver,
            vehicle=self.vehicle,
            period=TimestamptzRange(start, start + timedelta(minutes=1)),
            assigned_by=self.user,
        )
        trip = None
        if open_ is not None:
            trip = Trip.objects.create(service=s, assignment=a, started_at=start, odometer_start=0)
        return s, trip

    def point(self, secs=0, lat=LAT, lon=LON, **kw):
        return {
            "id": str(uuid.uuid4()),
            "service_id": str(self.service.pk),
            "lat": lat,
            "lon": lon,
            "accuracy": 10,
            "speed_kmh": 30,
            "captured_at": (self.now - timedelta(hours=1) + timedelta(seconds=secs)).isoformat(),
            **kw,
        }

    def send(self, *points):
        with context.tenant_context(self.t.id, user_id=self.user.pk):
            return services.ingest(tenant_id=self.t.id, user=self.user, device_id=self.device.pk, raw_points=list(points))


@pytest.fixture
def w(tenant_a):
    world = World(tenant_a)
    with context.tenant_context(tenant_a.id, user_id=world.user.pk):
        yield world


# -------------------------------------------------------------- recepción


def test_lote_idempotente_y_ultima_posicion_por_captura(w):
    a, b = w.point(0, speed_kmh=20), w.point(30, lat=LAT + 0.01)
    assert w.send(b) == {"accepted": 1, "duplicated": 0, "rejected": [], "retry": []}
    out = w.send(a, b)  # «a» llega tarde: va al historial, no a la última posición
    assert (out["accepted"], out["duplicated"]) == (1, 1)
    assert GPSPoint.objects.count() == 2
    last = LatestPosition.objects.get()
    assert float(last.latitude) == pytest.approx(LAT + 0.01)
    assert w.send(a, a)["duplicated"] == 2 and GPSPoint.objects.count() == 2


def test_mismo_id_con_otra_hora_no_se_duplica(w):
    p = w.point(0)
    w.send(p)
    assert w.send({**p, "captured_at": w.point(60)["captured_at"]})["duplicated"] == 1
    assert GPSPoint.objects.count() == 1


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"lat": 91}, "invalid_coordinates"),
        ({"lon": -181}, "invalid_coordinates"),
        ({"lat": 0, "lon": 0}, "invalid_coordinates"),
        ({"lat": "6.2"}, "invalid_coordinates"),
        ({"lat": True}, "invalid_coordinates"),
        ({"lat": math.nan}, "invalid_coordinates"),
        ({"lat": math.inf}, "invalid_coordinates"),
        ({"accuracy": -1}, "invalid_coordinates"),
        ({"accuracy": None}, "invalid_coordinates"),
        ({"id": "x"}, "malformed"),
        ({"service_id": None}, "malformed"),
        ({"captured_at": "ayer"}, "invalid_date"),
        ({"captured_at": "2026-11-29T10:00:00"}, "invalid_date"),
        ({"captured_at": "2099-01-01T00:00:00Z"}, "future_date"),
        ({"captured_at": "2020-01-01T00:00:00Z"}, "too_old"),
    ],
)
def test_puntos_invalidos_se_descartan_sin_afectar_a_los_demas(w, change, code):
    out = w.send(w.point(0, **change), w.point(10))
    assert out["accepted"] == 1 and out["rejected"][0]["code"] == code


def test_basura_y_lote_enorme(w):
    assert len(w.send("x", None, 3, [])["rejected"]) == 4
    with pytest.raises(BusinessError) as e:
        w.send(*[w.point(i) for i in range(501)])
    assert e.value.code == "batch_too_large"


def test_velocidad_imposible_se_ignora_pero_el_punto_sirve(w):
    w.send(w.point(0, speed_kmh=900, accuracy=500))
    p = GPSPoint.objects.get()
    assert p.speed_kmh is None and p.low_accuracy


# -------------------------------------------------------------- privacidad


def test_fuera_del_viaje_no_se_guarda(w):
    w.trip.ended_at = w.now - timedelta(minutes=50)
    w.trip.save()
    ok = w.point(0)  # hace 60 min
    after = w.point(60 * 20)  # 10 min después de terminar
    before = w.point(-3600 * 2)
    out = w.send(ok, after, before)
    assert out["accepted"] == 1 and {r["code"] for r in out["rejected"]} == {"outside_trip"}


def test_conductor_solo_envia_de_sus_servicios(w):
    other = make_member(w.t, roles=("DRIVER",))
    out = services.ingest(tenant_id=w.t.id, user=other, device_id=w.device.pk, raw_points=[w.point(0)])
    assert out["rejected"][0]["code"] == "not_assigned" and GPSPoint.objects.count() == 0


def test_salida_aun_no_sincronizada_pide_reintentar(w):
    s, _ = w.make_trip(w.now, status="ASIGNADO", open_=None)
    p = w.point(3600, service_id=str(s.pk))
    assert w.send(p)["retry"] == [p["id"]]


def test_aislamiento_entre_empresas(w, tenant_b):
    w.send(w.point(0))
    b = World(tenant_b, plate="BBB222")
    with context.tenant_context(tenant_b.id, user_id=b.user.pk):
        assert GPSPoint.objects.count() == 0 and LatestPosition.objects.count() == 0 and services.latest() == []
        assert b.send(w.point(0))["rejected"][0]["code"] == "not_assigned"  # servicio de otra empresa
        assert services.history(vehicle_id=w.vehicle.pk, since=w.now - timedelta(days=1), until=w.now)["points"] == 0
        with connection.cursor() as cur:  # ni por SQL directo a la partición
            cur.execute(
                "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid JOIN pg_class p ON p.oid = i.inhparent "
                "WHERE p.relname = 'tracking_gpspoint'"
            )
            for (t,) in cur.fetchall():
                cur.execute(f"SELECT count(*) FROM {t}")
                assert cur.fetchone()[0] == 0, t
                cur.execute("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname = %s", [t])
                assert cur.fetchone()[0], t
    with context.platform_context():
        assert GPSPoint.objects.count() == 0  # la consola de NautilusTech tampoco
    with context.tenant_context(w.t.id), pytest.raises(DatabaseError), transaction.atomic():
        LatestPosition.objects.create(vehicle=b.vehicle, trip=w.trip, latitude=1, longitude=1, accuracy_m=1, captured_at=w.now)


# -------------------------------------------------------------- geocercas


def fence(w, **kw):
    return Geofence.objects.create(**{"name": "Zona", "latitude": LAT, "longitude": LON, "radius_m": 200, "created_by": w.owner, **kw})


def north(m):
    return LAT + m * M


def test_geocerca_con_histeresis_y_sin_duplicados(w):
    fence(w)
    path = [500, 400, 150, 500, 150, 100, 50, 210, 220, 100, 260, 270, 400]
    #       fuera fuera dentro fuera | dentro dentro=ENTRADA | borde (<30 m) no cuenta | fuera fuera=SALIDA
    pts = [w.point(i * 30, lat=north(m)) for i, m in enumerate(path)]
    w.send(*pts)
    ev = list(GeofenceEvent.objects.order_by("at").values_list("kind", flat=True))
    assert ev == ["ENTRADA", "SALIDA"]
    w.send(*pts)  # reintento
    w.send(w.point(45, lat=north(0)), w.point(46, lat=north(0)))  # llegan tarde
    assert GeofenceEvent.objects.count() == 2


def test_empezar_dentro_no_es_una_entrada_y_la_baja_precision_no_cuenta(w):
    fence(w)
    w.send(w.point(0), w.point(30), w.point(60, lat=north(900), accuracy=300), w.point(90, lat=north(900), accuracy=300))
    assert GeofenceEvent.objects.count() == 0


def test_estado_se_conserva_entre_lotes(w):
    fence(w)
    for i, m in enumerate([500, 100, 100, 600, 600]):
        w.send(w.point(i * 30, lat=north(m)))
    assert list(GeofenceEvent.objects.order_by("at").values_list("kind", flat=True)) == ["ENTRADA", "SALIDA"]


def test_poligono_y_geocerca_inactiva_o_eliminada(w):
    d = 200 * M
    ring = [[LON - d, LAT - d], [LON + d, LAT - d], [LON + d, LAT + d], [LON - d, LAT + d]]
    g = Geofence.objects.create(name="P", kind="POLIGONO", ring=ring, created_by=w.owner)
    fence(w, name="Inactiva", active=False)
    fence(w, name="Borrada", deleted_at=w.now)
    w.send(*[w.point(i * 30, lat=north(m)) for i, m in enumerate([500, 100, 100])])
    assert GeofenceEvent.objects.get().geofence == g


@pytest.mark.parametrize("ring", [[[0, 0], [1, 1], [1, 0], [0, 1]], [[0, 0], [0, 0], [0, 0]]], ids=["cruzado", "degenerado"])
def test_la_base_rechaza_poligonos_invalidos(w, ring):
    with pytest.raises(DatabaseError), transaction.atomic():
        Geofence.objects.create(name="X", kind="POLIGONO", ring=ring, created_by=w.owner)


def test_sin_modulo_de_geocercas_no_hay_eventos_ni_alertas(w, monkeypatch):
    fence(w)
    real = services.licensing.has_module
    monkeypatch.setattr(services.licensing, "has_module", lambda t, m: m != "GEOFENCES" and real(t, m))
    w.send(*[w.point(i * 30, lat=north(m), speed_kmh=150) for i, m in enumerate([500, 100, 100])])
    assert GeofenceEvent.objects.count() == 0 and SpeedAlert.objects.count() == 0 and LatestPosition.objects.count() == 1


# -------------------------------------------------------------- velocidad


def test_alerta_de_velocidad_sostenida_una_sola_vez(w):
    speeds = [70, 95, 70, 90, 95, 110, 85, 60, 60]
    w.send(*[w.point(i * 30, speed_kmh=s) for i, s in enumerate(speeds)])
    a = SpeedAlert.objects.get()  # el pico aislado de 95 no alerta
    assert a.max_kmh == 110 and a.limit_kmh == 80 and a.ended_at is not None and a.driver == w.driver
    assert (a.ended_at - a.started_at).total_seconds() == 90


def test_alerta_sigue_entre_lotes_y_se_cierra_al_terminar_el_viaje(w):
    w.send(w.point(0, speed_kmh=100))
    w.send(w.point(30, speed_kmh=100))
    w.send(w.point(60, speed_kmh=120))
    a = SpeedAlert.objects.get()
    assert a.ended_at is None and a.max_kmh == 120
    services.close_alerts_for_trip(w.trip)
    a.refresh_from_db()
    assert a.ended_at == a.last_at


def test_hueco_de_senal_cierra_la_alerta(w):
    w.send(w.point(0, speed_kmh=100), w.point(30, speed_kmh=100), w.point(1200, speed_kmh=100))
    a = SpeedAlert.objects.get()
    assert (a.ended_at - a.started_at).total_seconds() == 0


def test_limite_de_zona_y_sin_limite(w):
    fence(w, speed_limit_kmh=30)
    w.send(*[w.point(i * 30, lat=north(50), speed_kmh=45) for i in range(3)])
    a = SpeedAlert.objects.get()
    assert a.limit_kmh == 30 and a.geofence is not None
    TenantSettings.objects.filter(tenant=w.t).update(speed_limit_kmh=None)
    w.send(*[w.point(600 + i * 30, lat=north(2000), speed_kmh=200) for i in range(4)])
    assert SpeedAlert.objects.count() == 1


# -------------------------------------------------- historial y mantenimiento


def test_historial_distancia_y_huecos(w):
    w.send(*[w.point(i * 30, lat=north(i * 500)) for i in range(5)], w.point(1500, lat=north(2000)))
    h = services.history(vehicle_id=w.vehicle.pk, since=w.now - timedelta(hours=3), until=w.now)
    assert h["points"] == 6 and h["distance_km"] == pytest.approx(2.0, abs=0.1) and h["gaps"] == 1
    with pytest.raises(BusinessError):
        services.history(vehicle_id=w.vehicle.pk, since=w.now - timedelta(days=3), until=w.now)


def test_retencion_borra_solo_lo_viejo_de_su_empresa(w):
    w.send(w.point(0))
    with context.system_context(tenant_id=w.t.id):
        assert services.purge(w.t.id) == 0
        assert services.purge(w.t.id, w.now + timedelta(days=91)) == 1


def test_particiones_se_crean_y_reciben_los_puntos(w):
    services.ensure_partitions()
    w.send(w.point(0))
    with connection.cursor() as cur:
        cur.execute("SELECT tableoid::regclass::text FROM tracking_gpspoint")
        assert cur.fetchone()[0] == f"tracking_gpspoint_{(w.now - timedelta(hours=1)):%Y%m}"


def test_frescura():
    now = timezone.now()
    assert [services.freshness(now - timedelta(seconds=s), now) for s in (10, 90, 91, 300, 301)] == [
        "reciente",
        "reciente",
        "atrasado",
        "atrasado",
        "desconectado",
    ]


# -------------------------------------------------------------- API y permisos


def batch(w, *pts, device=None):
    return {"device_id": str(device or w.device.pk), "points": list(pts)}


def test_api_envio_y_consultas(w):
    c = api_as(w.user, w.t)
    r = c.post("/api/v1/tracking/batch", batch(w, w.point(0)), format="json")
    assert r.status_code == 200 and r.data["accepted"] == 1
    assert c.get("/api/v1/tracking/latest").status_code == 403  # el conductor envía, no ve la flota
    o = api_as(w.owner, w.t)
    v = o.get("/api/v1/tracking/latest").data["vehicles"][0]
    assert v["plate"] == "AAA111" and v["freshness"] == "desconectado" and v["in_trip"]
    q = {"vehicle": str(w.vehicle.pk), "from": (w.now - timedelta(hours=5)).isoformat(), "to": w.now.isoformat()}
    assert o.get("/api/v1/tracking/history", q).data["points"] == 1
    assert o.get("/api/v1/tracking/history", {**q, "vehicle": "x"}).status_code == 422
    assert o.get("/api/v1/tracking/history", {**q, "vehicle": str(uuid.uuid4())}).status_code == 404
    with context.tenant_context(w.t.id):
        assert AuditEvent.objects.filter(action="Historial de recorrido consultado", actor=w.owner).count() == 1


def test_dispositivo_revocado_o_ajeno_no_envia(w):
    c = api_as(w.user, w.t)
    assert c.post("/api/v1/tracking/batch", batch(w, w.point(0), device=uuid.uuid4()), format="json").status_code == 403
    with context.tenant_context(w.t.id):
        Device.objects.filter(pk=w.device.pk).update(revoked_at=w.now)
    assert c.post("/api/v1/tracking/batch", batch(w, w.point(0)), format="json").data["code"] == "device_revoked"


VER = {"OWNER": 200, "ADMIN": 200, "DISPATCHER": 200, "AUDITOR": 200, "FINANCE": 403, "DRIVER": 403}


@pytest.mark.parametrize("role", list(VER))
def test_matriz_de_rastreo(role):
    t = make_tenant()
    user = make_member(t, roles=(role,))
    api, panel = api_as(user, t), panel_client(user, t)
    for url in ("/api/v1/tracking/latest", "/api/v1/geofences"):
        assert api.get(url).status_code == VER[role], url
    assert api.post("/api/v1/tracking/ws-ticket").status_code == VER[role]
    sent = api.post("/api/v1/tracking/batch", {"device_id": str(uuid.uuid4()), "points": []}, format="json")
    assert sent.data["code"] == ("device_revoked" if role == "DRIVER" else "permission_denied")
    for url in ("/app/mapa/", "/app/mapa/historial/", "/app/mapa/alertas/", "/app/geocercas/"):
        assert panel.get(url).status_code == VER[role], url
    r = panel.post("/app/geocercas/", {"name": "Z", "latitude": "6.2", "longitude": "-75.5", "radius_m": "100"})
    with context.tenant_context(t.id):
        assert Geofence.objects.count() == (1 if role in ("OWNER", "ADMIN", "DISPATCHER") else 0), r.status_code


def test_esencial_no_tiene_gps():
    t = make_tenant(plan="ESENCIAL")
    user = make_member(t, roles=("OWNER",))
    driver = make_member(t, roles=("DRIVER",))
    assert api_as(user, t).get("/api/v1/tracking/latest").data["code"] == "module_not_in_plan"
    r = api_as(driver, t).post("/api/v1/tracking/batch", {"device_id": str(uuid.uuid4()), "points": []}, format="json")
    assert r.data["code"] == "module_not_in_plan"
    for url in ("/app/mapa/", "/app/geocercas/"):
        r = panel_client(user, t).get(url)
        assert r.status_code == 403 and "Profesional" in r.content.decode()


def test_vencida_no_recibe_pero_deja_consultar(w):
    w.send(w.point(0))
    subscription(w.t, status="VENCIDA")
    r = api_as(w.user, w.t).post("/api/v1/tracking/batch", batch(w, w.point(30)), format="json")
    assert r.data["code"] == "subscription_expired"
    assert api_as(w.owner, w.t).get("/api/v1/tracking/latest").status_code == 200
    assert panel_client(w.owner, w.t).get("/app/mapa/").status_code == 200


def test_panel_geocercas_crear_editar_estado_y_borrar():
    t = make_tenant()
    owner = make_member(t, roles=("OWNER",))
    c = panel_client(owner, t)
    c.post("/app/geocercas/", {"name": "Patio", "latitude": "6.2", "longitude": "-75.57", "radius_m": "150", "speed_limit_kmh": "20"})
    with context.tenant_context(t.id):
        g = Geofence.objects.get()
    for bad in ({"radius_m": "5"}, {"latitude": "95"}, {"name": ""}, {"speed_limit_kmh": "900"}, {"latitude": ""}):
        base = {"name": "Mala", "latitude": "6.2", "longitude": "-75.57", "radius_m": "150"}
        assert c.post("/app/geocercas/", {**base, **bad}).status_code == 200
    c.post("/app/geocercas/", {"action": "toggle", "geofence": str(g.pk)})
    with context.tenant_context(t.id):
        assert Geofence.objects.get().active is False
    c.post("/app/geocercas/", {"action": "delete", "geofence": str(g.pk)})
    with context.tenant_context(t.id):
        assert Geofence.objects.filter(deleted_at__isnull=True).count() == 0 and Geofence.objects.count() == 1
        assert AuditEvent.objects.filter(action__startswith="Geocerca").count() == 3


def test_paginas_de_mapa_tienen_csp_acotada(w):
    r = panel_client(w.owner, w.t).get("/app/mapa/")
    csp = r["Content-Security-Policy"]
    assert "worker-src 'self'" in csp and "https://tile.openstreetmap.org" in csp and "unsafe-eval" not in csp
    assert r["Referrer-Policy"] == "strict-origin-when-cross-origin"
    other = panel_client(w.owner, w.t).get("/app/vehiculos/")
    assert "openstreetmap" not in other["Content-Security-Policy"]


# -------------------------------------------------------------- tiempo real


def test_ticket_un_solo_uso_y_caduca(w):
    t = realtime.issue_ticket(w.owner, w.t.id)
    assert realtime.redeem_ticket(t) == (str(w.owner.pk), str(w.t.id))
    assert realtime.redeem_ticket(t) is None and realtime.redeem_ticket("") is None and realtime.redeem_ticket("x" * 500) is None
    t2 = realtime.issue_ticket(w.owner, w.t.id)
    cache.delete(f"ws-ticket:{t2}")
    assert realtime.redeem_ticket(t2) is None


def test_can_view_respeta_rol_plan_y_cuenta(w):
    assert realtime.can_view(w.owner.pk, w.t.id)
    assert not realtime.can_view(w.user.pk, w.t.id)
    outsider = make_member(make_tenant(), roles=("OWNER",))
    assert not realtime.can_view(outsider.pk, w.t.id)
    w.owner.is_active = False
    w.owner.save()
    assert not realtime.can_view(w.owner.pk, w.t.id)


async def _closing(coro):
    """Cierra la conexión del hilo de base de datos que usa Channels, para no dejarla abierta entre pruebas."""
    try:
        return await coro
    finally:
        await database_sync_to_async(connections.close_all)()


def ws(ticket, origin=b"http://localhost"):
    from config.asgi import application

    return WebsocketCommunicator(application, f"/ws/fleet?ticket={ticket}", headers=[(b"origin", origin)])


@pytest.mark.django_db(transaction=True)
def test_websocket_instantanea_difusion_y_aislamiento():
    a, b = World(make_tenant()), World(make_tenant(), plate="BBB222")
    a.send(a.point(0))

    async def run():
        ca, cb = ws(realtime.issue_ticket(a.owner, a.t.id)), ws(realtime.issue_ticket(b.owner, b.t.id))
        assert (await ca.connect())[0] and (await cb.connect())[0]
        snap = await ca.receive_json_from()
        assert snap["type"] == "snapshot" and [v["plate"] for v in snap["vehicles"]] == ["AAA111"]
        assert (await cb.receive_json_from())["vehicles"] == []
        await asyncio.to_thread(_send_and_close, a)
        msg = await ca.receive_json_from(timeout=3)
        assert msg["type"] == "position" and msg["vehicle"]["plate"] == "AAA111"
        assert await cb.receive_nothing(timeout=0.5)  # la otra empresa no recibe nada
        await ca.send_json_to({"type": "x"})
        assert await ca.receive_nothing(timeout=0.2)
        await ca.disconnect()
        await cb.disconnect()

    asyncio.run(_closing(run()))


def _send_and_close(world):
    world.send(world.point(60))
    connections.close_all()


@pytest.mark.django_db(transaction=True)
def test_websocket_rechaza_sin_ticket_ticket_usado_origen_ajeno_y_conductor():
    w = World(make_tenant())

    async def refused(comm):
        ok, _ = await comm.connect()
        assert not ok

    async def run():
        await refused(ws(""))
        await refused(ws("inventado"))
        await refused(ws(realtime.issue_ticket(w.user, w.t.id)))  # conductor
        await refused(ws(realtime.issue_ticket(w.owner, w.t.id), origin=b"https://malicioso.test"))
        t = realtime.issue_ticket(w.owner, w.t.id)
        c = ws(t)
        assert (await c.connect())[0]
        await refused(ws(t))
        await c.disconnect()

    asyncio.run(_closing(run()))


@pytest.mark.django_db(transaction=True)
def test_recepcion_no_falla_si_el_canal_no_responde(monkeypatch):
    w = World(make_tenant())

    def boom():
        raise OSError("redis caído")

    monkeypatch.setattr(realtime, "get_channel_layer", boom)
    assert w.send(w.point(0))["accepted"] == 1


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_lotes_simultaneos_no_duplican_ni_rompen_el_estado():
    w = World(make_tenant())
    with context.tenant_context(w.t.id):
        fence(w)
    pts = [w.point(i * 30, lat=north(m), speed_kmh=100) for i, m in enumerate([500, 100, 100, 600, 600])]
    errors = []

    def worker():
        try:
            w.send(*pts)
        except Exception as e:
            errors.append(e)
        finally:
            connections.close_all()

    ths = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert not errors
    with context.tenant_context(w.t.id):
        assert GPSPoint.objects.count() == 5
        assert GeofenceEvent.objects.count() == 2 and SpeedAlert.objects.count() == 1


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_asgi_no_mezcla_empresas_con_solicitudes_simultaneas():
    """runserver/daphne atienden por ASGI: el contexto de RLS no debe pasar de una solicitud a otra."""
    from django.test import AsyncClient

    from .conftest import jwt_for

    worlds = [World(make_tenant(), plate=f"AS{i}000") for i in range(4)]
    for x in worlds:
        x.send(x.point(0))
    tokens = [jwt_for(x.owner) for x in worlds]

    async def one(i):
        h = {"authorization": f"Bearer {tokens[i]}", "x-tenant-id": str(worlds[i].t.id)}
        r = await AsyncClient().get("/api/v1/tracking/latest", headers=h)
        return i, r.status_code, [v.get("plate", v) for v in r.json().get("vehicles", [r.json()])]

    async def run():
        return await asyncio.gather(*[one(i % 4) for i in range(40)])

    for i, code, plates in asyncio.run(_closing(run())):
        assert code == 200 and plates == [f"AS{i}000"]


def test_fecha_de_hoy_es_valida_para_particiones():
    assert date.today().year >= 2026


def test_canal_quieto_no_se_desconecta():
    """Regresión: con el límite de lectura por defecto de redis-py, un canal sin mensajes caía a los 5 s."""
    from channels_redis.core import RedisChannelLayer

    from config.settings import base

    async def run():
        layer = RedisChannelLayer(**base.CHANNEL_LAYERS["default"]["CONFIG"])
        name = await layer.new_channel("prueba-quieta")
        task = asyncio.create_task(layer.receive(name))
        await asyncio.sleep(6.5)
        assert not task.done()
        await layer.send(name, {"type": "x"})
        out = await asyncio.wait_for(task, 5)
        await layer.close_pools()
        return out

    assert asyncio.run(run())["type"] == "x"
