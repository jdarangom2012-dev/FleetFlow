from functools import wraps

from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.models import MFA_REQUIRED_ROLES
from apps.accounts.permissions import can, roles_in
from apps.core import context
from apps.licensing import services as licensing
from apps.licensing.models import OPERATIVE_STATUSES

SESSION_TENANT = "ff_tenant_id"
SESSION_MFA_OK = "ff_mfa_ok"


def panel_login_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect(f"/app/ingresar/?next={request.path}")
        if user.is_staff:
            return HttpResponseForbidden("Las cuentas de NautilusTech usan la consola de plataforma, no el panel de empresas.")
        if TOTPDevice.objects.filter(user=user, confirmed=True).exists() and not request.session.get(SESSION_MFA_OK):
            return redirect("panel:mfa-verify")
        if user.must_change_password and request.resolver_match.url_name not in ("password-change", "logout"):
            messages.warning(request, "Tu contraseña es temporal. Crea la tuya para continuar.")
            return redirect("panel:password-change")
        return view(request, *args, **kwargs)

    return wrapper


def tenant_required(action: str | None = None, module: str | None = None, write: bool = False, read_if=None):
    """Valida la empresa activa de la sesión y fija el contexto de BD (RLS).

    Orden de la matriz RBAC: membresía → suscripción (escrituras) → módulo → rol.
    `read_if`: si la empresa perdió el módulo pero hay datos, se permite consultarlos (nunca escribir).
    """

    def decorator(view):
        @wraps(view)
        @panel_login_required
        def wrapper(request, *args, **kwargs):
            tenant_id = request.session.get(SESSION_TENANT)
            if not tenant_id:
                return redirect("panel:select-tenant")
            roles = roles_in(request.user, tenant_id)
            if not roles:
                request.session.pop(SESSION_TENANT, None)
                messages.error(request, "Ya no tienes acceso a esa empresa.")
                return redirect("panel:select-tenant")
            context.set_context(tenant_id=tenant_id, user_id=request.user.pk, scope="tenant")
            if roles & MFA_REQUIRED_ROLES and not TOTPDevice.objects.filter(user=request.user, confirmed=True).exists():
                if request.resolver_match.url_name not in ("mfa-setup", "logout"):
                    messages.warning(request, "Tu rol requiere verificación en dos pasos. Configúrala para continuar.")
                    return redirect("panel:mfa-setup")
            ent = licensing.entitlements(tenant_id)
            request.tenant_id = tenant_id
            request.roles = roles
            request.entitlements = ent
            request.subscription_operative = bool(ent and ent.subscription_status in OPERATIVE_STATUSES)
            request.module_readonly = False
            if write and request.method == "POST" and not request.subscription_operative:
                messages.error(request, "La suscripción no está activa: puedes consultar y exportar; tus datos se conservan.")
                return redirect(request.path)
            if action and not can(roles, action):
                return render_403(request, "Tu rol no permite ver esta sección.")
            if module and not (ent and module in ent.modules):
                if request.method not in ("GET", "HEAD") or read_if is None or not read_if():
                    return render_403(request, module_message(module), title="No incluido en tu plan", plan=True)
                request.module_readonly, request.subscription_operative = True, False
                messages.warning(request, "Solo lectura: " + module_message(module) + " Lo que ya registraste se conserva.")
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def module_message(module: str) -> str:
    plans = licensing.plans_with(module)
    if not plans:
        return "Esta función no está incluida en tu plan."
    return f"Esta función está disponible desde el plan {plans[0].name}."


def render_403(request, message, title="Sin acceso", plan=False):
    from django.shortcuts import render

    return render(request, "panel/403.html", {"message": message, "title": title, "plan": plan}, status=403)
