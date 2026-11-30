import io, os, wave
import numpy as np
import pytest
from engine import TTSEngine, EngineError, MODEL_FILE, VOICES_FILE

MODELS = os.path.join(os.path.dirname(__file__), "..", "models")
pytestmark = pytest.mark.skipif(not os.path.exists(os.path.join(MODELS, MODEL_FILE)), reason="modelo não baixado")


@pytest.fixture(scope="module")
def eng():
    return TTSEngine(MODELS)


def read_wav(b):
    with wave.open(io.BytesIO(b)) as w:
        n, sr = w.getnframes(), w.getframerate()
        pcm = np.frombuffer(w.readframes(n), dtype=np.int16)
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
    return pcm, sr


def test_voices_listing_has_portuguese_first(eng):
    v = eng.voices()
    assert v[0]["lang"] == "pt-br"
    assert {"pf_dora", "pm_alex"} <= {x["id"] for x in v}
    assert all({"id", "name", "lang", "language", "gender"} <= set(x) for x in v)


def test_synthesis_valid_wav_not_silent(eng):
    wav = eng.synthesize("Olá, este é um teste de leitura.", "pf_dora", 1.0)
    pcm, sr = read_wav(wav)
    assert sr == 24000 and len(pcm) / sr > 1.0
    assert np.abs(pcm).max() > 3000                      # tem sinal de voz
    assert np.sqrt(np.mean(pcm.astype(float) ** 2)) > 500


def test_longer_text_longer_audio(eng):
    a, sr = read_wav(eng.synthesize("Oi.", "pf_dora", 1.0))
    b, _ = read_wav(eng.synthesize("Esta é uma frase consideravelmente mais longa do que a anterior.", "pf_dora", 1.0))
    assert len(b) > 3 * len(a)


def test_speed_changes_duration(eng):
    t = "Uma frase média para medir a velocidade da leitura em voz alta."
    slow, _ = read_wav(eng.synthesize(t, "pm_alex", 0.8))
    fast, _ = read_wav(eng.synthesize(t, "pm_alex", 1.6))
    assert len(fast) < len(slow) * 0.7


def test_cache_returns_same_object_fast(eng):
    import time
    eng.synthesize("Texto para cache.", "pf_dora", 1.0)
    t = time.time()
    again = eng.synthesize("Texto para cache.", "pf_dora", 1.0)
    assert time.time() - t < 0.05 and again


def test_different_voices_differ(eng):
    a = eng.synthesize("Mesma frase para duas vozes.", "pf_dora", 1.0)
    b = eng.synthesize("Mesma frase para duas vozes.", "pm_alex", 1.0)
    assert a != b


def test_other_language(eng):
    pcm, sr = read_wav(eng.synthesize("Hello, this is a test.", "af_heart", 1.0))
    assert len(pcm) / sr > 1


def test_invalid_inputs(eng):
    with pytest.raises(EngineError):
        eng.synthesize("x", "voz_inexistente", 1.0)
    with pytest.raises(EngineError):
        eng.synthesize("   ", "pf_dora", 1.0)
    # velocidade fora do limite é ajustada, não quebra
    read_wav(eng.synthesize("Teste de limites.", "pf_dora", 99))


def test_text_with_only_symbols_does_not_crash(eng):
    wav = eng.synthesize("— * — 123 !!!", "pf_dora", 1.0)
    assert wav[:4] == b"RIFF"


def test_missing_models_message(tmp_path):
    e = TTSEngine(str(tmp_path))
    assert e.ready() is False
    with pytest.raises(EngineError) as ex:
        e.synthesize("oi", "pf_dora", 1.0)
    assert "baixar_modelos" in str(ex.value)
