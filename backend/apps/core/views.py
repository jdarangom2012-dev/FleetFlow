from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET


@require_GET
def health_live(request):
    return JsonResponse({"status": "ok"})


@require_GET
def health_ready(request):
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
        return JsonResponse({"status": "ok"})
    except Exception:  # noqa: BLE001 - sin detalles internos en la respuesta
        return JsonResponse({"status": "unavailable"}, status=503)


# Páginas legales públicas (Google Play exige la política y un canal para eliminar la cuenta).
LEGAL_CONTEXT = {"contact_email": "admin@nautilustech.app", "updated": "6 de diciembre de 2026"}


@require_GET
def legal_privacy(request):
    return render(request, "legal/privacidad.html", LEGAL_CONTEXT)


@require_GET
def legal_account_deletion(request):
    return render(request, "legal/eliminar_cuenta.html", LEGAL_CONTEXT)
