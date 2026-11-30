#!/usr/bin/env bash
# Inicia o Leitor Offline (Linux/macOS). Na 1ª vez instala as dependências e baixa as vozes (precisa de internet).
cd "$(dirname "$0")" || exit 1
PY=python3; command -v python3 >/dev/null 2>&1 || PY=python
if [ ! -x .venv/bin/python ]; then
  echo ">> Primeira execução: preparando ambiente (só precisa de internet agora)..."
  $PY -m venv .venv || { echo "Instale o Python 3.10+ (python.org) e rode de novo."; exit 1; }
  .venv/bin/pip install --quiet -r requirements.txt || { echo "Falha ao instalar dependências."; exit 1; }
  touch .venv/requisitos-v2.ok
fi
if [ ! -f .venv/requisitos-v2.ok ]; then   # atualização: pacote de MP3 (sem internet, segue sem ele)
  echo ">> Atualizando componentes (MP3)..."
  .venv/bin/pip install --quiet -r requirements.txt && touch .venv/requisitos-v2.ok
fi
if [ ! -f models/kokoro-v1.0.int8.onnx ] || [ ! -d models/piper/cadu ]; then
  .venv/bin/python baixar_modelos.py || exit 1
fi
exec .venv/bin/python app.py "$@"
