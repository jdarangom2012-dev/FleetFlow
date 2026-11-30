"""Recorridos GPS FICTICIOS para desarrollo y capturas del manual. Prohibido en producción.

Usa el mismo servicio de recepción que la app. `--segundos N` sigue enviando posiciones en vivo.
"""

import math
import time
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from psycopg.types.range import TimestamptzRange

from apps.accounts.models import Membership, MembershipRole, User
from apps.core import context
from apps.dispatch.models import Assignment, Service, Trip
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver, Vehicle
from apps.sync.models import Device
from apps.tenancy.models import Tenant
from apps.tracking import services
from apps.tracking.models import Geofence, GPSPoint

# Puntos de paso inventados sobre el Valle de Aburrá; no son recorridos de personas reales.
ROUTES = {
    "SIM101": [(6.1690, -75.5860), (6.1860, -75.5810), (6.2000, -75.5770), (6.2110, -75.5745), (6.2300, -75.5710), (6.2470, -75.5690)],
    "SIM102": [(6.2640, -75.5660), (6.2520, -75.5740), (6.2400, -75.5790), (6.2250, -75.5800), (6.2100, -75.5850)],
    "SIM103": [(6.3400, -75.5550), (6.3150, -75.5560), (6.2900, -75.5620), (6.2750, -75.5680)],
}
LAG_MINUTES = {"SIM101": 0, "SIM102": 3, "SIM103": 25}  # en línea, con retraso y sin señal


def along(route, f):
    x = min(max(f, 0), 0.9999) * (len(route) - 1)
    i = int(x)
    (a, b), (c, d) = route[i], route[i + 1]
    return a + (c - a) * (x - i), b + (d - b) * (x - i)


class Command(BaseCommand):
    help = "Genera recorridos GPS ficticios (no usar en producción)."

    def add_arguments(self, parser):
        parser.add_argument("--segundos", type=int, default=0, help="Sigue enviando en vivo durante N segundos.")

    def handle(self, *args, **opts):
        if getattr(settings, "FF_ENVIRONMENT", "") == "production":
            raise CommandError("Comando prohibido en producción.")
        owner = User.objects.get(email="dueno@transportes-ejemplo.test")
        with context.system_context():
            tenant = Tenant.objects.get(name="Transportes Ejemplo S.A.S.")
        users = {}
        for n, plate in enumerate(ROUTES, 1):
            email = f"gps{n}@transportes-ejemplo.test"
            user = User.objects.filter(email=email).first() or User.objects.create_user(
                email=email, password=None, full_name=f"Conductor Simulado {n}"
            )
            with context.system_context(tenant_id=tenant.id):
                m, _ = Membership.all_objects.get_or_create(tenant=tenant, user=user)
                MembershipRole.all_objects.get_or_create(tenant=tenant, membership=m, role="DRIVER")
            users[plate] = user
        now = timezone.now().replace(microsecond=0)
        live = {}
        with context.tenant_context(tenant.id, user_id=owner.pk):
            Trip.objects.filter(service__reference__startswith="SIM-", ended_at__isnull=True).update(ended_at=now, status="CERRADO")
            Service.objects.filter(reference__startswith="SIM-").update(status="FINALIZADO")
            GPSPoint.objects.filter(trip__service__reference__startswith="SIM-").delete()
            if not Geofence.objects.filter(deleted_at__isnull=True).exists():
                Geofence.objects.create(
                    name="Terminal Ficticia",
                    latitude="6.211000",
                    longitude="-75.574500",
                    radius_m=600,
                    speed_limit_kmh=40,
                    created_by=owner,
                )
            customer = Customer.objects.first()
            for plate, user in users.items():
                vehicle = Vehicle.objects.filter(plate=plate).first() or fleet.create_vehicle(
                    tenant_id=tenant.id, actor=owner, plate=plate, type="VAN", capacity=12, odometer_km=1000
                )
                driver, _ = Driver.objects.get_or_create(user=user, defaults={"full_name": user.full_name})
                start = now - timedelta(minutes=50)
                s = Service.objects.create(
                    customer=customer,
                    reference=f"SIM-{plate[3:]}",
                    scheduled_start=start,
                    scheduled_end=now + timedelta(hours=1),
                    status="RECOGIDO",
                    created_by=owner,
                )
                a = Assignment.objects.create(
                    service=s,
                    driver=driver,
                    vehicle=vehicle,
                    assigned_by=owner,
                    period=TimestamptzRange(now - timedelta(seconds=1), now),
                )
                Trip.objects.create(service=s, assignment=a, started_at=start, odometer_start=1000)
                device = Device.objects.filter(user=user).first() or Device.objects.create(user=user, platform="android")
                live[plate] = (user, device, s)
        for plate, (user, device, s) in live.items():
            end = now - timedelta(minutes=LAG_MINUTES[plate])
            total = int((end - start).total_seconds()) // 30
            pts = [self.point(s, plate, i / total * 0.8, end - timedelta(seconds=30 * (total - i)), i) for i in range(1, total + 1)]
            with context.tenant_context(tenant.id, user_id=user.pk):
                r = services.ingest(tenant_id=tenant.id, user=user, device_id=device.pk, raw_points=pts)
            self.stdout.write(f"{plate}: {r['accepted']} posiciones")
        user, device, s = live["SIM101"]
        until, f = time.monotonic() + opts["segundos"], 0.8
        while time.monotonic() < until:
            time.sleep(5)
            f += 0.004
            with context.tenant_context(tenant.id, user_id=user.pk):
                services.ingest(
                    tenant_id=tenant.id, user=user, device_id=device.pk, raw_points=[self.point(s, "SIM101", f, timezone.now(), 0)]
                )
        self.stdout.write(self.style.SUCCESS("Listo. Datos ficticios."))

    @staticmethod
    def point(s, plate, f, at, i):
        lat, lon = along(ROUTES[plate], f)
        speed = 96 if plate == "SIM101" and 30 <= i <= 40 else 32 + 8 * math.sin(i)
        return {
            "id": str(uuid.uuid4()), "service_id": str(s.pk), "lat": lat, "lon": lon, "accuracy": 8,
            "speed_kmh": round(speed, 1), "heading": None, "captured_at": at.isoformat(),
        }  # fmt: skip
