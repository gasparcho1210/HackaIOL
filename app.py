"""Front del proyecto: gestor de liquidez, radar de noticias y análisis de balances.

Correr con:
    streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="MCP IOL", page_icon="📈", layout="wide")

pagina = st.navigation([
    st.Page("paginas/liquidez.py", title="Gestor de liquidez", icon="💸", default=True),
    st.Page("paginas/radar.py", title="Radar de noticias", icon="📰"),
    st.Page("paginas/balances.py", title="Análisis de balances", icon="📊"),
])
pagina.run()
