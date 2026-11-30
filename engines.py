"""Junta os motores disponíveis (Kokoro 'natural' e Piper 'rápido') numa interface única."""
import os

from engine import EngineError, TTSEngine
from piper_engine import PiperEngine


class CombinedEngine:
    def __init__(self, models_dir: str):
        self.kokoro = TTSEngine(models_dir)
        self.piper = PiperEngine(os.path.join(models_dir, "piper"))

    def ready(self) -> bool:
        return self.kokoro.ready() or self.piper.ready()

    def status(self) -> dict:
        if not self.ready():
            return {"ready": False, "error": "Nenhum modelo de voz encontrado. Rode uma vez, com internet: python baixar_modelos.py",
                    "engines": {"kokoro": False, "piper": False}}
        return {"ready": True, "error": None, "engines": {"kokoro": self.kokoro.ready(), "piper": self.piper.ready()}}

    def voices(self) -> list[dict]:
        k = self.kokoro.voices() if self.kokoro.ready() else []
        p = self.piper.voices()
        k_pt = [v for v in k if v["lang"] == "pt-br"]
        k_other = [v for v in k if v["lang"] != "pt-br"]
        return k_pt + p + k_other

    def synthesize(self, text: str, voice: str, speed: float = 1.0, cache: bool = True) -> bytes:
        if voice.startswith("piper_"):
            return self.piper.synthesize(text, voice, speed, cache=cache)
        return self.kokoro.synthesize(text, voice, speed, cache=cache)
