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

        # Contraseña común para pruebas locales (FF_DEMO_PASSWORD en .env, fuera de Git). Solo con DEBUG.
        fixed = settings.DEMO_PASSWORD if settings.DEBUG else ""

        def password():
            return fixed or secrets.token_urlsafe(14)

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
        self._comercial(admin)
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
        with context.system_context():
            esencial = Tenant.objects.get(name=EMPRESAS[1][0])
        member("dueno@rutas-demo.test", esencial, ["OWNER"], mfa=True)

        self._flota(tenant)
        self._finanzas(tenant)
        self._historial(tenant)
        self._cuidado(tenant)

        out = settings.BASE_DIR / ".demo"
        out.mkdir(exist_ok=True)
        Path(out / "credenciales.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Datos ficticios listos. Credenciales en {out / 'credenciales.txt'} (ignorado por Git)."))

    def _comercial(self, admin):
        """Sprint 05: cobro ficticio de la empresa demo (un mes pagado y el actual emitido) y una cuota de ejemplo."""
        from apps.billing import services as billing
        from apps.billing.models import BillingPeriod, Metric, UsageQuota

        with context.platform_context(user_id=admin.pk):
            sub = Subscription.objects.select_related("plan").get(tenant__name=EMPRESAS[0][0])
            if not BillingPeriod.objects.filter(subscription=sub).exists():
                sub.billing_starts_at = billing.add_months(date.today(), -1)
                licensing.save_subscription(sub, actor=admin, reason="Inicio de cobro de demostración")
                first = billing.issue_periods(sub)[0]
                billing.register_payment(
                    period=first,
                    amount_cop=first.net_cop,
                    paid_at=date.today() - timedelta(days=25),
                    method="TRANSFERENCIA",
                    reference="DEMO-0001",
                    actor=admin,
                )
            UsageQuota.objects.get_or_create(
                plan=Plan.objects.get(code="INTELIGENTE"), metric=Metric.OCR, defaults={"limit_per_vehicle": 30}
            )

    def _flota(self, tenant):
        """Sprint 03: vehículos, conductores vinculados, clientes y servicios ficticios."""
        from datetime import timedelta

        from django.utils import timezone

        from apps.dispatch import services as dispatch
        from apps.dispatch.models import Service
        from apps.fleet import services as fleet
        from apps.fleet.models import Customer, Driver, Vehicle

        owner = User.objects.get(email="dueno@transportes-ejemplo.test")
        conductor = User.objects.get(email="conductor@transportes-ejemplo.test")
        with context.tenant_context(tenant.id, user_id=owner.pk):
            if not Vehicle.objects.exists():
                for plate, kind, cap, odo in [
                    ("ABC123", "VAN", 15, 45230),
                    ("DEF456", "MICROBUS", 24, 120400),
                    ("GHI789", "AUTOMOVIL", 4, 30210),
                ]:
                    fleet.create_vehicle(tenant_id=tenant.id, actor=owner, plate=plate, type=kind, capacity=cap, odometer_km=odo)
            if not Driver.objects.exists():
                Driver.objects.create(full_name="Persona Ficticia", user=conductor, license_category="C2", phone="3000000000")
                Driver.objects.create(full_name="Conductor Suplente Ficticio", license_category="C1")
            if not Customer.objects.exists():
                Customer.objects.create(name="Colegio Ficticio de Envigado", contact_name="Coordinación de transporte")
                Customer.objects.create(name="Hotel Demo El Poblado")
            if not Service.objects.exists():
                van, driver = Vehicle.objects.get(plate="ABC123"), Driver.objects.get(user=conductor)
                cust = list(Customer.objects.all())
                base = timezone.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                trips = [
                    ("Aeropuerto JMC, Rionegro", "Hotel Demo El Poblado", 0, 6),
                    ("Calle 10 # 43-12, El Poblado", "Colegio Ficticio de Envigado", 4, 12),
                ]
                for pickup, dest, offset, pax in trips:
                    s = dispatch.create_service(
                        tenant_id=tenant.id,
                        actor=owner,
                        stops=[{"address": pickup}, {"address": dest}],
                        customer=cust[1] if offset == 0 else cust[0],
                        scheduled_start=base + timedelta(hours=offset),
                        scheduled_end=base + timedelta(hours=offset + 2),
                        passengers_count=pax,
                        fare_cop=280000,
                        notes="Esperar en la puerta principal",
                    )
                    dispatch.transition(s, "PROGRAMADO", actor=owner, actor_roles={"OWNER"})
                    dispatch.assign(s, driver=driver, vehicle=van, actor=owner)

    def _cuidado(self, tenant):
        """Sprint 08: documentos, planes e incidentes ficticios en distintos estados."""
        from django.utils import timezone

        from apps.documents import services as docs
        from apps.documents.models import Document
        from apps.fleet.models import Driver, Vehicle
        from apps.incidents import services as incidents
        from apps.incidents.models import Incident
        from apps.maintenance import services as maint
        from apps.maintenance.models import MaintenancePlan

        owner = User.objects.get(email="dueno@transportes-ejemplo.test")
        conductor = User.objects.get(email="conductor@transportes-ejemplo.test")
        with context.tenant_context(tenant.id, user_id=owner.pk):
            TenantSettings.objects.filter(tenant=tenant, emergency_phone="").update(
                emergency_name="Coordinación Demo", emergency_phone="300 000 0000"
            )
            day = docs.today(tenant.id)
            abc, deff = Vehicle.objects.get(plate="ABC123"), Vehicle.objects.get(plate="DEF456")
            if not Document.objects.exists():
                for vehicle, kind, days in ((abc, "SOAT", 5), (abc, "RTM", 200), (deff, "SOAT", -3), (deff, "POLIZA", 25)):
                    docs.create(
                        tenant_id=tenant.id,
                        actor=owner,
                        type=kind,
                        vehicle=vehicle,
                        number="DEMO-0001",
                        expires_at=day + timedelta(days=days),
                    )
                docs.create(
                    tenant_id=tenant.id,
                    actor=owner,
                    type="LICENCIA",
                    driver=Driver.objects.get(user=conductor),
                    expires_at=day + timedelta(days=300),
                )
            if not MaintenancePlan.objects.exists():
                for vehicle, name, km, days, back in (
                    (abc, "Cambio de aceite", 5000, 180, 4700),
                    (deff, "Revisión de frenos", 10000, None, 10200),
                    (deff, "Alineación y balanceo", None, 365, 0),
                ):
                    maint.create_plan(
                        tenant_id=tenant.id,
                        actor=owner,
                        vehicle=vehicle,
                        name=name,
                        every_km=km,
                        every_days=days,
                        last_km=vehicle.odometer_km - back,
                        last_date=day - timedelta(days=60),
                    )
            if not Incident.objects.filter(vehicle=abc).exists():
                incidents.report(
                    tenant_id=tenant.id,
                    actor=conductor,
                    type="MECANICA",
                    severity="ALTA",
                    vehicle=abc,
                    description="Ruido ficticio en el freno delantero al bajar por Las Palmas",
                    occurred_at=timezone.now() - timedelta(hours=3),
                )

    def _historial(self, tenant):
        """Sprint 06: viajes y gastos ficticios de seis meses para el dashboard y los reportes."""
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from psycopg.types.range import TimestamptzRange

        from apps.billing.services import add_months
        from apps.dispatch.models import Assignment, Service, Stop, Trip
        from apps.expenses.models import Expense, ExpenseCategory
        from apps.fleet.models import Customer, Driver, Vehicle

        tz = ZoneInfo("America/Bogota")
        owner = User.objects.get(email="dueno@transportes-ejemplo.test")
        with context.tenant_context(tenant.id, user_id=owner.pk):
            if Service.objects.filter(reference__startswith="HIST-").exists():
                return
            drivers = list(Driver.objects.order_by("full_name"))
            customers = list(Customer.objects.order_by("name"))
            cat = {c.code: c for c in ExpenseCategory.objects.all()}
            routes = [
                ("Aeropuerto JMC, Rionegro", "Hotel Demo El Poblado", 280000, 42),
                ("Calle 10 # 43-12, El Poblado", "Colegio Ficticio de Envigado", 150000, 18),
                ("Terminal del Norte", "Centro Empresarial Ficticio", 190000, 25),
            ]
            today = datetime.now(tz).date()
            n = 0
            for back in range(5, -1, -1):
                month = add_months(today.replace(day=1), -back)
                for vi, plate in enumerate(("ABC123", "DEF456", "GHI789")):
                    vehicle = Vehicle.objects.get(plate=plate)
                    for k in range(4 + (5 - back) // 2 - vi):
                        end = datetime(month.year, month.month, 3 + k * 4 + vi, 9 + vi * 3, 0, tzinfo=tz)
                        if end >= datetime.now(tz):
                            continue
                        n += 1
                        origin, dest, fare, km = routes[(k + vi) % 3]
                        s = Service.objects.create(
                            customer=customers[n % len(customers)],
                            reference=f"HIST-{n:03d}",
                            scheduled_start=end - timedelta(hours=1),
                            scheduled_end=end,
                            passengers_count=6,
                            fare_cop=fare + back * 1000,
                            status="FINALIZADO",
                            created_by=owner,
                        )
                        Stop.objects.create(service=s, sequence=1, kind="RECOGIDA", address=origin, status="COMPLETADO", completed_at=end)
                        Stop.objects.create(service=s, sequence=2, kind="DESTINO", address=dest, status="COMPLETADO", completed_at=end)
                        a = Assignment.objects.create(
                            service=s,
                            driver=drivers[vi % len(drivers)],
                            vehicle=vehicle,
                            period=TimestamptzRange(end - timedelta(hours=1), end),
                            assigned_by=owner,
                        )
                        Trip.objects.create(
                            service=s,
                            assignment=a,
                            started_at=end - timedelta(hours=1),
                            ended_at=end,
                            odometer_start=10000 + n * 60,
                            odometer_end=10000 + n * 60 + km,
                            status="CERRADO",
                        )
                        common = {"driver": a.driver, "vehicle": vehicle, "status": "APROBADO", "created_by": owner, "reviewed_by": owner}
                        Expense.objects.create(
                            service=s, category=cat["PEAJE"], amount_cop=18000, occurred_at=end, vendor_name="Peaje Ficticio", **common
                        )
                        if k % 2 == 0:
                            Expense.objects.create(
                                category=cat["LAVADO"],
                                amount_cop=35000 + vi * 60000,
                                occurred_at=end,
                                vendor_name="Lavadero Ficticio",
                                **common,
                            )

    def _finanzas(self, tenant):
        """Sprint 04: un anticipo y gastos ficticios del conductor demo (pendientes y aprobados)."""
        from datetime import timedelta

        from django.utils import timezone

        from apps.expenses import services as fin
        from apps.expenses.models import Advance, Expense, ExpenseCategory
        from apps.fleet.models import Driver, Vehicle

        owner = User.objects.get(email="dueno@transportes-ejemplo.test")
        conductor = User.objects.get(email="conductor@transportes-ejemplo.test")
        with context.tenant_context(tenant.id, user_id=owner.pk):
            fin.ensure_categories(tenant.id)
            driver = Driver.objects.get(user=conductor)
            van = Vehicle.objects.get(plate="ABC123")
            now = timezone.now()
            if not Advance.objects.exists():
                fin.create_advance(
                    tenant_id=tenant.id,
                    driver=driver,
                    amount_cop=500000,
                    delivered_at=now - timedelta(days=1),
                    actor=owner,
                    notes="Anticipo ficticio de ruta",
                )
            if not Expense.objects.exists():
                cat = {c.code: c for c in ExpenseCategory.objects.all()}
                fin.create_expense(
                    tenant_id=tenant.id,
                    actor=conductor,
                    actor_roles={"DRIVER"},
                    driver=driver,
                    vehicle=van,
                    category=cat["COMBUSTIBLE"],
                    amount_cop=120000,
                    occurred_at=now - timedelta(hours=20),
                    vendor_name="Estación Ficticia Las Palmas",
                    fuel={"fuel_type": "ACPM", "quantity": "8.500", "unit": "GAL", "odometer_km": 45300, "full_tank": True},
                )
                peaje = fin.create_expense(
                    tenant_id=tenant.id,
                    actor=conductor,
                    actor_roles={"DRIVER"},
                    driver=driver,
                    vehicle=van,
                    category=cat["PEAJE"],
                    amount_cop=18000,
                    occurred_at=now - timedelta(hours=19),
                    vendor_name="Peaje Ficticio",
                )
                if not fin.receipt_missing(peaje):
                    fin.approve(peaje, actor=owner)
                fin.create_expense(
                    tenant_id=tenant.id,
                    actor=conductor,
                    actor_roles={"DRIVER"},
                    driver=driver,
                    vehicle=van,
                    category=cat["ALIMENTACION"],
                    amount_cop=32000,
                    occurred_at=now - timedelta(hours=16),
                    vendor_name="Restaurante Demo",
                )
