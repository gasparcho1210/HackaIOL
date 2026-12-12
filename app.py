"""Front del proyecto: resumen de cartera, gestor de liquidez, radar de noticias, análisis de balances, notificaciones y operaciones con el agente.

Correr con:
    streamlit run app.py
"""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

from cartera.real import CLAVE, CLAVE_EFECTIVA, MODOS, CarteraReal, cargar, efectiva, guardar
from operaciones import agente_cli

st.set_page_config(page_title="MCP IOL", page_icon="📈", layout="wide")

pagina = st.navigation([
    st.Page("paginas/resumen.py", title="Resumen de cartera", icon="🧭", default=True),
    st.Page("paginas/liquidez.py", title="Gestor de liquidez", icon="💸"),
    st.Page("paginas/radar.py", title="Radar de noticias", icon="📰"),
    st.Page("paginas/balances.py", title="Análisis de balances", icon="📊"),
    st.Page("paginas/notificaciones.py", title="Notificaciones", icon="📲"),
    st.Page("paginas/operaciones.py", title="Operar con el agente", icon="🤖"),
])

# ---------- Cartera: real (get_portfolio) o de ejemplo, para todas las páginas ----------
DATOS = Path(__file__).parent / "datos"
BA = ZoneInfo("America/Argentina/Buenos_Aires")
REFRESCO_MIN = 10   # al abrir la app, actualizar la cartera si el snapshot tiene más de estos minutos


def actualizar_cartera() -> str:
    """Pide get_portfolio con Claude Code (solo esa herramienta) y lo guarda como snapshot."""
    try:
        with st.spinner("Actualizando la cartera con get_portfolio (Claude Code + MCP de IOL)…"):
            pf = agente_cli.leer_portfolio(cwd=Path(__file__).parent)
        guardar(DATOS, pf, datetime.now(BA).replace(tzinfo=None))
        return ""
    except (agente_cli.AgenteNoDisponible, ValueError, OSError) as e:
        return str(e)


try:
    real = cargar(DATOS)
    error_cartera = ""
except ValueError as e:
    real, error_cartera = None, str(e)


def vieja(c: CarteraReal | None) -> bool:
    try:
        momento = datetime.strptime(f"{c.fecha} {c.hora}", "%Y-%m-%d %H:%M")
    except (AttributeError, ValueError):
        return True
    return (datetime.now(BA).replace(tzinfo=None) - momento).total_seconds() > REFRESCO_MIN * 60


# Se actualiza sola una vez al abrir la app (si hay Claude Code) y cuando Operar pide refrescar tras una orden.
pedir = st.session_state.pop("refrescar_cartera", False)
if agente_cli.binario() and (pedir or ("cartera_auto_hecha" not in st.session_state and vieja(real))):
    st.session_state.cartera_auto_hecha = True
    error_cartera = actualizar_cartera() or error_cartera
    real = cargar(DATOS) if not error_cartera else real
st.session_state.setdefault("cartera_auto_hecha", True)

st.sidebar.radio("Cartera", list(MODOS), format_func=MODOS.get, key=CLAVE,
                 help="Auto: usa tu cartera real de IOL (get_portfolio) si tiene activos; si está vacía, la de "
                      "ejemplo (8 activos con cantidades inventadas).")
if st.sidebar.button("🔄 Actualizar cartera", disabled=not agente_cli.binario(),
                     help="Lee get_portfolio con Claude Code (solo lectura)." if agente_cli.binario()
                     else "Hace falta Claude Code con el MCP de IOL (ver Operar con el agente)."):
    error_cartera = actualizar_cartera()
    if not error_cartera:
        st.rerun()
if real is not None:
    st.sidebar.caption(f"Cartera real: {real.cuando}")

activa = efectiva(st.session_state[CLAVE], real)
st.session_state[CLAVE_EFECTIVA] = activa
if error_cartera:
    st.warning(f"**No pude actualizar la cartera real:** {error_cartera}", icon="⚠️")
if activa is not None:
    if activa.vacia:
        st.info(f"**Cartera: real (simulador de IOL{', ' + activa.cuando if activa.cuando else ''}) · sin posiciones.** "
                "Elegiste la real a mano: los análisis quedan vacíos hasta que compres algo.", icon="💼")
    else:
        fcis = f" FCI como liquidez: {', '.join(sorted(activa.fcis))}." if activa.fcis else ""
        st.info(f"**Cartera: real (simulador de IOL, {activa.cuando})** · {len(activa.activos)} activos analizados: "
                f"{', '.join(sorted(activa.activos)) or 'ninguno'}.{fcis}", icon="💼")
else:
    motivo = ("tu cartera real está vacía" if st.session_state[CLAVE] == "auto" and real is not None
              else "no hay snapshot de la cartera real" if real is None and st.session_state[CLAVE] == "auto"
              else "la elegiste en la barra lateral")
    st.warning(f"**Cartera: de ejemplo** ({motivo}). Cantidades inventadas para ver los análisis: no es tu cuenta.",
               icon="🧪")
pagina.run()
