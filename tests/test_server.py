import io, json, time, wave
import pytest
from app import create_app
from make_pdf import make_pdf


class FakeEngine:
    def ready(self): return True
    def status(self): return {"ready": True, "error": None}
    def voices(self): return [{"id": "pf_dora", "name": "Dora", "lang": "pt-br", "language": "Português (Brasil)", "gender": "F"},
                              {"id": "wav", "name": "Wav", "lang": "pt-br", "language": "Português (Brasil)", "gender": "M"}]
    def synthesize(self, text, voice, speed, cache=True):
        if voice == "bad":
            from engine import EngineError
            raise EngineError("voz inválida")
        if voice == "wav":
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(bytes([16, 0]) * 2400)
            return buf.getvalue()
        return b"RIFF" + text.encode()


@pytest.fixture()
def client(tmp_path):
    app = create_app(FakeEngine(), data_dir=str(tmp_path))
    app.config["TESTING"] = True
    return app.test_client()


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and b"<html" in r.data.lower()


def test_status_and_voices(client):
    assert client.get("/api/status").get_json()["ready"] is True
    assert client.get("/api/voices").get_json()[0]["id"] == "pf_dora"


def test_parse_text(client):
    r = client.post("/api/parse", json={"text": "Olá. Tudo bem?"})
    j = r.get_json()
    assert r.status_code == 200 and j["stats"]["sentences"] == 2


def test_parse_empty_text(client):
    r = client.post("/api/parse", json={"text": "  "})
    assert r.status_code == 400 and "erro" in r.get_json()


def test_parse_pdf_upload(client):
    r = client.post("/api/parse", data={"file": (io.BytesIO(make_pdf(3)), "doc.pdf")}, content_type="multipart/form-data")
    j = r.get_json()
    assert r.status_code == 200 and j["stats"]["pages"] == 3 and j["title"] == "doc"


def test_parse_bad_file(client):
    r = client.post("/api/parse", data={"file": (io.BytesIO(b"x"), "a.exe")}, content_type="multipart/form-data")
    assert r.status_code == 400 and "suportado" in r.get_json()["erro"]


def test_tts_ok(client):
    r = client.post("/api/tts", json={"text": "Oi", "voice": "pf_dora", "speed": 1.2})
    assert r.status_code == 200 and r.mimetype == "audio/wav" and r.data == b"RIFFOi"


def test_tts_validation(client):
    assert client.post("/api/tts", json={"text": "", "voice": "pf_dora"}).status_code == 400
    assert client.post("/api/tts", json={"text": "x" * 5000, "voice": "pf_dora"}).status_code == 400
    assert client.post("/api/tts", json={"text": "oi", "voice": "bad"}).status_code == 400
    assert client.post("/api/tts", data="nao-json", content_type="text/plain").status_code == 400


def test_foreign_origin_rejected(client):
    r = client.post("/api/tts", json={"text": "oi", "voice": "pf_dora"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


def test_extension_origin_allowed(client):
    for origin in ("chrome-extension://abcdefghijklmnop", "moz-extension://1234-5678"):
        r = client.post("/api/tts", json={"text": "oi", "voice": "pf_dora"}, headers={"Origin": origin})
        assert r.status_code == 200


def test_segment_blocks(client):
    r = client.post("/api/segment", json={"blocks": ["Olá, Dr. Silva. Tudo bem?", "   ", "Título"]})
    assert r.status_code == 200
    assert r.get_json()["blocks"] == [["Olá, Dr. Silva.", "Tudo bem?"], [], ["Título"]]


def test_segment_validation(client):
    assert client.post("/api/segment", json={"blocks": "x"}).status_code == 400
    assert client.post("/api/segment", json={}).status_code == 400


def test_foreign_host_rejected(client):
    r = client.get("/api/status", headers={"Host": "evil.example:5005"})
    assert r.status_code == 403


def test_status_features(client):
    f = client.get("/api/status").get_json()["features"]
    assert set(f) == {"mp3", "ocr"}


def test_parse_saves_to_library_and_progress(client):
    j = client.post("/api/parse", json={"text": "Primeira frase. Segunda frase. Terceira frase."}).get_json()
    assert j["id"] and j["progress"]["idx"] == 0 and j["title"] == "Primeira frase."
    assert client.post(f"/api/library/{j['id']}/progress", json={"idx": 2}).status_code == 200
    lib = client.get("/api/library").get_json()
    assert lib[0]["id"] == j["id"] and lib[0]["idx"] == 2 and lib[0]["total"] == 3
    again = client.post("/api/parse", json={"text": "Primeira frase. Segunda frase. Terceira frase."}).get_json()
    assert again["id"] == j["id"] and again["progress"]["idx"] == 2      # reabrir o mesmo texto lembra a posição
    doc = client.get(f"/api/library/{j['id']}").get_json()
    assert doc["progress"]["idx"] == 2 and doc["paragraphs"]
    assert client.delete(f"/api/library/{j['id']}").status_code == 200
    assert client.get(f"/api/library/{j['id']}").status_code == 404
    assert client.get("/api/library/../../etc").status_code == 404


def test_export_mp3(client, tmp_path):
    pytest.importorskip("lameenc")
    segs = [{"text": "Olá.", "last": False}, {"text": "Tchau.", "last": True}]
    r = client.post("/api/export", json={"segments": segs, "voice": "wav", "speed": 1, "title": "Meu: livro?"})
    assert r.status_code == 200, r.get_json()
    job = r.get_json()
    for _ in range(100):
        job = client.get(f"/api/export/{job['id']}").get_json()
        if job["state"] != "running":
            break
        time.sleep(0.05)
    assert job["state"] == "done" and job["done"] == 2 and job["filename"] == "Meu livro.mp3"
    f = client.get(f"/api/export/{job['id']}/arquivo")
    assert f.status_code == 200 and f.mimetype == "audio/mpeg" and len(f.data) > 200
    assert f.data[:3] == b"ID3" or f.data[0] == 0xFF


def test_export_validation(client):
    assert client.post("/api/export", json={"segments": [{"text": "a"}], "voice": "nao-existe"}).status_code == 400
    assert client.post("/api/export", json={"segments": [], "voice": "pf_dora"}).status_code == 400
    assert client.post("/api/export", json={"voice": "pf_dora"}).status_code == 400
    assert client.get("/api/export/xyz").status_code == 404
