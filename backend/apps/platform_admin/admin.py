"""Modelos de PLATAFORMA en la consola. No se registra ningún modelo operativo de empresas
(servicios, gastos, archivos, GPS): decisión aprobada el 2026-11-29 (ADR-013)."""

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import passwords
from apps.accounts import services as account_services
from apps.accounts.models import (
    Invitation,
    InvitationKind,
    Membership,
    MembershipRole,
    MembershipStatus,
    Role,
    StaffUser,
    SupportAccessGrant,
    User,
)
from apps.audit import services as audit
from apps.audit.models import AuditEvent, Category
from apps.billing import services as billing
from apps.billing.models import (
    BillingPeriod,
    DiscountKind,
    DiscountRule,
    DiscountTier,
    Payment,
    Promotion,
    PromotionAssignment,
    UsageQuota,
    UsageRecord,
)
from apps.core import context
from apps.core.errors import BusinessError
from apps.licensing import services as licensing
from apps.licensing.models import (
    Module,
    Plan,
    PlanModule,
    PlanPrice,
    PlanStatus,
    PriceSource,
    Subscription,
    SubscriptionChange,
    SubscriptionStatus,
)
from apps.tenancy import services as tenancy_services
from apps.tenancy.models import Tenant

from .site import site

STATUS_CSS = {"ACTIVA": "success", "PRUEBA": "info", "PENDIENTE_PAGO": "warning", "VENCIDA": "danger", "SUSPENDIDA": "danger"}


def cop(value) -> str:
    return f"${value:,}".replace(",", ".") if value is not None else "—"


REASON_HELP = "Obligatorio. Se guarda con el valor anterior y el nuevo en el historial y la auditoría."


class PlatformPermissionsMixin:
    """Superadministrador: lectura y escritura. Soporte (staff no superusuario): solo lectura."""

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_staff

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False  # nada se borra desde la consola


class ReadOnlyMixin(PlatformPermissionsMixin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


def usage_by_tenant() -> dict:
    with connection.cursor() as cur:
        cur.execute("SELECT tenant_id, active_users, vehicles_in_use FROM ff_platform_tenant_usage()")
        return {row[0]: {"users": row[1], "vehicles": row[2]} for row in cur.fetchall()}


# --------------------------------------------------------------------- Empresas


class SubscriptionStatusFilter(admin.SimpleListFilter):
    title = "estado de suscripción"
    parameter_name = "estado"

    def lookups(self, request, model_admin):
        return SubscriptionStatus.choices

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(subscriptions__status=self.value())
        return queryset


class PlanFilter(admin.SimpleListFilter):
    title = "plan"
    parameter_name = "plan"

    def lookups(self, request, model_admin):
        return [(p.code, p.name) for p in Plan.objects.all()]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(subscriptions__plan__code=self.value()).exclude(subscriptions__status=SubscriptionStatus.CANCELLED)
        return queryset


class TenantCreateForm(forms.ModelForm):
    plan = forms.ModelChoiceField(
        queryset=Plan.objects.filter(status=PlanStatus.ACTIVE), label="Plan", help_text="Define los módulos disponibles para la empresa."
    )
    max_vehicles = forms.IntegerField(
        min_value=0, label="Máximo de vehículos", help_text="Licencias contratadas: vehículos activos o en taller que podrá registrar."
    )
    status = forms.ChoiceField(
        choices=[(SubscriptionStatus.TRIAL, "Prueba"), (SubscriptionStatus.ACTIVE, "Activa")],
        label="Estado inicial",
        help_text="PRUEBA o ACTIVA. Podrás suspender o reactivar después.",
    )
    starts_at = forms.DateField(label="Inicio de vigencia", initial=timezone.localdate, help_text="Formato AAAA-MM-DD.")
    ends_at = forms.DateField(
        label="Fin de vigencia", required=False, help_text="Opcional. Al pasar esta fecha queda VENCIDA (solo lectura)."
    )
    owner_email = forms.EmailField(
        label="Correo del Dueño",
        help_text="Recibirá un enlace de un solo uso (72 h) para crear la primera cuenta de la empresa. No puede ser una cuenta interna.",
    )
    reason = forms.CharField(label="Motivo", max_length=300, help_text=REASON_HELP, initial="Alta de empresa")

    class Meta:
        model = Tenant
        fields = ["name", "nit", "timezone"]

    def clean(self):
        data = super().clean()
        if data.get("ends_at") and data.get("starts_at") and data["ends_at"] <= data["starts_at"]:
            self.add_error("ends_at", "Debe ser posterior al inicio de vigencia.")
        return data


class AssignPasswordForm(forms.Form):
    username = forms.CharField(label="Usuario", max_length=30, required=False, help_text="Para ingresar sin el correo. Ejemplo: juan.perez")
    password = forms.CharField(
        label="Contraseña temporal",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": "form-control"}),
        help_text="Mínimo 12 caracteres. Vacía: no cambia.",
    )
    password2 = forms.CharField(
        label="Repite la contraseña",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": "form-control"}),
        help_text="Debe coincidir.",
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["username"].initial = user.username
        self.fields["username"].widget.attrs["class"] = "form-control"

    def clean(self):
        data = super().clean()
        data["username"] = (data.get("username") or "").strip().lower()
        candidate = User(pk=self.user.pk, email=self.user.email, username=data["username"] or None, full_name=self.user.full_name)
        candidate._state.adding = False
        try:
            candidate.clean_fields(exclude=["password", "email", "full_name"])
            candidate.validate_unique(exclude=["email"])
        except ValidationError as exc:
            self.add_error("username", exc.message_dict.get("username", exc.messages))
        password = data.get("password")
        if password or data.get("password2"):
            if password != data.get("password2"):
                self.add_error("password2", "Las contraseñas no coinciden.")
            else:
                try:
                    validate_password(password, user=self.user)
                except ValidationError as exc:
                    self.add_error("password", exc)
        return data


@admin.register(Tenant, site=site)
class TenantAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("name", "nit", "plan_label", "status_label", "licenses_label", "users_label", "valid_to")
    list_filter = (SubscriptionStatusFilter, PlanFilter)
    search_fields = ("name", "nit")
    search_help_text = "Buscar por nombre o NIT"
    readonly_fields = ("usage_summary", "admins_summary", "created_at")
    fields = ("name", "nit", "timezone", "admins_summary", "usage_summary", "created_at")

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = TenantCreateForm
            kwargs["fields"] = None
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        if obj is None:
            return ("name", "nit", "timezone", "plan", "max_vehicles", "status", "starts_at", "ends_at", "owner_email", "reason")
        if not request.user.is_superuser:
            return tuple(f for f in self.fields if f != "admins_summary")
        return self.fields

    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else self.readonly_fields

    def changelist_view(self, request, extra_context=None):
        self._usage = usage_by_tenant()
        return super().changelist_view(request, extra_context)

    def _sub(self, obj):
        if not hasattr(obj, "_ff_sub"):
            obj._ff_sub = licensing.current_subscription(obj.id)
        return obj._ff_sub

    @admin.display(description="Plan")
    def plan_label(self, obj):
        sub = self._sub(obj)
        return sub.plan.name if sub else "—"

    @admin.display(description="Estado")
    def status_label(self, obj):
        sub = self._sub(obj)
        if not sub:
            return "Sin suscripción"
        status = licensing.effective_status(sub)
        css = STATUS_CSS.get(status, "secondary")
        return format_html('<span class="badge badge-{}">{}</span>', css, SubscriptionStatus(status).label)

    @admin.display(description="Licencias (en uso / máx.)")
    def licenses_label(self, obj):
        sub = self._sub(obj)
        used = getattr(self, "_usage", {}).get(obj.id, {}).get("vehicles", 0)
        return f"{used} / {sub.max_vehicles}" if sub else "—"

    @admin.display(description="Usuarios activos")
    def users_label(self, obj):
        return getattr(self, "_usage", {}).get(obj.id, {}).get("users", 0)

    @admin.display(description="Vigencia hasta")
    def valid_to(self, obj):
        sub = self._sub(obj)
        return sub.ends_at if sub and sub.ends_at else "Sin fecha de fin"

    def get_urls(self):
        return [
            path("<uuid:tenant_id>/contrasena/<uuid:user_id>/", site.admin_view(self.password_view), name="tenancy_tenant_password"),
            *super().get_urls(),
        ]

    def password_view(self, request, tenant_id, user_id):
        """Asigna usuario y contraseña temporal, o envía un enlace de un solo uso."""
        if not request.user.is_superuser:
            raise PermissionDenied
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        with context.system_context(tenant_id=tenant.pk):
            membership = (
                Membership.all_objects.filter(tenant=tenant, user_id=user_id, roles__role__in=[Role.OWNER, Role.ADMIN])
                .select_related("user")
                .first()
            )
        if membership is None or membership.user.is_staff:
            raise Http404
        back = reverse("admin:tenancy_tenant_change", args=[tenant.pk])
        form = AssignPasswordForm(request.POST if request.POST.get("action") == "assign" else None, user=membership.user)
        if request.method == "POST" and request.POST.get("action") == "assign":
            if form.is_valid():
                with transaction.atomic():
                    user = membership.user
                    user.username = form.cleaned_data["username"] or None
                    user.save(update_fields=["username"])
                    if form.cleaned_data["password"]:
                        passwords.assign_temporary(
                            user, form.cleaned_data["password"], actor=request.user, tenant_id=tenant.pk, request=request
                        )
                    audit.record(
                        category=Category.PERMISSION,
                        action="Acceso de administrador editado",
                        request=request,
                        tenant_id=tenant.pk,
                        obj=user,
                        changes={"usuario": user.username, "contraseña_temporal": bool(form.cleaned_data["password"])},
                    )
                messages.success(request, f"Acceso de {user} guardado.")
                return redirect(back)
        elif request.method == "POST" and request.POST.get("action") == "status":
            reason = request.POST.get("reason", "").strip()[:300]
            if not reason:
                messages.error(request, "Escribe el motivo.")
                return redirect(request.path)
            with context.system_context(tenant_id=tenant.pk), transaction.atomic():
                m = Membership.all_objects.select_for_update(of=("self",)).get(pk=membership.pk)
                before = m.status
                m.status = MembershipStatus.ACTIVE if before != MembershipStatus.ACTIVE else MembershipStatus.SUSPENDED
                m.save(update_fields=["status", "updated_at", "version"])
                audit.record(
                    category=Category.PERMISSION,
                    action="Administrador " + ("reactivado" if m.status == MembershipStatus.ACTIVE else "suspendido"),
                    request=request,
                    tenant_id=tenant.pk,
                    obj=m,
                    changes={"anterior": before, "nuevo": m.status},
                    reason=reason,
                )
            messages.success(
                request, f"{membership.user}: acceso {'reactivado' if m.status == MembershipStatus.ACTIVE else 'suspendido'}."
            )
            return redirect(back)
        elif request.method == "POST" and request.POST.get("action") == "mfa_off":
            reason = request.POST.get("reason", "").strip()[:300]
            if not reason:
                messages.error(request, "Escribe el motivo.")
                return redirect(request.path)
            passwords.remove_mfa(membership.user, actor=request.user, request=request, tenant_id=tenant.pk, reason=reason)
            messages.success(request, f"{membership.user} ya no usa verificación en dos pasos.")
            return redirect(back)
        elif request.method == "POST" and not membership.user.email:
            messages.error(request, "Esta cuenta no tiene correo. Asígnale una contraseña temporal.")
            return redirect(request.path)
        elif request.method == "POST":
            url = passwords.send_link(membership.user, request=request, actor=request.user, tenant_id=tenant.pk)
            messages.success(request, f"Enlace enviado a {membership.user.email}. Vence en una hora.")
            if settings.DEBUG:
                messages.info(request, format_html('Desarrollo (sin correo): <a href="{}">enlace para cambiar la contraseña</a>.', url))
            return redirect(back)
        ctx = {
            **site.each_context(request),
            "title": "Cambiar contraseña",
            "tenant": tenant,
            "target": membership.user,
            "back": back,
            "form": form,
            "membership": membership,
            "has_mfa": TOTPDevice.objects.filter(user=membership.user, confirmed=True).exists(),
        }
        return TemplateResponse(request, "platform_admin/password_link.html", ctx)

    @admin.display(description="Administradores de la empresa")
    def admins_summary(self, obj):
        """Solo cuentas y roles; ningún dato operativo. El personal de soporte no los ve."""
        if obj is None or obj.pk is None:
            return "Se invita al Dueño al crear la empresa."
        with context.system_context(tenant_id=obj.pk):
            rows = list(
                MembershipRole.all_objects.filter(tenant=obj, role__in=[Role.OWNER, Role.ADMIN])
                .select_related("membership__user")
                .order_by("role", "membership__user__email")
            )
            data = [
                (
                    r.membership.user.full_name,
                    f"{r.membership.user.username} ({r.membership.user.email})" if r.membership.user.username else r.membership.user.email,
                    Role(r.role).label,
                    r.membership.get_status_display(),
                    reverse("admin:tenancy_tenant_password", args=[obj.pk, r.membership.user_id]),
                )
                for r in rows
            ]
        items = (
            format_html_join("", '<li>{} · {} · <strong>{}</strong> · {} · <a href="{}">Usuario y contraseña</a></li>', data)
            if data
            else format_html("<li>{}</li>", "Ninguno todavía")
        )
        url = reverse("admin:accounts_invitation_add") + f"?tenant={obj.pk}"
        return format_html('<ul class="mb-2">{}</ul><a class="btn btn-sm btn-success" href="{}">Asociar administrador</a>', items, url)

    @admin.display(description="Uso actual")
    def usage_summary(self, obj):
        usage = usage_by_tenant().get(obj.id, {"users": 0, "vehicles": 0})
        return (
            f"{usage['vehicles']} vehículos que ocupan licencia · {usage['users']} usuarios activos. "
            "Contadores agregados: la consola no accede a registros operativos."
        )

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if change:
            before = Tenant.objects.get(pk=obj.pk)
            obj.save()
            audit.record(
                category=Category.SUBSCRIPTION,
                action="Datos de empresa editados",
                request=request,
                tenant_id=obj.id,
                obj=obj,
                changes={
                    f: {"anterior": getattr(before, f), "nuevo": getattr(obj, f)}
                    for f in ("name", "nit", "timezone")
                    if getattr(before, f) != getattr(obj, f)
                },
            )
            return
        data = form.cleaned_data
        tenant = tenancy_services.create_tenant(
            name=data["name"], nit=data.get("nit"), timezone=data["timezone"], actor=request.user, request=request
        )
        sub = Subscription(
            tenant=tenant,
            plan=data["plan"],
            status=data["status"],
            max_vehicles=data["max_vehicles"],
            starts_at=data["starts_at"],
            ends_at=data.get("ends_at"),
        )
        licensing.save_subscription(sub, actor=request.user, reason=data["reason"], request=request)
        _, raw = account_services.create_invitation(
            tenant_id=tenant.id,
            email=data["owner_email"],
            roles=["OWNER"],
            invited_by=request.user,
            kind=InvitationKind.INITIAL_OWNER,
            request=request,
        )
        obj.pk = tenant.pk
        obj._state.adding = False
        messages.success(request, f"Empresa creada y enviada la invitación al Dueño ({data['owner_email']}).")
        show_dev_link(request, raw)


# ------------------------------------------------------- Suscripciones y licencias


class SubscriptionForm(forms.ModelForm):
    reason = forms.CharField(label="Motivo del cambio", max_length=300, help_text=REASON_HELP)
    confirm_below_usage = forms.BooleanField(
        label="Confirmo reducir por debajo del uso actual",
        required=False,
        help_text=(
            "Solo si el nuevo máximo es menor que los vehículos que ya ocupan licencia. "
            "No se desactiva ningún vehículo; se bloquean nuevas altas."
        ),
    )

    class Meta:
        model = Subscription
        fields = [
            "plan",
            "max_vehicles",
            "price_source",
            "unit_price_cop",
            "starts_at",
            "ends_at",
            "trial_ends_at",
            "billing_starts_at",
            "grace_days",
            "status",
        ]

    def clean(self):
        data = super().clean()
        new_max = data.get("max_vehicles")
        if self.instance.pk and new_max is not None:
            used = licensing.vehicles_in_use(self.instance.tenant_id)
            if new_max < used and not data.get("confirm_below_usage"):
                self.add_error("confirm_below_usage", f"El uso actual es {used}. Confirma para continuar.")
        if data.get("price_source") == PriceSource.SPECIAL and not data.get("unit_price_cop"):
            self.add_error("unit_price_cop", "Escribe el precio especial por vehículo.")
        plan = data.get("plan")
        if plan and plan.status != PlanStatus.ACTIVE and plan.pk != self.instance.plan_id:
            self.add_error("plan", "No se puede asignar un plan retirado.")
        return data


@admin.register(Subscription, site=site)
class SubscriptionAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    form = SubscriptionForm
    list_display = ("tenant", "plan", "status_badge", "licenses", "price_label", "estimate_label", "ends_at")
    list_filter = ("status", "plan")
    search_fields = ("tenant__name",)
    search_help_text = "Buscar por nombre de empresa"
    readonly_fields = ("tenant", "estimate_label", "suspended_at", "suspension_reason", "version")
    fieldsets = (
        ("Plan y licencias", {"fields": ("tenant", "plan", "max_vehicles", "confirm_below_usage", "status", "reason")}),
        ("Precio y cobro", {"fields": ("price_source", "unit_price_cop", "estimate_label", "billing_starts_at", "grace_days")}),
        ("Vigencia", {"fields": ("starts_at", "ends_at", "trial_ends_at", "suspended_at", "suspension_reason", "version")}),
    )
    AMOUNT_FIELDS = {"unit_price_cop", "price_label", "estimate_label"}

    def get_list_display(self, request):
        return self.list_display if request.user.is_superuser else tuple(f for f in self.list_display if f not in self.AMOUNT_FIELDS)

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser:
            return self.fieldsets
        # Soporte: ve si está al día, pero no montos. Tampoco campos del formulario que no puede editar.
        hide = self.AMOUNT_FIELDS | {"reason", "confirm_below_usage"}
        return tuple((t, {"fields": tuple(f for f in o["fields"] if f not in hide)}) for t, o in self.fieldsets)

    @admin.display(description="Precio por vehículo")
    def price_label(self, obj):
        return f"{cop(obj.unit_price_cop)} ({obj.get_price_source_display().lower()})"

    @admin.display(description="Valor mensual estimado")
    def estimate_label(self, obj):
        if obj is None or obj.pk is None:
            return "—"
        q = billing.quote(obj)
        off = f" − {cop(q.discount_cop)} ({q.benefit_label})" if q.discount_cop else ""
        return f"{q.vehicles} × {cop(q.unit_price_cop)}{off} = {cop(q.net_cop)} antes de impuestos"

    actions = ["suspend_selected", "reactivate_selected"]

    def has_add_permission(self, request):
        return False  # se crea junto con la empresa

    @admin.display(description="Estado")
    def status_badge(self, obj):
        status = licensing.effective_status(obj)
        css = STATUS_CSS.get(status, "secondary")
        return format_html('<span class="badge badge-{}">{}</span>', css, SubscriptionStatus(status).label)

    @admin.display(description="Licencias (en uso / máx.)")
    def licenses(self, obj):
        return f"{licensing.vehicles_in_use(obj.tenant_id)} / {obj.max_vehicles}"

    def save_model(self, request, obj, form, change):
        licensing.save_subscription(obj, actor=request.user, reason=form.cleaned_data["reason"], request=request)

    def get_urls(self):
        return [
            path("cambiar-estado/", self.admin_site.admin_view(self.change_status_view), name="licensing_subscription_change_status"),
        ] + super().get_urls()

    @admin.action(description="Suspender seleccionadas", permissions=["change"])
    def suspend_selected(self, request, queryset):
        return self._confirm(request, queryset, SubscriptionStatus.SUSPENDED)

    @admin.action(description="Reactivar seleccionadas", permissions=["change"])
    def reactivate_selected(self, request, queryset):
        return self._confirm(request, queryset, SubscriptionStatus.ACTIVE)

    def _confirm(self, request, queryset, target):
        usage = usage_by_tenant()
        rows = [
            {"sub": s, "users": usage.get(s.tenant_id, {}).get("users", 0), "vehicles": usage.get(s.tenant_id, {}).get("vehicles", 0)}
            for s in queryset.select_related("tenant", "plan")
        ]
        return TemplateResponse(
            request,
            "platform_admin/confirm_status.html",
            {
                **self.admin_site.each_context(request),
                "title": "¿Suspender la suscripción?" if target == SubscriptionStatus.SUSPENDED else "¿Reactivar la suscripción?",
                "rows": rows,
                "target": target,
                "is_suspend": target == SubscriptionStatus.SUSPENDED,
                "ids": ",".join(str(s.pk) for s in queryset),
                "opts": self.model._meta,
            },
        )

    def change_status_view(self, request):
        if request.method != "POST" or not request.user.is_superuser:
            return redirect("admin:licensing_subscription_changelist")
        reason = (request.POST.get("reason") or "").strip()
        target = request.POST.get("target")
        ids = [i for i in request.POST.get("ids", "").split(",") if i]
        if not reason or target not in (SubscriptionStatus.SUSPENDED, SubscriptionStatus.ACTIVE):
            messages.error(request, "El motivo es obligatorio.")
            return redirect("admin:licensing_subscription_changelist")
        done = 0
        for sub in Subscription.objects.filter(pk__in=ids).exclude(status=SubscriptionStatus.CANCELLED):
            goal = target
            if target == SubscriptionStatus.ACTIVE:
                if sub.status in (SubscriptionStatus.TRIAL, SubscriptionStatus.PAST_DUE):
                    continue  # ya opera: reactivar no convierte pruebas ni borra la mora
                if sub.status == SubscriptionStatus.SUSPENDED and sub.status_before_suspension:
                    goal = sub.status_before_suspension  # vuelve al estado anterior
            if sub.status != goal:
                sub.status = goal
                licensing.save_subscription(sub, actor=request.user, reason=reason, request=request)
                done += 1
        verb = "suspendidas" if target == SubscriptionStatus.SUSPENDED else "reactivadas"
        messages.success(request, f"{done} suscripciones {verb}. No se eliminó ningún dato.")
        return redirect("admin:licensing_subscription_changelist")


@admin.register(SubscriptionChange, site=site)
class SubscriptionChangeAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("at", "tenant", "field", "old_value", "new_value", "reason", "actor")
    list_filter = ("field",)
    search_fields = ("tenant__name", "reason")
    date_hierarchy = "at"


# ------------------------------------------------------------ Planes y módulos


class PlanModuleInline(admin.TabularInline):
    model = PlanModule
    extra = 0
    verbose_name = "módulo incluido"
    verbose_name_plural = "módulos incluidos"

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_staff


@admin.register(Plan, site=site)
class PlanAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("name", "code", "price_label", "modules_label", "trial_days", "grace_days", "status")
    inlines = [PlanModuleInline]
    fields = ("code", "name", "sort_order", "trial_days", "grace_days", "payment_due_days", "status")

    def get_readonly_fields(self, request, obj=None):
        return ("code",) if obj else ()

    @admin.display(description="Precio de lista vigente")
    def price_label(self, obj):
        price = licensing.list_price(obj)
        return f"{cop(price)} por vehículo al mes" if price else "Sin precio"

    def save_related(self, request, form, formsets, change):
        before = set(PlanModule.objects.filter(plan=form.instance).values_list("module_id", flat=True))
        super().save_related(request, form, formsets, change)
        after = set(PlanModule.objects.filter(plan=form.instance).values_list("module_id", flat=True))
        licensing.plan_modules_changed(form.instance, before, after, actor=request.user, request=request)

    @admin.display(description="Módulos")
    def modules_label(self, obj):
        return ", ".join(obj.modules.values_list("name", flat=True))

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit.record(
            category=Category.SUBSCRIPTION, action="Plan guardado", request=request, obj=obj, changes={"campos": form.changed_data}
        )


@admin.register(Module, site=site)
class ModuleAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("code", "name", "description")
    readonly_fields = ("code",)

    def has_add_permission(self, request):
        return False  # el catálogo se define en código (cada módulo necesita su verificación en backend)


# ---------------------------------------------------------------- Invitaciones


class OwnerInvitationForm(forms.ModelForm):
    role = forms.ChoiceField(
        label="Rol en la empresa",
        choices=[(Role.OWNER, "Dueño"), (Role.ADMIN, "Administrador")],
        initial=Role.ADMIN,
        help_text="Dueño: control total de su empresa. Administrador: gestiona la operación y los usuarios.",
    )
    full_name = forms.CharField(label="Nombre completo", max_length=150, required=False, help_text="Necesario si asignas contraseña.")
    username = forms.CharField(
        label="Usuario", max_length=30, required=False, help_text="Opcional, para ingresar sin el correo. Ejemplo: juan.perez"
    )
    temp_password = forms.CharField(
        label="Contraseña temporal",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Opcional. Mínimo 12 caracteres. La persona debe cambiarla al entrar. Vacía: se envía un enlace de activación.",
    )

    class Meta:
        model = Invitation
        fields = ["tenant", "email", "role", "full_name", "username", "temp_password"]
        help_texts = {
            "tenant": "Empresa que administrará esta persona.",
            "email": "No puede ser el correo de una cuenta interna. El enlace expira en 72 horas.",
        }

    def clean(self):
        data = super().clean()
        email, tenant = (data.get("email") or "").strip().lower(), data.get("tenant")
        if email and User.objects.filter(email=email, is_staff=True).exists():
            self.add_error("email", "Ese correo pertenece a una cuenta interna de NautilusTech.")
        elif email and tenant:
            with context.system_context(tenant_id=tenant.pk):
                if Membership.all_objects.filter(tenant=tenant, user__email=email).exists():
                    self.add_error("email", "Esa persona ya pertenece a la empresa.")
        self._clean_account(data, email)
        self.instance.roles = [data.get("role") or Role.OWNER]
        return data

    def _clean_account(self, data, email):
        username, password = (data.get("username") or "").strip().lower(), data.get("temp_password")
        data["username"] = username
        if not (username or password):
            return
        if not password:
            self.add_error("temp_password", "Para asignar un usuario, asigna también una contraseña temporal.")
            return
        if email and User.objects.filter(email=email).exists():
            # Puede trabajar en otra empresa: no se le cambia la contraseña desde aquí.
            self.add_error("email", "Ese correo ya tiene cuenta. Deja vacíos usuario y contraseña: se le enviará la invitación.")
            return
        if not (data.get("full_name") or "").strip():
            self.add_error("full_name", "Escribe el nombre de la persona.")
        candidate = User(email=email, username=username or None, full_name=data.get("full_name") or "")
        try:
            candidate.clean_fields(exclude=["password", "email", "full_name"])
            candidate.validate_unique(exclude=["email", "id"])
        except ValidationError as exc:
            self.add_error("username", exc.message_dict.get("username", exc.messages))
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            self.add_error("temp_password", exc)


@admin.register(Invitation, site=site)
class OwnerInvitationAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    form = OwnerInvitationForm
    list_display = ("email", "tenant", "role_label", "status", "expires_at", "invited_by")
    search_fields = ("email",)

    def get_queryset(self, request):
        return Invitation.all_objects.filter(kind=InvitationKind.INITIAL_OWNER).select_related("tenant", "invited_by")

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Estado")
    def status(self, obj):
        return obj.status_label

    @admin.display(description="Rol")
    def role_label(self, obj):
        return ", ".join(Role(r).label for r in obj.roles)

    def save_model(self, request, obj, form, change):
        try:
            inv, raw = account_services.create_invitation(
                tenant_id=obj.tenant_id,
                email=obj.email,
                roles=[form.cleaned_data["role"]],
                invited_by=request.user,
                kind=InvitationKind.INITIAL_OWNER,
                request=request,
                notify=not form.cleaned_data.get("temp_password"),
            )
        except account_services.InvitationError as exc:
            messages.error(request, str(exc))
            raise
        obj.pk = inv.pk
        obj._state.adding = False
        password = form.cleaned_data.get("temp_password")
        if not password:
            show_dev_link(request, raw)
            return
        user = account_services.accept_invitation(
            raw_token=raw, password=password, full_name=form.cleaned_data["full_name"], request=request
        )
        user.username = form.cleaned_data["username"] or None
        user.save(update_fields=["username"])
        passwords.assign_temporary(user, password, actor=request.user, tenant_id=inv.tenant_id, request=request)
        messages.success(
            request,
            f"{user.full_name} ya puede ingresar en /app/ con {user.username or user.email} y su contraseña temporal.",
        )


def show_dev_link(request, raw: str) -> None:
    """Solo en desarrollo, donde no hay servidor de correo: muestra el enlace de activación una vez."""
    if settings.DEBUG:
        url = account_services.invitation_url(raw, request)
        messages.info(
            request, format_html('Desarrollo (sin correo): <a href="{}">enlace de activación</a>. Ábrelo en una ventana de incógnito.', url)
        )


# ------------------------------------------------------- Personal NautilusTech


class StaffCreateForm(forms.ModelForm):
    password = forms.CharField(
        label="Contraseña inicial",
        widget=forms.PasswordInput,
        min_length=12,
        help_text="Mínimo 12 caracteres. La persona configura su MFA con el comando `crear_staff` o desde soporte interno.",
    )

    class Meta:
        model = StaffUser
        fields = ["email", "full_name", "is_superuser"]
        labels = {"is_superuser": "Superadministrador"}
        help_texts = {
            "is_superuser": "Marcado: crea empresas y modifica planes, licencias y suscripciones. Sin marcar: soporte de solo lectura."
        }


@admin.register(StaffUser, site=site)
class StaffUserAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("email", "full_name", "group_label", "mfa_label", "last_login", "is_active")
    fields = ("email", "full_name", "is_superuser", "is_active", "last_login")
    readonly_fields = ("email", "last_login")

    def get_queryset(self, request):
        return StaffUser.objects.filter(is_staff=True)

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = StaffCreateForm
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        return ("email", "full_name", "is_superuser", "password") if obj is None else self.fields

    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else self.readonly_fields

    @admin.display(description="Grupo")
    def group_label(self, obj):
        return "Superadministrador" if obj.is_superuser else "Soporte (solo lectura)"

    @admin.display(description="MFA")
    def mfa_label(self, obj):
        return "Activo" if TOTPDevice.objects.filter(user=obj, confirmed=True).exists() else "Pendiente"

    def save_model(self, request, obj, form, change):
        if not change:
            obj.is_staff = True
            obj.set_password(form.cleaned_data["password"])
        super().save_model(request, obj, form, change)
        audit.record(
            category=Category.PERMISSION,
            action="Personal NautilusTech " + ("editado" if change else "creado"),
            request=request,
            obj=obj,
            changes={"superadministrador": obj.is_superuser, "activo": obj.is_active},
        )


@admin.register(SupportAccessGrant, site=site)
class SupportAccessGrantAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("tenant", "staff_user", "granted_by", "expires_at", "status")

    def get_queryset(self, request):
        return SupportAccessGrant.all_objects.select_related("tenant", "staff_user", "granted_by")

    @admin.display(description="Estado")
    def status(self, obj):
        return obj.status_label


@admin.register(AuditEvent, site=site)
class AuditEventAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("at", "actor_label", "category", "action", "tenant", "reason")
    list_filter = ("category", "scope")
    search_fields = ("actor_label", "action", "reason")
    date_hierarchy = "at"
    readonly_fields = [f.name for f in AuditEvent._meta.fields]


# ------------------------------------------------- Comercial (ADR-024, documento 06)


class SuperuserOnlyMixin(PlatformPermissionsMixin):
    """Montos, precios especiales, descuentos y pagos: solo el superadministrador (soporte no los ve)."""

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser


def report_error(request, exc):
    messages.error(request, getattr(exc, "title", None) or str(exc))


@admin.register(PlanPrice, site=site)
class PlanPriceAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("plan", "price", "valid_from", "valid_to", "reason", "created_by")
    list_filter = ("plan",)
    fields = ("plan", "price_per_vehicle_cop", "valid_from", "reason")

    def has_change_permission(self, request, obj=None):
        return False  # una versión no se edita: se crea otra

    @admin.display(description="Precio por vehículo")
    def price(self, obj):
        return cop(obj.price_per_vehicle_cop)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)

        class PriceForm(form):
            def clean(self):
                data = super().clean()
                plan, start = data.get("plan"), data.get("valid_from")
                if start and start < timezone.localdate():
                    self.add_error("valid_from", "Debe ser hoy o una fecha futura.")
                elif plan and start and PlanPrice.objects.filter(plan=plan, valid_from__gte=start).exists():
                    self.add_error("valid_from", "Ya existe una versión desde esa fecha o posterior.")
                return data

            def validate_constraints(self):
                """El solape con la versión vigente se resuelve al guardar: se cierra el día anterior."""

        return PriceForm

    def save_model(self, request, obj, form, change):
        new = licensing.add_price_version(
            plan=obj.plan,
            price_cop=obj.price_per_vehicle_cop,
            valid_from=obj.valid_from,
            reason=obj.reason,
            actor=request.user,
            request=request,
        )
        obj.pk, obj._state.adding = new.pk, False


class ActivableAdmin(SuperuserOnlyMixin, admin.ModelAdmin):
    """Descuentos y promociones nacen inactivos. Activar pide motivo y muestra el impacto."""

    actions = ["activate", "deactivate"]

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj is not None and obj.active)

    def _confirm(self, request, queryset, active):
        rows = [
            {"obj": o, "impact": billing.impact(o) if active and isinstance(o, DiscountRule) and not o.active else None} for o in queryset
        ]
        return TemplateResponse(
            request,
            "platform_admin/confirm_active.html",
            {
                **self.admin_site.each_context(request),
                "title": "¿Activar?" if active else "¿Desactivar?",
                "rows": rows,
                "active": active,
                "ids": ",".join(str(o.pk) for o in queryset),
                "opts": self.model._meta,
                "action_url": reverse(f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_set_active"),
                "back_url": reverse(f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_changelist"),
            },
        )

    @admin.action(description="Aprobar y activar", permissions=["add"])
    def activate(self, request, queryset):
        return self._confirm(request, queryset, True)

    @admin.action(description="Desactivar", permissions=["add"])
    def deactivate(self, request, queryset):
        return self._confirm(request, queryset, False)

    def get_urls(self):
        name = f"{self.model._meta.app_label}_{self.model._meta.model_name}_set_active"
        return [path("activar/", self.admin_site.admin_view(self.set_active_view), name=name)] + super().get_urls()

    def set_active_view(self, request):
        back = redirect(f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_changelist")
        if request.method != "POST" or not request.user.is_superuser:
            return back
        ids = [i for i in request.POST.get("ids", "").split(",") if i]
        try:
            with transaction.atomic():
                for obj in self.model.objects.filter(pk__in=ids):
                    billing.set_active(
                        obj, request.POST.get("active") == "1", actor=request.user, reason=request.POST.get("reason", ""), request=request
                    )
        except BusinessError as exc:
            report_error(request, exc)
            return back
        messages.success(request, "Cambio guardado. Los periodos ya emitidos no cambian.")
        return back

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit.record(
            category=Category.BILLING,
            action=f"{obj._meta.verbose_name.capitalize()} {'editado' if change else 'creado'} (inactivo)",
            request=request,
            obj=obj,
            changes={"campos": form.changed_data, "nombre": str(obj)},
        )


class DiscountTierInline(admin.TabularInline):
    model = DiscountTier
    extra = 0

    def _ok(self, request, obj=None):
        return request.user.is_superuser and not (obj is not None and obj.active)

    has_add_permission = has_change_permission = has_delete_permission = _ok

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(DiscountRule, site=site)
class DiscountRuleAdmin(ActivableAdmin):
    list_display = ("name", "kind", "tenant", "detail", "valid_from", "valid_to", "active", "approved_by")
    list_filter = ("active", "kind")
    inlines = [DiscountTierInline]
    fields = ("name", "kind", "tenant", "plan", "percent", "valid_from", "valid_to", "priority")

    @admin.display(description="Detalle")
    def detail(self, obj):
        if obj.kind == DiscountKind.CUSTOM:
            return f"{obj.percent} %"
        return " · ".join(str(t) for t in obj.tiers.all())


@admin.register(Promotion, site=site)
class PromotionAdmin(ActivableAdmin):
    list_display = ("code", "description", "kind", "value", "active", "approved_by")
    list_filter = ("active", "kind")
    fields = ("code", "description", "kind", "value")


@admin.register(PromotionAssignment, site=site)
class PromotionAssignmentAdmin(SuperuserOnlyMixin, admin.ModelAdmin):
    list_display = ("tenant", "promotion", "starts_on", "ends_on", "reason", "assigned_by")
    fields = ("subscription", "promotion", "starts_on", "ends_on", "reason")

    def has_change_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "promotion":
            kwargs["queryset"] = Promotion.objects.filter(active=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.tenant_id = obj.subscription.tenant_id
        obj.assigned_by = request.user
        super().save_model(request, obj, form, change)
        audit.record(
            category=Category.BILLING,
            action="Promoción asignada",
            request=request,
            tenant_id=obj.tenant_id,
            obj=obj,
            changes={"promoción": obj.promotion.code, "desde": str(obj.starts_on), "hasta": str(obj.ends_on)},
            reason=obj.reason,
        )


class VoidableAdmin(SuperuserOnlyMixin, admin.ModelAdmin):
    """Anular con motivo desde la lista. Nada se borra."""

    actions = ["void_selected"]

    def has_void_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    @admin.action(description="Anular con motivo", permissions=["void"])
    def void_selected(self, request, queryset):
        name = f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}"
        return TemplateResponse(
            request,
            "platform_admin/confirm_active.html",
            {
                **self.admin_site.each_context(request),
                "title": "¿Anular?",
                "rows": [{"obj": o, "impact": None} for o in queryset],
                "void": True,
                "ids": ",".join(str(o.pk) for o in queryset),
                "opts": self.model._meta,
                "action_url": reverse(name + "_void"),
                "back_url": reverse(name + "_changelist"),
            },
        )

    def get_urls(self):
        name = f"{self.model._meta.app_label}_{self.model._meta.model_name}_void"
        return [path("anular/", self.admin_site.admin_view(self.void_view), name=name)] + super().get_urls()

    def void_view(self, request):
        back = redirect(f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_changelist")
        if request.method != "POST" or not request.user.is_superuser:
            return back
        try:
            with transaction.atomic():
                for obj in self.model.objects.filter(pk__in=[i for i in request.POST.get("ids", "").split(",") if i]):
                    self.void_fn(obj, reason=request.POST.get("reason", ""), actor=request.user, request=request)
        except BusinessError as exc:
            report_error(request, exc)
            return back
        messages.success(request, "Anulado. El registro se conserva con su motivo.")
        return back


@admin.register(BillingPeriod, site=site)
class BillingPeriodAdmin(VoidableAdmin):
    list_display = ("tenant", "period", "vehicles_billed", "gross", "discount", "net", "balance", "due_date", "status")
    list_filter = ("status", "plan_code")
    search_fields = ("tenant__name",)
    date_hierarchy = "period_start"
    void_fn = staticmethod(billing.void_period)

    def has_add_permission(self, request):
        return False  # los emite la tarea diaria

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Periodo")
    def period(self, obj):
        return f"{obj.period_start:%d/%m/%Y} – {obj.period_end:%d/%m/%Y}"

    @admin.display(description="Bruto")
    def gross(self, obj):
        return cop(obj.gross_cop)

    @admin.display(description="Descuento")
    def discount(self, obj):
        return f"{cop(obj.discount_cop)} {obj.benefit_label}".strip()

    @admin.display(description="Neto")
    def net(self, obj):
        return cop(obj.net_cop)

    @admin.display(description="Saldo")
    def balance(self, obj):
        return cop(billing.balance(obj))


class PaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["period", "amount_cop", "paid_at", "method", "reference", "note"]

    def clean(self):
        data = super().clean()
        period, amount = data.get("period"), data.get("amount_cop")
        if period and amount and amount > billing.balance(period):
            self.add_error("amount_cop", f"El saldo de este periodo es {cop(billing.balance(period))}.")
        return data


@admin.register(Payment, site=site)
class PaymentAdmin(VoidableAdmin):
    form = PaymentForm
    list_display = ("tenant", "period", "amount", "paid_at", "method", "reference", "registered_by", "voided_at", "void_reason")
    list_filter = ("method",)
    search_fields = ("tenant__name", "reference")
    void_fn = staticmethod(billing.void_payment)

    def has_change_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "period":
            kwargs["queryset"] = BillingPeriod.objects.filter(status__in=billing.OPEN_PERIODS).select_related("tenant")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="Monto")
    def amount(self, obj):
        return cop(obj.amount_cop)

    def save_model(self, request, obj, form, change):
        pay = billing.register_payment(
            period=obj.period,
            amount_cop=obj.amount_cop,
            paid_at=obj.paid_at,
            method=obj.method,
            reference=obj.reference,
            note=obj.note,
            actor=request.user,
            request=request,
        )
        obj.pk, obj._state.adding = pay.pk, False


@admin.register(UsageQuota, site=site)
class UsageQuotaAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("plan", "metric", "limit_per_vehicle", "on_exceed")
    list_filter = ("plan", "metric")

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser  # quitar una cuota es dejar la métrica sin límite

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        self._log(request, obj, "Cuota guardada")

    def delete_model(self, request, obj):
        self._log(request, obj, "Cuota eliminada")
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            self._log(request, obj, "Cuota eliminada")
        super().delete_queryset(request, queryset)

    def _log(self, request, obj, action):
        audit.record(
            category=Category.BILLING,
            action=action,
            request=request,
            obj=obj,
            changes={"cuota": str(obj), "límite por vehículo": obj.limit_per_vehicle, "al agotarse": obj.on_exceed},
        )


@admin.register(UsageRecord, site=site)
class UsageRecordAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("at", "tenant", "metric", "quantity", "cost", "provider")
    list_filter = ("metric",)
    search_fields = ("tenant__name",)
    fields = ("at", "tenant", "metric", "quantity", "provider", "ref")

    def get_list_display(self, request):
        return self.list_display if request.user.is_superuser else tuple(f for f in self.list_display if f != "cost")

    @admin.display(description="Costo estimado")
    def cost(self, obj):
        return cop(obj.estimated_cost_cop)


def platform_index_context(request):
    """Indicadores de plataforma para el inicio de la consola (sin datos operativos)."""
    subs = list(Subscription.objects.exclude(status=SubscriptionStatus.CANCELLED).select_related("plan"))
    usage = usage_by_tenant()
    today = timezone.localdate()
    statuses = [licensing.effective_status(s) for s in subs]
    return {
        "kpi_active": sum(1 for s in statuses if s in ("ACTIVA", "PRUEBA", "PENDIENTE_PAGO")),
        "kpi_suspended": sum(1 for s in statuses if s in ("SUSPENDIDA", "VENCIDA")),
        "commercial": billing.commercial_kpis() if request.user.is_superuser else None,
        "kpi_contracted": sum(s.max_vehicles for s in subs),
        "kpi_in_use": sum(u["vehicles"] for u in usage.values()),
        "kpi_expiring": sum(1 for s in subs if s.ends_at and 0 <= (s.ends_at - today).days <= 30),
        "tenants_url": reverse("admin:tenancy_tenant_changelist"),
    }
