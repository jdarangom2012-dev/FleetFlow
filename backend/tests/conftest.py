"""Fixtures con datos FICTICIOS (nunca datos reales, CLAUDE.md)."""

import itertools
from datetime import date, timedelta

import pytest
from django.test import Client
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice
from rest_framework.test import APIClient

from apps.accounts.models import Membership, MembershipRole, User
from apps.core import context
from apps.licensing import services as licensing
from apps.licensing.models import Plan, Subscription, SubscriptionStatus
from apps.tenancy.models import Tenant, TenantSettings

PASSWORD = "Prueba-Segura-2026!"
_seq = itertools.count(1)


@pytest.fixture(autouse=True)
def _clean_context():
    from django.core.cache import cache

    cache.clear()  # límites de intentos y throttling por prueba
    context._current.set(context.DbContext())
    yield
    context._current.set(context.DbContext())


def ensure_catalog():
    """Las pruebas transaccionales vacían la BD; se vuelve a sembrar el catálogo aprobado."""
    if not Plan.objects.exists():
        from importlib import import_module

        from django.apps import apps as django_apps

        import_module("apps.licensing.migrations.0004_catalogo_comercial").seed_catalog(django_apps)


def make_tenant(name=None, plan="PROFESIONAL", max_vehicles=25, status=SubscriptionStatus.ACTIVE, ends_at=None):
    ensure_catalog()
    n = next(_seq)
    with context.system_context():
        tenant = Tenant.objects.create(name=name or f"Transportes Ficticios {n} S.A.S.")
        TenantSettings.objects.create(tenant=tenant)
        Subscription.objects.create(
            tenant=tenant,
            plan=Plan.objects.get(code=plan),
            status=status,
            max_vehicles=max_vehicles,
            starts_at=date.today() - timedelta(days=30),
            ends_at=ends_at,
            unit_price_cop=licensing.list_price(Plan.objects.get(code=plan)),
        )
    return tenant


def make_member(tenant, roles=("DRIVER",), email=None):
    email = email or f"usuario{next(_seq)}@empresa-ficticia.test"
    user = User.objects.filter(email=email).first() or User.objects.create_user(
        email=email, password=PASSWORD, full_name="Persona Ficticia"
    )
    with context.system_context(tenant_id=tenant.id):
        m = Membership.all_objects.create(tenant=tenant, user=user)
        for r in roles:
            MembershipRole.all_objects.create(tenant=tenant, membership=m, role=r)
    return user


def add_totp(user):
    return TOTPDevice.objects.create(user=user, name="Autenticador", confirmed=True)


def current_code(device):
    return f"{totp(device.bin_key, device.step, device.t0, device.digits, device.drift):06d}"


def make_staff(superuser=True, email=None):
    email = email or f"staff{next(_seq)}@nautilustech.test"
    user = User.objects.create_user(email=email, password=PASSWORD, is_staff=True, is_superuser=superuser)
    device = add_totp(user)
    return user, device


@pytest.fixture
def tenant_a(db):
    return make_tenant("Transportes Alfa Ficticio S.A.S.")


@pytest.fixture
def tenant_b(db):
    return make_tenant("Rutas Beta Ficticia Ltda.")


@pytest.fixture
def api():
    return APIClient()


def jwt_for(user):
    from rest_framework_simplejwt.tokens import RefreshToken

    return str(RefreshToken.for_user(user).access_token)


def api_as(user, tenant=None):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(user)}")
    if tenant is not None:
        client.defaults["HTTP_X_TENANT_ID"] = str(tenant.id)
    return client


def staff_client(user, device):
    client = Client()
    from django.conf import settings

    resp = client.post(
        f"/{settings.ADMIN_URL}login/",
        {"username": user.email, "password": PASSWORD, "otp_token": current_code(device)},
    )
    assert resp.status_code == 302, resp.content[:500]
    return client
