"""Personas que la empresa crea directamente, sin correo (Juan, 2026-12-04).

Muchos conductores no tienen correo y en el piloto el correo no sale. La empresa crea la cuenta con un usuario y
una contraseña temporal que el sistema genera y muestra una sola vez; la persona la cambia al entrar (panel o app).
Reglas:
- La empresa nunca crea Dueños ni Administradores (solo NautilusTech, ver permissions.PLATFORM_ONLY_ROLES).
- El usuario es único en toda la plataforma; el correo es opcional y también único.
- La empresa solo puede restablecer la contraseña de personas que pertenecen únicamente a ella y que no son
  Dueños ni Administradores: así una empresa nunca afecta el acceso de alguien a otra empresa.
"""

from __future__ import annotations

import re
import secrets

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import context

from . import passwords
from .models import Membership, MembershipRole, MembershipStatus, Role, User
from .permissions import PLATFORM_ONLY_ROLES

COMPANY_CREATABLE_ROLES = {Role.DISPATCHER, Role.FINANCE, Role.DRIVER, Role.AUDITOR}


class MemberError(Exception):
    pass


# Palabras cortas del oficio, sin tildes ni ñ, que no empiezan con I/O (se confunden con 1/0).
_WORDS = (
    "Ruta",
    "Bus",
    "Carro",
    "Motor",
    "Viaje",
    "Rueda",
    "Frenos",
    "Faro",
    "Placa",
    "Peaje",
    "Mapa",
    "Turbo",
    "Tanque",
    "Camino",
    "Volante",
    "Bocina",
    "Puente",
    "Parada",
    "Pasaje",
    "Cabina",
    "Diesel",
    "Garaje",
    "Llanta",
    "Rampa",
)
_DIGITS = "23456789"  # sin 0 ni 1


def generate_temporary_password() -> str:
    """Ejemplo: «Ruta4827». Corta para escribirla en el celular (Juan, 2026-12-04).

    No es fija para todos: cada persona recibe una distinta (~16 bits). Su riesgo lo acotan el cambio obligatorio
    al primer ingreso y el bloqueo tras 5 intentos fallidos por 15 minutos. Solo la usa el sistema, nunca la persona.
    """
    return secrets.choice(_WORDS) + "".join(secrets.choice(_DIGITS) for _ in range(4))


def whatsapp_number(phone: str) -> str:
    """Número para wa.me: solo dígitos, con indicativo. Un celular colombiano de 10 dígitos recibe el 57."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10 and digits.startswith("3"):
        return "57" + digits
    return digits if 11 <= len(digits) <= 15 else ""


def suggest_username(full_name: str) -> str:
    """«María José Pérez Gómez» → «maria.perez»; si ya existe, «maria.perez2», «maria.perez3»…"""
    import unicodedata

    plain = unicodedata.normalize("NFKD", full_name or "").encode("ascii", "ignore").decode().lower()
    words = [w for w in re.split(r"[^a-z0-9]+", plain) if w]
    if not words:
        words = ["conductor"]
    base = ".".join([words[0], words[2] if len(words) >= 4 else words[-1]] if len(words) > 1 else words)[:26]
    if len(base) < 3:
        base = (base + "usr")[:3]
    candidate, n = base, 1
    while User.objects.filter(username=candidate).exists():
        n += 1
        candidate = f"{base}{n}"
    return candidate


@transaction.atomic
def create_member(
    *,
    tenant_id,
    full_name: str,
    username: str,
    roles: list[str],
    actor,
    email: str = "",
    phone: str = "",
    document_last4: str = "",
    driver=None,
    request=None,
) -> tuple[User, str]:
    """Crea la cuenta, la membresía activa y, si es conductor, su ficha en Conductores. Devuelve (usuario, contraseña)."""
    roles = sorted(set(roles))
    if not roles or set(roles) - set(Role.values):
        raise MemberError("Selecciona al menos un rol válido.")
    if set(roles) & PLATFORM_ONLY_ROLES:
        raise MemberError("Solo NautilusTech nombra Dueños y Administradores.")
    username = (username or "").strip().lower()
    email = (email or "").strip().lower()
    full_name = (full_name or "").strip()
    if not full_name:
        raise MemberError("Escribe el nombre de la persona.")
    username = username or suggest_username(full_name)
    if User.objects.filter(username=username).exists():
        raise MemberError("Ese usuario ya existe. Prueba con otro, por ejemplo agregando un número.")
    if email and User.objects.filter(email=email).exists():
        raise MemberError("Ese correo ya tiene cuenta en FleetFlow. Invítalo por correo en lugar de crearlo.")
    password = generate_temporary_password()
    user = User(username=username, email=email or None, full_name=full_name)
    try:
        user.full_clean(exclude=["password"])
    except ValidationError as exc:
        raise MemberError(" ".join(exc.messages))
    user.set_password(password)
    user.must_change_password = True
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError:  # otra solicitud tomó el mismo usuario o correo al mismo tiempo
        raise MemberError("Ese usuario o correo acaba de ser tomado. Prueba con otro.")
    membership = Membership.objects.create(user=user, status=MembershipStatus.ACTIVE, invited_by=actor)
    for role in roles:
        MembershipRole.objects.create(membership=membership, role=role)
    driver_id = None
    if Role.DRIVER in roles:
        driver_id = _link_driver(user, full_name=full_name, phone=phone, document_last4=document_last4, driver=driver)
    audit.record(
        category=Category.PERMISSION,
        action="Persona creada por la empresa",
        request=request,
        actor=actor,
        tenant_id=tenant_id,
        scope=Scope.TENANT,
        obj=membership,
        changes={"usuario": username, "correo": email or None, "roles": roles, "conductor": str(driver_id) if driver_id else None},
    )
    return user, password


def _link_driver(user, *, full_name, phone, document_last4, driver):
    from apps.fleet.models import Driver

    if driver is not None:
        driver = Driver.objects.select_for_update().filter(pk=driver.pk, user__isnull=True, deleted_at__isnull=True).first()
        if driver is None:
            raise MemberError("Ese conductor ya tiene cuenta o fue retirado.")
        driver.user = user
        if phone and not driver.phone:
            driver.phone = phone
        if document_last4 and not driver.document_last4:
            driver.document_last4 = document_last4
        driver.save()
        return driver.pk
    return Driver.objects.create(user=user, full_name=full_name, phone=phone, document_last4=document_last4).pk


def can_reset(membership: Membership) -> bool:
    """La empresa solo restablece cuentas que son exclusivamente suyas y sin roles de NautilusTech."""
    user = membership.user
    if user.is_staff or not user.is_active or membership.status != MembershipStatus.ACTIVE:
        return False
    if membership.role_codes & PLATFORM_ONLY_ROLES:
        return False
    with context.system_context():
        return not Membership.all_objects.filter(user_id=user.pk).exclude(tenant_id=membership.tenant_id).exists()


@transaction.atomic
def reset_password(*, membership: Membership, actor, request=None) -> str:
    """Nueva contraseña temporal sin correo. Cierra sus sesiones del panel y del celular."""
    if membership.user_id == actor.pk:
        raise MemberError("Para tu propia cuenta usa «Mi contraseña».")
    if not can_reset(membership):
        raise MemberError("No puedes restablecer la contraseña de esta persona. Pídelo a NautilusTech.")
    password = generate_temporary_password()
    passwords.assign_temporary(
        membership.user, password, actor=actor, tenant_id=membership.tenant_id, request=request, scope=Scope.TENANT, generated=True
    )
    return password
