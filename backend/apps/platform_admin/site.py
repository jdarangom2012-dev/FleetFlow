"""Consola de superadministración NautilusTech (Django Admin + Jazzmin + MFA)."""

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django_otp.admin import OTPAdminSite
from django_otp.forms import OTPAuthenticationFormMixin

from apps.accounts.backends import canonical
from apps.core import ratelimit


class PlatformLoginForm(AdminAuthenticationForm, OTPAuthenticationFormMixin):
    otp_device = forms.CharField(required=False, widget=forms.HiddenInput)
    otp_token = forms.CharField(
        label="Código MFA",
        required=False,
        max_length=8,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )
    otp_challenge = forms.CharField(required=False, widget=forms.HiddenInput)

    error_messages = {
        **AdminAuthenticationForm.error_messages,
        "invalid_login": "Usuario, correo, contraseña o código no válidos.",
        "inactive": "Usuario, correo, contraseña o código no válidos.",
        "locked": "Demasiados intentos. Espera 15 minutos e inténtalo de nuevo.",
    }
    otp_error_messages = {
        **OTPAuthenticationFormMixin.otp_error_messages,
        "token_required": "Escribe el código de 6 dígitos de tu app autenticadora.",
        "invalid_token": "Usuario, correo, contraseña o código no válidos.",
        "n_failed_attempts": "Demasiados intentos con código incorrecto. Espera e inténtalo de nuevo.",
        "verification_not_allowed": "Correo, contraseña o código no válidos.",
    }

    def clean(self):
        email = canonical(self.data.get("username") or "")
        ip = ratelimit.client_ip(self.request) if self.request else ""
        if ratelimit.is_locked("platform", email, ip):
            raise forms.ValidationError(self.error_messages["locked"], code="locked")
        try:
            cleaned = super().clean()
            user = self.get_user()
            if user is None or not user.is_staff:
                raise forms.ValidationError(self.error_messages["invalid_login"], code="invalid_login")
            self._verify_totp(user)
        except forms.ValidationError:
            ratelimit.register_failure("platform", email, ip)
            raise
        ratelimit.reset("platform", email, ip)
        return cleaned

    def _verify_totp(self, user):
        """MFA obligatorio: valida el código contra los dispositivos TOTP confirmados del staff.
        django-otp guarda `user.otp_device` en la sesión al iniciar sesión."""
        from django_otp.plugins.otp_totp.models import TOTPDevice

        token = (self.cleaned_data.get("otp_token") or "").strip()
        if not token:
            raise forms.ValidationError(self.otp_error_messages["token_required"], code="token_required")
        for device in TOTPDevice.objects.filter(user=user, confirmed=True):
            if device.verify_token(token):
                user.otp_device = device
                return
        raise forms.ValidationError(self.otp_error_messages["invalid_token"], code="invalid_token")


class PlatformAdminSite(OTPAdminSite):
    site_header = "FleetFlow AI · Plataforma"
    site_title = "FleetFlow AI · Plataforma"
    index_title = "Consola de superadministración"
    login_form = PlatformLoginForm
    login_template = "admin/login.html"  # plantilla Jazzmin propia con campo MFA
    enable_nav_sidebar = False

    def has_permission(self, request):
        user = request.user
        return bool(user.is_active and user.is_staff and user.is_verified())

    def each_context(self, request):
        ctx = super().each_context(request)
        from django.conf import settings

        ctx["ff_environment"] = {"development": "DESARROLLO", "test": "PRUEBAS", "production": "PRODUCCIÓN"}.get(
            getattr(settings, "FF_ENVIRONMENT", "development"), "DESARROLLO"
        )
        return ctx

    def index(self, request, extra_context=None):
        from .admin import platform_index_context

        k = platform_index_context(request)
        extra_context = {
            **(extra_context or {}),
            "ff_kpis": [
                {
                    "label": "Empresas activas",
                    "value": k["kpi_active"],
                    "help": "Empresas en prueba, activas o con pago pendiente (operan con normalidad).",
                },
                {
                    "label": "Suspendidas o vencidas",
                    "value": k["kpi_suspended"],
                    "help": "Empresas en solo lectura. Sus datos y pendientes se conservan.",
                },
                {
                    "label": "Licencias contratadas",
                    "value": k["kpi_contracted"],
                    "help": "Suma de vehículos máximos contratados por todas las empresas.",
                },
                {"label": "Licencias en uso", "value": k["kpi_in_use"], "help": "Vehículos activos o en taller que ocupan cupo."},
                {"label": "Vencen en 30 días", "value": k["kpi_expiring"], "help": "Suscripciones cuya vigencia termina pronto."},
            ],
        }
        c = k["commercial"]
        if c:
            from .admin import cop

            extra_context["ff_commercial"] = c["by_plan"]
            extra_context["ff_commercial_kpis"] = [
                {
                    "label": "Ingreso mensual (MRR)",
                    "value": cop(c["mrr"]),
                    "help": "Valor mensual neto de empresas activas y con pago pendiente. Excluye pruebas; no son pagos recibidos.",
                },
                {"label": "Ingreso anual (ARR)", "value": cop(c["arr"]), "help": "MRR × 12."},
                {"label": "Recibido este mes", "value": cop(c["received"]), "help": "Pagos registrados este mes, sin los anulados."},
                {"label": "Por cobrar", "value": cop(c["pending"]), "help": "Saldo de periodos emitidos sin pagar."},
                {"label": "En prueba", "value": c["trial"], "help": f"{c['trials_ending']} terminan en 7 días. No suman al MRR."},
                {"label": "Pago pendiente", "value": c["past_due"], "help": "Operan con aviso hasta cumplir los días de gracia."},
                {
                    "label": "Costo externo del mes",
                    "value": cop(c["external_cost"]),
                    "help": "Costo estimado de IA y mapas según el consumo registrado.",
                },
            ]
        return super().index(request, extra_context)


site = PlatformAdminSite(name="admin")
