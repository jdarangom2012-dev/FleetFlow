"""Motores propios y gratuitos: faster-whisper (voz) y RapidOCR (facturas). Se cargan una vez por proceso.

Los modelos se leen de AI_MODELS_DIR; nunca se descargan al procesar (sin sorpresas de red en producción).
"""

from __future__ import annotations

import io
import threading
from pathlib import Path

from django.conf import settings

from .extract import UNITS, normalize
from .providers import ProviderUnavailable, Transcript, UnreadableFile

MAX_SECONDS = 90
NUMBER_WORDS = {w for w, n in UNITS.items() if n >= 2}  # «un», «mil» y «pesos» se oyen bajo aunque estén bien
MIN_NUMBER_PROB = 0.6
MIN_LOGPROB = -0.6
MAX_PIXELS = 25_000_000
_lock = threading.Lock()
_cache: dict[str, object] = {}


def _once(key: str, build):
    with _lock:
        if key not in _cache:
            _cache[key] = build()
        return _cache[key]


def _model_dir(name: str) -> Path:
    p = Path(settings.AI_MODELS_DIR) / name
    if not p.exists():
        raise ProviderUnavailable(f"Falta el modelo {name}.")
    return p


class LocalSpeech:
    name = "faster-whisper-small"

    def transcribe(self, data: bytes) -> Transcript:
        try:
            import av
            from faster_whisper import WhisperModel
            from faster_whisper.audio import decode_audio
        except ImportError as exc:
            raise ProviderUnavailable("faster-whisper no está instalado.") from exc
        path = _model_dir("faster-whisper-small")
        model = _once("stt", lambda: WhisperModel(str(path), device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True))
        try:
            audio = decode_audio(io.BytesIO(data), sampling_rate=16000)
        except (av.FFmpegError, EOFError, IndexError) as exc:  # solo archivo dañado; un error de programa debe verse
            raise UnreadableFile("audio") from exc
        seconds = len(audio) / 16000
        if seconds < 0.5 or seconds > MAX_SECONDS:
            raise UnreadableFile("duration")
        segments, _ = model.transcribe(
            audio,
            language="es",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            word_timestamps=True,
            hotwords="peaje almuerzo desayuno parqueadero lavada hotel hospedaje ACPM gasolina galones odómetro pesos mil",
        )
        segs = list(segments)
        words = [w for seg in segs for w in (seg.words or [])]
        sure = [w.probability for w in words if any(c.isdigit() for c in w.word) or normalize(w.word).strip(" .,$") in NUMBER_WORDS]
        numbers_ok = min(sure, default=1.0) >= MIN_NUMBER_PROB and all(seg.avg_logprob > MIN_LOGPROB for seg in segs)
        return Transcript(text=" ".join(seg.text.strip() for seg in segs), seconds=seconds, numbers_ok=numbers_ok)


class LocalOCR:
    name = "rapidocr-ppocrv5-latin"

    def read(self, data: bytes) -> str:
        try:
            import numpy as np
            from PIL import Image, ImageOps
            from rapidocr import RapidOCR
        except ImportError as exc:
            raise ProviderUnavailable("RapidOCR no está instalado.") from exc
        d = _model_dir("ppocrv5-latin")
        try:
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > MAX_PIXELS:
                raise UnreadableFile("pixels")
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((2000, 2000))
        except UnreadableFile:
            raise
        except Exception as exc:
            raise UnreadableFile("image") from exc
        engine = _once("ocr", lambda: self._engine(RapidOCR, d))
        out = engine(np.asarray(img)[:, :, ::-1])
        if out is None or out.txts is None:
            return ""
        return group_lines([(box, txt) for box, txt, score in zip(out.boxes, out.txts, out.scores, strict=True) if score >= 0.5])

    @staticmethod
    def _engine(cls, d: Path):
        return cls(
            params={
                "Global.use_cls": False,
                "Det.model_path": str(d / "det.onnx"),
                "Rec.model_path": str(d / "rec.onnx"),
                "Rec.rec_keys_path": str(d / "dict.txt"),
            }
        )


def group_lines(items) -> str:
    """Une los textos que están a la misma altura: la etiqueta TOTAL y su valor quedan en una línea."""
    rows = []
    for box, txt in items:
        ys, xs = [float(p[1]) for p in box], [float(p[0]) for p in box]
        rows.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(xs), txt))
    rows.sort()
    lines: list[list[tuple]] = []
    for r in rows:
        if lines and abs(r[0] - lines[-1][0][0]) < 0.5 * max(r[1], lines[-1][0][1]):
            lines[-1].append(r)
        else:
            lines.append([r])
    return "\n".join(" ".join(x[3] for x in sorted(line, key=lambda x: x[2])) for line in lines)
