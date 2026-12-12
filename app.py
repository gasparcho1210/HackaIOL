"""Front del proyecto: resumen de cartera, gestor de liquidez, radar de noticias, análisis de balances, notificaciones y operaciones con el agente.

Correr con:
    streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="MCP IOL", page_icon="📈", layout="wide")

pagina = st.navigation([
    st.Page("paginas/resumen.py", title="Resumen de cartera", icon="🧭", default=True),
    st.Page("paginas/liquidez.py", title="Gestor de liquidez", icon="💸"),
    st.Page("paginas/radar.py", title="Radar de noticias", icon="📰"),
    st.Page("paginas/balances.py", title="Análisis de balances", icon="📊"),
    st.Page("paginas/notificaciones.py", title="Notificaciones", icon="📲"),
    st.Page("paginas/operaciones.py", title="Operar con el agente", icon="🤖"),
])
pagina.run()
