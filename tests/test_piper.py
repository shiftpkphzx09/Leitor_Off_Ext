import io, os, wave
import numpy as np
import pytest
from piper_engine import PiperEngine
from engine import EngineError

MODELS = os.path.join(os.path.dirname(__file__), "..", "models")
pytestmark = pytest.mark.skipif(not os.path.isdir(os.path.join(MODELS, "piper", "cadu")), reason="voz piper não instalada")


@pytest.fixture(scope="module")
def eng():
    return PiperEngine(os.path.join(MODELS, "piper"))


def pcm(b):
    with wave.open(io.BytesIO(b)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16), w.getframerate()


def test_voices(eng):
    ids = {v["id"] for v in eng.voices()}
    assert {"piper_cadu", "piper_faber"} <= ids
    assert all(v["engine"] == "piper" and v["lang"] == "pt-br" for v in eng.voices())


def test_synth_valid_audio(eng):
    p, sr = pcm(eng.synthesize("Olá, este é um teste de leitura rápida.", "piper_cadu", 1.0))
    assert sr == 22050 and len(p) / sr > 1.0 and np.abs(p).max() > 3000


def test_speed(eng):
    t = "Uma frase média para medir a velocidade da leitura em voz alta."
    slow, _ = pcm(eng.synthesize(t, "piper_faber", 0.8))
    fast, _ = pcm(eng.synthesize(t, "piper_faber", 1.6))
    assert len(fast) < len(slow) * 0.7


def test_faster_than_realtime(eng):
    import time
    t = "O Brasil é o maior país da América do Sul e o quinto maior do mundo em área territorial."
    eng.synthesize("Aquecer.", "piper_cadu", 1.0)
    t0 = time.time()
    p, sr = pcm(eng.synthesize(t, "piper_cadu", 1.0))
    assert (time.time() - t0) < (len(p) / sr)


def test_symbols_only_gives_short_silence(eng):
    p, sr = pcm(eng.synthesize("— * — !!!", "piper_cadu", 1.0))
    assert len(p) > 0 and np.abs(p).max() == 0


def test_unknown_voice(eng):
    with pytest.raises(EngineError):
        eng.synthesize("oi", "piper_xxx", 1.0)
