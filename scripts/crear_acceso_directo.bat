@echo off
rem Doble clic: crea el acceso directo "MCP IOL" en el escritorio (abre iniciar.bat).
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar.ps1" -AccesoDirecto
pause
