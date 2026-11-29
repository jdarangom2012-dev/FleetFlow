"""Crea el bucket privado de comprobantes en el almacenamiento S3 compatible (desarrollo: SeaweedFS).

Idempotente. En producción el bucket lo crea la infraestructura; este comando solo se usa en dev/pruebas.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Crea el bucket S3 de comprobantes si no existe (solo desarrollo)."

    def handle(self, *args, **opts):
        if getattr(settings, "FF_ENVIRONMENT", "") == "production":
            raise CommandError("En producción el bucket lo gestiona la infraestructura.")
        cfg = settings.STORAGES["default"]
        if not cfg["BACKEND"].endswith("S3Storage"):
            self.stdout.write("Almacenamiento local de archivos: no hay bucket que crear.")
            return
        import boto3
        from botocore.exceptions import ClientError

        o = cfg["OPTIONS"]
        s3 = boto3.client(
            "s3",
            endpoint_url=o["endpoint_url"],
            aws_access_key_id=o["access_key"],
            aws_secret_access_key=o["secret_key"],
            region_name=o.get("region_name", "us-east-1"),
        )
        try:
            s3.head_bucket(Bucket=o["bucket_name"])
            self.stdout.write(f"El bucket {o['bucket_name']} ya existe.")
        except ClientError:
            s3.create_bucket(Bucket=o["bucket_name"])
            self.stdout.write(self.style.SUCCESS(f"Bucket {o['bucket_name']} creado (privado)."))
