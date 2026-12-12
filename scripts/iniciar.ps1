<#
.SYNOPSIS
  Abre la app MCP IOL en Windows: busca Python x64, crea o reusa .venv, instala lo que falta,
  revisa .env y Claude Code, y abre el navegador.

.EXAMPLE
  # Lo normal es hacer doble clic en iniciar.bat. Desde PowerShell:
  powershell -ExecutionPolicy Bypass -File scripts\iniciar.ps1
  powershell -ExecutionPolicy Bypass -File scripts\iniciar.ps1 -AccesoDirecto   # crea el acceso directo y sale
  powershell -ExecutionPolicy Bypass -File scripts\iniciar.ps1 -Reinstalar      # reinstala los paquetes

.NOTES
  En Windows ARM (Snapdragon) hace falta el Python x64 de python.org: Streamlit usa pyarrow, que no tiene
  paquetes para Windows ARM64. Este script descarta un Python ARM64 y busca el x64.
#>
param(
    [switch] $AccesoDirecto,
    [switch] $Reinstalar,
    [switch] $SinNavegador
)

# Continue: en Windows PowerShell 5.1, "Stop" corta el script si un programa escribe en stderr.
$ErrorActionPreference = "Continue"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz
try { $Host.UI.RawUI.WindowTitle = "MCP IOL" } catch { }

function Paso($texto)  { Write-Host "`n> $texto" -ForegroundColor Cyan }
function Ok($texto)    { Write-Host "  OK  $texto" -ForegroundColor Green }
function Aviso($texto) { Write-Host "  !   $texto" -ForegroundColor Yellow }
function Falla($texto) { Write-Host "  X   $texto" -ForegroundColor Red }

# ---------- Acceso directo en el escritorio ----------
if ($AccesoDirecto) {
    $Escritorio = [Environment]::GetFolderPath("Desktop")
    $Lnk = Join-Path $Escritorio "MCP IOL.lnk"
    $Shell = New-Object -ComObject WScript.Shell
    $Atajo = $Shell.CreateShortcut($Lnk)
    $Atajo.TargetPath = Join-Path $Raiz "iniciar.bat"
    $Atajo.WorkingDirectory = $Raiz
    $Atajo.IconLocation = "$env:SystemRoot\System32\imageres.dll,1"
    $Atajo.Description = "Abre la app MCP IOL"
    $Atajo.Save()
    Ok "Acceso directo creado: $Lnk"
    exit 0
}

Write-Host "MCP IOL: asistente de inversiones" -ForegroundColor White
Write-Host "Carpeta: $Raiz"

# ---------- 1. Python x64, 3.10 o más nuevo ----------
# Devuelve "3.12 win-amd64" o $null si no anda. Usa sysconfig.get_platform() y no platform.machine(): un Python
# x64 emulado en Windows ARM dice "ARM64" en platform.machine(), pero su plataforma es win-amd64.
function Probar-Python([string] $Exe, [string[]] $Extra = @()) {
    if (-not $Exe) { return $null }
    if ($Exe -like "*\WindowsApps\*") { return $null }   # atajo de la Microsoft Store: abre la tienda
    try {
        $salida = & $Exe @Extra -c "import sys, sysconfig; print('%d.%d %s' % (sys.version_info[0], sys.version_info[1], sysconfig.get_platform()))" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $salida) { return $null }
        return ($salida | Select-Object -Last 1).Trim()
    } catch { return $null }
}

function Sirve([string] $Info) {
    if (-not $Info) { return $false }
    $version, $maquina = $Info.Split(" ")
    $mayor, $menor = $version.Split(".") | ForEach-Object { [int] $_ }
    return ($mayor -eq 3 -and $menor -ge 10) -and ($maquina -notmatch "arm|win32$")
}

$Venv = Join-Path $Raiz ".venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"

Paso "Busco Python"
$InfoVenv = if (Test-Path $VenvPy) { Probar-Python $VenvPy } else { $null }
if ((Test-Path $Venv) -and -not (Sirve $InfoVenv)) {
    $Viejo = "$Venv.viejo-$(Get-Date -Format yyyyMMdd-HHmmss)"
    Aviso "El .venv que había no sirve ($(if ($InfoVenv) { $InfoVenv } else { 'no arranca' })). Lo muevo a $(Split-Path -Leaf $Viejo) y creo uno nuevo."
    Move-Item $Venv $Viejo -ErrorAction Stop
    $InfoVenv = $null
}

if ($InfoVenv) {
    Ok "Uso el .venv que ya existe (Python $InfoVenv)."
} else {
    $Elegido = $null
    $Candidatos = @()
    # Los Python que conoce el lanzador "py" (con su ruta). Se prueban por ruta: así "py" no intenta instalar nada.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $lista = try { & py -0p 2>$null } catch { @() }
        foreach ($l in $lista) {
            if ($l -match '([A-Za-z]:\\.*?python\.exe)\s*$' -and $l -notmatch 'arm64|-32') { $Candidatos += , @($Matches[1]) }
        }
    }
    $Carpetas = @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles")
    foreach ($c in $Carpetas) {
        if (Test-Path $c) {
            Get-ChildItem $c -Directory -Filter "Python3*" -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -notmatch "arm64|-32" } | Sort-Object Name -Descending |
                ForEach-Object { $Candidatos += , @((Join-Path $_.FullName "python.exe")) }
        }
    }
    foreach ($n in "python", "python3") {
        $cmd = Get-Command $n -ErrorAction SilentlyContinue
        if ($cmd) { $Candidatos += , @($cmd.Source) }
    }
    $Descartados = @()
    foreach ($c in $Candidatos) {
        $exe = $c[0]; $extra = @($c | Select-Object -Skip 1)
        if (-not (Test-Path $exe)) { continue }
        $info = Probar-Python $exe $extra
        if (Sirve $info) { $Elegido = $c; break }
        if ($info) { $Descartados += "$($c -join ' ') -> $info" }
    }
    if (-not $Elegido) {
        Falla "No encontré un Python x64 de 3.10 o más nuevo."
        foreach ($d in ($Descartados | Select-Object -Unique)) { Write-Host "      descartado: $d" }
        Write-Host ""
        Write-Host "  Instalá Python 3.12 para Windows x64 de python.org ('Windows installer (64-bit)')."
        Write-Host "  En una compu con procesador ARM (Snapdragon) también va el x64, NO el ARM64."
        Write-Host "  Después volvé a hacer doble clic en iniciar.bat."
        Start-Process "https://www.python.org/downloads/windows/"
        exit 1
    }
    $exe = $Elegido[0]; $extra = @($Elegido | Select-Object -Skip 1)
    Ok "Encontré Python $(Probar-Python $exe $extra) ($($Elegido -join ' '))."
    Paso "Creo el entorno .venv (solo la primera vez, tarda un poco)"
    & $exe @extra -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Falla "No pude crear .venv."; exit 1 }
    Ok "Entorno creado."
}

# ---------- 2. Paquetes: se instalan si cambió requirements.txt ----------
Paso "Reviso los paquetes"
$Req = Join-Path $Raiz "requirements.txt"
$Marca = Join-Path $Venv ".requirements.sha256"
$Hash = (Get-FileHash $Req -Algorithm SHA256).Hash
$Anterior = if (Test-Path $Marca) { (Get-Content $Marca -Raw).Trim() } else { "" }
& $VenvPy -c "import streamlit, pandas, altair, defusedxml" 2>$null
$Importan = ($LASTEXITCODE -eq 0)
if ($Reinstalar -or $Hash -ne $Anterior -or -not $Importan) {
    Write-Host "  Instalo lo de requirements.txt (la primera vez tarda unos minutos)..."
    & $VenvPy -m pip install --disable-pip-version-check -q -r $Req
    if ($LASTEXITCODE -ne 0) {
        Falla "pip no pudo instalar los paquetes. Revisá la conexión a internet y volvé a probar."
        Write-Host "  Si dice algo de 'pyarrow' y tu compu es ARM, borrá la carpeta .venv e instalá el Python x64."
        exit 1
    }
    Set-Content -Path $Marca -Value $Hash -Encoding ASCII
    Ok "Paquetes instalados."
} else {
    Ok "Paquetes al día."
}

# ---------- 3. .env y Claude Code (opcionales) ----------
Paso "Reviso la configuración"
$ArchivoEnv = Join-Path $Raiz ".env"
if (-not (Test-Path $ArchivoEnv)) {
    Copy-Item (Join-Path $Raiz ".env.example") $ArchivoEnv -ErrorAction Stop
    Aviso "No había .env: creé uno vacío desde .env.example. Las notificaciones quedan en modo demo (no mandan nada)."
    Write-Host "      Para mandar por Telegram o WhatsApp, completalo. Ver docs\modulos\notificaciones.md."
} else {
    $Claves = @{}
    foreach ($linea in Get-Content $ArchivoEnv) {
        if ($linea -match '^\s*([A-Z_]+)\s*=\s*(.*)$' -and $Matches[2].Trim().Trim('"').Trim("'")) { $Claves[$Matches[1]] = $true }
    }
    $Canales = @()
    if ($Claves["TELEGRAM_BOT_TOKEN"]) { $Canales += "Telegram" }
    if ($Claves["TWILIO_ACCOUNT_SID"] -and $Claves["TWILIO_AUTH_TOKEN"]) { $Canales += "WhatsApp (Twilio)" }
    if ($Claves["META_WHATSAPP_TOKEN"] -and $Claves["META_PHONE_NUMBER_ID"]) { $Canales += "WhatsApp (Meta)" }
    if ($Canales) { Ok ".env con credenciales de: $($Canales -join ', ')." }
    else { Aviso ".env sin credenciales: las notificaciones quedan en modo demo." }
}
$Claude = if ($env:CLAUDE_BIN) { $env:CLAUDE_BIN } else { (Get-Command claude -ErrorAction SilentlyContinue).Source }
if (-not $Claude) {
    # Claude Code que trae la app de escritorio de Claude (no queda en el PATH): el más nuevo.
    $Claude = Get-ChildItem "$env:LOCALAPPDATA\Claude-Data\*\claude-code\*\*\claude.exe" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if ($Claude) { $env:CLAUDE_BIN = $Claude }   # la app lo lee de CLAUDE_BIN
if ($Claude) { Ok "Claude Code encontrado: 'Operar con el agente' y la cartera real se actualizan solos." }
else { Aviso "No encontré Claude Code (comando 'claude'). La app anda igual con los snapshots; 'Operar con el agente' te da el prompt para copiar." }

# ---------- 4. Arrancar Streamlit y abrir el navegador ----------
function Puerto-Libre {
    foreach ($p in 8501..8520) {
        $l = $null
        try {
            $l = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $p)
            $l.Start(); return $p
        } catch { } finally { if ($l) { $l.Stop() } }
    }
    throw "No hay ningún puerto libre entre 8501 y 8520."
}
$Puerto = Puerto-Libre
$Url = "http://localhost:$Puerto"

Paso "Abro la app en $Url"
Write-Host "  Para cerrarla, cerrá esta ventana (o tocá Ctrl+C)." -ForegroundColor White
# Solo en esta compu (localhost): la app puede mandar órdenes, así que no se abre a la red.
$ArgsApp = @("-m", "streamlit", "run", "app.py", "--server.port", "$Puerto", "--server.address", "localhost",
             "--server.headless", "true", "--browser.gatherUsageStats", "false")
$Proc = Start-Process -FilePath $VenvPy -ArgumentList $ArgsApp -WorkingDirectory $Raiz -NoNewWindow -PassThru

# Espera a que la app conteste y recién ahí abre el navegador (hasta 90 segundos).
$Listo = $false
for ($i = 0; $i -lt 90 -and -not $Proc.HasExited; $i++) {
    try {
        # 127.0.0.1 y no localhost: localhost prueba primero ::1 (IPv6) y Streamlit escucha solo en IPv4.
        $r = Invoke-WebRequest "http://127.0.0.1:$Puerto/_stcore/health" -UseBasicParsing -TimeoutSec 2
        if ($r.StatusCode -eq 200) { $Listo = $true; break }
    } catch { Start-Sleep -Seconds 1 }
}
if ($Listo) {
    Ok "La app está andando."
    if (-not $SinNavegador) { Start-Process $Url }
} elseif ($Proc.HasExited) {
    Falla "Streamlit se cerró al arrancar. Mirá el error de arriba."
    exit 1
} else {
    Aviso "La app tarda en arrancar. Si no se abre sola, entrá a $Url"
}
$Proc.WaitForExit()
