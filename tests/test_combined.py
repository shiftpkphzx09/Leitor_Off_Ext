import os
import pytest
from engines import CombinedEngine
from engine import EngineError

MODELS = os.path.join(os.path.dirname(__file__), "..", "models")
pytestmark = pytest.mark.skipif(not os.path.isdir(os.path.join(MODELS, "piper", "cadu")), reason="modelos ausentes")


def test_lists_both_engines_and_dispatches():
    e = CombinedEngine(MODELS)
    v = e.voices()
    engines = {x["engine"] for x in v}
    assert engines == {"kokoro", "piper"}
    assert e.status()["ready"] is True
    assert e.synthesize("Teste rápido.", "piper_cadu", 1.0)[:4] == b"RIFF"
    assert e.synthesize("Teste natural.", "pf_dora", 1.0)[:4] == b"RIFF"
    with pytest.raises(EngineError):
        e.synthesize("x", "nada", 1.0)


def test_works_with_only_one_engine(tmp_path):
    e = CombinedEngine(str(tmp_path))
    assert e.status()["ready"] is False and e.voices() == []
