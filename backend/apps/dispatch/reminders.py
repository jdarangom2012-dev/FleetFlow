"""Recordatorios de servicios agendados: 24 h y 3 h antes del inicio (Juan, 10-dic-2026).

Por ahora solo por correo. El envío está separado por canal (`CHANNELS`) para conectar WhatsApp más
adelante sin tocar la lógica de cuándo y a quién avisar. Ningún canal de pago se activa sin autorización.

Reglas:
- Solo servicios PROGRAMADO o ASIGNADO cuyo inicio aún no llega.
- 24 h: cuando faltan 24 h o menos y más de 3 h. 3 h: cuando faltan 3 h o menos.
  Si un servicio se agenda con menos de 3 h, recibe solo el de 3 h (el de 24 h ya no tiene sentido).
- Cada recordatorio se marca al enviarse y no se repite (aunque la tarea corra varias veces).
- Destinatarios: el conductor asignado y quien agendó, si tienen correo y siguen activos en la empresa.
- El mensaje NO incluye la tarifa ni si está facturado.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import Service, ServiceStatus

log = logging.getLogger(__name__)

WINDOWS = (("24h", timedelta(hours=24)), ("3h", timedelta(hours=3)))
PENDING_STATUSES = (ServiceStatus.SCHEDULED, ServiceStatus.ASSIGNED)


@dataclass(frozen=True)
class Recipient:
    name: str
    email: str = ""
    phone: str = ""


@dataclass(frozen=True)
class Reminder:
    service: Service
    window: str  # "24h" | "3h"
    subject: str
    body: str


class EmailChannel:
    name = "correo"

    def send(self, reminder: Reminder, recipients: list[Recipient]) -> int:
        emails = sorted({r.email for r in recipients if r.email})
        if not emails:
            return 0
        # Un correo por persona: nadie ve la dirección del otro.
        for e in emails:
            send_mail(subject=reminder.subject, message=reminder.body, from_email=None, recipient_list=[e])
        return len(emails)


# WhatsApp (futuro): agregar aquí un canal con el mismo método `send`, usando `Recipient.phone`.
CHANNELS = [EmailChannel()]


def _local(dt):
    return timezone.localtime(dt)


DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def human_datetime(dt) -> str:
    d = _local(dt)
    return f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} de {d.year}, {d:%H:%M}"


def build(service: Service, window: str) -> Reminder:
    from .services import current_assignment

    a = current_assignment(service)
    stops = list(service.stops.order_by("sequence"))
    when = "mañana" if window == "24h" else "en 3 horas"
    lines = [
        f"Recordatorio: tienes un servicio {when}.",
        "",
        f"Fecha y hora: {human_datetime(service.scheduled_start)} (hora de Colombia)",
        f"Cliente: {service.customer.name}",
    ]
    if stops:
        lines.append(f"Recogida: {stops[0].address}")
        lines.append(f"Destino: {stops[-1].address}")
    lines.append(f"Pasajeros: {service.passengers_count}")
    if a:
        lines.append(f"Conductor: {a.driver.full_name} · Vehículo: {a.vehicle.plate}")
    else:
        lines.append("Conductor y vehículo: SIN ASIGNAR. Asígnalos en el panel de FleetFlow.")
    if service.reference:
        lines.append(f"Referencia: {service.reference}")
    if service.notes:
        lines.append(f"Indicaciones: {service.notes}")
    lines += ["", "Recuerda hacer la inspección del vehículo antes de salir.", "FleetFlow AI"]
    subject = f"Servicio {when}: {_local(service.scheduled_start):%d/%m %H:%M} · {service.customer.name}"
    return Reminder(service=service, window=window, subject=subject, body="\n".join(lines))


def recipients(service: Service) -> list[Recipient]:
    from apps.accounts.models import Membership, MembershipStatus

    from .services import current_assignment

    def active_member(user) -> bool:
        return bool(
            user
            and user.is_active
            and Membership.all_objects.filter(user_id=user.pk, tenant_id=service.tenant_id, status=MembershipStatus.ACTIVE).exists()
        )

    out: list[Recipient] = []
    a = current_assignment(service)
    if a:
        u = a.driver.user
        email = u.email if active_member(u) else ""
        out.append(Recipient(name=a.driver.full_name, email=email or "", phone=a.driver.phone))
    creator = service.created_by
    if active_member(creator):
        out.append(Recipient(name=str(creator), email=creator.email or ""))
    return out


def due_window(service: Service, now) -> str | None:
    left = service.scheduled_start - now
    if left <= timedelta(0):
        return None
    if left <= timedelta(hours=3):
        return "3h" if service.reminder_3h_sent_at is None else None
    if left <= timedelta(hours=24):
        return "24h" if service.reminder_24h_sent_at is None else None
    return None


def send_due(tenant_id, now=None) -> int:
    """Envía los recordatorios pendientes de una empresa. Devuelve cuántos servicios se avisaron."""
    now = now or timezone.now()
    qs = Service.objects.filter(
        tenant_id=tenant_id,
        status__in=PENDING_STATUSES,
        scheduled_start__gt=now,
        scheduled_start__lte=now + timedelta(hours=24),
    ).select_related("customer", "created_by")
    sent = 0
    for s in qs:
        window = due_window(s, now)
        if window is None:
            continue
        with transaction.atomic():
            locked = Service.objects.select_for_update().get(pk=s.pk)
            if due_window(locked, now) != window:
                continue  # otro proceso ya lo envió
            field = f"reminder_{window}_sent_at"
            setattr(locked, field, now)
            fields = [field]
            if window == "3h" and locked.reminder_24h_sent_at is None:
                locked.reminder_24h_sent_at = now  # ya no tiene sentido mandarlo
                fields.append("reminder_24h_sent_at")
            # Sin cambiar `version` ni `updated_at`: no es un cambio del servicio para la sincronización.
            Service.all_objects.filter(pk=locked.pk).update(**{f: getattr(locked, f) for f in fields})
            reminder = build(s, window)
            people = recipients(s)
            for ch in CHANNELS:
                try:
                    ch.send(reminder, people)
                except Exception:
                    log.exception("Recordatorio %s del servicio %s: falló el canal %s", window, s.pk, ch.name)
        sent += 1
    return sent
