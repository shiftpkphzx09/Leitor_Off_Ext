#!/usr/bin/env bash
# Registra a integração da extensão com o programa (Linux/macOS).
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || { echo "Rode ./iniciar.sh uma vez antes."; exit 1; }
exec .venv/bin/python nativo/instalar.py "$@"
