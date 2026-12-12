@echo off
rem Doble clic: registra la tarea que manda las alertas cada 30 minutos.
rem Para otro intervalo: programar_alertas.bat 60   |   Para quitarla: programar_alertas.bat quitar
cd /d "%~dp0.."
if /i "%~1"=="quitar" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\programar_alertas.ps1" -Quitar
) else if "%~1"=="" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\programar_alertas.ps1"
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\programar_alertas.ps1" -Minutos %~1
)
pause
