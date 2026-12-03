@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Instalar PhysicFlix
echo.
echo  === PhysicFlix: instalacao ===
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo  O Python nao foi encontrado.
  where winget >nul 2>nul
  if errorlevel 1 (
    echo  Instale o Python 3.10 ou mais novo em https://www.python.org/downloads/
    echo  ^(marque "Add python.exe to PATH"^) e rode este instalador de novo.
    goto erro
  )
  choice /m " Instalar o Python 3.12 agora pelo winget (oficial da Microsoft)"
  if errorlevel 2 goto erro
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if errorlevel 1 goto erro
  echo.
  echo  Python instalado. Feche esta janela e abra o instalar.bat de novo.
  pause
  exit /b 0
)

echo  [1/2] Bibliotecas do Python (pywebview, Pillow)...
python -m pip install --upgrade --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto erro

echo.
echo  [2/2] Ferramentas de disco (ffmpeg, DVDStyler, tsMuxeR) na pasta tools...
python -m physicflix.setup_tools
if errorlevel 1 (
  echo.
  echo  Algumas ferramentas nao foram instaladas. O PhysicFlix funciona mesmo assim;
  echo  voce pode tentar de novo em Configuracoes ^> Ferramentas.
)

echo.
echo  Pronto! Para abrir o PhysicFlix, de dois cliques em run.bat.
pause
exit /b 0

:erro
echo.
echo  A instalacao nao terminou. Veja as mensagens acima.
pause
exit /b 1
