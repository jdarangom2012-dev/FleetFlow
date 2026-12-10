from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.accounts import services as account_services
from apps.accounts.models import Invitation, InvitationKind, Membership, MembershipRole, MembershipStatus, Role, SupportAccessGrant, User
from apps.accounts.permissions import can
from apps.audit import services as audit
from apps.audit.models import AuditEvent, Category, Scope
from apps.billing import services as billing
from apps.billing.models import BillingPeriod
from apps.core.errors import BusinessError
from apps.licensing import services as licensing
from apps.tenancy.models import Tenant, TenantSettings

from .base import TenantAPIView, UserAPIView

# ------------------------------------------------------------------ /me


class MeView(UserAPIView):
    @extend_schema(summary="Usuario autenticado")
    def get(self, request):
        u = request.user
        return Response({"id": str(u.pk), "email": u.email, "username": u.username, "full_name": u.full_name})


class MyTenantsView(UserAPIView):
    @extend_schema(summary="Empresas del usuario con roles y derechos de uso (entitlements)")
    def get(self, request):
        memberships = Membership.all_objects.filter(user_id=request.user.pk, status=MembershipStatus.ACTIVE).select_related("tenant")
        out = []
        for m in memberships:
            roles = sorted(MembershipRole.all_objects.filter(membership_id=m.id).values_list("role", flat=True))
            from apps.core import context

            with context.tenant_context(m.tenant_id, user_id=request.user.pk):
                ent = licensing.entitlements(m.tenant_id)
            out.append(
                {"tenant_id": str(m.tenant_id), "name": m.tenant.name, "roles": roles, "entitlements": ent.as_dict() if ent else None}
            )
        return Response(out)


# ---------------------------------------------------------------- Empresa


class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = ["id", "name", "nit", "timezone"]
        read_only_fields = ["id", "name", "nit", "timezone"]


class TenantView(TenantAPIView):
    action_perms = {"GET": "tenant.view"}  # nombre, NIT y zona horaria los administra NautilusTech

    @extend_schema(responses=TenantSerializer, summary="Empresa activa")
    def get(self, request):
        return Response(TenantSerializer(Tenant.objects.get(pk=request.tenant_id)).data)


class TenantSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = TenantSettings
        exclude = ["tenant"]
        read_only_fields = ["updated_at"]

    def validate_doc_alert_days(self, value):
        if not isinstance(value, list) or not all(isinstance(v, int) and 0 < v <= 365 for v in value):
            raise serializers.ValidationError("Lista de días entre 1 y 365. Ejemplo: [30, 15, 7].")
        return sorted(set(value), reverse=True)


class TenantSettingsView(TenantAPIView):
    action_perms = {"GET": "tenant.view", "PATCH": "tenant_settings.edit"}

    @extend_schema(responses=TenantSettingsSerializer)
    def get(self, request):
        return Response(TenantSettingsSerializer(TenantSettings.objects.get(tenant_id=request.tenant_id)).data)

    @extend_schema(request=TenantSettingsSerializer, responses=TenantSettingsSerializer)
    def patch(self, request):
        obj = TenantSettings.objects.get(tenant_id=request.tenant_id)
        ser = TenantSettingsSerializer(obj, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        audit.record(
            category=Category.DATA,
            action="Configuración de empresa editada",
            request=request,
            tenant_id=request.tenant_id,
            scope=Scope.TENANT,
            obj=obj,
            changes=dict(request.data),
        )
        return Response(ser.data)


class SubscriptionView(TenantAPIView):
    """Solo lectura: la empresa no puede modificar plan, licencias ni vigencia."""

    action_perms = {"GET": "subscription.view"}
    allow_writes_when_suspended = True

    @extend_schema(summary="Suscripción, plan, módulos y licencias de la empresa")
    def get(self, request):
        ent = licensing.entitlements(request.tenant_id)
        if ent is None:
            return Response({})
        q = billing.quote(licensing.current_subscription(request.tenant_id))
        return Response(
            {
                **ent.as_dict(),
                "unit_price_cop": q.unit_price_cop,
                "monthly_estimate": {
                    "vehicles": q.vehicles,
                    "gross_cop": q.gross_cop,
                    "discount_cop": q.discount_cop,
                    "net_cop": q.net_cop,
                    "benefit": q.benefit_label,
                    "before_taxes": True,
                },
            }
        )


class BillingPeriodSerializer(serializers.ModelSerializer):
    paid_cop = serializers.SerializerMethodField()
    balance_cop = serializers.SerializerMethodField()

    class Meta:
        model = BillingPeriod
        fields = [
            "id",
            "period_start",
            "period_end",
            "plan_code",
            "unit_price_cop",
            "vehicles_billed",
            "gross_cop",
            "discount_cop",
            "net_cop",
            "benefit_label",
            "status",
            "due_date",
            "paid_cop",
            "balance_cop",
        ]

    def get_paid_cop(self, obj) -> int:
        return billing.paid_amount(obj)

    def get_balance_cop(self, obj) -> int:
        return billing.balance(obj)


class BillingPeriodsView(TenantAPIView):
    """Estado de cuenta interno con NautilusTech. No es factura electrónica."""

    action_perms = {"GET": "billing.view"}

    @extend_schema(responses=BillingPeriodSerializer(many=True), summary="Estado de cuenta (periodos y pagos registrados)")
    def get(self, request):
        rows = BillingPeriod.objects.filter(tenant_id=request.tenant_id)[:36]
        return Response(BillingPeriodSerializer(rows, many=True).data)


class ChangeRequestSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=500)


class SubscriptionChangeRequestView(TenantAPIView):
    action_perms = {"POST": "subscription.request_change"}
    allow_writes_when_suspended = True  # una empresa suspendida puede pedir reactivación

    @extend_schema(request=ChangeRequestSerializer, summary="Solicitar cambio de plan o licencias a NautilusTech (no modifica nada)")
    def post(self, request):
        ser = ChangeRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        audit.record(
            category=Category.SUBSCRIPTION,
            action="Solicitud de cambio de suscripción",
            request=request,
            tenant_id=request.tenant_id,
            scope=Scope.PLATFORM,
            reason=ser.validated_data["message"],
        )
        return Response({"detail": "Solicitud enviada a NautilusTech."}, status=status.HTTP_202_ACCEPTED)


# --------------------------------------------------- Usuarios e invitaciones


class MembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True, allow_null=True)
    username = serializers.CharField(source="user.username", read_only=True, allow_null=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    roles = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ["id", "email", "username", "full_name", "status", "roles", "version"]

    def get_roles(self, obj):
        return sorted(r.role for r in obj.roles.all())


class MembershipUpdateSerializer(serializers.Serializer):
    roles = serializers.ListField(child=serializers.ChoiceField(choices=Role.choices), required=False, allow_empty=False)
    status = serializers.ChoiceField(choices=[MembershipStatus.ACTIVE, MembershipStatus.SUSPENDED], required=False)
    version = serializers.IntegerField()


class MembershipListView(TenantAPIView):
    action_perms = {"GET": "users.view"}

    @extend_schema(responses=MembershipSerializer(many=True))
    def get(self, request):
        qs = Membership.objects.select_related("user").prefetch_related("roles").order_by("user__email")
        return Response(MembershipSerializer(qs, many=True).data)


class MembershipDetailView(TenantAPIView):
    action_perms = {"GET": "users.view", "PATCH": "users.change_roles"}

    def _get(self, pk):
        try:
            return Membership.objects.select_related("user").get(pk=pk)
        except (Membership.DoesNotExist, ValueError):
            from rest_framework.exceptions import NotFound

            raise NotFound() from None

    @extend_schema(responses=MembershipSerializer)
    def get(self, request, pk):
        return Response(MembershipSerializer(self._get(pk)).data)

    @extend_schema(request=MembershipUpdateSerializer, responses=MembershipSerializer)
    def patch(self, request, pk):
        m = self._get(pk)
        ser = MembershipUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if ser.validated_data["version"] != m.version:
            raise BusinessError(
                status_code=409, code="version_conflict", title="Otra persona modificó este registro.", server_version=m.version
            )
        try:
            if "roles" in ser.validated_data:
                account_services.set_roles(
                    membership=m, roles=set(ser.validated_data["roles"]), actor=request.user, actor_roles=request.roles, request=request
                )
            if "status" in ser.validated_data and ser.validated_data["status"] != m.status:
                if not can(request.roles, "users.suspend") or m.user_id == request.user.pk:
                    raise account_services.InvitationError("No puedes cambiar el estado de esta persona.")
                target_roles = {r.role for r in m.roles.all()}
                privileged = target_roles & {Role.OWNER, Role.ADMIN}
                # Por seguridad, el Dueño puede suspender de inmediato a un Administrador; reactivarlo es de NautilusTech.
                emergency = privileged == {Role.ADMIN} and Role.OWNER in request.roles and ser.validated_data["status"] == "SUSPENDIDA"
                if privileged and not emergency:
                    raise account_services.InvitationError("Solo NautilusTech cambia el estado de Dueños y Administradores.")
                m.refresh_from_db()
                m.status = ser.validated_data["status"]
                m.save(update_fields=["status", "updated_at", "version"])
                audit.record(
                    category=Category.PERMISSION,
                    action="Estado de usuario cambiado",
                    request=request,
                    tenant_id=request.tenant_id,
                    scope=Scope.TENANT,
                    obj=m,
                    changes={"estado": m.status},
                )
        except account_services.InvitationError as exc:
            raise BusinessError(status_code=403, code="permission_denied", title=str(exc)) from None
        m = self._get(pk)
        return Response(MembershipSerializer(m).data)


class InvitationSerializer(serializers.ModelSerializer):
    status = serializers.CharField(source="status_label", read_only=True)
    roles = serializers.ListField(child=serializers.ChoiceField(choices=Role.choices), allow_empty=False)

    class Meta:
        model = Invitation
        fields = ["id", "email", "roles", "status", "expires_at", "created_at"]
        read_only_fields = ["id", "status", "expires_at", "created_at"]


class InvitationListView(TenantAPIView):
    action_perms = {"GET": "users.view", "POST": "users.invite"}

    @extend_schema(responses=InvitationSerializer(many=True))
    def get(self, request):
        return Response(InvitationSerializer(Invitation.objects.all(), many=True).data)

    @extend_schema(request=InvitationSerializer, responses=InvitationSerializer)
    def post(self, request):
        from apps.accounts.permissions import assignable_roles

        ser = InvitationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        roles = set(ser.validated_data["roles"])
        if roles - assignable_roles(request.roles):
            raise BusinessError(status_code=403, code="permission_denied", title="No puedes asignar ese rol.")
        try:
            inv, _ = account_services.create_invitation(
                tenant_id=request.tenant_id,
                email=ser.validated_data["email"],
                roles=sorted(roles),
                invited_by=request.user,
                request=request,
            )
        except account_services.InvitationError as exc:
            raise BusinessError(status_code=409, code="invitation_conflict", title=str(exc)) from None
        return Response(InvitationSerializer(inv).data, status=status.HTTP_201_CREATED)


class InvitationRevokeView(TenantAPIView):
    action_perms = {"POST": "users.invite"}

    def post(self, request, pk):
        inv = Invitation.objects.filter(pk=pk, kind=InvitationKind.USER).first()
        if inv is None:
            from rest_framework.exceptions import NotFound

            raise NotFound()
        if inv.used_at is None and inv.revoked_at is None:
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
        return Response(InvitationSerializer(inv).data)


# -------------------------------------------------------- Acceso de soporte


class SupportGrantSerializer(serializers.ModelSerializer):
    staff_email = serializers.EmailField(write_only=True)
    hours = serializers.IntegerField(min_value=1, max_value=72, write_only=True)
    status = serializers.CharField(source="status_label", read_only=True)

    class Meta:
        model = SupportAccessGrant
        fields = ["id", "staff_email", "hours", "reason", "starts_at", "expires_at", "status"]
        read_only_fields = ["id", "starts_at", "expires_at", "status"]


class SupportAccessView(TenantAPIView):
    action_perms = {"GET": "support_access.view", "POST": "support_access.grant"}

    def get(self, request):
        return Response(SupportGrantSerializer(SupportAccessGrant.objects.all(), many=True).data)

    @extend_schema(request=SupportGrantSerializer, responses=SupportGrantSerializer)
    def post(self, request):
        ser = SupportGrantSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        staff = User.objects.filter(email=ser.validated_data["staff_email"].lower(), is_staff=True, is_active=True).first()
        if staff is None:
            raise serializers.ValidationError({"staff_email": "No corresponde a una cuenta de soporte de NautilusTech."})
        grant = SupportAccessGrant.objects.create(
            staff_user=staff,
            granted_by=request.user,
            reason=ser.validated_data["reason"],
            expires_at=timezone.now() + timedelta(hours=ser.validated_data["hours"]),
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
        return Response(SupportGrantSerializer(grant).data, status=status.HTTP_201_CREATED)


class SupportAccessRevokeView(TenantAPIView):
    action_perms = {"POST": "support_access.grant"}
    allow_writes_when_suspended = True

    def post(self, request, pk):
        grant = SupportAccessGrant.objects.filter(pk=pk).first()
        if grant is None:
            from rest_framework.exceptions import NotFound

            raise NotFound()
        if grant.revoked_at is None:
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
        return Response(SupportGrantSerializer(grant).data)


class AuditEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["id", "at", "actor_label", "category", "action", "object_type", "object_id", "changes", "reason"]


class AuditListView(TenantAPIView):
    action_perms = {"GET": "audit.view"}

    def get(self, request):
        qs = AuditEvent.objects.filter(tenant_id=request.tenant_id).order_by("-at")[:200]
        return Response(AuditEventSerializer(qs, many=True).data)
