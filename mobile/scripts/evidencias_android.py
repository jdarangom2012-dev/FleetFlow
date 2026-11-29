"""Recorrido de evidencias en el emulador Android (datos ficticios de `manage.py datos_demo`).

Uso: py -3.12 mobile/scripts/evidencias_android.py
Requiere: emulador con el APK instalado, servidor de desarrollo en 127.0.0.1:8010 y adb en D:\\Android\\Sdk.
Prueba en el teléfono real (emulado) el flujo offline-first: novedad sin red → pendiente → envío al volver la red.
"""

import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ADB = r"D:\Android\Sdk\platform-tools\adb.exe"
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "sprint-02" / "evidencias"
CREDS = ROOT / "backend" / ".demo" / "credenciales.txt"
PKG = "com.nautilustech.fleetflow"


def adb(*args, check=True):
    return subprocess.run([ADB, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=check).stdout


def shot(name):
    adb("shell", "screencap", "-p", "/sdcard/ff.png")
    adb("pull", "/sdcard/ff.png", str(OUT / f"{name}.png"))
    print("captura", name)


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    xml = adb("shell", "cat", "/sdcard/ui.xml")
    return ET.fromstring(xml[xml.index("<?xml") :]).iter("node")


def find(text, attr=("text", "content-desc"), exact=False, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        for n in nodes():
            for a in attr:
                v = n.get(a) or ""
                if (v == text) if exact else (text in v):
                    x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
                    return (x1 + x2) // 2, (y1 + y2) // 2
        time.sleep(1)
    raise RuntimeError(f"No encontré '{text}' en pantalla")


def tap(text, **kw):
    x, y = find(text, **kw)
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(1.2)


def type_into(label, value):
    x, y = find(label)
    adb("shell", "input", "tap", str(x), str(y + 120))  # el campo está bajo su etiqueta
    adb("shell", "input", "text", value.replace(" ", "%s"))
    time.sleep(0.5)


def network(on: bool):
    state = "enable" if on else "disable"
    adb("shell", "svc", "wifi", state)
    adb("shell", "svc", "data", state)
    time.sleep(4)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    line = next(l for l in CREDS.read_text(encoding="utf-8").splitlines() if "| conductor@transportes-ejemplo.test |" in l)
    password = line.split("|")[2].strip()
    adb("shell", "pm", "clear", PKG)  # instalación limpia: sin sesión previa
    adb("reverse", "--remove-all", check=False)
    network(True)
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(6)
    shot("app-login")
    type_into("Correo", "conductor@transportes-ejemplo.test")
    x, y = find("Contraseña", exact=True)
    adb("shell", "input", "tap", str(x), str(y + 120))
    adb("shell", "input", "text", password)
    adb("shell", "input", "keyevent", "4")  # ocultar teclado
    tap("Ingresar", exact=True)
    find("Inicio", exact=True, timeout=30)
    time.sleep(4)
    shot("app-inicio-sincronizado")

    tap("Ayuda: Novedad", attr=("content-desc",))
    shot("app-ayuda-novedad")
    tap("Entendido", exact=True)

    network(False)
    tap("Reportar novedad")
    tap("Falla mecánica")
    type_into("Descripción", "Ruido en el freno delantero al bajar por Las Palmas")
    adb("shell", "input", "keyevent", "4")
    shot("app-formulario-novedad")
    tap("Guardar novedad", exact=True)
    time.sleep(2)
    shot("app-novedad-pendiente-sin-red")
    tap("Sincronización", exact=True)
    shot("app-centro-sincronizacion-sin-red")

    network(True)
    tap("Sincronizar ahora", exact=True)
    time.sleep(6)
    shot("app-centro-sincronizacion-enviado")
    tap("Novedades", exact=True)
    shot("app-novedad-enviada")

    tap("Más", exact=True)
    tap("Oscuro", exact=True)
    tap("Inicio", exact=True)
    shot("app-inicio-oscuro")
    print("Listo. Capturas en", OUT)


if __name__ == "__main__":
    sys.exit(main())
