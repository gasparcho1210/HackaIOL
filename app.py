"""Front del proyecto: gestor de liquidez y radar de noticias.

Correr con:
    streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="MCP IOL", page_icon="📈", layout="wide")

pagina = st.navigation([
    st.Page("paginas/liquidez.py", title="Gestor de liquidez", icon="💸", default=True),
    st.Page("paginas/radar.py", title="Radar de noticias", icon="📰"),
])
pagina.run()
