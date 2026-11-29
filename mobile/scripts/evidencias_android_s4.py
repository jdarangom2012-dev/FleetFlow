"""Sprint 04 en el emulador: el conductor registra combustible SIN conexión con foto del comprobante;
al volver la red se envían el gasto y la foto. Fase B (tras aprobar en el panel): el conductor ve el gasto aprobado.

Uso:
  py -3.12 mobile/scripts/evidencias_android_s4.py a   # registrar sin red y sincronizar
  py -3.12 mobile/scripts/evidencias_android_s4.py b   # ver la aprobación
Requiere APK actualizado, servidor en 127.0.0.1:8010 y `manage.py datos_demo`. Imagen de recibo FICTICIA.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import evidencias_android as ev  # noqa: E402

ev.OUT = ev.ROOT / "docs" / "sprint-04" / "evidencias"


def recibo_ficticio() -> Path:
    from PIL import Image, ImageDraw

    import tempfile

    p = Path(tempfile.gettempdir()) / "recibo-ficticio.jpg"
    img = Image.new("RGB", (600, 800), "white")
    d = ImageDraw.Draw(img)
    for i, t in enumerate(["ESTACION FICTICIA LAS PALMAS", "RECIBO DE PRUEBA - NO VALIDO", "ACPM  8,5 GAL", "TOTAL  $120.000", "DATOS FICTICIOS"]):
        d.text((40, 80 + i * 60), t, fill="black")
    img.save(p, "JPEG", quality=85)
    return p


SAFE_BOTTOM = 2200  # debajo empiezan la barra de pestañas y el área de gestos


def scroll_find(text, tries=8, margin=0):
    """Busca el texto desplazando el formulario; exige que quede `margin` px por encima de la barra de pestañas."""
    for _ in range(tries):
        try:
            x, y = ev.find(text, timeout=2)
            if y + margin < SAFE_BOTTOM:
                return x, y
        except RuntimeError:
            pass
        ev.adb("shell", "input", "swipe", "540", "1600", "540", "1000", "500")
        time.sleep(1)
    raise RuntimeError(f"No encontré '{text}'")


def hide_kb():
    """Atrás solo si el teclado está visible; si no, Atrás cerraría la app."""
    if "mInputShown=true" in ev.adb("shell", "dumpsys", "input_method"):
        ev.adb("shell", "input", "keyevent", "4")


def fill(label, value):
    x, y = scroll_find(label, margin=160)
    ev.adb("shell", "input", "tap", str(x), str(y + 120))
    ev.adb("shell", "input", "text", value)
    time.sleep(0.5)
    hide_kb()
    time.sleep(0.6)


def tap_scroll(text, **kw):
    x, y = scroll_find(text)
    ev.adb("shell", "input", "tap", str(x), str(y))
    time.sleep(1.2)


def dismiss_anr():
    """El emulador en frío a veces muestra «X isn't responding» del launcher: se cierra ese proceso, no la app."""
    for _ in range(4):
        texts = [n.get("text") or "" for n in ev.nodes()]
        if not any("isn't responding" in t for t in texts):
            return
        ev.tap("Close app", exact=True, timeout=3)
        time.sleep(3)


def login():
    line = next(l for l in ev.CREDS.read_text(encoding="utf-8").splitlines() if "| conductor@transportes-ejemplo.test |" in l)
    password = line.split("|")[2].strip()
    ev.adb("shell", "pm", "clear", ev.PKG)
    ev.network(True)
    ev.adb("shell", "monkey", "-p", ev.PKG, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(6)
    dismiss_anr()
    ev.type_into("Correo", "conductor@transportes-ejemplo.test")
    x, y = ev.find("Contraseña", exact=True)
    ev.adb("shell", "input", "tap", str(x), str(y + 120))
    ev.adb("shell", "input", "text", password)
    ev.adb("shell", "input", "keyevent", "4")
    ev.tap("Ingresar", exact=True)
    ev.find("Inicio", exact=True, timeout=30)
    time.sleep(6)  # bootstrap


def fase_a():
    ev.OUT.mkdir(parents=True, exist_ok=True)
    foto = recibo_ficticio()
    ev.adb("push", str(foto), "/sdcard/Pictures/recibo-ficticio.jpg")
    ev.adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", "file:///sdcard/Pictures/recibo-ficticio.jpg")
    login()
    ev.tap("Gastos", exact=True)
    ev.network(False)  # desde aquí, sin señal
    ev.tap("+ Registrar gasto", exact=True)
    ev.tap("Combustible", exact=True)
    fill("Valor pagado (COP)", "120000")
    tap_scroll("ACPM (diésel)")
    fill("Cantidad", "8,5")
    fill("Odómetro (km)", "45300")
    tap_scroll("Tanque lleno")
    tap_scroll("Galería")
    time.sleep(3)
    # Selector de fotos del sistema: la miniatura más reciente.
    for label in ("Photo taken", "Foto tomada", "recibo-ficticio", "Image", "Imagen"):
        try:
            ev.tap(label, timeout=4)
            break
        except RuntimeError:
            continue
    time.sleep(2)
    try:  # algunos selectores piden confirmar
        ev.tap("Done", exact=True, timeout=2)
    except RuntimeError:
        pass
    scroll_find("Comprobante listo")
    ev.shot("app-gasto-combustible-sin-red")
    tap_scroll("Guardar gasto")
    time.sleep(1)
    ev.shot("app-gastos-pendiente-envio")
    ev.network(True)
    ev.tap("Sincronizar", exact=True)
    ev.tap("Sincronizar ahora", exact=True)
    time.sleep(10)
    ev.tap("Gastos", exact=True)
    ev.find("Pendiente de aprobación", timeout=20)
    ev.shot("app-gastos-sincronizado")


def fase_b():
    ev.tap("Sincronizar", exact=True)
    ev.tap("Sincronizar ahora", exact=True)
    time.sleep(8)
    ev.tap("Gastos", exact=True)
    ev.find("Aprobado", timeout=20)
    ev.shot("app-gasto-aprobado")


if __name__ == "__main__":
    {"a": fase_a, "b": fase_b}[sys.argv[1] if len(sys.argv) > 1 else "a"]()
    print("Listo. Capturas en", ev.OUT)
