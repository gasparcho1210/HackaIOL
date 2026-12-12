@echo off
rem Doble clic para abrir la app MCP IOL en el navegador.
rem La primera vez crea el entorno .venv e instala los paquetes (tarda unos minutos).
rem   iniciar.bat reinstalar   -> reinstala los paquetes
chcp 65001 >nul
cd /d "%~dp0"
set "EXTRA="
if /i "%~1"=="reinstalar" set "EXTRA=-Reinstalar"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\iniciar.ps1" %EXTRA%
if errorlevel 1 pause
