"""Avisos de cartera para las páginas de Streamlit."""
from __future__ import annotations

import streamlit as st

from .real import CarteraReal, sin_datos

COMO = {"radar": "sacá un snapshot nuevo del radar con `prompts/radar_noticias.md` (en una sesión aparte)",
        "balances": "sacá un snapshot nuevo de balances con `prompts/analisis_balances.md`"}


def avisar_sin_datos(real: CarteraReal | None, snap_radar: dict | None, snap_bal: dict | None,
                     secciones: tuple[str, ...] = ("radar", "balances")) -> None:
    """Tenencias reales que todavía no tienen datos: se muestran como 'sin datos', sin inventar nada."""
    faltan = sin_datos(real, snap_radar, snap_bal)
    for s in secciones:
        if faltan[s]:
            nombre = "noticias" if s == "radar" else "balance"
            st.info(f"**Sin datos de {nombre} todavía:** {', '.join(faltan[s])}. Para sumarlos, {COMO[s]}.",
                    icon="🕳️")
