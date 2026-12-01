"""Alta de empresas (solo plataforma), invitaciones y aceptación. Sin registro público."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import context

from .models import (
    Invitation,
    InvitationKind,
    Membership,
    MembershipRole,
    MembershipStatus,
    Role,
    User,
    hash_token,
)


class InvitationError(Exception):
    pass


def invitation_url(raw_token: str, request=None) -> str:
    path = reverse("panel:accept-invitation", args=[raw_token])
    return request.build_absolute_uri(path) if request is not None else path


@transaction.atomic
def create_invitation(
    *, tenant_id, email: str, roles: list[str], invited_by, kind=InvitationKind.USER, request=None, notify: bool = True
) -> tuple[Invitation, str]:
    email = email.strip().lower()
    if User.objects.filter(email=email, is_staff=True).exists():
        raise InvitationError("Ese correo pertenece a una cuenta interna de NautilusTech.")
    if kind == InvitationKind.INITIAL_OWNER:
        # Desde la consola solo se asocian quienes administran la empresa; el resto lo invita la empresa.
        roles = list(roles) or [Role.OWNER]
        if set(roles) - {Role.OWNER, Role.ADMIN}:
            raise InvitationError("NautilusTech solo asocia Dueños y Administradores.")
    elif set(roles) & {Role.OWNER, Role.ADMIN}:
        raise InvitationError("Solo NautilusTech nombra Dueños y Administradores.")
    invalid = set(roles) - set(Role.values)
    if not roles or invalid:
        raise InvitationError("Roles no válidos.")
    with context.system_context(tenant_id=tenant_id) if kind == InvitationKind.INITIAL_OWNER else _noop():
        existing = Membership.all_objects.filter(tenant_id=tenant_id, user__email=email).exists()
        if existing:
            raise InvitationError("Esa persona ya pertenece a la empresa.")
        # Revoca invitaciones pendientes previas al mismo correo.
        Invitation.all_objects.filter(tenant_id=tenant_id, email=email, used_at__isnull=True, revoked_at__isnull=True).update(
            revoked_at=timezone.now()
        )
        inv = Invitation(tenant_id=tenant_id, email=email, roles=sorted(set(roles)), kind=kind, invited_by=invited_by)
        raw = inv.issue_token()
        inv.full_clean(exclude=["tenant", "token_hash", "expires_at"])
        inv.save()
        audit.record(
            category=Category.PERMISSION,
            action="Invitación enviada",
            request=request,
            actor=invited_by,
            tenant_id=tenant_id,
            scope=Scope.PLATFORM if kind == InvitationKind.INITIAL_OWNER else Scope.TENANT,
            obj=inv,
            changes={"correo": email, "roles": inv.roles},
        )
    if not notify:  # la cuenta se crea de inmediato con contraseña temporal: no hay enlace que enviar
        return inv, raw
    link = invitation_url(raw, request)
    send_mail(
        subject="Invitación a FleetFlow AI",
        message=(
            f"Te invitaron a FleetFlow AI. Activa tu cuenta en las próximas {settings.INVITATION_TTL_HOURS} horas:\n{link}\n\n"
            "Si no esperabas este correo, ignóralo."
        ),
        from_email=None,
        recipient_list=[email],
    )
    return inv, raw


class _noop:
    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return False


def find_invitation(raw_token: str) -> Invitation | None:
    with context.db_context(invitation_token_hash=hash_token(raw_token)):
        return Invitation.all_objects.filter(token_hash=hash_token(raw_token)).first()


@transaction.atomic
def accept_invitation(*, raw_token: str, password: str | None, full_name: str = "", request=None) -> User:
    inv = find_invitation(raw_token)
    if inv is None or not inv.is_usable:
        raise InvitationError("El enlace no es válido o ya venció. Pide una nueva invitación.")
    if inv.kind == InvitationKind.USER and set(inv.roles) & {Role.OWNER, Role.ADMIN}:  # invitaciones anteriores a la regla
        raise InvitationError("Solo NautilusTech nombra Dueños y Administradores. Pide una nueva invitación.")
    user = User.objects.filter(email=inv.email).first()
    if user is not None and user.is_staff:
        raise InvitationError("Ese correo pertenece a una cuenta interna de NautilusTech.")
    if user is None:
        validate_password(password or "", user=User(email=inv.email, full_name=full_name))
        user = User.objects.create_user(email=inv.email, password=password, full_name=full_name.strip())
    with context.system_context(tenant_id=inv.tenant_id):
        membership, _ = Membership.all_objects.get_or_create(
            tenant_id=inv.tenant_id, user=user, defaults={"status": MembershipStatus.ACTIVE, "invited_by": inv.invited_by}
        )
        for role in inv.roles:
            MembershipRole.all_objects.get_or_create(tenant_id=inv.tenant_id, membership=membership, role=role)
        inv.used_at = timezone.now()
        inv.save(update_fields=["used_at", "updated_at", "version"])
        audit.record(
            category=Category.PERMISSION,
            action="Invitación aceptada",
            request=request,
            actor=user,
            tenant_id=inv.tenant_id,
            scope=Scope.TENANT,
            obj=membership,
            changes={"roles": inv.roles},
        )
    return user


@transaction.atomic
def set_roles(*, membership: Membership, roles: set[str], actor, actor_roles: set[str], request=None) -> None:
    from .permissions import assignable_roles

    current = set(MembershipRole.objects.filter(membership=membership).values_list("role", flat=True))
    allowed = assignable_roles(actor_roles)
    touched = current ^ roles
    if not roles:
        raise InvitationError("La persona debe conservar al menos un rol.")
    if touched - allowed:
        raise InvitationError("No puedes asignar ni quitar ese rol.")
    if membership.user_id == actor.pk and Role.OWNER in current and Role.OWNER not in roles:
        raise InvitationError("No puedes quitarte el rol Dueño a ti mismo.")
    MembershipRole.objects.filter(membership=membership, role__in=current - roles).delete()
    for role in roles - current:
        MembershipRole.objects.create(membership=membership, role=role)
    membership.save(update_fields=["updated_at", "version"])
    audit.record(
        category=Category.PERMISSION,
        action="Cambio de roles",
        request=request,
        actor=actor,
        tenant_id=membership.tenant_id,
        scope=Scope.TENANT,
        obj=membership,
        changes={"anterior": sorted(current), "nuevo": sorted(roles)},
    )
