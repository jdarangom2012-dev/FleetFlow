import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.ids import uuid7
from apps.core.models import TenantScopedModel


class Role(models.TextChoices):
    OWNER = "OWNER", "Dueño"
    ADMIN = "ADMIN", "Administrador"
    DISPATCHER = "DISPATCHER", "Despachador"
    FINANCE = "FINANCE", "Financiero"
    DRIVER = "DRIVER", "Conductor"
    AUDITOR = "AUDITOR", "Auditor"


MFA_REQUIRED_ROLES = {Role.OWNER, Role.ADMIN, Role.FINANCE}


def mfa_required_for(roles) -> bool:
    """Las empresas la exigen solo si COMPANY_MFA_REQUIRED está activo. Quien la activó la usa siempre."""
    return settings.COMPANY_MFA_REQUIRED and bool(set(roles) & MFA_REQUIRED_ROLES)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email and not extra.get("username"):
            raise ValueError("El correo o el usuario es obligatorio")
        user = self.model(email=self.normalize_email(email).lower() if email else None, **extra)
        user.set_password(password)
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        """Superadministrador NautilusTech (cuenta de plataforma, sin membresías)."""
        extra.update(is_staff=True, is_superuser=True)
        return self._create(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Identidad única por correo o por usuario.

    El correo es opcional para quien la empresa crea sin correo (por ejemplo, conductores): entra con su usuario.

    `is_staff`/`is_superuser` solo para personal NautilusTech. Un staff nunca tiene
    membresías de empresa (restricción en BD, ver migración 0002).
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    email = models.EmailField("correo", max_length=254, unique=True, null=True, blank=True)
    username = models.CharField(
        "usuario",
        max_length=30,
        unique=True,
        null=True,
        blank=True,
        validators=[RegexValidator(r"^[a-z0-9][a-z0-9._-]{2,29}$", "De 3 a 30: letras minúsculas, números, punto, guion o guion bajo.")],
        help_text="Opcional. Sirve para ingresar en lugar del correo.",
    )
    full_name = models.CharField("nombre completo", max_length=150, blank=True)
    must_change_password = models.BooleanField(
        "debe cambiar la contraseña", default=False, help_text="Contraseña temporal asignada por NautilusTech."
    )
    is_active = models.BooleanField("activo", default=True)
    is_staff = models.BooleanField(
        "personal NautilusTech",
        default=False,
        help_text="Solo cuentas internas. Permite entrar a la consola de superadministración.",
    )
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        constraints = [
            models.CheckConstraint(condition=models.Q(email=Lower("email")), name="accounts_user_email_lowercase"),
            models.CheckConstraint(
                condition=models.Q(is_superuser=False) | models.Q(is_staff=True), name="accounts_user_superuser_is_staff"
            ),
            models.CheckConstraint(
                condition=models.Q(email__isnull=False) | models.Q(username__isnull=False), name="accounts_user_email_or_username"
            ),
            models.CheckConstraint(condition=~models.Q(email=""), name="accounts_user_email_not_blank"),
        ]

    def __str__(self):
        return self.email or self.username or ""

    @property
    def login_name(self) -> str:
        """Lo que la persona escribe para ingresar: el usuario si lo tiene, si no el correo."""
        return self.username or self.email or ""

    def clean(self):
        self.email = (self.email or "").strip().lower() or None
        self.username = (self.username or "").strip().lower() or None
        if not (self.email or self.username):
            raise ValidationError("La cuenta necesita un usuario o un correo.")


class StaffUser(User):
    """Vista de la consola solo para cuentas de personal NautilusTech."""

    class Meta:
        proxy = True
        verbose_name = "personal NautilusTech"
        verbose_name_plural = "personal NautilusTech"


class MembershipStatus(models.TextChoices):
    INVITED = "INVITADA", "Invitada"
    ACTIVE = "ACTIVA", "Activa"
    SUSPENDED = "SUSPENDIDA", "Suspendida"


class Membership(TenantScopedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships")
    status = models.CharField(max_length=12, choices=MembershipStatus.choices, default=MembershipStatus.ACTIVE)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "membresía"
        verbose_name_plural = "membresías"
        constraints = [models.UniqueConstraint(fields=["tenant", "user"], name="accounts_membership_tenant_user_uniq")]

    def __str__(self):
        return f"{self.user_id} @ {self.tenant_id}"

    @property
    def role_codes(self) -> set[str]:
        return {r.role for r in MembershipRole.all_objects.filter(membership_id=self.id)}


class MembershipRole(TenantScopedModel):
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="roles")
    role = models.CharField(max_length=12, choices=Role.choices)

    class Meta:
        verbose_name = "rol"
        verbose_name_plural = "roles"
        constraints = [models.UniqueConstraint(fields=["membership", "role"], name="accounts_membershiprole_uniq")]


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class InvitationKind(models.TextChoices):
    INITIAL_OWNER = "OWNER_INICIAL", "Enviada por NautilusTech"
    USER = "USUARIO", "Usuario de la empresa"


class Invitation(TenantScopedModel):
    """Única vía de alta: no existe registro público. Se guarda solo el hash del enlace."""

    email = models.EmailField("correo", help_text="Recibirá un enlace de un solo uso que expira en 72 horas.")
    roles = ArrayField(models.CharField(max_length=12, choices=Role.choices), default=list)
    kind = models.CharField(max_length=14, choices=InvitationKind.choices, default=InvitationKind.USER)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField(editable=False)
    used_at = models.DateTimeField(null=True, blank=True, editable=False)
    revoked_at = models.DateTimeField(null=True, blank=True, editable=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "invitación"
        verbose_name_plural = "invitaciones"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} ({self.get_kind_display()})"

    def issue_token(self) -> str:
        """Genera el enlace secreto; devuelve el valor en claro una sola vez."""
        raw = secrets.token_urlsafe(32)
        self.token_hash = hash_token(raw)
        self.expires_at = timezone.now() + timedelta(hours=settings.INVITATION_TTL_HOURS)
        return raw

    @property
    def is_usable(self) -> bool:
        return self.used_at is None and self.revoked_at is None and self.expires_at > timezone.now()

    @property
    def status_label(self) -> str:
        if self.used_at:
            return "Usada"
        if self.revoked_at:
            return "Revocada"
        if self.expires_at <= timezone.now():
            return "Vencida"
        return "Pendiente"

    def clean(self):
        self.email = (self.email or "").strip().lower()
        if not self.roles:
            raise ValidationError({"roles": "Selecciona al menos un rol."})


class SupportAccessGrant(TenantScopedModel):
    """Acceso temporal de solo lectura que el Dueño concede al personal de soporte."""

    staff_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField("motivo", max_length=300)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "acceso de soporte"
        verbose_name_plural = "accesos de soporte"
        ordering = ["-starts_at"]

    @property
    def is_active(self) -> bool:
        now = timezone.now()
        return self.revoked_at is None and self.starts_at <= now < self.expires_at

    @property
    def status_label(self) -> str:
        if self.revoked_at:
            return "Revocado"
        return "Vigente" if self.is_active else "Vencido"
