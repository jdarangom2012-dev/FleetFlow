"""API de flota, servicios e inspecciones (Sprint 03)."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.accounts.permissions import can
from apps.core.errors import BusinessError
from apps.dispatch import services as dispatch
from apps.dispatch.models import Service, ServiceStatus
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver, Vehicle, VehicleStatus, VehicleType
from apps.inspections import services as inspections
from apps.inspections.models import Inspection
from apps.licensing import services as licensing

from .base import TenantAPIView


def _get(model, pk):
    obj = model.objects.filter(pk=pk).first()
    if obj is None or getattr(obj, "deleted_at", None):
        raise NotFound()
    return obj


# ---------------------------------------------------------------- Vehículos


class VehicleSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(required=False)
    type = serializers.ChoiceField(choices=VehicleType.choices)
    status = serializers.ChoiceField(choices=VehicleStatus.choices, required=False)

    class Meta:
        model = Vehicle
        fields = ["id", "plate", "type", "brand_model", "capacity", "odometer_km", "status", "version"]
        read_only_fields = ["version"]


class VehicleListView(TenantAPIView):
    action_perms = {"GET": "fleet.view", "POST": "vehicles.manage"}

    @extend_schema(responses=VehicleSerializer(many=True))
    def get(self, request):
        return Response(VehicleSerializer(Vehicle.objects.filter(deleted_at__isnull=True), many=True).data)

    @extend_schema(
        request=VehicleSerializer, responses=VehicleSerializer, summary="Registrar vehículo (consume una licencia; idempotente por id)"
    )
    def post(self, request):
        ser = VehicleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        if data.get("id") and (existing := Vehicle.objects.filter(pk=data["id"]).first()):
            return Response(VehicleSerializer(existing).data, status=status.HTTP_200_OK)  # reintento: no consume otro cupo
        v = fleet.create_vehicle(tenant_id=request.tenant_id, actor=request.user, request=request, **data)
        return Response(VehicleSerializer(v).data, status=status.HTTP_201_CREATED)


class VehicleStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=VehicleStatus.choices)


class VehicleStatusView(TenantAPIView):
    action_perms = {"POST": "vehicles.manage"}

    @extend_schema(
        request=VehicleStatusSerializer, responses=VehicleSerializer, summary="Activar, enviar a taller o inactivar (libera licencia)"
    )
    def post(self, request, pk):
        ser = VehicleStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = fleet.change_vehicle_status(_get(Vehicle, pk), ser.validated_data["status"], actor=request.user, request=request)
        return Response(VehicleSerializer(v).data)


class LicenseUsageView(TenantAPIView):
    action_perms = {"GET": "fleet.view"}

    def get(self, request):
        sub = licensing.current_subscription(request.tenant_id)
        used = licensing.vehicles_in_use(request.tenant_id)
        mx = sub.max_vehicles if sub else 0
        return Response({"used": used, "max": mx, "available": max(0, mx - used)})


# ------------------------------------------------------- Conductores / clientes


class DriverSerializer(serializers.ModelSerializer):
    class Meta:
        model = Driver
        fields = ["id", "full_name", "document_last4", "phone", "license_category", "license_expiry", "status", "user", "version"]
        read_only_fields = ["id", "version"]


class DriverListView(TenantAPIView):
    action_perms = {"GET": "fleet.view", "POST": "drivers.manage"}

    def get(self, request):
        return Response(DriverSerializer(Driver.objects.filter(deleted_at__isnull=True), many=True).data)

    @extend_schema(request=DriverSerializer, responses=DriverSerializer)
    def post(self, request):
        ser = DriverSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = ser.validated_data.get("user")
        if user is not None:
            from apps.accounts.permissions import roles_in

            if "DRIVER" not in roles_in(user, request.tenant_id):
                raise BusinessError(status_code=422, code="user_not_driver", title="La cuenta debe tener el rol Conductor en la empresa.")
        d = Driver.objects.create(tenant_id=request.tenant_id, **ser.validated_data)
        return Response(DriverSerializer(d).data, status=status.HTTP_201_CREATED)


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "name", "contact_name", "phone", "email", "nit", "version"]
        read_only_fields = ["id", "version"]


class CustomerListView(TenantAPIView):
    action_perms = {"GET": "fleet.view", "POST": "customers.manage"}

    def get(self, request):
        return Response(CustomerSerializer(Customer.objects.filter(deleted_at__isnull=True), many=True).data)

    @extend_schema(request=CustomerSerializer, responses=CustomerSerializer)
    def post(self, request):
        ser = CustomerSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        c = Customer.objects.create(tenant_id=request.tenant_id, **ser.validated_data)
        return Response(CustomerSerializer(c).data, status=status.HTTP_201_CREATED)


# ----------------------------------------------------------------- Servicios


class StopInSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["RECOGIDA", "DESTINO", "PARADA"], required=False)
    address = serializers.CharField(max_length=200)


class ServiceSerializer(serializers.ModelSerializer):
    stops = StopInSerializer(many=True, write_only=True)

    class Meta:
        model = Service
        fields = [
            "id",
            "customer",
            "reference",
            "scheduled_start",
            "scheduled_end",
            "passengers_count",
            "fare_cop",
            "invoiced",
            "notes",
            "status",
            "cancel_reason",
            "version",
            "stops",
        ]
        read_only_fields = ["id", "status", "cancel_reason", "version", "invoiced"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if not (request and can(getattr(request, "roles", set()), "services.billing")):
            # Tarifa y facturado: solo Dueño y Administrador (Juan, 10-dic-2026).
            data.pop("fare_cop", None)
            data.pop("invoiced", None)
        return data

    def validate(self, data):
        if data["scheduled_end"] <= data["scheduled_start"]:
            raise serializers.ValidationError({"scheduled_end": "Debe ser posterior al inicio."})
        return data


class ServiceListView(TenantAPIView):
    action_perms = {"GET": "services.view", "POST": "services.schedule"}

    @extend_schema(
        parameters=[
            OpenApiParameter("from", OpenApiTypes.DATE, description="Desde esta fecha (hora de Colombia), incluida."),
            OpenApiParameter("to", OpenApiTypes.DATE, description="Hasta esta fecha (hora de Colombia), incluida."),
        ]
    )
    def get(self, request):
        qs = Service.objects.select_related("customer").order_by("scheduled_start")
        qs = dispatch.filter_by_dates(qs, request.query_params.get("from"), request.query_params.get("to"))
        return Response(ServiceSerializer(qs[:500], many=True, context={"request": request}).data)

    @extend_schema(request=ServiceSerializer, responses=ServiceSerializer)
    def post(self, request):
        ser = ServiceSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        stops = data.pop("stops")
        s = dispatch.create_service(tenant_id=request.tenant_id, actor=request.user, stops=stops, request=request, **data)
        return Response(ServiceSerializer(s, context={"request": request}).data, status=status.HTTP_201_CREATED)


class AssignSerializer(serializers.Serializer):
    driver_id = serializers.UUIDField()
    vehicle_id = serializers.UUIDField()


class ServiceAssignView(TenantAPIView):
    action_perms = {"POST": "services.manage"}

    @extend_schema(request=AssignSerializer, responses=ServiceSerializer, summary="Asignar conductor y vehículo (sin solapes de horario)")
    def post(self, request, pk):
        ser = AssignSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        service = _get(Service, pk)
        dispatch.assign(
            service,
            driver=_get(Driver, ser.validated_data["driver_id"]),
            vehicle=_get(Vehicle, ser.validated_data["vehicle_id"]),
            actor=request.user,
            request=request,
        )
        service.refresh_from_db()
        return Response(ServiceSerializer(service, context={"request": request}).data)


class BillingSerializer(serializers.Serializer):
    fare_cop = serializers.IntegerField(min_value=0, max_value=999_999_999)
    invoiced = serializers.BooleanField()


class ServiceBillingView(TenantAPIView):
    action_perms = {"PATCH": "services.billing"}

    @extend_schema(request=BillingSerializer, responses=ServiceSerializer, summary="Tarifa y facturado sí/no (solo Dueño y Administrador)")
    def patch(self, request, pk):
        ser = BillingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        service = dispatch.set_billing(
            _get(Service, pk), actor=request.user, actor_roles=request.roles, request=request, **ser.validated_data
        )
        return Response(ServiceSerializer(service, context={"request": request}).data)


class TransitionSerializer(serializers.Serializer):
    to = serializers.ChoiceField(choices=ServiceStatus.choices)
    version = serializers.IntegerField()
    occurred_at = serializers.DateTimeField(required=False)
    odometer_km = serializers.IntegerField(min_value=0, required=False)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class ServiceTransitionView(TenantAPIView):
    action_perms = {"POST": "services.view"}  # el permiso fino lo decide dispatch.transition (conductor asignado o gestión)

    @extend_schema(request=TransitionSerializer, responses=ServiceSerializer, summary="Transición de estado validada en el servidor")
    def post(self, request, pk):
        ser = TransitionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        service = _get(Service, pk)
        if ser.validated_data["version"] != service.version:
            raise BusinessError(
                status_code=409, code="version_conflict", title="Otra persona modificó este servicio.", server_version=service.version
            )
        d = ser.validated_data
        service = dispatch.transition(
            service,
            d["to"],
            actor=request.user,
            actor_roles=request.roles,
            occurred_at=d.get("occurred_at"),
            odometer_km=d.get("odometer_km"),
            reason=d.get("reason", ""),
            source="api",
            request=request,
        )
        return Response(ServiceSerializer(service, context={"request": request}).data)


class ResolveSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=300)


class InspectionResolveView(TenantAPIView):
    action_perms = {"POST": "inspection.resolve"}

    @extend_schema(request=ResolveSerializer, summary="Resolver hallazgo crítico (habilita la salida)")
    def post(self, request, pk):
        ser = ResolveSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        insp = inspections.resolve(_get(Inspection, pk), actor=request.user, note=ser.validated_data["note"], request=request)
        return Response({"id": str(insp.id), "resolved": insp.resolved_at is not None})
