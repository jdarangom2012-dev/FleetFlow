import base64
from datetime import timedelta
from io import BytesIO

import qrcode
import qrcode.image.svg
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import members, passwords
from apps.accounts import services as account_services
from apps.accounts.backends import canonical
from apps.accounts.models import Invitation, InvitationKind, Membership, MembershipRole, MembershipStatus, SupportAccessGrant, User
from apps.accounts.permissions import assignable_roles, can
from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import context, ratelimit
from apps.tenancy.models import TenantSettings

from . import forms
from .decorators import SESSION_MFA_OK, SESSION_TENANT, panel_login_required, tenant_required


def _safe_next(request, default="panel:dashboard"):
    nxt = request.GET.get("next") or request.POST.get("next") or ""
    return nxt if nxt.startswith("/app/") and "//" not in nxt else default


@require_http_methods(["GET", "POST"])
def login_view(request):
    form = forms.LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = canonical(form.cleaned_data["email"])
        ip = ratelimit.client_ip(request)
        if ratelimit.is_locked("panel", email, ip):
            form.add_error(None, "Demasiados intentos. Espera 15 minutos e inténtalo de nuevo.")
        else:
            user = authenticate(request, username=email, password=form.cleaned_data["password"])
            if user is None or user.is_staff or not user.is_active:
                ratelimit.register_failure("panel", email, ip)
                form.add_error(None, "Usuario, correo o contraseña no válidos.")
            else:
                ratelimit.reset("panel", email, ip)
                login(request, user)
                request.session[SESSION_MFA_OK] = False
                if TOTPDevice.objects.filter(user=user, confirmed=True).exists():
                    return redirect("panel:mfa-verify")
                request.session[SESSION_MFA_OK] = True
                return redirect(_safe_next(request, "panel:select-tenant"))
    return render(request, "panel/login.html", {"form": form, "next": request.GET.get("next", "")})


@require_http_methods(["GET", "POST"])
def mfa_verify(request):
    if not request.user.is_authenticated or request.user.is_staff:
        return redirect("panel:login")
    form = forms.OtpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ip = ratelimit.client_ip(request)
        key = str(request.user.pk)
        if ratelimit.is_locked("panel-mfa", key, ip):
            form.add_error(None, "Demasiados intentos. Espera 15 minutos.")
        else:
            for device in TOTPDevice.objects.filter(user=request.user, confirmed=True):
                if device.verify_token(form.cleaned_data["code"]):
                    otp_login(request, device)
                    ratelimit.reset("panel-mfa", key, ip)
                    request.session[SESSION_MFA_OK] = True
                    return redirect("panel:select-tenant")
            ratelimit.register_failure("panel-mfa", key, ip)
            form.add_error("code", "Código no válido.")
    return render(request, "panel/mfa_verify.html", {"form": form})


@panel_login_required
def logout_view(request):
    logout(request)
    messages.info(request, "Sesión cerrada.")
    return redirect("panel:login")


@panel_login_required
def select_tenant(request):
    memberships = list(
        Membership.all_objects.filter(user_id=request.user.pk, status=MembershipStatus.ACTIVE)
        .select_related("tenant")
        .order_by("tenant__name")
    )
    if request.method == "POST":
        chosen = request.POST.get("tenant_id")
        match = next((m for m in memberships if str(m.tenant_id) == chosen), None)
        if match:
            request.session[SESSION_TENANT] = chosen
            request.session["ff_tenant_name"] = match.tenant.name
            return redirect("panel:dashboard")
        messages.error(request, "No tienes acceso a esa empresa.")
    if len(memberships) == 1 and request.method == "GET":
        request.session[SESSION_TENANT] = str(memberships[0].tenant_id)
        request.session["ff_tenant_name"] = memberships[0].tenant.name
        return redirect("panel:dashboard")
    rows = []
    for m in memberships:
        roles = MembershipRole.all_objects.filter(membership_id=m.id).values_list("role", flat=True)
        rows.append({"tenant": m.tenant, "roles": [dict(MembershipRole._meta.get_field("role").choices)[r] for r in roles]})
    return render(request, "panel/select_tenant.html", {"rows": rows})


@tenant_required(action="subscription.view")
def subscription(request):
    form = forms.ChangeRequestForm(request.POST or None)
    if request.method == "POST":
        if not can(request.roles, "subscription.request_change"):
            messages.error(request, "Solo el Dueño puede solicitar cambios.")
        elif form.is_valid():
            audit.record(
                category=Category.SUBSCRIPTION,
                action="Solicitud de cambio de suscripción",
                request=request,
                tenant_id=request.tenant_id,
                scope=Scope.PLATFORM,
                reason=form.cleaned_data["message"],
            )
            messages.success(request, "Solicitud enviada a NautilusTech. No cambia nada hasta que la apliquen.")
            return redirect("panel:subscription")
    from apps.billing import services as billing
    from apps.billing.models import BillingPeriod
    from apps.licensing.models import Module
    from apps.licensing.services import current_subscription, plans_with

    modules = {m.code: m for m in Module.objects.all()}
    ent = request.entitlements
    sub = current_subscription(request.tenant_id)
    can_bill = can(request.roles, "billing.view")
    periods = [
        {"p": p, "paid": billing.paid_amount(p), "balance": billing.balance(p)}
        for p in (BillingPeriod.objects.filter(tenant_id=request.tenant_id)[:12] if can_bill else [])
    ]
    return render(
        request,
        "panel/subscription.html",
        {
            "form": form,
            "included": [modules[c] for c in (ent.modules if ent else []) if c in modules],
            "excluded": [
                {"m": m, "plan": next((p.name for p in plans_with(c)), "")} for c, m in modules.items() if not ent or c not in ent.modules
            ],
            "quote": billing.quote(sub) if sub else None,
            "sub": sub,
            "periods": periods,
            "can_bill": can_bill,
            "can_request": can(request.roles, "subscription.request_change"),
        },
    )


def _driver_choices():
    from apps.fleet.models import Driver

    return [(str(d.pk), d.full_name) for d in Driver.objects.filter(user__isnull=True, deleted_at__isnull=True).order_by("full_name")]


def _access_message(request, user, password: str) -> dict:
    """Datos de acceso que se muestran UNA sola vez, con el mensaje listo para WhatsApp."""
    from urllib.parse import quote

    from apps.fleet.models import Driver
    from apps.tenancy.models import Tenant

    tenant_name = Tenant.objects.get(pk=request.tenant_id).name
    roles = set(MembershipRole.objects.filter(membership__user=user).values_list("role", flat=True))
    first = (user.full_name or "").split(" ")[0]
    lines = [f"Hola {first}, ya tienes acceso a FleetFlow AI de {tenant_name.rstrip('.')}.", ""]
    if "DRIVER" in roles:
        app = settings.APP_DOWNLOAD_URL or "te la enviamos en un mensaje aparte"
        lines += [f"1. Instala la app FleetFlow: {app}", "2. Ábrela e ingresa con:"]
    else:
        lines += [f"Ingresa desde el navegador: {request.build_absolute_uri('/app/')}", "Con estos datos:"]
    lines += [f"Usuario: {user.login_name}", f"Contraseña temporal: {password}", ""]
    lines += ["Al entrar te pedirá crear tu propia contraseña. No compartas estos datos con nadie."]
    text = "\n".join(lines)
    phone = Driver.objects.filter(user=user, deleted_at__isnull=True).values_list("phone", flat=True).first() or ""
    phone = phone or request.POST.get("phone", "")
    number = members.whatsapp_number(phone)
    return {
        "name": user.full_name,
        "login": user.login_name,
        "password": password,
        "text": text,
        "whatsapp_url": f"https://wa.me/{number}?text={quote(text)}",
        "has_number": bool(number),
    }


def _create_form(request, data, allowed):
    return forms.CreateMemberForm(
        data, auto_id="crear_%s", allowed_roles=allowed & members.COMPANY_CREATABLE_ROLES, driver_choices=_driver_choices()
    )


def _users_page(request, *, form=None, invite_form=None, created=None, show_invite=False):
    allowed = assignable_roles(request.roles)
    members_qs = Membership.objects.select_related("user").prefetch_related("roles").order_by("user__full_name", "user__username")
    rows = []
    for m in members_qs:
        rows.append(
            {
                "m": m,
                "can_reset": m.user_id != request.user.pk and members.can_reset(m),
                "can_edit": members.can_manage_member(m, request.user),
            }
        )
    ctx = {
        "form": form or _create_form(request, None, allowed),
        "invite_form": invite_form or forms.InviteForm(allowed_roles=allowed),
        "rows": rows,
        "invitations": Invitation.objects.filter(used_at__isnull=True).order_by("-created_at")[:50],
        "created": created,
        "show_invite": show_invite,
        "can_manage": can(request.roles, "users.invite") and request.subscription_operative,
    }
    template = "panel/partials/users_body.html" if request.htmx else "panel/users.html"
    resp = render(request, template, ctx)
    if created:
        resp["Cache-Control"] = "no-store"  # la contraseña temporal no se guarda en el navegador ni en proxies
    return resp


def _write_blocked(request) -> bool:
    if not request.subscription_operative:
        messages.error(request, "La suscripción está suspendida: no se pueden agregar personas.")
        return True
    if not can(request.roles, "users.invite"):
        messages.error(request, "Tu rol no permite agregar personas.")
        return True
    return False


@tenant_required(action="users.view")
def users(request):
    allowed = assignable_roles(request.roles)
    if request.method != "POST":
        return _users_page(request)
    if request.POST.get("action") == "invite" or ("full_name" not in request.POST and "email" in request.POST):
        invite_form = forms.InviteForm(request.POST, allowed_roles=allowed)
        if not _write_blocked(request) and invite_form.is_valid():
            try:
                account_services.create_invitation(
                    tenant_id=request.tenant_id,
                    email=invite_form.cleaned_data["email"],
                    roles=invite_form.cleaned_data["roles"],
                    invited_by=request.user,
                    request=request,
                )
                messages.success(request, f"Invitación enviada a {invite_form.cleaned_data['email']}.")
                if not request.htmx:
                    return redirect("panel:users")
                return _users_page(request)
            except account_services.InvitationError as exc:
                invite_form.add_error("email", str(exc))
        return _users_page(request, invite_form=invite_form, show_invite=True)
    form = _create_form(request, request.POST, allowed)
    if not _write_blocked(request) and form.is_valid():
        from apps.fleet.models import Driver

        data = form.cleaned_data
        driver = Driver.objects.filter(pk=data["driver"]).first() if data.get("driver") else None
        try:
            with transaction.atomic():
                user, password = members.create_member(
                    tenant_id=request.tenant_id,
                    full_name=data["full_name"],
                    username=data["username"],
                    email=data["email"],
                    phone=data["phone"].strip(),
                    document_last4=data.get("document_last4") or "",
                    roles=data["roles"],
                    driver=driver,
                    actor=request.user,
                    request=request,
                )
        except members.MemberError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, f"{user.full_name} ya tiene cuenta. Envíale sus datos de acceso.")
            return _users_page(request, created=_access_message(request, user, password))
    return _users_page(request, form=form)


@require_POST
@tenant_required(action="users.invite", write=True)
def reset_member_password(request, pk):
    membership = Membership.objects.select_related("user").filter(pk=pk).first()
    if membership is None:
        messages.error(request, "Esa persona no pertenece a la empresa.")
        return _users_page(request)
    try:
        password = members.reset_password(membership=membership, actor=request.user, request=request)
    except members.MemberError as exc:
        messages.error(request, str(exc))
        return _users_page(request)
    messages.success(request, f"Nueva contraseña temporal para {membership.user.full_name or membership.user.login_name}.")
    return _users_page(request, created=_access_message(request, membership.user, password))


@tenant_required(action="users.change_roles", write=True)
def edit_member(request, pk):
    membership = get_object_or_404(Membership.objects.select_related("user"), pk=pk)
    if not members.can_manage_member(membership, request.user):
        messages.error(request, "No puedes modificar a esta persona. Los Dueños y Administradores los gestiona NautilusTech.")
        return redirect("panel:users")
    identity = members.can_edit_identity(membership)
    initial = {
        "full_name": membership.user.full_name,
        "username": membership.user.username or "",
        "email": membership.user.email or "",
        "roles": sorted(membership.role_codes),
        "status": membership.status if membership.status != "INVITADA" else "ACTIVA",
    }
    form = forms.EditMemberForm(request.POST or None, initial=initial, allowed_roles=members.COMPANY_CREATABLE_ROLES, identity=identity)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            members.update_member(
                membership=membership,
                actor=request.user,
                roles=d["roles"],
                status=d["status"],
                full_name=d.get("full_name") if identity else None,
                username=d.get("username"),
                email=d.get("email"),
                request=request,
            )
            messages.success(
                request, f"{d.get('full_name') or membership.user.full_name or membership.user.login_name}: cambios guardados."
            )
            return redirect("panel:users")
        except members.MemberError as exc:
            form.add_error(None, str(exc))
    title = f"Editar a {membership.user.full_name or membership.user.login_name}"
    note = "" if identity else "Esta persona también trabaja con otra empresa en FleetFlow: aquí solo cambias sus roles y su estado."
    return render(request, "panel/edit_form.html", {"form": form, "title": title, "note": note, "back_url": reverse("panel:users")})


@require_POST
@tenant_required(action="users.suspend", write=True)
def remove_member(request, pk):
    membership = get_object_or_404(Membership.objects.select_related("user"), pk=pk)
    name = membership.user.full_name or membership.user.login_name
    try:
        members.remove_member(membership=membership, actor=request.user, request=request)
        messages.success(request, f"{name} ya no tiene acceso a la empresa. Su historial se conserva.")
    except members.MemberError as exc:
        messages.error(request, str(exc))
    return redirect("panel:users")


@require_POST
@tenant_required(action="users.invite", write=True)
def revoke_invitation(request, pk):
    inv = Invitation.objects.filter(pk=pk, kind=InvitationKind.USER).first()  # las de NautilusTech no las revoca la empresa
    if inv and inv.used_at is None and inv.revoked_at is None:
        inv.revoked_at = timezone.now()
        inv.save(update_fields=["revoked_at", "updated_at", "version"])
        audit.record(
            category=Category.PERMISSION,
            action="Invitación revocada",
            request=request,
            tenant_id=request.tenant_id,
            scope=Scope.TENANT,
            obj=inv,
        )
        messages.success(request, f"Invitación a {inv.email} revocada.")
    return redirect("panel:users")


@tenant_required(action="support_access.view")
def support_access(request):
    form = forms.SupportGrantForm(request.POST or None)
    if request.method == "POST":
        if not can(request.roles, "support_access.grant"):
            messages.error(request, "Solo el Dueño concede acceso de soporte.")
        elif form.is_valid():
            staff = User.objects.filter(email=form.cleaned_data["staff_email"].lower(), is_staff=True, is_active=True).first()
            if staff is None:
                form.add_error("staff_email", "No corresponde a una cuenta de soporte de NautilusTech.")
            else:
                grant = SupportAccessGrant.objects.create(
                    staff_user=staff,
                    granted_by=request.user,
                    reason=form.cleaned_data["reason"],
                    expires_at=timezone.now() + timedelta(hours=form.cleaned_data["hours"]),
                )
                audit.record(
                    category=Category.SUPPORT_ACCESS,
                    action="Acceso de soporte concedido",
                    request=request,
                    tenant_id=request.tenant_id,
                    scope=Scope.PLATFORM,
                    obj=grant,
                    reason=grant.reason,
                )
                messages.success(request, "Acceso concedido. Puedes revocarlo cuando quieras.")
                return redirect("panel:support-access")
    grants = SupportAccessGrant.objects.select_related("staff_user").order_by("-starts_at")
    return render(
        request, "panel/support_access.html", {"form": form, "grants": grants, "can_grant": can(request.roles, "support_access.grant")}
    )


@require_POST
@tenant_required(action="support_access.grant")
def revoke_support_access(request, pk):
    grant = SupportAccessGrant.objects.filter(pk=pk).first()
    if grant and grant.revoked_at is None:
        grant.revoked_at = timezone.now()
        grant.save(update_fields=["revoked_at", "updated_at", "version"])
        audit.record(
            category=Category.SUPPORT_ACCESS,
            action="Acceso de soporte revocado",
            request=request,
            tenant_id=request.tenant_id,
            scope=Scope.PLATFORM,
            obj=grant,
        )
        messages.success(request, "Acceso de soporte revocado.")
    return redirect("panel:support-access")


@tenant_required()
def settings_view(request):
    obj = TenantSettings.objects.get(tenant_id=request.tenant_id)
    can_edit = can(request.roles, "tenant_settings.edit")
    form = forms.TenantSettingsForm(request.POST or None, instance=obj)
    if not can_edit:
        for f in form.fields.values():
            f.disabled = True
    if request.method == "POST" and can_edit and request.subscription_operative and form.is_valid():
        form.save()
        audit.record(
            category=Category.DATA,
            action="Configuración de empresa editada",
            request=request,
            tenant_id=request.tenant_id,
            scope=Scope.TENANT,
            obj=obj,
            changes={"campos": form.changed_data},
        )
        messages.success(request, "Configuración guardada.")
        return redirect("panel:settings")
    return render(request, "panel/settings.html", {"form": form, "can_edit": can_edit})


@tenant_required(action="devices.view")
def devices(request):
    """Último estado REPORTADO por cada dispositivo: el servidor no conoce pendientes nuevos de un equipo sin red."""
    from apps.sync.models import Device

    if request.method == "POST":
        if not can(request.roles, "devices.revoke"):
            messages.error(request, "Tu rol no permite revocar dispositivos.")
        else:
            device = Device.objects.filter(pk=request.POST.get("device_id")).first()
            if device and device.revoked_at is None:
                device.revoked_at = timezone.now()
                device.save(update_fields=["revoked_at", "updated_at", "version"])
                audit.record(
                    category=Category.PERMISSION,
                    action="Dispositivo revocado",
                    request=request,
                    tenant_id=request.tenant_id,
                    scope=Scope.TENANT,
                    obj=device,
                )
                messages.success(request, "Dispositivo revocado: ya no podrá sincronizar.")
        return redirect("panel:devices")
    rows = Device.objects.select_related("user").order_by("-last_sync_at")
    return render(
        request, "panel/devices.html", {"devices": rows, "can_revoke": can(request.roles, "devices.revoke"), "now": timezone.now()}
    )


def _mfa_disable(request):
    """Ya está activa: permite quitarla con la contraseña y un código, salvo que la empresa deba usarla."""
    form = forms.DisableMfaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ip, key = ratelimit.client_ip(request), str(request.user.pk)
        if settings.COMPANY_MFA_REQUIRED:
            form.add_error(None, "La verificación en dos pasos es obligatoria.")
        elif ratelimit.is_locked("panel-mfa", key, ip):
            form.add_error(None, "Demasiados intentos. Espera 15 minutos.")
        elif not request.user.check_password(form.cleaned_data["current"]) or not any(
            d.verify_token(form.cleaned_data["code"]) for d in TOTPDevice.objects.filter(user=request.user, confirmed=True)
        ):
            ratelimit.register_failure("panel-mfa", key, ip)
            form.add_error(None, "Contraseña o código no válidos.")
        else:
            passwords.remove_mfa(request.user, actor=request.user, request=request)
            messages.success(request, "Verificación en dos pasos desactivada. Tu cuenta queda protegida solo por la contraseña.")
            return redirect("panel:dashboard")
    return render(
        request,
        "panel/password_form.html",
        {
            "form": form,
            "title": "Verificación en dos pasos",
            "email": request.user.login_name,
            "button": "Desactivar",
            "note": "Está activa.",
        },
    )


@panel_login_required
def mfa_setup(request):
    if TOTPDevice.objects.filter(user=request.user, confirmed=True).exists():
        return _mfa_disable(request)
    device = TOTPDevice.objects.filter(user=request.user, confirmed=False).first() or TOTPDevice.objects.create(
        user=request.user, name="Autenticador", confirmed=False
    )
    form = forms.OtpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if device.verify_token(form.cleaned_data["code"]):
            device.confirmed = True
            device.save()
            otp_login(request, device)
            request.session[SESSION_MFA_OK] = True
            audit.record(category=Category.AUTH, action="MFA activado", request=request, scope=Scope.TENANT)
            messages.success(request, "Verificación en dos pasos activada.")
            return redirect("panel:dashboard")
        form.add_error("code", "Código no válido. Revisa la hora de tu teléfono.")
    img = qrcode.make(device.config_url, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
    buf = BytesIO()
    img.save(buf)
    qr = "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()
    return render(request, "panel/mfa_setup.html", {"form": form, "qr": qr})


@require_http_methods(["GET", "POST"])
def accept_invitation(request, token):
    inv = account_services.find_invitation(token)
    if inv is None or not inv.is_usable:
        return render(request, "panel/invitation_invalid.html", status=410)
    existing = User.objects.filter(email=inv.email).exists()
    form = forms.AcceptInvitationForm(request.POST or None)
    if existing:
        form.fields["password"].required = False
        form.fields["password2"].required = False
        form.fields["full_name"].required = False
    if request.method == "POST" and form.is_valid():
        try:
            account_services.accept_invitation(
                raw_token=token,
                password=form.cleaned_data.get("password"),
                full_name=form.cleaned_data.get("full_name", ""),
                request=request,
            )
            messages.success(request, "Cuenta activada. Inicia sesión para continuar.")
            return redirect("panel:login")
        except ValidationError as exc:
            form.add_error("password", exc)
        except account_services.InvitationError as exc:
            form.add_error(None, str(exc))
    with context.system_context(tenant_id=inv.tenant_id):
        tenant_name = inv.tenant.name
    return render(request, "panel/accept_invitation.html", {"form": form, "inv": inv, "tenant_name": tenant_name, "existing": existing})


@require_http_methods(["GET", "POST"])
def password_forgot(request):
    """Responde siempre igual: no revela si el correo existe."""
    form = forms.ForgotPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email, ip = form.cleaned_data["email"].strip().lower(), ratelimit.client_ip(request)
        if not (ratelimit.is_locked("forgot", email, ip) or ratelimit.is_locked("forgot-ip", "", ip)):
            ratelimit.register_failure("forgot", email, ip)
            ratelimit.register_failure("forgot-ip", "", ip)
            user = User.objects.filter(email=email, is_active=True, is_staff=False).first()
            if user is not None:
                passwords.send_link(user, request=request)
        messages.success(request, "Si la cuenta existe, enviamos un enlace al correo. Vence en una hora.")
        return redirect("panel:login")
    return render(request, "panel/password_form.html", {"form": form, "title": "Olvidé mi contraseña", "button": "Enviar enlace"})


@require_http_methods(["GET", "POST"])
def password_reset(request, uid, token):
    user = passwords.find_user(uid, token)
    if user is None:
        return render(request, "panel/invitation_invalid.html", status=410)
    form = forms.NewPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            passwords.change(user, form.cleaned_data["password"], request=request)
            messages.success(request, "Contraseña cambiada. Inicia sesión con la nueva.")
            return redirect("panel:login")
        except ValidationError as exc:
            form.add_error("password", exc)
    resp = render(
        request, "panel/password_form.html", {"form": form, "title": "Crea tu contraseña", "email": user.login_name, "button": "Guardar"}
    )
    resp["Referrer-Policy"] = "same-origin"  # el enlace no sale del sitio; «no-referrer» rompería la verificación CSRF en HTTPS
    return resp


@panel_login_required
def password_change(request):
    form = forms.ChangePasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ip = ratelimit.client_ip(request)
        if ratelimit.is_locked("password", request.user.login_name, ip):
            form.add_error(None, "Demasiados intentos. Espera 15 minutos e inténtalo de nuevo.")
        elif not request.user.check_password(form.cleaned_data["current"]):
            ratelimit.register_failure("password", request.user.login_name, ip)
            form.add_error("current", "La contraseña actual no es correcta.")
        else:
            try:
                passwords.change(request.user, form.cleaned_data["password"], request=request)
                update_session_auth_hash(request, request.user)  # conserva esta sesión y cierra las demás
                ratelimit.reset("password", request.user.login_name, ip)
                messages.success(request, "Contraseña cambiada. Se cerraron tus otras sesiones y las del celular.")
                return redirect("panel:dashboard")
            except ValidationError as exc:
                form.add_error("password", exc)
    return render(
        request,
        "panel/password_form.html",
        {"form": form, "title": "Mi contraseña", "email": request.user.login_name, "button": "Cambiar contraseña", "mfa_link": True},
    )


def set_theme(request):
    """Guarda la preferencia de tema (claro/oscuro/automático) en una cookie."""
    theme = request.POST.get("theme") if request.method == "POST" else None
    resp = redirect(request.META.get("HTTP_REFERER") or "panel:dashboard")
    if theme in ("light", "dark", "auto"):
        resp.set_cookie("ff_theme", theme, max_age=60 * 60 * 24 * 365, samesite="Lax")
    return resp
