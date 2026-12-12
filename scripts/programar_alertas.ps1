<#
.SYNOPSIS
  Registra (o quita) la tarea de Windows que manda las alertas nuevas cada N minutos.

.EXAMPLE
  # Desde la carpeta del proyecto, en PowerShell:
  powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1               # cada 30 minutos
  powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Minutos 60   # cada 1 hora
  powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Probar       # una corrida ahora
  powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Quitar       # borra la tarea

.NOTES
  La tarea corre con tu usuario y solo mientras tenés la sesión de Windows abierta (no pide contraseña).
  Usa el Python de .venv si existe; si no, el "python" del PATH.
#>
param(
    [ValidateRange(5, 1440)] [int] $Minutos = 30,
    [switch] $Quitar,
    [switch] $Probar
)

$ErrorActionPreference = "Stop"
$Nombre = "MCP IOL - alertas"
$Raiz = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $Raiz "enviar_alertas.py"

if ($Quitar) {
    if (Get-ScheduledTask -TaskName $Nombre -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $Nombre -Confirm:$false
        Write-Host "Listo: se quitó la tarea '$Nombre'."
    } else {
        Write-Host "No había ninguna tarea '$Nombre'."
    }
    exit 0
}

if (-not (Test-Path $Script)) { throw "No encuentro $Script. Corré este script desde la carpeta del proyecto." }

# pythonw.exe corre sin abrir una ventana negra cada N minutos (el script escribe en su log).
$Python = Join-Path $Raiz ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $Python)) { $Python = Join-Path $Raiz ".venv\Scripts\python.exe" }
if (-not (Test-Path $Python)) {
    $Python = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $Python) { throw "No encuentro Python. Creá el entorno con: python -m venv .venv" }
}

if ($Probar) {
    & ($Python -replace "pythonw\.exe$", "python.exe") $Script   # con ventana, para ver la salida
    exit $LASTEXITCODE
}

$Accion = New-ScheduledTaskAction -Execute $Python `
    -Argument "`"$Script`" --silencioso --intervalo $Minutos" -WorkingDirectory $Raiz
$Disparador = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $Minutos)
$Ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $Nombre -Action $Accion -Trigger $Disparador -Settings $Ajustes `
    -Description "Manda las alertas nuevas del proyecto MCP IOL por WhatsApp o Telegram." -Force | Out-Null

Write-Host "Listo: la tarea '$Nombre' corre cada $Minutos minutos (la primera, en 1 minuto)."
Write-Host "Log: $(Join-Path $Raiz 'datos\notificaciones\envio_automatico.log')"
Write-Host "Para quitarla: powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Quitar"
