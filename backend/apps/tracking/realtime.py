"""Tiempo real: tickets de un solo uso y canal por empresa (ADR-026).

El ticket lo pide una sesión ya autenticada; vale 60 s, se usa una vez y queda ligado a usuario y empresa.
La conexión se revalida cada minuto y se cierra a los 15: el navegador pide otro ticket.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from urllib.parse import parse_qs

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.layers import get_channel_layer
from django.core.cache import cache

from apps.core import context

TICKET_TTL = 60
MAX_SESSION = 15 * 60
RECHECK = 60
log = logging.getLogger(__name__)


def group_name(tenant_id) -> str:
    return f"fleet.{str(tenant_id).replace('-', '')}"


def issue_ticket(user, tenant_id) -> str:
    ticket = secrets.token_urlsafe(32)
    cache.set(f"ws-ticket:{ticket}", f"{user.pk}|{tenant_id}", TICKET_TTL)
    return ticket


def redeem_ticket(ticket: str) -> tuple[str, str] | None:
    """Un solo uso, también con dos conexiones a la vez: solo una logra agregar la marca."""
    if not ticket or len(ticket) > 100:
        return None
    value = cache.get(f"ws-ticket:{ticket}")
    if value is None or not cache.add(f"ws-used:{ticket}", 1, TICKET_TTL * 2):
        return None
    cache.delete(f"ws-ticket:{ticket}")
    user_id, tenant_id = value.split("|")
    return user_id, tenant_id


def can_view(user_id, tenant_id) -> bool:
    from apps.accounts.models import User
    from apps.accounts.permissions import can, roles_in
    from apps.licensing import services as licensing

    user = User.objects.filter(pk=user_id, is_active=True, is_staff=False).first()
    with context.tenant_context(tenant_id, user_id=user_id):
        return bool(user) and can(roles_in(user, tenant_id), "tracking.view") and licensing.has_module(tenant_id, "GPS")


def _snapshot(user_id, tenant_id) -> list[dict]:
    from .services import latest

    with context.tenant_context(tenant_id, user_id=user_id):
        return latest()


def broadcast_position(tenant_id, vehicle_id) -> None:
    """Nunca hace fallar la recepción: si el canal no responde, el panel consulta por su cuenta."""
    from .services import latest_queryset, serialize_latest

    try:
        x = latest_queryset().get(vehicle_id=vehicle_id)
        async_to_sync(get_channel_layer().group_send)(group_name(tenant_id), {"type": "fleet.position", "data": serialize_latest(x)})
    except Exception:
        log.exception("No se pudo difundir la posición")


class FleetConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.group = None
        self.task = None
        ticket = parse_qs(self.scope.get("query_string", b"").decode("latin-1")).get("ticket", [""])[0]
        redeemed = await database_sync_to_async(redeem_ticket)(ticket)
        if redeemed is None or not await database_sync_to_async(can_view)(*redeemed):
            await self.close(code=4403)
            return
        self.user_id, self.tenant_id = redeemed
        self.group = group_name(self.tenant_id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        await self.send_json({"type": "snapshot", "vehicles": await database_sync_to_async(_snapshot)(*redeemed)})
        self.task = asyncio.create_task(self._watch())

    async def _watch(self):
        end = time.monotonic() + MAX_SESSION
        while time.monotonic() < end:
            await asyncio.sleep(RECHECK)
            if not await database_sync_to_async(can_view)(self.user_id, self.tenant_id):
                await self.close(code=4403)
                return
        await self.close(code=4001)  # renovar ticket

    async def disconnect(self, code):
        if self.task:
            self.task.cancel()
        if self.group:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        """El canal es de solo lectura: lo que envíe el cliente se ignora."""

    async def fleet_position(self, event):
        await self.send_json({"type": "position", "vehicle": event["data"]})
