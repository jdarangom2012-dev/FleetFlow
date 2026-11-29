"""Datos FICTICIOS para desarrollo y capturas del manual. Prohibido en producción.

Crea personal NautilusTech, tres empresas ficticias (una suspendida) y usuarios de ejemplo.
Las credenciales se generan al azar y se guardan en `backend/.demo/credenciales.txt`
(carpeta ignorada por Git). Nunca usar datos reales.
"""

import secrets
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.models import Membership, MembershipRole, User
from apps.core import context
from apps.licensing import services as licensing
from apps.licensing.models import Plan, Subscription, SubscriptionStatus
from apps.tenancy.models import Tenant, TenantSettings

EMPRESAS = [
    ("Transportes Ejemplo S.A.S.", "PROFESIONAL", 25, SubscriptionStatus.ACTIVE, 365),
    ("Rutas Demo Ltda.", "ESENCIAL", 5, SubscriptionStatus.TRIAL, 30),
    ("Viajes Ficticios S.A.S.", "INTELIGENTE", 30, SubscriptionStatus.SUSPENDED, 200),
]


class Command(BaseCommand):
    help = "Carga datos ficticios de desarrollo (no usar en producción)."

    def handle(self, *args, **opts):
        if getattr(settings, "FF_ENVIRONMENT", "") == "production":
            raise CommandError("Comando prohibido en producción.")
        lines = []

        def password():
            return secrets.token_urlsafe(14)

        def staff(email, superuser):
            pw = password()
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email=email, password=pw, full_name="Demo NautilusTech", is_staff=True, is_superuser=superuser
                )
            else:
                user.set_password(pw)
                user.save()
            dev, _ = TOTPDevice.objects.get_or_create(user=user, name="Autenticador", defaults={"confirmed": True})
            lines.append(f"STAFF {email} | {pw} | {dev.config_url}")
            return user

        admin = staff("superadmin@nautilustech.test", True)
        staff("soporte@nautilustech.test", False)

        for name, plan, max_v, status, days in EMPRESAS:
            with context.system_context():
                tenant, created = Tenant.objects.get_or_create(name=name, defaults={"created_by": admin})
                TenantSettings.objects.get_or_create(tenant=tenant)
            if created:
                with context.platform_context(user_id=admin.pk):
                    sub = Subscription(
                        tenant=tenant,
                        plan=Plan.objects.get(code=plan),
                        status=status,
                        max_vehicles=max_v,
                        starts_at=date.today() - timedelta(days=10),
                        ends_at=date.today() + timedelta(days=days),
                    )
                    licensing.save_subscription(sub, actor=admin, reason="Datos de demostración")
        tenant = Tenant.objects.none()
        with context.system_context():
            tenant = Tenant.objects.get(name=EMPRESAS[0][0])
            suspended = Tenant.objects.get(name=EMPRESAS[2][0])

        def member(email, t, roles, mfa=False):
            pw = password()
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(email=email, password=pw, full_name="Persona Ficticia")
            else:
                user.set_password(pw)
                user.save()
            with context.system_context(tenant_id=t.id):
                m, _ = Membership.all_objects.get_or_create(tenant=t, user=user)
                for r in roles:
                    MembershipRole.all_objects.get_or_create(tenant=t, membership=m, role=r)
            extra = ""
            if mfa:
                dev, _ = TOTPDevice.objects.get_or_create(user=user, name="Autenticador", defaults={"confirmed": True})
                extra = f" | {dev.config_url}"
            lines.append(f"EMPRESA {t.name} | {email} | {pw} | {','.join(roles)}{extra}")

        member("dueno@transportes-ejemplo.test", tenant, ["OWNER"], mfa=True)
        member("conductor@transportes-ejemplo.test", tenant, ["DRIVER"])
        member("auditor@transportes-ejemplo.test", tenant, ["AUDITOR"])
        member("conductor@viajes-ficticios.test", suspended, ["DRIVER"])

        out = settings.BASE_DIR / ".demo"
        out.mkdir(exist_ok=True)
        Path(out / "credenciales.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Datos ficticios listos. Credenciales en {out / 'credenciales.txt'} (ignorado por Git)."))
