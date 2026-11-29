"""Modelos de PLATAFORMA en la consola. No se registra ningún modelo operativo de empresas
(servicios, gastos, archivos, GPS): decisión aprobada el 2026-11-29 (ADR-013)."""

from django import forms
from django.contrib import admin, messages
from django.db import connection, transaction
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import services as account_services
from apps.accounts.models import Invitation, InvitationKind, StaffUser, SupportAccessGrant
from apps.audit import services as audit
from apps.audit.models import AuditEvent, Category
from apps.licensing import services as licensing
from apps.licensing.models import Module, Plan, PlanModule, PlanStatus, Subscription, SubscriptionChange, SubscriptionStatus
from apps.tenancy import services as tenancy_services
from apps.tenancy.models import Tenant

from .site import site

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
    ends_at = forms.DateField(label="Fin de vigencia", required=False, help_text="Opcional. Al vencer, la suscripción pasa a SUSPENDIDA.")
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


@admin.register(Tenant, site=site)
class TenantAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    list_display = ("name", "nit", "plan_label", "status_label", "licenses_label", "users_label", "valid_to")
    list_filter = (SubscriptionStatusFilter, PlanFilter)
    search_fields = ("name", "nit")
    search_help_text = "Buscar por nombre o NIT"
    readonly_fields = ("usage_summary", "created_at")
    fields = ("name", "nit", "timezone", "usage_summary", "created_at")

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = TenantCreateForm
            kwargs["fields"] = None
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        if obj is None:
            return ("name", "nit", "timezone", "plan", "max_vehicles", "status", "starts_at", "ends_at", "owner_email", "reason")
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
        css = {"ACTIVA": "success", "PRUEBA": "info", "SUSPENDIDA": "danger"}.get(status, "secondary")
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
        account_services.create_invitation(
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
        fields = ["plan", "max_vehicles", "starts_at", "ends_at", "status"]

    def clean(self):
        data = super().clean()
        new_max = data.get("max_vehicles")
        if self.instance.pk and new_max is not None:
            used = licensing.vehicles_in_use(self.instance.tenant_id)
            if new_max < used and not data.get("confirm_below_usage"):
                self.add_error("confirm_below_usage", f"El uso actual es {used}. Confirma para continuar.")
        plan = data.get("plan")
        if plan and plan.status != PlanStatus.ACTIVE and plan.pk != self.instance.plan_id:
            self.add_error("plan", "No se puede asignar un plan retirado.")
        return data


@admin.register(Subscription, site=site)
class SubscriptionAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    form = SubscriptionForm
    list_display = ("tenant", "plan", "status_badge", "licenses", "starts_at", "ends_at")
    list_filter = ("status", "plan")
    search_fields = ("tenant__name",)
    search_help_text = "Buscar por nombre de empresa"
    readonly_fields = ("tenant", "suspended_at", "suspension_reason", "version")
    fields = (
        "tenant",
        "plan",
        "max_vehicles",
        "starts_at",
        "ends_at",
        "status",
        "reason",
        "confirm_below_usage",
        "suspended_at",
        "suspension_reason",
        "version",
    )
    actions = ["suspend_selected", "reactivate_selected"]

    def has_add_permission(self, request):
        return False  # se crea junto con la empresa

    @admin.display(description="Estado")
    def status_badge(self, obj):
        status = licensing.effective_status(obj)
        css = {"ACTIVA": "success", "PRUEBA": "info", "SUSPENDIDA": "danger"}.get(status, "secondary")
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
            if sub.status != target:
                sub.status = target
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
    list_display = ("name", "code", "price_label", "modules_label", "status")
    inlines = [PlanModuleInline]
    fields = ("code", "name", "price_per_vehicle_cop", "min_monthly_cop", "ai_monthly_quota", "status")

    @admin.display(description="Precio propuesto")
    def price_label(self, obj):
        return f"{obj.price_per_vehicle_cop:,} COP/vehículo/mes".replace(",", ".")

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
    class Meta:
        model = Invitation
        fields = ["tenant", "email"]
        help_texts = {
            "tenant": "Empresa a la que pertenecerá el Dueño.",
            "email": "No puede ser el correo de una cuenta interna. El enlace expira en 72 horas.",
        }


@admin.register(Invitation, site=site)
class OwnerInvitationAdmin(PlatformPermissionsMixin, admin.ModelAdmin):
    form = OwnerInvitationForm
    list_display = ("email", "tenant", "status", "expires_at", "invited_by")
    search_fields = ("email",)

    def get_queryset(self, request):
        return Invitation.all_objects.filter(kind=InvitationKind.INITIAL_OWNER).select_related("tenant", "invited_by")

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Estado")
    def status(self, obj):
        return obj.status_label

    def save_model(self, request, obj, form, change):
        try:
            inv, _ = account_services.create_invitation(
                tenant_id=obj.tenant_id,
                email=obj.email,
                roles=["OWNER"],
                invited_by=request.user,
                kind=InvitationKind.INITIAL_OWNER,
                request=request,
            )
        except account_services.InvitationError as exc:
            messages.error(request, str(exc))
            raise
        obj.pk = inv.pk
        obj._state.adding = False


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


def platform_index_context(request):
    """Indicadores de plataforma para el inicio de la consola (sin datos operativos)."""
    subs = list(Subscription.objects.exclude(status=SubscriptionStatus.CANCELLED).select_related("plan"))
    usage = usage_by_tenant()
    today = timezone.localdate()
    statuses = [licensing.effective_status(s) for s in subs]
    return {
        "kpi_active": sum(1 for s in statuses if s in ("ACTIVA", "PRUEBA")),
        "kpi_suspended": sum(1 for s in statuses if s == "SUSPENDIDA"),
        "kpi_contracted": sum(s.max_vehicles for s in subs),
        "kpi_in_use": sum(u["vehicles"] for u in usage.values()),
        "kpi_expiring": sum(1 for s in subs if s.ends_at and 0 <= (s.ends_at - today).days <= 30),
        "tenants_url": reverse("admin:tenancy_tenant_changelist"),
    }
