#!/usr/bin/env bash
# Abre la app MCP IOL en Mac o Linux: crea o reusa .venv, instala los paquetes si cambiaron, revisa .env y
# Claude Code, y abre el navegador.  Uso: ./iniciar.sh   (o: ./iniciar.sh reinstalar)
set -euo pipefail
cd "$(dirname "$0")"

ok()    { printf '  \033[32mOK\033[0m  %s\n' "$1"; }
aviso() { printf '  \033[33m!\033[0m   %s\n' "$1"; }
falla() { printf '  \033[31mX\033[0m   %s\n' "$1"; }
paso()  { printf '\n\033[36m> %s\033[0m\n' "$1"; }

echo "MCP IOL: asistente de inversiones"
VENV=.venv
PY="$VENV/bin/python"
sirve() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; }

# 1. Python 3.10 o más nuevo
paso "Busco Python"
if [ -x "$PY" ] && sirve "$PY"; then
  ok "Uso el .venv que ya existe ($("$PY" --version))."
else
  if [ -d "$VENV" ]; then
    VIEJO="$VENV.viejo-$(date +%Y%m%d-%H%M%S)"
    aviso "El .venv que había no sirve: lo muevo a $VIEJO y creo uno nuevo."
    mv "$VENV" "$VIEJO"
  fi
  BASE=""
  for c in python3.12 python3.13 python3.11 python3.10 python3.14 python3 python; do
    if command -v "$c" >/dev/null 2>&1 && sirve "$(command -v "$c")"; then BASE="$(command -v "$c")"; break; fi
  done
  if [ -z "$BASE" ]; then
    falla "No encontré Python 3.10 o más nuevo. Instalalo (python.org, Homebrew o tu gestor de paquetes) y volvé a probar."
    exit 1
  fi
  ok "Encontré $("$BASE" --version) ($BASE)."
  paso "Creo el entorno .venv (solo la primera vez)"
  "$BASE" -m venv "$VENV" || { falla "No pude crear .venv (en Debian/Ubuntu: sudo apt install python3-venv)."; exit 1; }
fi

# 2. Paquetes: se instalan si cambió requirements.txt
paso "Reviso los paquetes"
MARCA="$VENV/.requirements.sha256"
if command -v sha256sum >/dev/null 2>&1; then HASH=$(sha256sum requirements.txt | cut -d' ' -f1)
else HASH=$(shasum -a 256 requirements.txt | cut -d' ' -f1); fi
if [ "${1:-}" = "reinstalar" ] || [ "$HASH" != "$(cat "$MARCA" 2>/dev/null)" ] \
   || ! "$PY" -c 'import streamlit, pandas, altair, defusedxml' 2>/dev/null; then
  echo "  Instalo lo de requirements.txt (la primera vez tarda unos minutos)..."
  "$PY" -m pip install --disable-pip-version-check -q -r requirements.txt || { falla "pip no pudo instalar los paquetes."; exit 1; }
  echo "$HASH" > "$MARCA"
  ok "Paquetes instalados."
else
  ok "Paquetes al día."
fi

# 3. .env y Claude Code (opcionales)
paso "Reviso la configuración"
if [ ! -f .env ]; then
  cp .env.example .env
  aviso "No había .env: creé uno vacío. Las notificaciones quedan en modo demo (ver docs/modulos/notificaciones.md)."
else
  tiene() { grep -Eq "^[[:space:]]*$1[[:space:]]*=[[:space:]]*[^[:space:]#]" .env; }
  CANALES=""
  tiene TELEGRAM_BOT_TOKEN && CANALES="$CANALES Telegram"
  tiene TWILIO_AUTH_TOKEN && CANALES="$CANALES WhatsApp(Twilio)"
  tiene META_WHATSAPP_TOKEN && CANALES="$CANALES WhatsApp(Meta)"
  if [ -n "$CANALES" ]; then ok ".env con credenciales de:$CANALES."; else aviso ".env sin credenciales: notificaciones en modo demo."; fi
fi
if [ -n "${CLAUDE_BIN:-}" ] || command -v claude >/dev/null 2>&1; then
  ok "Claude Code encontrado: 'Operar con el agente' y la cartera real se actualizan solos."
else
  aviso "No encontré Claude Code ('claude'). La app anda con los snapshots; 'Operar con el agente' te da el prompt para copiar."
fi

# 4. Puerto libre, Streamlit y navegador
PUERTO=$("$PY" - <<'PYEOF'
import socket
for p in range(8501, 8521):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", p)); print(p); break
    except OSError:
        pass
    finally:
        s.close()
PYEOF
)
URL="http://localhost:$PUERTO"
paso "Abro la app en $URL"
echo "  Para cerrarla, tocá Ctrl+C en esta ventana."
"$PY" -m streamlit run app.py --server.port "$PUERTO" --server.address localhost --server.headless true --browser.gatherUsageStats false &
APP=$!
trap 'kill $APP 2>/dev/null' EXIT INT TERM
for _ in $(seq 1 90); do
  if "$PY" -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:$PUERTO/_stcore/health', timeout=2)" 2>/dev/null; then
    ok "La app está andando."
    if [ -z "${SIN_NAVEGADOR:-}" ]; then
      if command -v open >/dev/null 2>&1; then open "$URL"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1 || true; fi
    fi
    break
  fi
  kill -0 $APP 2>/dev/null || { falla "Streamlit se cerró al arrancar. Mirá el error de arriba."; exit 1; }
  sleep 1
done
wait $APP
