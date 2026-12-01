from __future__ import annotations

import logging
import math
from datetime import timedelta

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.billing import services as billing
from apps.billing.models import Metric
from apps.core import files
from apps.core.errors import BusinessError, QuotaExceeded
from apps.licensing import services as licensing
from apps.tenancy.models import TenantSettings

from . import providers
from .extract import extract
from .models import FINAL, AIJob, JobKind, JobStatus

log = logging.getLogger(__name__)
MODULE = {JobKind.VOICE: "VOICE", JobKind.OCR: "OCR"}
METRIC = {JobKind.VOICE: Metric.VOICE, JobKind.OCR: Metric.OCR}
MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_ATTEMPTS = 3
MAX_OPEN = 20  # por persona: evita llenar la cola
STUCK_AFTER = timedelta(minutes=10)
UNCONFIRMED_DAYS = 30


def sniff_audio(data: bytes) -> tuple[str, str] | None:
    if data[4:8] == b"ftyp":
        return "audio/mp4", "m4a"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav", "wav"
    if data[:4] == b"OggS":
        return "audio/ogg", "ogg"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm", "webm"
    return None


def _check_audio(data: bytes, declared_sha256: str) -> tuple[str, str, str]:
    import hashlib

    if not data:
        raise BusinessError(status_code=422, code="empty_file", title="El audio está vacío.")
    if len(data) > MAX_AUDIO_BYTES:
        raise BusinessError(status_code=413, code="file_too_large", title="El audio supera 5 MB.")
    kind = sniff_audio(data)
    if kind is None:
        raise BusinessError(status_code=415, code="unsupported_file", title="Ese formato de audio no se acepta.")
    digest = hashlib.sha256(data).hexdigest()
    if declared_sha256.lower() != digest:
        raise BusinessError(status_code=422, code="checksum_mismatch", title="El archivo llegó incompleto o dañado. La app lo reintentará.")
    return digest, *kind


@transaction.atomic
def create_job(*, tenant_id, user, job_id, kind: str, data: bytes, sha256: str, captured_at, consent: bool, request=None) -> AIJob:
    """Recibe el archivo y encola. Idempotente por id."""
    licensing.assert_module(tenant_id, MODULE[kind])
    if not consent:
        raise BusinessError(status_code=422, code="consent_required", title="Falta aceptar el uso de voz o fotos para leer el gasto.")
    existing = AIJob.objects.filter(pk=job_id).first()
    if existing is not None:
        if existing.created_by_id != user.pk or existing.kind != kind:
            raise BusinessError(status_code=409, code="duplicate_id", title="Ese trabajo ya existe.")
        return existing
    if AIJob.objects.filter(created_by=user, status__in=[JobStatus.PENDING, JobStatus.PROCESSING]).count() >= MAX_OPEN:
        raise BusinessError(status_code=429, code="too_many_jobs", title="Tienes muchos en cola. Espera a que terminen.")
    if kind == JobKind.VOICE:
        digest, mime, ext = _check_audio(data, sha256)
    else:
        digest, mime, ext = files.check(data, max_bytes=settings.MAX_ATTACHMENT_BYTES, declared_sha256=sha256, images_only=True)
    key = files.save(tenant_id, "ai", data, ext)
    try:
        with transaction.atomic():
            job = AIJob.objects.create(
                id=job_id,
                tenant_id=tenant_id,
                created_by=user,
                kind=kind,
                captured_at=captured_at,
                object_key=key,
                sha256=digest,
                mime=mime,
                size=len(data),
            )
    except IntegrityError:
        default_storage.delete(key)
        raise BusinessError(status_code=409, code="duplicate_id", title="Ese trabajo ya existe.") from None
    audit.record(
        category=Category.DATA,
        action=f"Trabajo de IA recibido ({job.get_kind_display()})",
        request=request,
        actor=user,
        tenant_id=tenant_id,
        scope=Scope.TENANT,
        obj=job,
        changes={"bytes": len(data)},
    )
    enqueue(job)
    return job


def enqueue(job: AIJob) -> None:
    from .tasks import process_job

    tid, jid = str(job.tenant_id), str(job.pk)
    transaction.on_commit(lambda: process_job.delay(tid, jid))


def _quota_left(tenant_id, metric, quantity: int) -> bool:
    sub = licensing.current_subscription(tenant_id)
    q = billing.quota_summary(sub).get(metric) if sub else None
    if q is None:
        return True
    from apps.billing.models import OnExceed, UsageQuota

    blocks = UsageQuota.objects.filter(plan_id=sub.plan_id, metric=metric, on_exceed=OnExceed.BLOCK).exists()
    return not blocks or q["used"] + quantity <= q["limit"]


def process(job_id) -> AIJob | None:
    """Reclama, lee y propone. Un fallo del motor no consume cuota; el consumo se registra junto con el resultado."""
    now = timezone.now()
    claimed = AIJob.objects.filter(pk=job_id, status=JobStatus.PENDING).update(status=JobStatus.PROCESSING, started_at=now)
    if not claimed:
        return AIJob.objects.filter(pk=job_id).first()
    job = AIJob.objects.get(pk=job_id)
    job.attempts += 1
    numbers_ok = True
    try:
        licensing.assert_operative(job.tenant_id)
        licensing.assert_module(job.tenant_id, MODULE[job.kind])
        if not _quota_left(job.tenant_id, METRIC[job.kind], 1):
            return _finish(job, JobStatus.QUOTA, error="quota_exceeded")
        with default_storage.open(job.object_key, "rb") as fh:
            data = fh.read()
        if job.kind == JobKind.VOICE:
            engine = providers.speech()
            out = engine.transcribe(data)
            job.text, job.seconds, numbers_ok = out.text, math.ceil(out.seconds), out.numbers_ok
            units = max(1, math.ceil(out.seconds / 60))
        else:
            engine = providers.ocr()
            job.text, units = engine.read(data), 1
        job.provider = engine.name
    except providers.ProviderUnavailable:
        log.exception("Motor de IA no disponible")
        return _retry_or_fail(job, "provider_unavailable")
    except providers.UnreadableFile as exc:
        return _finish(job, JobStatus.FAILED, error=f"unreadable_{exc}"[:40])
    except BusinessError as exc:
        if exc.code.startswith("subscription_"):  # suspensión: espera a la reactivación, no se pierde
            AIJob.objects.filter(pk=job.pk, status=JobStatus.PROCESSING).update(status=JobStatus.PENDING, error_code=exc.code)
            job.refresh_from_db()
            return job
        return _finish(job, JobStatus.FAILED, error=exc.code)
    except Exception:
        log.exception("Trabajo de IA falló")
        return _retry_or_fail(job, "internal_error")
    from apps.documents.services import today

    if not job.text.strip():
        return _finish(job, JobStatus.FAILED, error="nothing_found")
    job.text = job.text[:5000]
    job.result = extract(job.text, job.kind, today(job.tenant_id), numbers_ok)
    try:
        with transaction.atomic():
            billing.consume_quota(job.tenant_id, METRIC[job.kind], units, f"ai-{job.pk}", provider=job.provider)
            return _finish(job, JobStatus.READY)
    except QuotaExceeded:
        job.text, job.result = "", None
        return _finish(job, JobStatus.QUOTA, error="quota_exceeded")


def _finish(job: AIJob, status: str, error: str = "") -> AIJob:
    """No pisa un descarte que llegó mientras se procesaba."""
    with transaction.atomic():
        current = AIJob.objects.select_for_update(of=("self",)).get(pk=job.pk)
        if current.status != JobStatus.PROCESSING:
            return current
        job.status, job.error_code, job.finished_at = status, error, timezone.now()
        job.version = current.version
        job.save()
    return job


def _retry_or_fail(job: AIJob, code: str) -> AIJob:
    if job.attempts >= MAX_ATTEMPTS:
        return _finish(job, JobStatus.FAILED, error=code)
    AIJob.objects.filter(pk=job.pk, status=JobStatus.PROCESSING).update(status=JobStatus.PENDING, attempts=job.attempts, error_code=code)
    job.refresh_from_db()
    return job


@transaction.atomic
def discard(job: AIJob) -> AIJob:
    job = AIJob.objects.select_for_update(of=("self",)).get(pk=job.pk)
    if job.status not in FINAL:
        job.status = JobStatus.DISCARDED
        job.save(update_fields=["status", "updated_at", "version"])
        _drop_file(job)
    return job


@transaction.atomic
def confirm(job_id, *, user, expense) -> bool:
    """Vincula el gasto que la persona confirmó. Si el trabajo no es suyo o no está listo, el gasto queda como manual."""
    job = AIJob.objects.select_for_update(of=("self",)).filter(pk=job_id, created_by=user, status=JobStatus.READY).first()
    if job is None:
        return False
    expense.source = job.kind  # VOZ u OCR
    expense.save(update_fields=["source", "updated_at", "version"])
    job.status, job.expense, job.finished_at = JobStatus.CONFIRMED, expense, timezone.now()
    job.save(update_fields=["status", "expense", "finished_at", "updated_at", "version"])
    return True


def _drop_file(job: AIJob) -> None:
    if not job.object_key:
        return
    key = job.object_key
    AIJob.objects.filter(pk=job.pk).update(object_key="", text="")
    transaction.on_commit(lambda: default_storage.delete(key))


def purge(tenant_id, now=None) -> int:
    """Borra audio, foto y texto al cumplir la retención. La foto que respalda el gasto es otro archivo y se conserva."""
    now = now or timezone.now()
    days = TenantSettings.objects.values_list("audio_retention_days", flat=True).get(tenant_id=tenant_id)
    n = 0
    old = AIJob.objects.exclude(object_key="")
    done = old.filter(
        status__in=[JobStatus.CONFIRMED, JobStatus.DISCARDED, JobStatus.FAILED, JobStatus.QUOTA], updated_at__lt=now - timedelta(days=days)
    )
    for job in done:
        _drop_file(job)
        n += 1
    for job in old.filter(status=JobStatus.READY, created_at__lt=now - timedelta(days=UNCONFIRMED_DAYS)):
        discard(job)
        n += 1
    return n


def requeue(tenant_id, now=None) -> int:
    """Reintenta lo pendiente y lo que quedó a medias porque se cayó el proceso."""
    now = now or timezone.now()
    AIJob.objects.filter(status=JobStatus.PROCESSING, started_at__lt=now - STUCK_AFTER, attempts__gte=MAX_ATTEMPTS).update(
        status=JobStatus.FAILED, error_code="timeout"
    )
    for job in AIJob.objects.filter(status=JobStatus.PROCESSING, started_at__lt=now - STUCK_AFTER):
        AIJob.objects.filter(pk=job.pk, status=JobStatus.PROCESSING).update(status=JobStatus.PENDING, attempts=job.attempts + 1)
    jobs = list(AIJob.objects.filter(status=JobStatus.PENDING, created_at__lt=now - timedelta(seconds=30))[:100])
    for job in jobs:
        enqueue(job)
    return len(jobs)
