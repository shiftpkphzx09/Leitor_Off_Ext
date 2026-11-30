"""Motor de voz neural 100% offline (Kokoro-82M via ONNX Runtime)."""
import io
import os
import threading
import wave
from collections import OrderedDict

import numpy as np

from speechprep import prepare_speech

MODEL_FILE = "kokoro-v1.0.int8.onnx"
VOICES_FILE = "voices-v1.0.bin"
SAMPLE_RATE = 24000
MIN_SPEED, MAX_SPEED = 0.5, 2.0

LANGS = {  # prefixo do id da voz -> (código do espeak/kokoro, nome exibido)
    "p": ("pt-br", "Português (Brasil)"),
    "a": ("en-us", "English (US)"),
    "b": ("en-gb", "English (UK)"),
    "e": ("es", "Español"),
    "f": ("fr-fr", "Français"),
    "i": ("it", "Italiano"),
}
LANG_ORDER = ["p", "a", "e", "f", "i", "b"]


class EngineError(Exception):
    """Erro amigável mostrado ao usuário."""


class TTSEngine:
    def __init__(self, models_dir: str, cache_size: int = 300):
        self.models_dir = models_dir
        self.model_path = os.path.join(models_dir, MODEL_FILE)
        self.voices_path = os.path.join(models_dir, VOICES_FILE)
        self._kokoro = None
        self._lock = threading.Lock()
        self._cache: OrderedDict = OrderedDict()
        self._cache_size = cache_size
        self._load_error: str | None = None

    # ---------------------------------------------------------------- estado
    def ready(self) -> bool:
        return os.path.exists(self.model_path) and os.path.exists(self.voices_path)

    def status(self) -> dict:
        if not self.ready():
            return {"ready": False, "error": "Modelo de voz não encontrado. Rode: python baixar_modelos.py"}
        return {"ready": True, "error": self._load_error}

    def _missing(self) -> EngineError:
        return EngineError("Modelo de voz não encontrado. Rode uma vez (com internet): python baixar_modelos.py")

    def _load(self):
        if self._kokoro is None:
            if not self.ready():
                raise self._missing()
            from kokoro_onnx import Kokoro
            try:
                self._kokoro = Kokoro(self.model_path, self.voices_path)
            except Exception as e:  # noqa: BLE001
                self._load_error = f"Falha ao carregar o modelo: {e}"
                raise EngineError(self._load_error) from e
        return self._kokoro

    # ---------------------------------------------------------------- vozes
    def voices(self) -> list[dict]:
        if not os.path.exists(self.voices_path):
            return []
        names = list(np.load(self.voices_path).files)
        out = []
        for vid in names:
            if len(vid) < 4 or vid[0] not in LANGS or vid[1] not in "fm" or vid[2] != "_":
                continue
            lang, language = LANGS[vid[0]]
            out.append({"id": vid, "name": vid[3:].replace("_", " ").title(), "lang": lang,
                        "language": language, "gender": vid[1].upper(), "engine": "kokoro"})
        out.sort(key=lambda v: (LANG_ORDER.index(next(k for k, (c, _) in LANGS.items() if c == v["lang"])),
                                v["id"] != "pf_dora", v["gender"] != "F", v["name"]))
        return out

    def _lang_for(self, voice: str) -> str:
        for v in self.voices():
            if v["id"] == voice:
                return v["lang"]
        raise EngineError(f"Voz desconhecida: {voice}")

    # ---------------------------------------------------------------- síntese
    def synthesize(self, text: str, voice: str, speed: float = 1.0, cache: bool = True) -> bytes:
        text = " ".join((text or "").split())
        if not text:
            raise EngineError("Texto vazio.")
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            speed = 1.0
        speed = round(min(MAX_SPEED, max(MIN_SPEED, speed)), 2)
        if not self.ready():
            raise self._missing()
        key = (text, voice, speed)
        with self._lock:
            if cache and key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            lang = self._lang_for(voice)
            kokoro = self._load()
            spoken = prepare_speech(text)
            samples, sr = np.zeros(0, dtype=np.float32), SAMPLE_RATE
            if spoken is not None:
                try:
                    samples, sr = kokoro.create(spoken, voice=voice, speed=speed, lang=lang)
                except Exception:  # noqa: BLE001 - texto que o fonemizador não entende
                    samples = np.zeros(0, dtype=np.float32)
            if len(samples) == 0:
                samples = np.zeros(int(SAMPLE_RATE * 0.3), dtype=np.float32)
            wav = _to_wav(samples, sr)
            if cache:
                self._cache[key] = wav
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
            return wav


def _to_wav(samples: np.ndarray, sr: int) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
