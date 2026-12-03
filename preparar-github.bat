@echo off
cd /d "%~dp0"
REM Coloca o workflow do GitHub Actions no lugar certo (.github\workflows). Rode uma vez antes do primeiro "git push".
if not exist ".github\workflows" mkdir ".github\workflows"
copy /y "github-workflow\build-windows.yml" ".github\workflows\build-windows.yml" >nul && echo Workflow pronto em .github\workflows\build-windows.yml
pause
