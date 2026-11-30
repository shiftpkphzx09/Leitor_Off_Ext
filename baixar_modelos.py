#!/usr/bin/env python3
"""Baixa os modelos de voz (uma única vez, precisa de internet). Depois disso o leitor funciona 100% offline."""
import argparse
import os
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
KOKORO_FILES = ["kokoro-v1.0.int8.onnx", "voices-v1.0.bin"]
SHERPA_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models"
PIPER_VOICES = ["cadu", "faber"]


class DownloadError(Exception):
    pass


def download(url: str, dest: str, log=print) -> None:
    part = dest + ".part"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "leitor-offline"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done, last = 0, 0.0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total and time.time() - last > 0.5:
                    log(f"\r  {os.path.basename(dest)}: {done / 1e6:.0f}/{total / 1e6:.0f} MB")
                    last = time.time()
        if total and done != total:
            raise DownloadError("Download incompleto.")
        os.replace(part, dest)
        log("")
    except DownloadError:
        raise
    except Exception as e:  # noqa: BLE001
        raise DownloadError(f"Falha ao baixar {url}: {e}") from e
    finally:
        if os.path.exists(part):
            os.remove(part)


def safe_extract(archive: str, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    root = os.path.realpath(out_dir)
    with tarfile.open(archive) as t:
        for m in t.getmembers():
            target = os.path.realpath(os.path.join(root, m.name))
            if not (target == root or target.startswith(root + os.sep)) or m.issym() or m.islnk():
                raise DownloadError(f"Arquivo suspeito no pacote: {m.name}")
        try:
            t.extractall(root, filter="data")
        except TypeError:  # Python < 3.12
            t.extractall(root)


def cli_log(msg: str) -> None:
    """Mensagens que começam com \r atualizam a mesma linha (barra de progresso)."""
    print(msg, end="" if msg.startswith("\r") else "\n", flush=True)


def install_kokoro(models_dir: str, base_url: str = KOKORO_URL, log=print) -> None:
    os.makedirs(models_dir, exist_ok=True)
    for name in KOKORO_FILES:
        dest = os.path.join(models_dir, name)
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            continue
        log(f"Baixando {name} ...")
        download(f"{base_url}/{name}", dest, log)


def install_piper(voice: str, models_dir: str, base_url: str = SHERPA_URL, log=print) -> None:
    piper = os.path.join(models_dir, "piper")
    target = os.path.join(piper, voice)
    if os.path.exists(os.path.join(target, "model.onnx")):
        return
    pkg = f"vits-piper-pt_BR-{voice}-medium"
    os.makedirs(piper, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=piper) as tmp:
        arc = os.path.join(tmp, pkg + ".tar.bz2")
        log(f"Baixando voz Piper '{voice}' ...")
        download(f"{base_url}/{pkg}.tar.bz2", arc, log)
        safe_extract(arc, os.path.join(tmp, "x"))
        src = os.path.join(tmp, "x", pkg)
        onnx = [f for f in os.listdir(src) if f.endswith(".onnx")]
        if not onnx or not os.path.exists(os.path.join(src, "tokens.txt")):
            raise DownloadError(f"Pacote da voz '{voice}' veio incompleto.")
        os.makedirs(target, exist_ok=True)
        shutil.move(os.path.join(src, onnx[0]), os.path.join(target, "model.onnx"))
        shutil.move(os.path.join(src, "tokens.txt"), os.path.join(target, "tokens.txt"))
        data = os.path.join(piper, "espeak-ng-data")
        if not os.path.isdir(data) and os.path.isdir(os.path.join(src, "espeak-ng-data")):
            shutil.move(os.path.join(src, "espeak-ng-data"), data)


def main() -> int:
    ap = argparse.ArgumentParser(description="Baixa os modelos de voz (só precisa de internet esta vez).")
    ap.add_argument("--sem-kokoro", action="store_true", help="não baixar a voz natural (~120 MB)")
    ap.add_argument("--sem-piper", action="store_true", help="não baixar as vozes rápidas (~70 MB)")
    args = ap.parse_args()
    models = os.path.join(HERE, "models")
    try:
        if not args.sem_piper:
            for v in PIPER_VOICES:
                install_piper(v, models, log=cli_log)
        if not args.sem_kokoro:
            install_kokoro(models, log=cli_log)
    except DownloadError as e:
        print(f"\nErro: {e}\nVerifique sua conexão e rode de novo (o que já foi baixado é mantido).")
        return 1
    print("\nPronto! Agora o leitor funciona sem internet. Abra com iniciar.bat (Windows) ou ./iniciar.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
