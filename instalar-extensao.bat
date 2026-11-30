@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Rode o iniciar.bat uma vez antes ^(ele prepara o programa^).
  pause
  exit /b 1
)
".venv\Scripts\python.exe" nativo\instalar.py %*
echo.
echo Agora instale a extensao: abra chrome://extensions ^(ou edge://extensions^), ligue o
echo "Modo do desenvolvedor", clique em "Carregar sem compactacao" e escolha a pasta:
echo   %~dp0extensao
pause
