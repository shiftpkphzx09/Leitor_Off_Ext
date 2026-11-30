#!/usr/bin/env python3
"""Leitor offline estilo Speechify: servidor local (Flask) + interface web."""
import argparse
import atexit
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import PurePath
from urllib.parse import urlparse

from flask import Flask, Response, jsonify, request, send_file, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from documents import DocumentError, load_document  # noqa: E402
from engine import EngineError  # noqa: E402
from engines import CombinedEngine  # noqa: E402
from export import ExportError, ExportManager, mp3_available  # noqa: E402
from library import Library  # noqa: E402
from textproc import clean, parse_text, split_sentences  # noqa: E402

MAX_TTS_CHARS = 1200
MAX_SEGMENT_BLOCKS = 5000
EXTENSION_SCHEMES = ("chrome-extension", "moz-extension")  # extensão "Leitor Offline" do navegador
LOCAL_HOSTS = ("127.0.0.1", "localhost")
DATA_DIR = os.environ.get("LEITOR_DADOS") or os.path.join(HERE, "dados")
PORT_FILE = os.path.join(DATA_DIR, "porta.json")   # lido pela extensão (via host nativo) para achar o programa


def _title_from_text(doc: dict) -> str:
    first = doc["paragraphs"][0]["sentences"][0] if doc["paragraphs"] else ""
    return (first[:60].rstrip() + "…") if len(first) > 60 else (first or "Texto colado")


def create_app(engine=None, data_dir: str = DATA_DIR) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024
    engine = engine or CombinedEngine(os.path.join(HERE, "models"))
    library = Library(os.path.join(data_dir, "biblioteca"))
    exports = ExportManager(engine, os.path.join(data_dir, "exportacoes"))

    app.last_request = time.time()
    app.exports = exports

    def erro(msg, code=400):
        return jsonify({"erro": msg}), code

    @app.before_request
    def only_local():
        app.last_request = time.time()
        # bloqueia "DNS rebinding": só atende quando acessado por 127.0.0.1/localhost
        if request.host.rsplit(":", 1)[0].strip("[]") not in LOCAL_HOSTS:
            return erro("Acesso permitido só pelo próprio computador.", 403)
        origin = request.headers.get("Origin")
        if not origin:
            return None
        o = urlparse(origin)
        if o.scheme in EXTENSION_SCHEMES or o.netloc == request.host:
            return None
        return erro("Origem não permitida.", 403)

    @app.after_request
    def no_cache(resp):
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(413)
    def too_big(_):
        return erro("Arquivo grande demais (limite de 300 MB).", 413)

    @app.get("/")
    def index():
        return send_from_directory(os.path.join(HERE, "static"), "index.html")

    @app.get("/api/status")
    def status():
        st = dict(engine.status())
        import ocr
        st["features"] = {"mp3": mp3_available(), "ocr": ocr.backend() is not None}
        st["app"] = "leitor-offline"
        return jsonify(st)

    @app.get("/api/voices")
    def voices():
        return jsonify(engine.voices())

    # ------------------------------------------------------------ documentos
    @app.post("/api/parse")
    def parse():
        try:
            if request.files.get("file"):
                f = request.files["file"]
                doc = load_document(f.filename or "", f.read())
                doc["title"] = PurePath(f.filename or "documento").stem
            else:
                body = request.get_json(silent=True) or {}
                doc = parse_text(str(body.get("text", "")))
                if not doc["paragraphs"]:
                    raise DocumentError("Nenhum texto para ler. Cole um texto ou abra um arquivo.")
                doc["title"] = str(body.get("title") or "").strip()[:120] or _title_from_text(doc)
        except DocumentError as e:
            return erro(str(e))
        try:
            meta = library.save(doc)
            doc["id"] = meta["id"]
            doc["progress"] = {"idx": meta.get("idx", 0), "total": meta.get("total", 0)}
        except OSError:
            pass   # sem permissão de escrita: funciona, só não lembra
        return jsonify(doc)

    @app.post("/api/segment")
    def segment():
        """Divide blocos de texto (parágrafos de uma página web) em frases, mantendo a ordem dos blocos."""
        body = request.get_json(silent=True)
        blocks = body.get("blocks") if isinstance(body, dict) else None
        if not isinstance(blocks, list) or len(blocks) > MAX_SEGMENT_BLOCKS:
            return erro("Requisição inválida.")
        return jsonify({"blocks": [split_sentences(clean(str(b))) for b in blocks]})

    # ------------------------------------------------------------ biblioteca (recentes + onde parou)
    @app.get("/api/library")
    def library_list():
        return jsonify(library.list())

    @app.get("/api/library/<doc_id>")
    def library_get(doc_id):
        doc = library.open(doc_id)
        return jsonify(doc) if doc else erro("Documento não encontrado.", 404)

    @app.delete("/api/library/<doc_id>")
    def library_delete(doc_id):
        return jsonify({"ok": True}) if library.delete(doc_id) else erro("Documento não encontrado.", 404)

    @app.post("/api/library/<doc_id>/progress")
    def library_progress(doc_id):
        body = request.get_json(silent=True)
        try:
            idx = int(body.get("idx")) if isinstance(body, dict) else None
        except (TypeError, ValueError):
            idx = None
        if idx is None:
            return erro("Requisição inválida.")
        return jsonify({"ok": True}) if library.set_progress(doc_id, idx) else erro("Documento não encontrado.", 404)

    # ------------------------------------------------------------ voz
    @app.post("/api/tts")
    def tts():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return erro("Requisição inválida.")
        text = str(body.get("text", "")).strip()
        if not text:
            return erro("Texto vazio.")
        if len(text) > MAX_TTS_CHARS:
            return erro("Trecho longo demais.")
        try:
            wav = engine.synthesize(text, str(body.get("voice", "pf_dora")), body.get("speed", 1.0))
        except EngineError as e:
            return erro(str(e))
        return Response(wav, mimetype="audio/wav")

    # ------------------------------------------------------------ exportar MP3
    @app.post("/api/export")
    def export_start():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get("segments"), list):
            return erro("Requisição inválida.")
        voice = str(body.get("voice", ""))
        if not any(v["id"] == voice for v in engine.voices()):
            return erro("Voz desconhecida.")
        try:
            speed = min(2.0, max(0.5, float(body.get("speed", 1.0))))
        except (TypeError, ValueError):
            speed = 1.0
        if any(len(str(s.get("text", ""))) > MAX_TTS_CHARS for s in body["segments"] if isinstance(s, dict)):
            return erro("Trecho longo demais.")
        try:
            job = exports.start(body["segments"], voice, speed, str(body.get("title") or "leitura"))
        except ExportError as e:
            running = exports.running()
            return jsonify({"erro": str(e), "job": running.info() if running else None}), 409 if running else 400
        return jsonify(job.info())

    @app.get("/api/export/current")
    def export_current():
        running = exports.running()
        return jsonify(running.info() if running else None)

    @app.get("/api/export/<job_id>")
    def export_status(job_id):
        job = exports.get(job_id)
        return jsonify(job.info()) if job else erro("Exportação não encontrada.", 404)

    @app.post("/api/export/<job_id>/cancel")
    def export_cancel(job_id):
        job = exports.get(job_id)
        if not job:
            return erro("Exportação não encontrada.", 404)
        job.cancel.set()
        return jsonify({"ok": True})

    @app.get("/api/export/<job_id>/arquivo")
    def export_file(job_id):
        job = exports.get(job_id)
        if not job or job.state != "done" or not os.path.exists(job.path):
            return erro("Arquivo não disponível.", 404)
        return send_file(job.path, mimetype="audio/mpeg", as_attachment=True, download_name=job.info()["filename"])

    return app


# ---------------------------------------------------------------- inicialização
def free_port(preferred: int) -> int:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.close()
    with socket.socket() as s2:
        s2.bind(("127.0.0.1", 0))
        return s2.getsockname()[1]


def running_instance() -> str | None:
    """URL de um Leitor Offline já aberto (ex.: iniciado pela extensão), se houver."""
    try:
        with open(PORT_FILE, encoding="utf-8") as f:
            port = int(json.load(f)["port"])
        url = f"http://127.0.0.1:{port}/"
        with urllib.request.urlopen(url + "api/status", timeout=1.5) as r:
            if json.load(r).get("app") == "leitor-offline":
                return url
    except Exception:  # noqa: BLE001
        pass
    return None


def write_port_file(port: int) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PORT_FILE, "w", encoding="utf-8") as f:
        json.dump({"port": port, "pid": os.getpid()}, f)

    def remove():
        try:
            with open(PORT_FILE, encoding="utf-8") as f:
                if json.load(f).get("pid") == os.getpid():
                    os.remove(PORT_FILE)
        except Exception:  # noqa: BLE001
            pass
    atexit.register(remove)


def start_idle_watchdog(app, idle_seconds: float) -> None:
    def watch():
        while True:
            time.sleep(min(60, idle_seconds / 4))
            if time.time() - app.last_request > idle_seconds and not app.exports.running():
                try:   # atexit não roda com os._exit: remove o arquivo da porta aqui
                    with open(PORT_FILE, encoding="utf-8") as f:
                        if json.load(f).get("pid") == os.getpid():
                            os.remove(PORT_FILE)
                except Exception:  # noqa: BLE001
                    pass
                os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    ap = argparse.ArgumentParser(description="Leitor offline de textos e PDFs")
    ap.add_argument("--port", type=int, default=None, help="porta (padrão 5005; se informada, abre uma instância nova)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--fechar-ocioso", type=float, default=0, metavar="MIN",
                    help="encerra sozinho após MIN minutos sem uso (usado quando a extensão abre o programa)")
    args = ap.parse_args()
    existing = running_instance() if args.port is None else None
    if existing:
        print(f"\n  O Leitor Offline já está aberto em {existing}\n")
        if not args.no_browser:
            webbrowser.open(existing)
        return
    app = create_app()
    port = free_port(args.port or 5005)
    url = f"http://127.0.0.1:{port}/"
    if args.port is None:   # só a instância "principal" se anuncia para a extensão
        try:
            write_port_file(port)
        except OSError:
            pass
    print(f"\n  Leitor offline rodando em {url}\n  (feche esta janela ou pressione Ctrl+C para encerrar)\n")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    if args.fechar_ocioso > 0:
        start_idle_watchdog(app, args.fechar_ocioso * 60)
    import logging
    import flask.cli
    flask.cli.show_server_banner = lambda *a, **k: None   # sem aviso de "servidor de desenvolvimento"
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # sem uma linha de log por requisição
    app.run(host="127.0.0.1", port=port, threaded=True, debug=False)


if __name__ == "__main__":
    main()
