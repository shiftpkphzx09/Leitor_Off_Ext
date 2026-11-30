#!/usr/bin/env python3
"""Registra o host nativo para a extensão Leitor Offline poder abrir o programa sozinha.
Uso: python nativo/instalar.py           (registra)
     python nativo/instalar.py --remover (desfaz)
"""
import json
import os
import stat
import sys

NAME = "com.leitor_offline.host"
EXTENSION_ID = "ahlmjhblhblekacfihhajfboiakiacel"   # fixo pela "key" do extensao/manifest.json
HERE = os.path.dirname(os.path.abspath(__file__))

WIN_KEYS = [r"Software\Google\Chrome\NativeMessagingHosts", r"Software\Microsoft\Edge\NativeMessagingHosts",
            r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts", r"Software\Chromium\NativeMessagingHosts",
            r"Software\Vivaldi\NativeMessagingHosts", r"Software\Opera Software\NativeMessagingHosts"]
HOME = os.path.expanduser("~")
UNIX_DIRS = {
    "darwin": ["Library/Application Support/Google/Chrome", "Library/Application Support/Microsoft Edge",
               "Library/Application Support/BraveSoftware/Brave-Browser", "Library/Application Support/Chromium"],
    "linux": [".config/google-chrome", ".config/microsoft-edge", ".config/BraveSoftware/Brave-Browser", ".config/chromium"],
}


def manifest(host_path: str) -> dict:
    return {"name": NAME, "description": "Leitor Offline", "path": host_path, "type": "stdio",
            "allowed_origins": [f"chrome-extension://{EXTENSION_ID}/"]}


def install_windows(remove: bool) -> None:
    import winreg
    path = os.path.join(HERE, NAME + ".json")
    if not remove:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(manifest(os.path.join(HERE, "leitor_host.bat")), f, indent=2)
    for key in WIN_KEYS:
        if remove:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key + "\\" + NAME)
            except OSError:
                pass
        else:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key + "\\" + NAME) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, path)


def install_unix(remove: bool) -> None:
    host = os.path.join(HERE, "leitor_host.sh")
    if not remove:
        with open(host, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nDIR="$(cd "$(dirname "$0")" && pwd)"\nexec "$DIR/../.venv/bin/python" "$DIR/leitor_host.py" "$@"\n')
        os.chmod(host, os.stat(host).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    for d in UNIX_DIRS.get("darwin" if sys.platform == "darwin" else "linux", []):
        target = os.path.join(HOME, d, "NativeMessagingHosts", NAME + ".json")
        if remove:
            try:
                os.remove(target)
            except OSError:
                pass
        elif os.path.isdir(os.path.join(HOME, d)):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                json.dump(manifest(host), f, indent=2)


def main() -> None:
    remove = "--remover" in sys.argv
    (install_windows if os.name == "nt" else install_unix)(remove)
    print("Integração removida." if remove else
          "Pronto! A extensão agora consegue abrir o Leitor Offline sozinha (Chrome, Edge, Brave...).\n"
          "Se o navegador já estava aberto, recarregue a extensão em chrome://extensions.")


if __name__ == "__main__":
    main()
