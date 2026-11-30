"""Deja un servicio FICTICIO asignado al conductor demo para probar el GPS en un celular. Prohibido en producción."""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.core import context
from apps.dispatch import services as dispatch
from apps.dispatch.models import Service
from apps.fleet.models import Customer, Driver, Vehicle
from apps.tenancy.models import Tenant


class Command(BaseCommand):
    help = "Crea un servicio ficticio para probar el GPS en un celular (no usar en producción)."

    def handle(self, *args, **opts):
        if getattr(settings, "FF_ENVIRONMENT", "") == "production":
            raise CommandError("Comando prohibido en producción.")
        owner = User.objects.get(email="dueno@transportes-ejemplo.test")
        conductor = User.objects.get(email="conductor@transportes-ejemplo.test")
        with context.system_context():
            tenant = Tenant.objects.get(name="Transportes Ejemplo S.A.S.")
        with context.tenant_context(tenant.id, user_id=owner.pk):
            open_ = Service.objects.filter(reference="PRUEBA-GPS")
            if open_.filter(status__in=["EN_CAMINO", "RECOGIDO"]).exists():
                raise CommandError("Ya hay un servicio PRUEBA-GPS en curso: finalízalo en la app primero.")
            for old in open_.filter(status__in=["BORRADOR", "PROGRAMADO", "ASIGNADO"]):
                dispatch.transition(old, "CANCELADO", actor=owner, actor_roles={"OWNER"}, reason="Reinicio de la prueba de GPS")
            start = timezone.now().replace(second=0, microsecond=0) + timedelta(minutes=5)
            s = dispatch.create_service(
                tenant_id=tenant.id,
                actor=owner,
                stops=[{"address": "Origen de prueba"}, {"address": "Destino de prueba"}],
                customer=Customer.objects.first(),
                reference="PRUEBA-GPS",
                scheduled_start=start,
                scheduled_end=start + timedelta(hours=2),
                passengers_count=1,
            )
            dispatch.transition(s, "PROGRAMADO", actor=owner, actor_roles={"OWNER"})
            dispatch.assign(s, driver=Driver.objects.get(user=conductor), vehicle=Vehicle.objects.get(plate="GHI789"), actor=owner)
        self.stdout.write(self.style.SUCCESS("Servicio PRUEBA-GPS asignado a conductor@transportes-ejemplo.test (vehículo GHI789)."))
