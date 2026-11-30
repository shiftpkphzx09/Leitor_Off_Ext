#!/usr/bin/env python3
"""Host nativo da extensão: deixa o navegador abrir o Leitor Offline sozinho (sem precisar do iniciar.bat).

Protocolo "native messaging" do Chrome/Edge: cada mensagem = 4 bytes (tamanho, little-endian) + JSON em UTF-8.
Comandos: {"cmd": "ping"} -> diz se o programa está aberto; {"cmd": "start"} -> abre (se preciso) e devolve a URL.
"""
import json
import os
import struct
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PORT_FILE = os.path.join(ROOT, "dados", "porta.json")
START_TIMEOUT = 90


def read_message(stream):
    raw = stream.read(4)
    if len(raw) < 4:
        return None
    (n,) = struct.unpack("<I", raw)
    return json.loads(stream.read(n).decode("utf-8"))


def write_message(stream, obj) -> None:
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def current_url(port_file: str = PORT_FILE) -> str | None:
    try:
        with open(port_file, encoding="utf-8") as f:
            port = int(json.load(f)["port"])
        url = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(url + "/api/status", timeout=1.5) as r:
            if json.load(r).get("app") == "leitor-offline":
                return url
    except Exception:  # noqa: BLE001
        pass
    return None


def python_exe() -> str:
    scripts = os.path.join(ROOT, ".venv", "Scripts" if os.name == "nt" else "bin")
    for name in ("pythonw.exe", "python.exe") if os.name == "nt" else ("python",):
        p = os.path.join(scripts, name)
        if os.path.exists(p):
            return p
    return sys.executable


def launch() -> None:
    cmd = [python_exe(), os.path.join(ROOT, "app.py"), "--no-browser", "--fechar-ocioso", "30"]
    kw = dict(cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name == "nt":
        detached, new_group, breakaway, no_window = 0x8, 0x200, 0x01000000, 0x08000000
        try:   # sai do "job" do navegador, senão o programa fecharia junto com este host
            subprocess.Popen(cmd, creationflags=detached | new_group | breakaway | no_window, **kw)
        except OSError:
            subprocess.Popen(cmd, creationflags=detached | new_group | no_window, **kw)
    else:
        subprocess.Popen(cmd, start_new_session=True, **kw)


def handle(msg: dict) -> dict:
    cmd = (msg or {}).get("cmd")
    if cmd == "ping":
        url = current_url()
        return {"ok": True, "running": bool(url), "url": url}
    if cmd == "start":
        url = current_url()
        if url:
            return {"ok": True, "url": url, "started": False}
        if not os.path.exists(os.path.join(ROOT, "models")):
            return {"ok": False, "error": "As vozes ainda não foram instaladas. Rode o iniciar.bat uma vez (com internet)."}
        launch()
        deadline = time.time() + START_TIMEOUT
        while time.time() < deadline:
            time.sleep(0.4)
            url = current_url()
            if url:
                return {"ok": True, "url": url, "started": True}
        return {"ok": False, "error": "O Leitor Offline não respondeu a tempo. Tente abrir o iniciar.bat."}
    return {"ok": False, "error": "Comando desconhecido."}


def main() -> None:
    if os.name == "nt":
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    msg = read_message(sys.stdin.buffer)
    if msg is not None:
        try:
            reply = handle(msg)
        except Exception as e:  # noqa: BLE001
            reply = {"ok": False, "error": str(e)}
        write_message(sys.stdout.buffer, reply)


if __name__ == "__main__":
    main()
