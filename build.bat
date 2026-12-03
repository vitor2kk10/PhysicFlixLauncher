@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Gerar o PhysicFlix (exe + instalador)
REM Gera no seu PC o mesmo que o GitHub gera:
REM   dist\PhysicFlix\PhysicFlix.exe          app pronto (pasta)
REM   dist\PhysicFlix-Setup-<versao>.exe      instalador
REM   dist\PhysicFlix-Portable-<versao>.zip   versao portatil
REM Precisa do Python 3.10+; o Inno Setup 6 e opcional (sem ele, so sai o exe e o portatil).

set /p VER=<VERSION
echo.
echo  === PhysicFlix %VER% ===

if not exist ".venv-build\Scripts\python.exe" (
  echo  [1/5] Criando ambiente de build...
  python -m venv .venv-build || goto erro
)
set PY=.venv-build\Scripts\python.exe

echo  [2/5] Dependencias...
"%PY%" -m pip install --upgrade --disable-pip-version-check -q pip
"%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt "pyinstaller>=6.6" || goto erro

echo  [3/5] Fixando os hashes das ferramentas de disco (tools\pinned.json)...
"%PY%" -m physicflix.setup_tools --pin
if errorlevel 1 echo      (nao consegui fixar agora; o app confere pelo hash publicado no GitHub)

echo  [4/5] Gerando o PhysicFlix.exe (PyInstaller)...
"%PY%" -m PyInstaller PhysicFlix.spec --noconfirm --clean || goto erro
copy /y THIRD_PARTY_NOTICES.txt dist\PhysicFlix\ >nul
copy /y README.md dist\PhysicFlix\ >nul

echo  [5/5] Instalador e versao portatil...
set ISCC=
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do if exist %%P set ISCC=%%P
if defined ISCC (
  %ISCC% /Qp "/DAppVersion=%VER%" installer\PhysicFlix.iss || goto erro
) else (
  echo      Inno Setup 6 nao encontrado: pulei o instalador. Para gerar, instale com:
  echo      winget install -e --id JRSoftware.InnoSetup
)
powershell -NoProfile -Command "$p='dist\PhysicFlix'; Set-Content -Path ($p+'\portable.txt') -Value 'Modo portatil: acervo e ferramentas ficam nesta pasta.' -Encoding UTF8; Compress-Archive -Path $p -DestinationPath 'dist\PhysicFlix-Portable-%VER%.zip' -Force; Remove-Item ($p+'\portable.txt')" || goto erro

echo.
echo  Pronto! Veja a pasta dist:
dir /b dist
echo.
echo  Para testar sem instalar: dist\PhysicFlix\PhysicFlix.exe
pause
exit /b 0

:erro
echo.
echo  O build falhou. Veja as mensagens acima.
pause
exit /b 1
