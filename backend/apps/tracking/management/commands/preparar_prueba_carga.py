"""Empresa FICTICIA para la prueba de carga: N vehículos en servicio con su conductor y dispositivo.

Imprime en la salida un JSON con la empresa, los servicios y tokens de acceso de 15 minutos (datos ficticios).
Prohibido en producción, salvo en la copia local de la pila de producción con FF_PERMITIR_PRUEBA_CARGA=1.
"""

import json
import os
from datetime import date, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from psycopg.types.range import TimestamptzRange
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Membership, MembershipRole, User
from apps.core import context
from apps.dispatch.models import Assignment, Service, Trip
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver, Vehicle
from apps.licensing import services as licensing
from apps.licensing.models import Plan, Subscription, SubscriptionStatus
from apps.sync.models import Device
from apps.tenancy.models import Tenant, TenantSettings

NAME = "Carga Ficticia S.A.S."
DOMAIN = "carga-ficticia.test"


class Command(BaseCommand):
    help = "Prepara una empresa ficticia para la prueba de carga (no usar en producción real)."

    def add_arguments(self, parser):
        parser.add_argument("--vehiculos", type=int, default=50)

    def handle(self, *args, **opts):
        if getattr(settings, "FF_ENVIRONMENT", "") == "production" and os.environ.get("FF_PERMITIR_PRUEBA_CARGA") != "1":
            raise CommandError("Comando prohibido en producción.")
        n = opts["vehiculos"]
        admin = User.objects.filter(is_superuser=True).order_by("date_joined").first()
        if admin is None:
            admin = User.objects.create_user(
                email=f"nautilus@{DOMAIN}", password=None, full_name="Plataforma Ficticia", is_staff=True, is_superuser=True
            )

        def user(email, roles, tenant):
            u = User.objects.filter(email=email).first() or User.objects.create_user(
                email=email, password=None, full_name="Persona Ficticia"
            )
            with context.system_context(tenant_id=tenant.id):
                m, _ = Membership.all_objects.get_or_create(tenant=tenant, user=u)
                for r in roles:
                    MembershipRole.all_objects.get_or_create(tenant=tenant, membership=m, role=r)
            return u

        with context.system_context():
            tenant, created = Tenant.objects.get_or_create(name=NAME, defaults={"created_by": admin})
            TenantSettings.objects.get_or_create(tenant=tenant)
        if created:
            with context.platform_context(user_id=admin.pk):
                sub = Subscription(
                    tenant=tenant,
                    plan=Plan.objects.get(code="PROFESIONAL"),
                    status=SubscriptionStatus.ACTIVE,
                    max_vehicles=n + 5,
                    starts_at=date.today() - timedelta(days=1),
                    ends_at=date.today() + timedelta(days=30),
                )
                licensing.save_subscription(sub, actor=admin, reason="Prueba de carga con datos ficticios")
        owner = user(f"dueno@{DOMAIN}", ["OWNER"], tenant)
        now = timezone.now().replace(microsecond=0)
        drivers = []
        with context.tenant_context(tenant.id, user_id=owner.pk):
            Trip.objects.filter(service__reference__startswith="CARGA-", ended_at__isnull=True).update(ended_at=now, status="CERRADO")
            Service.objects.filter(reference__startswith="CARGA-").exclude(status="FINALIZADO").update(status="FINALIZADO")
            customer = Customer.objects.first() or Customer.objects.create(name="Cliente Ficticio")
            for i in range(1, n + 1):
                plate = f"CAR{i:03d}"
                u = user(f"conductor{i}@{DOMAIN}", ["DRIVER"], tenant)
                vehicle = Vehicle.objects.filter(plate=plate).first() or fleet.create_vehicle(
                    tenant_id=tenant.id, actor=owner, plate=plate, type="VAN", capacity=12, odometer_km=1000
                )
                driver, _ = Driver.objects.get_or_create(user=u, defaults={"full_name": f"Conductor Ficticio {i}"})
                s = Service.objects.create(
                    customer=customer,
                    reference=f"CARGA-{i:03d}-{now:%H%M%S}",
                    scheduled_start=now - timedelta(minutes=5),
                    scheduled_end=now + timedelta(hours=3),
                    status="RECOGIDO",
                    created_by=owner,
                )
                a = Assignment.objects.create(
                    service=s, driver=driver, vehicle=vehicle, assigned_by=owner, period=TimestamptzRange(now - timedelta(seconds=1), now)
                )
                Trip.objects.create(service=s, assignment=a, started_at=now - timedelta(minutes=5), odometer_start=1000)
                device = Device.objects.filter(user=u, revoked_at__isnull=True).first() or Device.objects.create(user=u, platform="android")
                drivers.append({"service_id": str(s.pk), "device_id": str(device.pk), "token": str(RefreshToken.for_user(u).access_token)})
        out = {"tenant_id": str(tenant.pk), "owner_token": str(RefreshToken.for_user(owner).access_token), "drivers": drivers}
        self.stdout.write(json.dumps(out))
