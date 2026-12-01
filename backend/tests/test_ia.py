"""Sprint 09: trabajos de voz y facturas, cuotas, confirmación y privacidad. El motor se simula."""

import hashlib
import uuid
from datetime import timedelta

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.ai import providers, services
from apps.ai.local import group_lines
from apps.ai.models import AIJob
from apps.billing.models import Metric, UsageQuota, UsageRecord
from apps.core import context
from apps.expenses.models import Expense
from apps.licensing.models import Plan, Subscription
from apps.sync.models import Device

from .conftest import api_as, make_member
from .test_flota_servicios import setup_tenant

pytestmark = pytest.mark.django_db
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
Fake = providers.FakeProvider


class World:
    def __init__(self):
        self.t, self.owner, self.user, self.v, self.d, self.c = setup_tenant()
        with context.system_context():
            Subscription.objects.filter(tenant=self.t).update(plan=Plan.objects.get(code="INTELIGENTE"), max_vehicles=2)

    def ctx(self):
        return context.tenant_context(self.t.id, user_id=self.user.pk)

    def send(self, kind="VOZ", data=None, user=None, tenant=None, **over):
        data = data if data is not None else (WAV if kind == "VOZ" else PNG)
        body = {
            "job_id": str(uuid.uuid4()),
            "kind": kind,
            "sha256": hashlib.sha256(data).hexdigest(),
            "captured_at": timezone.now().isoformat(),
            "consent": "true",
            "file": SimpleUploadedFile("a", data, content_type="application/octet-stream"),
            **over,
        }
        return api_as(user or self.user, tenant or self.t).post("/api/v1/ai/jobs", body, format="multipart")

    def ready(self, text="Pagué dieciocho mil pesos de peaje", seconds=5):
        Fake.next = providers.Transcript(text, seconds)
        jid = self.send().json()["id"]
        with context.system_context(tenant_id=self.t.id):
            return services.process(jid)

    def quota(self, metric, per_vehicle, on_exceed="BLOQUEAR"):
        with context.system_context():
            UsageQuota.objects.update_or_create(
                plan=Plan.objects.get(code="INTELIGENTE"),
                metric=metric,
                defaults={"limit_per_vehicle": per_vehicle, "on_exceed": on_exceed},
            )

    def used(self, metric=Metric.VOICE):
        with context.system_context():
            return sum(UsageRecord.objects.filter(tenant=self.t, metric=metric).values_list("quantity", flat=True))

    def push(self, ai_job_id, **over):
        with self.ctx():
            dev = Device.objects.filter(user=self.user).first() or Device.objects.create(user=self.user, platform="android")
        payload = {
            "vehicle_id": str(self.v.pk),
            "category": "PEAJE",
            "amount_cop": 18000,
            "occurred_at": timezone.now().isoformat(),
            "ai_job_id": str(ai_job_id) if ai_job_id else None,
        }
        ev = {
            "event_id": str(uuid.uuid4()),
            "entity": "expense",
            "entity_id": str(uuid.uuid4()),
            "operation": "create",
            "base_version": None,
            "schema_version": 1,
            "occurred_at": timezone.now().isoformat(),
            "payload": payload,
            **over,
        }
        r = api_as(self.user, self.t).post("/api/v1/sync/push", {"device_id": str(dev.pk), "events": [ev]}, format="json")
        return r.json()["results"][0]


@pytest.fixture(autouse=True)
def _fake(settings):
    settings.AI_STT_PROVIDER = settings.AI_OCR_PROVIDER = "fake"
    Fake.next = providers.Transcript("Pagué dieciocho mil pesos de peaje", 5)


@pytest.fixture
def w():
    return World()


# ----------------------------------------------------------------- recepción


def test_voz_de_punta_a_punta_propone_sin_crear_gasto(w):
    job = w.ready()
    assert job.status == "LISTO" and job.result["amount_cop"] == 18000 and job.provider == "fake"
    r = api_as(w.user, w.t).get(f"/api/v1/ai/jobs/{job.pk}").json()
    assert r["result"]["category"] == "PEAJE" and "peaje" in r["text"]
    with w.ctx():
        assert not Expense.objects.exists()  # nada se contabiliza sin confirmar


def test_voz_con_ruido_no_propone_el_valor(w):
    Fake.next = providers.Transcript("Pagué dieciocho mil pesos de peaje", 5, numbers_ok=False)
    jid = w.send().json()["id"]
    with context.system_context(tenant_id=w.t.id):
        r = services.process(jid).result
    assert r["amount_cop"] is None and r["amount_options"] == [18000] and "ruido" in r["warnings"][0]


def test_factura_de_punta_a_punta(w):
    Fake.next = "PEAJE FICTICIO\nTOTAL $ 18.000"
    jid = w.send("OCR").json()["id"]
    with context.system_context(tenant_id=w.t.id):
        job = services.process(jid)
    assert job.result["amount_cop"] == 18000 and w.used(Metric.OCR) == 1


def test_envio_idempotente(w):
    jid = str(uuid.uuid4())
    assert w.send(job_id=jid).status_code == w.send(job_id=jid).status_code == 202
    with w.ctx():
        assert AIJob.objects.count() == 1


def test_el_procesamiento_se_encola_al_guardar(w, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        jid = w.send().json()["id"]
    with w.ctx():
        assert AIJob.objects.get(pk=jid).status == "LISTO"


@pytest.mark.parametrize(
    ("kw", "status", "code"),
    [
        ({"consent": "false"}, 422, "consent_required"),
        ({"data": b"hola mundo"}, 415, "unsupported_file"),
        ({"data": b""}, 400, None),
        ({"sha256": "0" * 64}, 422, "checksum_mismatch"),
        ({"kind": "VIDEO"}, 400, None),
        ({"captured_at": "2099-01-01T00:00:00Z"}, 400, None),
    ],
)
def test_envios_invalidos(w, kw, status, code):
    r = w.send(**kw)
    assert r.status_code == status, r.content
    if code:
        assert r.json()["code"] == code
    with w.ctx():
        assert not AIJob.objects.exists()


def test_audio_muy_grande(w):
    assert w.send(data=WAV + b"\x00" * services.MAX_AUDIO_BYTES).status_code == 413


def test_pdf_no_es_foto(w):
    assert w.send("OCR", data=b"%PDF-1.7").status_code == 415


def test_cola_con_limite_por_persona(w, monkeypatch):
    monkeypatch.setattr(services, "MAX_OPEN", 2)
    assert [w.send().status_code for _ in range(3)] == [202, 202, 429]


# ------------------------------------------------------------------- permisos


@pytest.mark.parametrize("plan", ["ESENCIAL", "PROFESIONAL"])
def test_otros_planes_no_incluyen_ia(plan):
    w = World()
    with context.system_context():
        Subscription.objects.filter(tenant=w.t).update(plan=Plan.objects.get(code=plan))
    for kind in ("VOZ", "OCR"):
        r = w.send(kind)
        assert r.status_code == 403 and r.json()["code"] == "module_not_in_plan"


@pytest.mark.parametrize("role", ["OWNER", "ADMIN", "DISPATCHER", "FINANCE", "AUDITOR"])
def test_solo_el_conductor(w, role):
    u = make_member(w.t, roles=(role,))
    assert w.send(user=u).status_code == 403


def test_nadie_mas_ve_ni_descarta_ni_confirma_el_trabajo(w):
    job = w.ready()
    other = make_member(w.t, roles=("DRIVER",))
    foreign = World()
    for u, t in ((other, w.t), (foreign.user, foreign.t)):
        api = api_as(u, t)
        assert api.get(f"/api/v1/ai/jobs/{job.pk}").status_code == 404
        assert api.post(f"/api/v1/ai/jobs/{job.pk}/discard").status_code == 404
    assert w.send(user=other, job_id=str(job.pk)).status_code == 409
    foreign.push(job.pk)
    with w.ctx():
        assert AIJob.objects.get(pk=job.pk).status == "LISTO"


def test_rls_y_llave_por_empresa(w):
    job = w.ready()
    b = World()
    with b.ctx():
        assert not AIJob.all_objects.filter(pk=job.pk).exists()
    b.push(None)
    with context.system_context():
        exp = Expense.all_objects.get(tenant=b.t)
    with pytest.raises(DatabaseError), transaction.atomic(), context.system_context():
        AIJob.all_objects.filter(pk=job.pk).update(expense=exp, status="CONFIRMADO")


@pytest.mark.parametrize("status", ["SUSPENDIDA", "VENCIDA"])
def test_cuenta_inactiva_no_envia(w, status):
    with context.system_context():
        Subscription.objects.filter(tenant=w.t).update(status=status)
    assert w.send().status_code == 403


# --------------------------------------------------------------------- cuotas


@pytest.mark.parametrize(("seconds", "units"), [(1, 1), (60, 1), (60.1, 2), (89, 2)])
def test_consumo_en_minutos_medidos_por_el_servidor(w, seconds, units):
    w.ready(seconds=seconds)
    assert w.used() == units


def test_cuota_agotada_pausa_la_ia_y_no_el_gasto_manual(w):
    w.quota(Metric.VOICE, 0)
    job = w.ready()
    assert job.status == "SIN_CUOTA" and job.text == "" and w.used() == 0
    assert w.push(None)["status"] == "acked"


def test_cuota_que_solo_avisa_no_bloquea(w):
    w.quota(Metric.VOICE, 0, "AVISAR")
    assert w.ready().status == "LISTO"


def test_si_la_cuota_se_agota_al_medir_no_se_entrega_el_texto(w):
    w.quota(Metric.VOICE, 1)  # 2 vehículos: 2 minutos
    w.ready(seconds=60)
    job = w.ready(seconds=80)  # necesita 2 y queda 1
    assert job.status == "SIN_CUOTA" and job.result is None and job.text == "" and w.used() == 1


@pytest.mark.parametrize("exc", [providers.ProviderUnavailable("x"), RuntimeError("x")])
def test_fallo_del_motor_reintenta_y_no_consume(w, exc):
    Fake.next = exc
    jid = w.send().json()["id"]
    with context.system_context(tenant_id=w.t.id):
        assert [services.process(jid).status for _ in range(4)] == ["PENDIENTE", "PENDIENTE", "FALLIDO", "FALLIDO"]
    assert w.used() == 0


def test_archivo_ilegible_no_reintenta_ni_consume(w):
    Fake.next = providers.UnreadableFile("audio")
    jid = w.send().json()["id"]
    with context.system_context(tenant_id=w.t.id):
        job = services.process(jid)
    assert (job.status, job.error_code, job.attempts) == ("FALLIDO", "unreadable_audio", 1) and w.used() == 0


def test_silencio_no_consume(w):
    assert w.ready(text="  ").error_code == "nothing_found" and w.used() == 0


def test_no_se_procesa_dos_veces(w):
    job = w.ready()
    with context.system_context(tenant_id=w.t.id):
        services.process(job.pk)
    assert w.used() == 1


def test_sin_motor_configurado_queda_pendiente(w, settings):
    settings.AI_STT_PROVIDER = "null"
    jid = w.send().json()["id"]
    with context.system_context(tenant_id=w.t.id):
        assert services.process(jid).status == "PENDIENTE"


def test_el_motor_simulado_no_existe_en_produccion(settings):
    settings.FF_ENVIRONMENT = "production"
    assert providers.speech().name == "null"


# ---------------------------------------------------------------- confirmación


def test_confirmar_crea_un_gasto_pendiente_con_su_origen(w):
    job = w.ready()
    assert w.push(job.pk)["status"] == "acked"
    with w.ctx():
        e = Expense.objects.get()
        assert (e.source, e.status) == ("VOZ", "PENDIENTE")
        job.refresh_from_db()
        assert job.status == "CONFIRMADO" and job.expense_id == e.pk


def test_vale_lo_que_confirma_la_persona_no_la_propuesta(w):
    job = w.ready(text="Pagué veinticinco mil pesos de peaje")
    assert job.result["amount_cop"] == 25000
    w.push(job.pk)  # la persona corrigió a 18.000
    with w.ctx():
        e = Expense.objects.get()
        assert (e.amount_cop, e.source) == (18000, "VOZ")


def test_un_trabajo_no_confirma_dos_gastos(w):
    job = w.ready()
    w.push(job.pk)
    w.push(job.pk)
    with w.ctx():
        assert sorted(Expense.objects.values_list("source", flat=True)) == ["MANUAL", "VOZ"]


def test_trabajo_vencido_o_ajeno_no_pierde_el_gasto(w):
    assert w.push(uuid.uuid4())["status"] == "acked"
    with w.ctx():
        assert Expense.objects.get().source == "MANUAL"


def test_descartar_borra_el_archivo_y_no_se_puede_confirmar(w, django_capture_on_commit_callbacks):
    job = w.ready()
    key = job.object_key
    assert default_storage.exists(key)
    with django_capture_on_commit_callbacks(execute=True):
        assert api_as(w.user, w.t).post(f"/api/v1/ai/jobs/{job.pk}/discard").json()["status"] == "DESCARTADO"
    assert not default_storage.exists(key)
    w.push(job.pk)
    with w.ctx():
        assert Expense.objects.get().source == "MANUAL"


def test_descarte_mientras_se_procesa_no_se_pisa(w):
    jid = w.send().json()["id"]

    class Slow:
        name = "slow"

        def transcribe(self, data):
            with context.system_context(tenant_id=w.t.id):
                services.discard(AIJob.objects.get(pk=jid))
            return providers.Transcript("peaje 18 mil", 3)

    orig = providers.speech
    providers.speech = lambda: Slow()
    try:
        with context.system_context(tenant_id=w.t.id):
            assert services.process(jid).status == "DESCARTADO"
    finally:
        providers.speech = orig


# ------------------------------------------------------ privacidad y reintentos


def test_retencion_borra_audio_y_texto_pero_conserva_el_gasto(w, django_capture_on_commit_callbacks):
    job = w.ready()
    w.push(job.pk)
    with context.system_context(tenant_id=w.t.id):
        assert services.purge(w.t.id) == 0
        with django_capture_on_commit_callbacks(execute=True):
            assert services.purge(w.t.id, timezone.now() + timedelta(days=8)) == 1
        job.refresh_from_db()
        assert job.object_key == "" and job.text == "" and Expense.objects.count() == 1
    assert not default_storage.exists(job.object_key or "nada")


def test_sin_confirmar_se_descarta_a_los_30_dias(w):
    job = w.ready()
    with context.system_context(tenant_id=w.t.id):
        services.purge(w.t.id, timezone.now() + timedelta(days=31))
        job.refresh_from_db()
        assert job.status == "DESCARTADO"


def test_lo_que_quedo_a_medias_se_reintenta(w):
    jid = w.send().json()["id"]
    with context.system_context(tenant_id=w.t.id):
        AIJob.objects.filter(pk=jid).update(status="PROCESANDO", started_at=timezone.now() - timedelta(minutes=11))
        assert services.requeue(w.t.id, timezone.now() + timedelta(minutes=1)) == 1
        assert AIJob.objects.get(pk=jid).status == "PENDIENTE"
        AIJob.objects.filter(pk=jid).update(status="PROCESANDO", attempts=3)
        services.requeue(w.t.id, timezone.now() + timedelta(minutes=1))
        assert AIJob.objects.get(pk=jid).status == "FALLIDO"


def test_el_texto_no_queda_en_la_auditoria_ni_en_el_registro(w, caplog):
    from apps.audit.models import AuditEvent

    w.ready(text="peaje secreto 18 mil")
    with context.system_context():
        assert not AuditEvent.objects.filter(changes__icontains="secreto").exists()
    assert "secreto" not in caplog.text


def test_renglones_de_factura_se_unen_por_altura():
    box = lambda x, y: [[x, y], [x + 50, y], [x + 50, y + 20], [x, y + 20]]  # noqa: E731
    assert group_lines([(box(300, 102), "$ 18.000"), (box(10, 100), "TOTAL"), (box(10, 10), "PEAJE")]) == "PEAJE\nTOTAL $ 18.000"


def test_si_se_suspende_antes_de_procesar_espera_y_no_se_pierde(w):
    jid = w.send().json()["id"]
    with context.system_context():
        Subscription.objects.filter(tenant=w.t).update(status="SUSPENDIDA")
    with context.system_context(tenant_id=w.t.id):
        assert services.process(jid).status == "PENDIENTE"
    with context.system_context():
        Subscription.objects.filter(tenant=w.t).update(status="ACTIVA")
    with context.system_context(tenant_id=w.t.id):
        assert services.process(jid).status == "LISTO"
