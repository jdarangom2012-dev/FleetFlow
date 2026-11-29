"""Crea una cuenta de personal NautilusTech con MFA (TOTP) ya configurado.

Uso:
    python manage.py crear_staff --email persona@nautilustech.example --superadmin

La contraseña se genera al azar y se muestra una sola vez, igual que la URI otpauth://
para registrar la app autenticadora. Nada se guarda en archivos.
"""

import secrets

from django.core.management.base import BaseCommand, CommandError
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Crea personal NautilusTech (superadministrador o soporte) con MFA."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--nombre", default="")
        parser.add_argument("--superadmin", action="store_true", help="Sin esta opción la cuenta es de soporte (solo lectura).")

    def handle(self, *args, **opts):
        email = opts["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise CommandError("Ya existe una cuenta con ese correo.")
        password = secrets.token_urlsafe(18)
        user = User.objects.create_user(
            email=email, password=password, full_name=opts["nombre"], is_staff=True, is_superuser=opts["superadmin"]
        )
        device = TOTPDevice.objects.create(user=user, name="Autenticador", confirmed=True)
        self.stdout.write(self.style.SUCCESS(f"Cuenta creada: {email} ({'Superadministrador' if user.is_superuser else 'Soporte'})"))
        self.stdout.write(f"Contraseña inicial (cámbiala al entrar): {password}")
        self.stdout.write(f"Registra el MFA con esta URI en tu app autenticadora: {device.config_url}")
