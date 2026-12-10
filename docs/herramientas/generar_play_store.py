"""Genera los gráficos de la ficha de Google Play a partir de capturas reales con datos ficticios.

Uso (desde D:\\Obras\\FleetFlow):  backend\\.venv\\Scripts\\python docs\\herramientas\\generar_play_store.py

Salida en docs/google-play/graficos/:
- icono-512.png            ícono de la tienda (512 x 512, PNG)
- grafico-destacado.png    gráfico de funciones (1024 x 500)
- captura-0N-*.png         capturas de teléfono 1080 x 1920 (9:16). Google rechaza proporciones mayores a 2:1,
                           por eso la captura del celular (1080 x 2400) va dentro de un marco con un titular.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parents[2]
SALIDA = RAIZ / "docs" / "google-play" / "graficos"
NAVY = (16, 43, 63)
TEAL = (65, 217, 180)
BLANCO = (255, 255, 255)
FUENTE_B = "C:/Windows/Fonts/segoeuib.ttf"
FUENTE = "C:/Windows/Fonts/segoeui.ttf"

CAPTURAS = [
    ("sprint-03/evidencias/app-mis-servicios.png", "Tus servicios del día", "Recogida, destino y pasajeros en un solo lugar"),
    ("sprint-07/evidencias/app-activa.png", "Recorrido durante el servicio", "Solo mientras el servicio está en curso"),
    ("sprint-04/evidencias/app-gasto-combustible-sin-red.png", "Gastos con foto, aun sin señal", "Se envían solos al volver la conexión"),
    ("sprint-09/evidencias/app-revisar.png", "Registra gastos con tu voz", "La app llena el formulario por ti"),
    ("sprint-03/evidencias/app-servicio-asignado-sin-red.png", "Inspección antes de salir", "Desde el celular del conductor"),
    ("sprint-08/evidencias/app-novedad-foto.png", "Reporta novedades al instante", "Fallas y problemas en la vía, con foto"),
]


def fuente(ruta: str, tam: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(ruta, tam)


def centrar(d: ImageDraw.ImageDraw, y: int, texto: str, f, color, ancho: int) -> None:
    w = d.textbbox((0, 0), texto, font=f)[2]
    d.text(((ancho - w) // 2, y), texto, font=f, fill=color)


def redondear(img: Image.Image, radio: int) -> Image.Image:
    mascara = Image.new("L", img.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, *img.size), radio, fill=255)
    img = img.convert("RGBA")
    img.putalpha(mascara)
    return img


def captura(origen: Path, titulo: str, sub: str, destino: Path) -> None:
    W, H = 1080, 1920
    lienzo = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(lienzo)
    centrar(d, 70, titulo, fuente(FUENTE_B, 64), BLANCO, W)
    centrar(d, 165, sub, fuente(FUENTE, 40), TEAL, W)
    tel = Image.open(origen).convert("RGB")
    alto = H - 290
    ancho = round(tel.width * alto / tel.height)
    tel = redondear(tel.resize((ancho, alto), Image.LANCZOS), 48)
    x = (W - ancho) // 2
    d.rounded_rectangle((x - 10, 270, x + ancho + 10, H + 60), 58, fill=(8, 24, 36))
    lienzo.paste(tel, (x, 280), tel)
    lienzo.save(destino, optimize=True)


def destacado(icono: Image.Image, destino: Path) -> None:
    W, H = 1024, 500
    lienzo = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(lienzo)
    ico = redondear(icono.resize((300, 300), Image.LANCZOS), 60)
    lienzo.paste(ico, (70, 100), ico)
    d.text((420, 120), "FleetFlow AI", font=fuente(FUENTE_B, 76), fill=BLANCO)
    d.text((424, 230), "Servicios, gastos y recorridos", font=fuente(FUENTE, 38), fill=TEAL)
    d.text((424, 280), "de tu flota, aun sin señal", font=fuente(FUENTE, 38), fill=TEAL)
    d.text((424, 360), "App para conductores de empresas de transporte", font=fuente(FUENTE, 26), fill=(190, 205, 215))
    lienzo.save(destino, optimize=True)


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    icono = Image.open(RAIZ / "mobile" / "assets" / "icon.png").convert("RGB")
    icono.resize((512, 512), Image.LANCZOS).save(SALIDA / "icono-512.png", optimize=True)
    destacado(icono, SALIDA / "grafico-destacado.png")
    for i, (ruta, titulo, sub) in enumerate(CAPTURAS, start=1):
        nombre = Path(ruta).stem.removeprefix("app-")
        captura(RAIZ / "docs" / ruta, titulo, sub, SALIDA / f"captura-{i:02d}-{nombre}.png")
    for f in sorted(SALIDA.iterdir()):
        with Image.open(f) as im:
            print(f"{f.name}: {im.size[0]}x{im.size[1]}, {f.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
