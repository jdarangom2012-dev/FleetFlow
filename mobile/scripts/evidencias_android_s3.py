"""Sprint 03 en el emulador: el conductor hace su servicio SIN conexión (inspección, salida, recogida, cierre)
y todo se confirma al volver la red. Requiere APK actualizado, servidor y `manage.py datos_demo`.

Uso: py -3.12 mobile/scripts/evidencias_android_s3.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import evidencias_android as ev  # noqa: E402

ev.OUT = ev.ROOT / "docs" / "sprint-03" / "evidencias"


def main():
    ev.OUT.mkdir(parents=True, exist_ok=True)
    line = next(l for l in ev.CREDS.read_text(encoding="utf-8").splitlines() if "| conductor@transportes-ejemplo.test |" in l)
    password = line.split("|")[2].strip()
    ev.adb("shell", "pm", "clear", ev.PKG)
    ev.network(True)
    ev.adb("shell", "monkey", "-p", ev.PKG, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(6)
    ev.type_into("Correo", "conductor@transportes-ejemplo.test")
    x, y = ev.find("Contraseña", exact=True)
    ev.adb("shell", "input", "tap", str(x), str(y + 120))
    ev.adb("shell", "input", "text", password)
    ev.adb("shell", "input", "keyevent", "4")
    ev.tap("Ingresar", exact=True)
    ev.find("Inicio", exact=True, timeout=30)
    time.sleep(5)  # bootstrap: descarga los servicios asignados

    ev.tap("Servicios", exact=True)
    time.sleep(1)
    ev.shot("app-mis-servicios")
    ev.network(False)  # desde aquí, todo sin señal
    ev.tap("Aeropuerto JMC")
    ev.shot("app-servicio-asignado-sin-red")
    ev.tap("Hacer inspección del vehículo")
    for label in ("Llantas (estado y presión)", "Luces y direccionales", "Frenos y freno de mano", "Aceite, refrigerante y frenos", "Cinturones de seguridad"):
        ev.tap(f"{label}: Bien", attr=("content-desc",))
    ev.shot("app-inspeccion")
    ev.tap("Guardar inspección", exact=True)
    x, y = ev.find("Odómetro inicial (km)")
    ev.adb("shell", "input", "tap", str(x), str(y + 120))
    ev.adb("shell", "input", "text", "45240")
    ev.adb("shell", "input", "keyevent", "4")
    ev.tap("Iniciar servicio", exact=True)
    ev.tap("Registrar recogida", exact=True)
    x, y = ev.find("Odómetro final (km)")
    ev.adb("shell", "input", "tap", str(x), str(y + 120))
    ev.adb("shell", "input", "text", "45288")
    ev.adb("shell", "input", "keyevent", "4")
    ev.shot("app-servicio-cierre-sin-red")
    ev.tap("Finalizar servicio", exact=True)
    time.sleep(1)
    ev.shot("app-servicio-finalizado-pendiente")

    ev.network(True)
    ev.tap("Sincronizar", exact=True)
    ev.tap("Sincronizar ahora", exact=True)
    time.sleep(8)
    ev.shot("app-sincronizado-servicio")
    ev.tap("Servicios", exact=True)
    time.sleep(1)
    ev.shot("app-mis-servicios-final")
    print("Listo. Capturas en", ev.OUT)


if __name__ == "__main__":
    sys.exit(main())
