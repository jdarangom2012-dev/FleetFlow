"""Agenda a fecha futura, tarifa y «facturado» solo para Dueño y Administrador, recordatorios por correo (10-dic-2026)."""

from datetime import timedelta

import pytest
from django.core import mail
from django.test import Client
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.core import context
from apps.core.errors import BusinessError
from apps.dispatch import reminders
from apps.dispatch import services as dispatch
from apps.dispatch.models import Service
from apps.dispatch.tasks import send_reminders_task
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver
from apps.sync.handlers import ServiceHandler

from .conftest import PASSWORD, add_totp, api_as, current_code, make_member, make_tenant

pytestmark = pytest.mark.django_db


def panel(user, totp=False):
    c = Client()
    c.post("/app/ingresar/", {"email": user.email, "password": PASSWORD})
    if totp:
        c.post("/app/verificar/", {"code": current_code(add_totp(user))})
    c.get("/app/empresa/")
    return c


def setup():
    t = make_tenant()
    admin = make_member(t, roles=("ADMIN",))
    dispatcher = make_member(t, roles=("DISPATCHER",))
    driver_user = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=admin.pk):
        v = fleet.create_vehicle(tenant_id=t.id, actor=admin, plate="AGD123", type="VAN", capacity=15, odometer_km=100)
        d = Driver.objects.create(full_name="Conductor Agenda", user=driver_user, phone="3000000000")
        cust = Customer.objects.create(name="Colegio Ficticio")
    return t, admin, dispatcher, driver_user, v, d, cust


def service_at(t, admin, cust, start, fare=250000):
    with context.tenant_context(t.id, user_id=admin.pk):
        s = dispatch.create_service(
            tenant_id=t.id,
            actor=admin,
            stops=[{"address": "Aeropuerto JMC"}, {"address": "Envigado"}],
            customer=cust,
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=2),
            passengers_count=8,
            fare_cop=fare,
            notes="Esperar en la puerta 3",
        )
        dispatch.transition(s, "PROGRAMADO", actor=admin, actor_roles={"ADMIN"})
    return s


def form_data(cust, start, **extra):
    return {
        "customer": str(cust.id),
        "scheduled_start": start.strftime("%Y-%m-%dT%H:%M"),
        "scheduled_end": (start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
        "pickup": "Aeropuerto JMC",
        "destination": "Envigado",
        "passengers_count": 5,
        **extra,
    }


# ------------------------------------------------------------ CA-1 agendar a futuro


def test_ca1_administrador_agenda_para_dentro_de_5_dias_y_aparece_en_proximos():
    t, admin, *_rest, cust = setup()
    c = panel(admin)
    start = (timezone.localtime() + timedelta(days=5)).replace(hour=7, minute=30, second=0, microsecond=0)
    r = c.post("/app/servicios/", form_data(cust, start, fare_cop=420000), follow=True)
    html = r.content.decode()
    assert f"Servicio agendado para el {start:%d/%m/%Y} a las 07:30" in html
    with context.tenant_context(t.id):
        s = Service.objects.get()
        assert s.status == "PROGRAMADO" and s.fare_cop == 420000 and not s.invoiced
        assert timezone.localtime(s.scheduled_start) == start
    proximos = c.get("/app/servicios/").content.decode()
    assert "07:30 · Colegio Ficticio" in proximos and str(start.year) in proximos
    assert "07:30 · Colegio Ficticio" not in c.get("/app/servicios/?ver=anteriores").content.decode()


def test_ca2_agenda_separa_proximos_y_anteriores_y_filtra_por_fechas():
    t, admin, *_rest, cust = setup()
    now = timezone.localtime()
    past = service_at(t, admin, cust, now - timedelta(days=3))
    soon = service_at(t, admin, cust, now + timedelta(days=1))
    later = service_at(t, admin, cust, now + timedelta(days=10))
    c = panel(admin)
    html = c.get("/app/servicios/").content.decode()
    assert str(soon.id) in html and str(later.id) in html and str(past.id) not in html
    assert html.index(str(soon.id)) < html.index(str(later.id))  # del más cercano al más lejano
    assert "Mañana · " in html
    html = c.get("/app/servicios/?ver=anteriores").content.decode()
    assert str(past.id) in html and str(soon.id) not in html
    day = (now + timedelta(days=10)).date().isoformat()
    html = c.get(f"/app/servicios/?desde={day}&hasta={day}").content.decode()
    assert str(later.id) in html and str(soon.id) not in html
    # La API acepta el mismo rango.
    api = api_as(admin, t)
    ids = {x["id"] for x in api.get(f"/api/v1/services?from={day}&to={day}").json()}
    assert ids == {str(later.id)}


# ---------------------------------------------- CA-3 solo el Administrador agenda


def test_ca3_despachador_no_agenda_pero_ve_y_asigna():
    t, admin, dispatcher, _du, v, d, cust = setup()
    c = panel(dispatcher)
    html = c.get("/app/servicios/").content.decode()
    assert "Agendar servicio" not in html
    start = timezone.localtime() + timedelta(days=2)
    r = c.post("/app/servicios/", form_data(cust, start), follow=True)
    assert "Solo el Administrador puede agendar servicios." in r.content.decode()
    with context.tenant_context(t.id):
        assert not Service.objects.exists()
    s = service_at(t, admin, cust, start)
    r = c.post(f"/app/servicios/{s.id}/", {"action": "assign", "driver": str(d.id), "vehicle": str(v.id)}, follow=True)
    assert "Asignado a Conductor Agenda" in r.content.decode()
    # API: crear también está reservado.
    api = api_as(dispatcher, t)
    body = {
        "customer": str(cust.id),
        "scheduled_start": (start + timedelta(days=1)).isoformat(),
        "scheduled_end": (start + timedelta(days=1, hours=2)).isoformat(),
        "stops": [{"address": "A"}, {"address": "B"}],
    }
    assert api.post("/api/v1/services", body, format="json").status_code == 403
    assert api_as(admin, t).post("/api/v1/services", body, format="json").status_code == 201


def test_ca3_dueno_tambien_agenda():
    t, _admin, *_rest, cust = setup()
    owner = make_member(t, roles=("OWNER",))
    c = panel(owner, totp=True)
    r = c.post("/app/servicios/", form_data(cust, timezone.localtime() + timedelta(days=4), fare_cop=1000))
    assert r.status_code == 302


# -------------------------------------- CA-4 tarifa y facturado solo Dueño/Admin


def test_ca4_tarifa_y_facturado_invisibles_para_otros_roles():
    t, admin, dispatcher, driver_user, v, d, cust = setup()
    s = service_at(t, admin, cust, timezone.localtime() + timedelta(days=1), fare=987654)
    auditor = make_member(t, roles=("AUDITOR",))
    for user in (dispatcher, auditor):
        c = panel(user, totp=user is auditor)
        for url in ("/app/servicios/", f"/app/servicios/{s.id}/"):
            html = c.get(url).content.decode()
            assert "987.654" not in html and "Facturación" not in html and "Tarifa" not in html, (user, url)
        data = api_as(user, t).get("/api/v1/services").json()
        assert "fare_cop" not in data[0] and "invoiced" not in data[0]
    admin_html = panel(admin).get(f"/app/servicios/{s.id}/").content.decode()
    assert "987.654" in admin_html and "Guardar facturación" in admin_html
    data = api_as(admin, t).get("/api/v1/services").json()
    assert data[0]["fare_cop"] == 987654 and data[0]["invoiced"] is False
    # El conductor: la app nunca recibe la tarifa ni la facturación.
    with context.tenant_context(t.id, user_id=admin.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=admin)
        payload = ServiceHandler().serialize(Service.objects.get(pk=s.pk))
    assert "fare_cop" not in payload and "invoiced" not in payload


def test_ca5_administrador_marca_facturado_y_corrige_tarifa_con_auditoria():
    t, admin, dispatcher, *_rest, cust = setup()
    s = service_at(t, admin, cust, timezone.localtime() + timedelta(days=1), fare=0)
    c = panel(admin)
    r = c.post(f"/app/servicios/{s.id}/", {"action": "billing", "fare_cop": "300000", "invoiced": "on"}, follow=True)
    assert "Facturación guardada." in r.content.decode()
    with context.tenant_context(t.id):
        s.refresh_from_db()
        assert s.fare_cop == 300000 and s.invoiced and s.invoiced_at is not None
        ev = AuditEvent.objects.filter(action="Servicio: facturación actualizada").get()
        assert ev.changes["facturado"] == ["no", "sí"] and ev.changes["tarifa"] == [0, 300000]
    html = c.get("/app/servicios/?facturado=si").content.decode()
    assert "✓ Facturado" in html and str(s.id) in html
    assert str(s.id) not in c.get("/app/servicios/?facturado=no").content.decode()
    # Desmarcar
    c.post(f"/app/servicios/{s.id}/", {"action": "billing", "fare_cop": "300000"})
    with context.tenant_context(t.id):
        s.refresh_from_db()
        assert not s.invoiced and s.invoiced_at is None
    # API
    r = api_as(admin, t).patch(f"/api/v1/services/{s.id}/billing", {"fare_cop": 310000, "invoiced": True}, format="json")
    assert r.status_code == 200 and r.json()["invoiced"] is True and r.json()["fare_cop"] == 310000


def test_ca5_otros_roles_no_cambian_la_facturacion():
    t, admin, dispatcher, driver_user, *_rest, cust = setup()
    s = service_at(t, admin, cust, timezone.localtime() + timedelta(days=1), fare=1000)
    r = panel(dispatcher).post(f"/app/servicios/{s.id}/", {"action": "billing", "fare_cop": "1", "invoiced": "on"}, follow=True)
    assert "Solo el Administrador o el Dueño" in r.content.decode()
    for user in (dispatcher, driver_user):
        r = api_as(user, t).patch(f"/api/v1/services/{s.id}/billing", {"fare_cop": 1, "invoiced": True}, format="json")
        assert r.status_code == 403
    with context.tenant_context(t.id, user_id=dispatcher.pk):
        with pytest.raises(BusinessError):
            dispatch.set_billing(s, fare_cop=1, invoiced=True, actor=dispatcher, actor_roles={"DISPATCHER"})
        s.refresh_from_db()
        assert s.fare_cop == 1000 and not s.invoiced


def test_ca5_facturacion_aislada_entre_empresas():
    t, admin, *_rest, cust = setup()
    s = service_at(t, admin, cust, timezone.localtime() + timedelta(days=1))
    t2 = make_tenant()
    admin2 = make_member(t2, roles=("ADMIN",))
    r = api_as(admin2, t2).patch(f"/api/v1/services/{s.id}/billing", {"fare_cop": 1, "invoiced": True}, format="json")
    assert r.status_code == 404


# ------------------------------------------------------- CA-6 recordatorios correo


def test_ca6_recordatorios_24h_y_3h_una_sola_vez_al_conductor_y_a_quien_agendo():
    t, admin, _disp, driver_user, v, d, cust = setup()
    now = timezone.now()
    start = now + timedelta(days=3)
    s = service_at(t, admin, cust, start, fare=777777)
    with context.tenant_context(t.id, user_id=admin.pk):
        dispatch.assign(s, driver=d, vehicle=v, actor=admin)
    mail.outbox.clear()
    with context.system_context(tenant_id=t.id):
        assert reminders.send_due(t.id, now=now) == 0  # faltan 3 días
        assert reminders.send_due(t.id, now=start - timedelta(hours=23)) == 1
        assert reminders.send_due(t.id, now=start - timedelta(hours=22)) == 0  # no se repite
    assert sorted(m.to[0] for m in mail.outbox) == sorted([driver_user.email, admin.email])
    body = mail.outbox[0].body
    assert "mañana" in mail.outbox[0].subject and "AGD123" in body and "Aeropuerto JMC" in body and "puerta 3" in body
    assert "777" not in body and "factur" not in body.lower()  # nunca el valor
    mail.outbox.clear()
    with context.system_context(tenant_id=t.id):
        assert reminders.send_due(t.id, now=start - timedelta(hours=2, minutes=55)) == 1
        assert reminders.send_due(t.id, now=start - timedelta(hours=1)) == 0
    assert len(mail.outbox) == 2 and "en 3 horas" in mail.outbox[0].subject
    with context.tenant_context(t.id):
        s.refresh_from_db()
        assert s.reminder_24h_sent_at and s.reminder_3h_sent_at


def test_ca6_servicio_agendado_con_menos_de_3h_recibe_solo_el_de_3h():
    t, admin, *_rest, cust = setup()
    now = timezone.now()
    service_at(t, admin, cust, now + timedelta(hours=2))
    mail.outbox.clear()
    with context.system_context(tenant_id=t.id):
        assert reminders.send_due(t.id, now=now) == 1
        assert reminders.send_due(t.id, now=now + timedelta(minutes=5)) == 0
    # Sin conductor asignado: solo a quien agendó, con el aviso de asignar.
    assert [m.to[0] for m in mail.outbox] == [admin.email]
    assert "SIN ASIGNAR" in mail.outbox[0].body


def test_ca6_cancelados_y_conductores_sin_correo_no_reciben():
    t, admin, _disp, _du, v, _d, cust = setup()
    now = timezone.now()
    s = service_at(t, admin, cust, now + timedelta(hours=10))
    with context.tenant_context(t.id, user_id=admin.pk):
        dispatch.transition(s, "CANCELADO", actor=admin, actor_roles={"ADMIN"}, reason="El cliente canceló")
        # Conductor sin correo (personas sin correo): no falla y avisa solo a quien agendó.
        sin_correo = Driver.objects.create(full_name="Sin Correo")
    mail.outbox.clear()
    with context.system_context(tenant_id=t.id):
        assert reminders.send_due(t.id, now=now) == 0
    s2 = service_at(t, admin, cust, now + timedelta(hours=12))
    with context.tenant_context(t.id, user_id=admin.pk):
        dispatch.assign(s2, driver=sin_correo, vehicle=v, actor=admin)
    with context.system_context(tenant_id=t.id):
        assert reminders.send_due(t.id, now=now) == 1
    assert [m.to[0] for m in mail.outbox] == [admin.email]


def test_ca6_la_tarea_periodica_recorre_todas_las_empresas_sin_mezclar():
    t, admin, *_rest, cust = setup()
    t2, admin2, *_rest2, cust2 = setup()
    now = timezone.now()
    service_at(t, admin, cust, now + timedelta(hours=5))
    service_at(t2, admin2, cust2, now + timedelta(hours=6))
    mail.outbox.clear()
    assert send_reminders_task() == {"sent": 2}
    assert sorted(m.to[0] for m in mail.outbox) == sorted([admin.email, admin2.email])
    assert send_reminders_task() == {"sent": 0}


def test_ca6_canales_separados_para_agregar_whatsapp_despues():
    assert [ch.name for ch in reminders.CHANNELS] == ["correo"]  # WhatsApp/SMS de pago: apagados hasta autorización
