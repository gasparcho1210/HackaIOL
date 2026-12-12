"""Front del proyecto: resumen de cartera, gestor de liquidez, radar de noticias, análisis de balances, notificaciones y operaciones con el agente.

Correr con:
    streamlit run app.py
"""
from pathlib import Path

import streamlit as st

from cartera.real import CLAVE, MODOS, cargar

st.set_page_config(page_title="MCP IOL", page_icon="📈", layout="wide")

pagina = st.navigation([
    st.Page("paginas/resumen.py", title="Resumen de cartera", icon="🧭", default=True),
    st.Page("paginas/liquidez.py", title="Gestor de liquidez", icon="💸"),
    st.Page("paginas/radar.py", title="Radar de noticias", icon="📰"),
    st.Page("paginas/balances.py", title="Análisis de balances", icon="📊"),
    st.Page("paginas/notificaciones.py", title="Notificaciones", icon="📲"),
    st.Page("paginas/operaciones.py", title="Operar con el agente", icon="🤖"),
])

# Selector global de cartera: vale para todas las páginas. Por defecto, la real.
st.sidebar.radio("Cartera", list(MODOS), format_func=MODOS.get, key=CLAVE,
                 help="Real: lo que tu cuenta de IOL tiene (get_portfolio). Ejemplo: 8 activos con cantidades "
                      "inventadas, para ver los análisis con una cartera armada.")
try:
    real = cargar(Path(__file__).parent / "datos")
except ValueError as e:
    real, error_cartera = None, str(e)
else:
    error_cartera = ""
cuando = f"{real.fecha[8:10]}/{real.fecha[5:7]} {real.hora}" if real and len(real.fecha) == 10 else ""
if st.session_state[CLAVE] == "real":
    if real is None:
        st.warning(f"**Cartera real:** no hay snapshot de `get_portfolio` en `datos/cartera/` {error_cartera}. "
                   "Sacalo con el prompt de `prompts/cartera.md`.")
    elif real.vacia:
        st.info(f"**Cartera: real (simulador de IOL, {cuando}) · sin posiciones.** Resumen, Radar y "
                "Balances analizan una **lista de seguimiento** (8 activos con pesos de ejemplo): no son tenencias "
                "tuyas. Operaciones no recomienda vender lo que no tenés.", icon="💼")
    else:
        st.info(f"**Cartera: real (simulador de IOL, {cuando}) · {len(real.posiciones)} posiciones:** "
                f"{', '.join(sorted(real.posiciones))}. Los análisis usan la lista de seguimiento con pesos de ejemplo.",
                icon="💼")
else:
    st.warning("**Cartera: de ejemplo.** Cantidades inventadas para ver los análisis. No es tu cuenta: IOL rechaza "
               "las ventas de estas tenencias.", icon="🧪")
pagina.run()
