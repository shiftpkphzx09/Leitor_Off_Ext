@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py -3
if not exist ".venv\Scripts\python.exe" (
  echo ^>^> Primeira execucao: preparando ambiente ^(so precisa de internet agora^)...
  %PY% -m venv .venv || (echo Instale o Python 3.10+ em python.org ^(marque "Add to PATH"^) e rode de novo. & pause & exit /b 1)
  ".venv\Scripts\pip.exe" install --quiet -r requirements.txt || (echo Falha ao instalar dependencias. & pause & exit /b 1)
  echo v2> ".venv\requisitos-v2.ok"
)
rem Atualizacao: instala os pacotes novos (OCR e MP3). Se estiver sem internet, segue sem eles.
if not exist ".venv\requisitos-v2.ok" (
  echo ^>^> Atualizando componentes ^(OCR e MP3^)...
  ".venv\Scripts\pip.exe" install --quiet -r requirements.txt && echo v2> ".venv\requisitos-v2.ok"
)
if not exist "models\kokoro-v1.0.int8.onnx" (
  ".venv\Scripts\python.exe" baixar_modelos.py || (pause & exit /b 1)
) else if not exist "models\piper\cadu" (
  ".venv\Scripts\python.exe" baixar_modelos.py || (pause & exit /b 1)
)
".venv\Scripts\python.exe" app.py %*
pause
