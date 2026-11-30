"""Sprint 03: licencias de vehículos, asignación sin solapes, transiciones, inspección y sincronización."""

import threading
import uuid
from datetime import timedelta

import pytest
from django.db import connection, connections, transaction
from django.utils import timezone

from apps.core import context
from apps.core.errors import BusinessError, LicenseLimitReached
from apps.dispatch import services as dispatch
from apps.dispatch.models import Assignment, Service, Trip
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver, Vehicle
from apps.inspections import services as inspections

from .conftest import api_as, make_member, make_tenant

pytestmark = pytest.mark.django_db

OK_ITEMS = [{"code": c, "ok": True} for c in ("LLANTAS", "LUCES", "FRENOS", "FLUIDOS", "CINTURONES")]


def setup_tenant(max_vehicles=5):
    t = make_tenant(max_vehicles=max_vehicles)
    owner = make_member(t, roles=("OWNER", "DISPATCHER"))
    driver_user = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        v = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="ABC123", type="VAN", capacity=15, odometer_km=1000)
        d = Driver.objects.create(full_name="Conductor Ficticio", user=driver_user)
        c = Customer.objects.create(name="Cliente Ficticio S.A.S.")
    return t, owner, driver_user, v, d, c


def new_service(t, owner, c, start=None, hours=2):
    start = start or timezone.now() + timedelta(hours=1)
    with context.tenant_context(t.id, user_id=owner.pk):
        s = dispatch.create_service(
            tenant_id=t.id,
            actor=owner,
            stops=[{"address": "Aeropuerto JMC, Rionegro"}, {"address": "El Poblado, Medellín"}],
            customer=c,
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=hours),
            passengers_count=4,
        )
        dispatch.transition(s, "PROGRAMADO", actor=owner, actor_roles={"OWNER"})
    return s


# ---------------------------------------------------------------- licencias


def test_alta_de_vehiculo_respeta_el_limite():
    t, owner, *_ = setup_tenant(max_vehicles=2)
    with context.tenant_context(t.id, user_id=owner.pk):
        fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="DEF456", type="VAN", capacity=10)
        with pytest.raises(LicenseLimitReached) as e:
            fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="GHI789", type="VAN", capacity=10)
        assert e.value.extra == {"used": 2, "max": 2}


def test_trigger_de_bd_impide_superar_limite_aunque_se_salte_el_servicio():
    t, owner, *_ = setup_tenant(max_vehicles=1)
    with context.tenant_context(t.id, user_id=owner.pk), pytest.raises(Exception) as e, transaction.atomic():
        Vehicle.objects.create(plate="XYZ999", type="VAN", capacity=10)  # sin pasar por fleet.create_vehicle
    assert "license_limit_reached" in str(e.value)


def test_inactivar_libera_y_reactivar_exige_cupo():
    t, owner, _, v, *_ = setup_tenant(max_vehicles=1)
    with context.tenant_context(t.id, user_id=owner.pk):
        fleet.change_vehicle_status(v, "INACTIVO", actor=owner)
        v2 = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="NEW111", type="VAN", capacity=10)
        with pytest.raises(LicenseLimitReached):
            fleet.change_vehicle_status(v, "ACTIVO", actor=owner)
        fleet.change_vehicle_status(v2, "TALLER", actor=owner)  # taller sigue ocupando cupo
        with pytest.raises(LicenseLimitReached):
            fleet.change_vehicle_status(v, "ACTIVO", actor=owner)


def test_placa_unica_por_empresa_pero_repetible_entre_empresas():
    t, owner, *_ = setup_tenant()
    t2, owner2, *_ = setup_tenant()
    with context.tenant_context(t.id, user_id=owner.pk), pytest.raises(BusinessError) as e:
        fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="abc-123", type="VAN", capacity=10)
    assert e.value.code == "duplicate_plate"
    with context.tenant_context(t2.id, user_id=owner2.pk):
        assert Vehicle.objects.filter(plate="ABC123").count() == 1  # la de su propia empresa


def test_suspendida_no_registra_vehiculos():
    from apps.core.errors import SubscriptionSuspended

    t = make_tenant(status="SUSPENDIDA")
    owner = make_member(t, roles=("OWNER",))
    with context.tenant_context(t.id, user_id=owner.pk), pytest.raises(SubscriptionSuspended):
        fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="SUS123", type="VAN", capacity=10)


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_altas_concurrentes_por_api_con_un_cupo():
    t = make_tenant(max_vehicles=1)
    owner = make_member(t, roles=("OWNER",))
    from .conftest import add_totp

    add_totp(owner)
    results, barrier = [], threading.Barrier(6)

    def worker(i):
        try:
            client = api_as(owner, t)
            barrier.wait()
            r = client.post("/api/v1/vehicles", {"plate": f"CON{i:03d}", "type": "VAN", "capacity": 10}, format="json")
            results.append((r.status_code, r.data.get("code")))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    [th.start() for th in threads]
    [th.join() for th in threads]
    assert sorted(s for s, _ in results) == [201, 409, 409, 409, 409, 409]
    assert all(code == "license_limit_reached" for s, code in results if s == 409)
    with context.system_context(), connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM fleet_vehicle WHERE tenant_id = %s", [str(t.id)])
        assert cur.fetchone()[0] == 1


def test_api_alta_idempotente_por_id():
    t, owner, *_ = setup_tenant(max_vehicles=3)
    from .conftest import add_totp

    add_totp(owner)
    c = api_as(owner, t)
    vid = str(uuid.uuid4())
    r1 = c.post("/api/v1/vehicles", {"id": vid, "plate": "IDE001", "type": "VAN", "capacity": 10}, format="json")
    r2 = c.post("/api/v1/vehicles", {"id": vid, "plate": "IDE001", "type": "VAN", "capacity": 10}, format="json")
    assert (r1.status_code, r2.status_code) == (201, 200)
    assert c.get("/api/v1/vehicles/license-usage").data["used"] == 2


# ------------------------------------------------------- asignación sin solapes


def test_no_se_asigna_el_mismo_conductor_o_vehiculo_en_horarios_cruzados():
    t, owner, _, v, d, c = setup_tenant()
    s1 = new_service(t, owner, c)
    s2 = new_service(t, owner, c, start=s1.scheduled_start + timedelta(minutes=30))
    with context.tenant_context(t.id, user_id=owner.pk):
        dispatch.assign(s1, driver=d, vehicle=v, actor=owner)
        with pytest.raises(BusinessError) as e:
            dispatch.assign(s2, driver=d, vehicle=v, actor=owner)
        assert e.value.code == "driver_overlap"
        d2 = Driver.objects.create(full_name="Otro Conductor")
        with pytest.raises(BusinessError) as e:
            dispatch.assign(s2, driver=d2, vehicle=v, actor=owner)
        assert e.value.code == "vehicle_overlap"
        s3 = new_service(t, owner, c, start=s1.scheduled_end)  # justo después: sí cabe
        dispatch.assign(s3, driver=d, vehicle=v, actor=owner)


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_asignaciones_concurrentes_no_se_cruzan():
    t, owner, _, v, d, c = setup_tenant()
    services_ = [new_service(t, owner, c) for _ in range(4)]  # mismo horario
    ok, barrier = [], threading.Barrier(4)

    def worker(s):
        try:
            with context.tenant_context(t.id, user_id=owner.pk):
                barrier.wait()
                dispatch.assign(s, driver=d, vehicle=v, actor=owner)
                ok.append(s.pk)
        except BusinessError:
            pass
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(s,)) for s in services_]
    [th.start() for th in threads]
    [th.join() for th in threads]
    assert len(ok) == 1
    with context.tenant_context(t.id):
        assert Assignment.objects.filter(status="VIGENTE").count() == 1


def test_capacidad_y_vehiculo_en_taller():
    t, owner, _, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=owner.pk):
        small = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="SMA001", type="AUTOMOVIL", capacity=3)
        with pytest.raises(BusinessError) as e:
            dispatch.assign(s, driver=d, vehicle=small, actor=owner)
        assert e.value.code == "capacity_exceeded"
        fleet.change_vehicle_status(v, "TALLER", actor=owner)
        with pytest.raises(BusinessError) as e:
            dispatch.assign(s, driver=d, vehicle=v, actor=owner)
        assert e.value.code == "vehicle_unavailable"


# ------------------------------------------------------ transiciones y viaje


def test_flujo_completo_con_inspeccion_y_odometro():
    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=driver_user.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=owner)
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "EN_CAMINO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1010)
        assert e.value.code == "inspection_required"
        inspections.record_inspection(tenant_id=t.id, vehicle=v, driver=d, items=OK_ITEMS)
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "EN_CAMINO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=900)
        assert e.value.code == "odometer_lower"
        dispatch.transition(s, "EN_CAMINO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1010)
        dispatch.transition(s, "RECOGIDO", actor=driver_user, actor_roles={"DRIVER"})
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "FINALIZADO", actor=driver_user, actor_roles={"DRIVER"})
        assert e.value.code == "odometer_required"
        with pytest.raises(BusinessError):
            dispatch.transition(s, "FINALIZADO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1005)
        dispatch.transition(s, "FINALIZADO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1062)
        s.refresh_from_db()
        assert s.status == "FINALIZADO"
        trip = Trip.objects.get(service=s)
        assert (trip.odometer_start, trip.odometer_end, trip.status) == (1010, 1062, "CERRADO")
        assert Vehicle.objects.get(pk=v.pk).odometer_km == 1062
        assert list(s.events.values_list("to_status", flat=True)) == [
            "BORRADOR",
            "PROGRAMADO",
            "ASIGNADO",
            "EN_CAMINO",
            "RECOGIDO",
            "FINALIZADO",
        ]
        assert not s.stops.filter(status="PENDIENTE").exists()


def test_hallazgo_critico_bloquea_salida_hasta_resolverlo():
    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=driver_user.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=owner)
        items = [dict(i) for i in OK_ITEMS]
        items[2] = {"code": "FRENOS", "ok": False, "note": "Pedal esponjoso"}
        insp = inspections.record_inspection(tenant_id=t.id, vehicle=v, driver=d, items=items)
        assert insp.result == "CRITICA"
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "EN_CAMINO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1001)
        assert e.value.code == "critical_inspection"
        with pytest.raises(BusinessError):
            inspections.resolve(insp, actor=owner, note=" ")
        inspections.resolve(insp, actor=owner, note="Se cambiaron pastillas en taller aliado")
        dispatch.transition(s, "EN_CAMINO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1001)


def test_inspeccion_incompleta_se_rechaza():
    t, owner, _, v, d, _ = setup_tenant()
    with context.tenant_context(t.id), pytest.raises(BusinessError) as e:
        inspections.record_inspection(tenant_id=t.id, vehicle=v, driver=d, items=OK_ITEMS[:2])
    assert e.value.code == "inspection_incomplete"


def test_transiciones_invalidas_y_permisos():
    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    other_driver = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "FINALIZADO", actor=owner, actor_roles={"OWNER"})
        assert e.value.code == "invalid_transition"
        dispatch.assign(s, driver=d, vehicle=v, actor=owner)
        inspections.record_inspection(tenant_id=t.id, vehicle=v, driver=d, items=OK_ITEMS)
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "EN_CAMINO", actor=other_driver, actor_roles={"DRIVER"}, odometer_km=1001)
        assert e.value.code == "not_assigned"
        with pytest.raises(BusinessError) as e:
            dispatch.transition(s, "CANCELADO", actor=owner, actor_roles={"OWNER"})
        assert e.value.code == "reason_required"
        dispatch.transition(s, "CANCELADO", actor=owner, actor_roles={"OWNER"}, reason="El cliente canceló")
        s.refresh_from_db()
        assert (s.status, s.cancel_reason) == ("CANCELADO", "El cliente canceló")


def test_correccion_de_odometro_auditada():
    from apps.audit.models import AuditEvent

    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=owner.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=owner)
        inspections.record_inspection(tenant_id=t.id, vehicle=v, driver=d, items=OK_ITEMS)
        dispatch.transition(s, "EN_CAMINO", actor=driver_user, actor_roles={"DRIVER"}, odometer_km=1000)
        trip = Trip.objects.get(service=s)
        dispatch.correct_odometer(trip, odometer_start=1002, odometer_end=None, actor=owner, reason="Error de digitación")
        assert AuditEvent.objects.filter(action="Corrección de odómetro", reason="Error de digitación").exists()


# --------------------------------------------------------- sincronización


def _device(client):
    did = str(uuid.uuid4())
    client.post("/api/v1/devices/register", {"id": did, "platform": "android"}, format="json")
    return did


def _ev(entity, payload, entity_id=None):
    return {
        "event_id": str(uuid.uuid4()),
        "entity": entity,
        "entity_id": entity_id or str(uuid.uuid4()),
        "operation": "create",
        "base_version": None,
        "schema_version": 1,
        "occurred_at": timezone.now().isoformat(),
        "payload": payload,
    }


def test_conductor_hace_el_servicio_desde_la_app_sin_conexion():
    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=owner.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=owner)
    client = api_as(driver_user, t)
    dev = _device(client)
    pulled = client.get("/api/v1/sync/bootstrap").data["records"]
    service_rec = next(r for r in pulled if r["entity"] == "service")
    assert service_rec["data"]["vehicle"]["plate"] == "ABC123" and len(service_rec["data"]["stops"]) == 2
    now = timezone.now().isoformat()
    events = [
        _ev("inspection", {"vehicle_id": str(v.id), "service_id": str(s.id), "performed_at": now, "items": OK_ITEMS}),
        _ev("service_transition", {"service_id": str(s.id), "to": "EN_CAMINO", "occurred_at": now, "odometer_km": 1020}),
        _ev("service_transition", {"service_id": str(s.id), "to": "RECOGIDO", "occurred_at": now}),
        _ev("service_transition", {"service_id": str(s.id), "to": "FINALIZADO", "occurred_at": now, "odometer_km": 1055}),
    ]
    r = client.post("/api/v1/sync/push", {"device_id": dev, "events": events}, format="json")
    assert [x["status"] for x in r.data["results"]] == ["acked"] * 4, r.data
    with context.tenant_context(t.id):
        assert Service.objects.get(pk=s.pk).status == "FINALIZADO"


def test_reasignado_mientras_estaba_sin_senal_queda_en_conflicto():
    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=owner.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=owner)
    client = api_as(driver_user, t)
    dev = _device(client)
    cursor = client.get("/api/v1/sync/bootstrap").data["cursor"]
    with context.tenant_context(t.id, user_id=owner.pk):
        d2 = Driver.objects.create(full_name="Conductor Reemplazo")
        dispatch.assign(s, driver=d2, vehicle=v, actor=owner)  # reasignación en el panel
    ev = _ev(
        "service_transition", {"service_id": str(s.id), "to": "EN_CAMINO", "occurred_at": timezone.now().isoformat(), "odometer_km": 1010}
    )
    [res] = client.post("/api/v1/sync/push", {"device_id": dev, "events": [ev]}, format="json").data["results"]
    assert res["status"] == "conflict" and "reasignado" in res["message"]
    pulled = client.get("/api/v1/sync/pull", {"cursor": cursor}).data["changes"]
    assert [(ch["entity"], ch["op"]) for ch in pulled] == [("service", "delete")]  # ya no es suyo


def test_conductor_no_ve_servicios_de_otros_ni_de_otra_empresa():
    t, owner, driver_user, v, d, c = setup_tenant()
    s = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=owner.pk):
        other = Driver.objects.create(full_name="Otro")
        dispatch.assign(s, driver=other, vehicle=v, actor=owner)
    t2, owner2, driver2, v2, d2, c2 = setup_tenant()
    assert [r for r in api_as(driver_user, t).get("/api/v1/sync/bootstrap").data["records"] if r["entity"] == "service"] == []
    r = api_as(driver2, t2).get(f"/api/v1/services/{s.pk}/transition")
    assert r.status_code in (403, 404, 405)


def test_api_servicios_respeta_matriz():
    t, owner, driver_user, *_ = setup_tenant()
    finance = make_member(t, roles=("FINANCE",))
    from .conftest import add_totp

    add_totp(finance)
    assert api_as(driver_user, t).get("/api/v1/services").status_code == 403
    assert api_as(finance, t).get("/api/v1/services").status_code == 403
    assert (
        api_as(driver_user, t).post("/api/v1/vehicles", {"plate": "DRV001", "type": "VAN", "capacity": 4}, format="json").status_code == 403
    )


def test_cancelar_libera_el_horario_y_el_conductor_ve_la_cancelacion():
    """Regresión: un servicio cancelado dejaba ocupados al conductor y al vehículo en ese horario."""
    t, owner, driver_user, v, d, c = setup_tenant()
    s1 = new_service(t, owner, c)
    with context.tenant_context(t.id, user_id=owner.pk):
        dispatch.assign(s1, driver=d, vehicle=v, actor=owner)
        dispatch.transition(s1, "CANCELADO", actor=owner, actor_roles={"OWNER"}, reason="Prueba")
        s2 = new_service(t, owner, c, start=s1.scheduled_start)
        dispatch.assign(s2, driver=d, vehicle=v, actor=owner)
    body = api_as(driver_user, t).get("/api/v1/sync/bootstrap").json()
    states = {r["entity_id"] if "entity_id" in r else r["id"]: r for r in body["records"] if r["entity"] == "service"}
    assert {str(s1.pk), str(s2.pk)} <= set(states)
