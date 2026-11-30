"""Vozes Piper (VITS) via sherpa-onnx: leves e bem mais rápidas que o tempo real."""
import os
import threading
from collections import OrderedDict

import numpy as np

from engine import EngineError, MAX_SPEED, MIN_SPEED, _to_wav
from speechprep import prepare_speech


class PiperEngine:
    def __init__(self, piper_dir: str, cache_size: int = 300):
        self.dir = piper_dir
        self.data_dir = os.path.join(piper_dir, "espeak-ng-data")
        self._tts: dict[str, object] = {}
        self._lock = threading.Lock()
        self._cache: OrderedDict = OrderedDict()
        self._cache_size = cache_size

    def _names(self) -> list[str]:
        if not os.path.isdir(self.dir) or not os.path.isdir(self.data_dir):
            return []
        return sorted(n for n in os.listdir(self.dir)
                      if os.path.isfile(os.path.join(self.dir, n, "model.onnx"))
                      and os.path.isfile(os.path.join(self.dir, n, "tokens.txt")))

    def ready(self) -> bool:
        return bool(self._names())

    def voices(self) -> list[dict]:
        return [{"id": f"piper_{n}", "name": n.title(), "lang": "pt-br", "language": "Português (Brasil)",
                 "gender": "M", "engine": "piper"} for n in self._names()]

    def _load(self, name: str):
        if name not in self._tts:
            import sherpa_onnx
            d = os.path.join(self.dir, name)
            cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=os.path.join(d, "model.onnx"),
                                                           tokens=os.path.join(d, "tokens.txt"),
                                                           data_dir=self.data_dir),
                num_threads=max(1, min(4, os.cpu_count() or 2)), provider="cpu"))
            self._tts[name] = sherpa_onnx.OfflineTts(cfg)
        return self._tts[name]

    def synthesize(self, text: str, voice: str, speed: float = 1.0, cache: bool = True) -> bytes:
        text = " ".join((text or "").split())
        if not text:
            raise EngineError("Texto vazio.")
        name = voice.removeprefix("piper_")
        if not voice.startswith("piper_") or name not in self._names():
            raise EngineError(f"Voz desconhecida: {voice}")
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            speed = 1.0
        speed = round(min(MAX_SPEED, max(MIN_SPEED, speed)), 2)
        key = (text, voice, speed)
        with self._lock:
            if cache and key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            tts = self._load(name)
            spoken = prepare_speech(text)
            sr = tts.sample_rate
            if spoken is None:
                samples = np.zeros(int(sr * 0.3), dtype=np.float32)
            else:
                audio = tts.generate(spoken, sid=0, speed=speed)
                samples = np.asarray(audio.samples, dtype=np.float32)
                if samples.size == 0:
                    raise EngineError("O sintetizador não gerou áudio para este trecho.")
                samples = _trim(samples, sr)
            wav = _to_wav(samples, sr)
            if cache:
                self._cache[key] = wav
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
            return wav


def _trim(x: np.ndarray, sr: int, thresh: float = 0.01, keep_ms: int = 40) -> np.ndarray:
    idx = np.flatnonzero(np.abs(x) > thresh)
    if idx.size == 0:
        return x
    pad = int(sr * keep_ms / 1000)
    return x[max(0, idx[0] - pad): idx[-1] + 1 + pad]
