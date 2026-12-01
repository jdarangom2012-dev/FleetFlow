"""Mide los motores locales con material FICTICIO: voces sintéticas de Windows y facturas dibujadas con ruido.

Uso (desde backend/): .venv/Scripts/python ../docs/herramientas/medir_ia.py CARPETA_TEMPORAL
No reemplaza medir con personas, ruido de carretera y facturas reales (piloto, con autorización).
"""

import io
import os
import random
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
import django  # noqa: E402

django.setup()
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from apps.ai.extract import extract  # noqa: E402
from apps.ai.local import LocalOCR, LocalSpeech  # noqa: E402

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
TODAY = date(2026, 12, 1)
VOICE = [
    ("Pagué dieciocho mil pesos de peaje", 18000, "PEAJE"),
    ("Almuerzo treinta y dos mil pesos", 32000, "ALIMENTACION"),
    ("Parqueadero ocho mil pesos", 8000, "PARQUEADERO"),
    ("Tanqueé ocho galones de ACPM por ciento veinte mil pesos, odómetro cuarenta y cinco mil trescientos", 120000, "COMBUSTIBLE"),
    ("Lavada del carro por cuarenta y cinco mil pesos", 45000, "LAVADO"),
    ("Cambio de aceite, doscientos ochenta mil pesos", 280000, "LUBRICANTES"),
    ("Compré una llanta por un millón cien mil pesos", 1100000, "REPUESTOS"),
    ("Hotel ciento cuarenta mil pesos", 140000, "HOSPEDAJE"),
    ("Peaje de doce mil setecientos pesos", 12700, "PEAJE"),
    ("Gasolina corriente, cinco galones, setenta y ocho mil pesos", 78000, "COMBUSTIBLE"),
]
TICKETS = [
    (["EDS FICTICIA LAS PALMAS", "NIT 900.123.456-7", "FECHA 28/11/2026 14:32", "ACPM  8.500 GAL", "PRECIO GAL  $ 14.118", "SUBTOTAL   $ 120.000", "TOTAL      $ 120.000", "KM 45300"], 120000, "COMBUSTIBLE"),
    (["PEAJE FICTICIO NORTE", "NIT 901222333", "28/11/2026 09:10", "CATEGORIA II", "TOTAL  $ 18.200"], 18200, "PEAJE"),
    (["RESTAURANTE DEMO", "FACTURA 10233", "ALMUERZO EJECUTIVO  32.000", "SUBTOTAL  29.630", "IMPOCONSUMO  2.370", "TOTAL A PAGAR  $ 32.000"], 32000, "ALIMENTACION"),
    (["PARQUEADERO CENTRO DEMO", "ENTRADA 08:00", "SALIDA 12:00", "VALOR TOTAL  $ 14.500"], 14500, "PARQUEADERO"),
    (["AUTOLAVADO FICTICIO", "LAVADO GENERAL", "TOTAL  $ 45.000"], 45000, "LAVADO"),
    (["HOTEL DEMO ORIENTE", "HOSPEDAJE 1 NOCHE", "IVA  $ 22.353", "TOTAL  $ 140.000"], 140000, "HOSPEDAJE"),
]  # fmt: skip
PS = """Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;
$v=$s.GetInstalledVoices()|?{$_.VoiceInfo.Culture.Name -like 'es-*' -and $_.Enabled}; if(-not $v){exit 3};
$s.SelectVoice(($v|select -First 1).VoiceInfo.Name); $s.SetOutputToWaveFile($args[0]); $s.Speak($args[1]); $s.Dispose(); ($v|select -First 1).VoiceInfo.Name"""


def noise_wav(data: bytes, level: int) -> bytes:
    import numpy as np

    head, body = data[:44], np.frombuffer(data[44 : 44 + (len(data) - 44) // 2 * 2], dtype=np.int16).astype(np.int32)
    rng = np.random.default_rng(7)
    return head + np.clip(body + rng.normal(0, level, body.shape), -32768, 32767).astype(np.int16).tobytes()


def voice():
    (OUT / "say.ps1").write_text(PS, encoding="utf-8-sig")
    stt, good, secs, cpu = LocalSpeech(), 0, 0.0, 0.0
    stt_cases = []
    for i, (text, amount, cat) in enumerate(VOICE):
        f = OUT / f"v{i}.wav"
        r = subprocess.run(["powershell", "-NoProfile", "-File", str(OUT / "say.ps1"), str(f), text], capture_output=True, text=True)
        if r.returncode:
            print("VOZ: sin voz en español instalada", r.returncode, r.stderr[:200])
            return
        stt_cases.append((text, amount, cat, f.read_bytes(), r.stdout.strip()))
    print("VOZ sintética:", stt_cases[0][4])
    for label, level in (("limpio", 0), ("con ruido", 900), ("ruido fuerte", 2500)):
        good = wrong = 0
        secs = cpu = 0.0
        for text, amount, cat, data, _ in stt_cases:
            t0 = time.perf_counter()
            tr = stt.transcribe(noise_wav(data, level) if level else data)
            cpu += time.perf_counter() - t0
            secs += tr.seconds
            r = extract(tr.text, "VOZ", TODAY, tr.numbers_ok)
            ok = r["amount_cop"] == amount and r["category"] == cat
            good += ok
            bad = r["amount_cop"] not in (None, amount)
            wrong += bad
            if not ok:
                print(f"   [{label}] «{tr.text}» -> {r['amount_cop']} {r['category']} {r['amount_options']} {'<< VALOR ERRADO' if bad else ''}")
        print(f"VOZ {label}: {good}/{len(VOICE)} completos, {wrong} valores errados, {cpu / secs:.2f} s de proceso por s de audio")


def draw(lines, mode, seed) -> bytes:
    rnd = random.Random(seed)
    img = Image.new("RGB", (720, 90 + 62 * len(lines)), (250, 249, 245))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("consola.ttf", 34)
    for i, line in enumerate(lines):
        d.text((40, 40 + 62 * i), line, font=font, fill=(40, 40, 40) if mode != "gastado" else (150, 150, 150))
    if mode in ("foto", "gastado"):
        img = img.rotate(rnd.uniform(-4, 4), expand=True, fillcolor=(110, 95, 80)).filter(ImageFilter.GaussianBlur(1.1))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90 if mode == "limpia" else 55)
    return buf.getvalue()


def ocr():
    engine = LocalOCR()
    engine.read(draw(TICKETS[0][0], "limpia", 0))  # carga del modelo
    for mode in ("limpia", "foto", "gastado"):
        good = wrong = 0
        t0 = time.perf_counter()
        for i, (lines, amount, cat) in enumerate(TICKETS):
            text = engine.read(draw(lines, mode, i))
            r = extract(text, "OCR", TODAY)
            ok = r["amount_cop"] == amount and r["category"] == cat
            good += ok
            bad = r["amount_cop"] not in (None, amount)
            wrong += bad
            if not ok:
                print(f"   [{mode}] {text.splitlines()} -> {r['amount_cop']} {r['category']} {r['amount_options']} {'<< VALOR ERRADO' if bad else ''}")
        print(f"FACTURA {mode}: {good}/{len(TICKETS)} completas, {wrong} valores errados, {(time.perf_counter() - t0) / len(TICKETS):.2f} s por página")


ocr()
voice()
