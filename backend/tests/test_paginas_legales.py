"""Páginas legales públicas que exige Google Play: privacidad y eliminación de cuenta."""

import pytest

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("url", "texto"),
    [
        ("/privacidad/", "Política de privacidad de FleetFlow AI"),
        ("/eliminar-cuenta/", "Eliminar tu cuenta de FleetFlow AI"),
    ],
)
def test_pagina_publica_sin_sesion(client, url, texto):
    r = client.get(url)
    assert r.status_code == 200
    html = r.content.decode()
    assert texto in html
    assert "admin@nautilustech.app" in html
    # Pública: no redirige al ingreso ni muestra la navegación del panel.
    assert "Navegación principal" not in html


def test_privacidad_declara_ubicacion_solo_en_servicio(client):
    html = client.get("/privacidad/").content.decode()
    assert "Solo mientras tienes un servicio en curso" in html
    assert "pantalla apagada" in html
    assert "/eliminar-cuenta/" in html


def test_solo_lectura(client):
    assert client.post("/privacidad/").status_code == 405
