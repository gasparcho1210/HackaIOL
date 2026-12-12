"""Front del gestor de liquidez ociosa.

Correr con:
    streamlit run app.py
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from liquidez.gestor import TIPOS_FCI_PERMITIDOS, Config, proponer
from liquidez.rendimiento import ganancia, tna_de_serie

DATOS = Path(__file__).parent / "datos"
AZUL, VERDE, GRIS, ROJO = "#2563eb", "#16a34a", "#9ca3af", "#dc2626"

st.set_page_config(page_title="Gestor de liquidez ociosa", page_icon="💸", layout="wide")


def pesos(x: float) -> str:
    return f"${x:,.0f}".replace(",", ".")


def pct(x: float | None) -> str:
    return "-" if x is None else f"{x:.2%}".replace(".", ",")


# ---------- Datos ----------
st.sidebar.header("1. Datos de IOL")
snapshots = sorted(DATOS.glob("snapshot_*.json"), reverse=True)
subido = st.sidebar.file_uploader("Subir snapshot JSON", type="json")
if subido:
    snap = json.load(subido)
elif snapshots:
    elegido = st.sidebar.selectbox("Snapshot guardado", snapshots, format_func=lambda p: p.stem)
    snap = json.loads(elegido.read_text(encoding="utf-8"))
else:
    st.error("No hay snapshots en datos/. Generá uno con el prompt de prompts/gestor_liquidez.md.")
    st.stop()

historias = {k: [tuple(x) for x in v] for k, v in snap["historias_fci"].items()}
saldo_real = snap["get_balance"]["arg_ars"]["available"]["t0"]

# ---------- Parámetros ----------
st.sidebar.header("2. Tu plata")
usar_real = st.sidebar.toggle("Usar saldo real de IOL", value=saldo_real > 0,
                              help=f"Saldo disponible T0 en el snapshot: {pesos(saldo_real)}")
monto_sim = st.sidebar.number_input("Saldo a simular ($)", min_value=0, value=1_000_000, step=100_000,
                                    disabled=usar_real)
reserva = st.sidebar.number_input("Reserva mínima que no se toca ($)", min_value=0, value=0, step=50_000)
tope = st.sidebar.number_input("Tope por operación ($)", min_value=0, value=5_000_000, step=500_000)

st.sidebar.header("3. Reglas")
umbral = st.sidebar.slider("La caución tiene que ganar por (pp de TNA)", 0.0, 5.0, 1.5, 0.25) / 100
arancel = st.sidebar.slider("Arancel estimado de la caución (pp de TNA)", 0.0, 5.0, 0.0, 0.25) / 100

tasas = snap["get_caucion_rates"]
sin_tasa = all(t.get("rate") is None for t in tasas)
st.sidebar.header("4. Caución")
manual = st.sidebar.toggle("Simular tasa de caución", value=sin_tasa,
                           help="Útil el fin de semana, cuando IOL no publica tasas.")
if manual:
    tna_manual = st.sidebar.number_input("TNA caución 1 día (%)", 0.0, 200.0, 20.0, 0.5)
    tasas = [{**t, "rate": tna_manual if t["days"] == 1 else t.get("rate")} for t in tasas]

cfg = Config(reserva_minima=reserva, monto_maximo=tope, umbral_caucion_pp=umbral, arancel_caucion_tna=arancel)
monto = None if usar_real else max(0.0, min(monto_sim - reserva, tope))
prop = proponer(snap["get_balance"], tasas, snap["get_fci_funds"], historias, cfg, monto=monto)

# ---------- Encabezado ----------
st.title("💸 Gestor de liquidez ociosa")
st.caption(f"Datos del MCP de IOL al {snap.get('fecha', '?')}. "
           "Este gestor **solo propone**: no ejecuta operaciones.")
if snap.get("nota"):
    st.info(snap["nota"])

if prop.elegida is None:
    st.warning(prop.motivo)
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Monto a invertir", pesos(prop.monto))
c2.metric("Propuesta", prop.elegida.instrumento, "caución" if prop.elegida.tipo == "caucion" else "FCI money market")
c3.metric("TNA / TEA", pct(prop.elegida.tna), f"TEA {pct(prop.elegida.tea)}", delta_color="off")
c4.metric("Ganancia por día", pesos(prop.ganancia_diaria), f"{pesos(ganancia(prop.monto, prop.elegida.tna, 30))} en 30 días",
          delta_color="off")
st.success(f"**Por qué:** {prop.motivo}  \n**Siguiente paso:** validar con `{prop.herramienta_validacion}` "
           "y ejecutar vos en IOL.")

# ---------- Tabla de todos los FCI ----------
st.subheader("Comparación de instrumentos")
st.markdown(
    "Cada fila es una opción. La **TNA 30d** y la **TNA 7d** salen de la variación de la cuotaparte. "
    "Si las dos difieren mucho, el fondo es inestable y el gestor lo descarta. "
    "Solo se aceptan FCI money market y caución corta."
)
nombres = {f["asset"]: f.get("description", f["asset"]) for f in snap["get_fci_funds"]}
filas = []
for f in snap["get_fci_funds"]:
    serie = historias.get(f["asset"], [])
    t30, t7 = tna_de_serie(serie, cfg.ventana_fci_dias), tna_de_serie(serie, cfg.ventana_estabilidad_dias)
    if f.get("fciType") not in TIPOS_FCI_PERMITIDOS:
        estado = "❌ No permitido (no es money market)"
    elif t30 is None:
        estado = "⚪ Sin datos"
    elif t7 is not None and abs(t7 - t30) > cfg.max_desvio_estabilidad_pp:
        estado = "⚠️ Inestable"
    else:
        estado = "✅ Apto"
    filas.append({"Instrumento": f["asset"], "Nombre": f.get("description", ""), "Tipo": f.get("fciType", ""),
                  "TNA 30d": t30, "TNA 7d": t7, "Estado": estado})
for o in prop.alternativas:
    if o.tipo == "caucion":
        filas.append({"Instrumento": o.instrumento, "Nombre": "Caución colocadora" + (" (simulada)" if manual else ""),
                      "Tipo": "caucion", "TNA 30d": o.tna, "TNA 7d": o.tna, "Estado": "✅ Apto"})
df = pd.DataFrame(filas)
df["Elegida"] = df["Instrumento"].eq(prop.elegida.instrumento).map({True: "⭐", False: ""})
st.dataframe(
    df[["Elegida", "Instrumento", "Nombre", "Tipo", "TNA 30d", "TNA 7d", "Estado"]],
    hide_index=True, width="stretch",
    column_config={c: st.column_config.NumberColumn(c, format="percent") for c in ("TNA 30d", "TNA 7d")},
)

# ---------- Gráficos ----------
g1, g2 = st.columns(2)
with g1:
    st.markdown("**TNA por instrumento (30 vs 7 días)**")
    st.caption("Si la barra de 7 días es muy distinta a la de 30, el rendimiento no es estable.")
    largo = df.dropna(subset=["TNA 30d"]).melt(id_vars=["Instrumento", "Estado"], value_vars=["TNA 30d", "TNA 7d"],
                                                var_name="Ventana", value_name="TNA")
    barras = alt.Chart(largo).mark_bar().encode(
        x=alt.X("Instrumento:N", sort="-y", title=None),
        xOffset="Ventana:N",
        y=alt.Y("TNA:Q", axis=alt.Axis(format="%"), title="TNA"),
        color=alt.Color("Ventana:N", scale=alt.Scale(range=[AZUL, "#93c5fd"]), legend=alt.Legend(orient="bottom")),
        tooltip=["Instrumento", "Ventana", alt.Tooltip("TNA:Q", format=".2%"), "Estado"],
    )
    linea = alt.Chart(pd.DataFrame({"y": [prop.elegida.tna]})).mark_rule(color=VERDE, strokeDash=[4, 4]).encode(y="y:Q")
    st.altair_chart(barras + linea, width="stretch")

with g2:
    st.markdown("**Evolución de la cuotaparte (base 100)**")
    st.caption("Todas las curvas arrancan en 100. Una curva que sube recta es estable; una que cae, pierde plata.")
    puntos = []
    for activo, serie in historias.items():
        if not serie:
            continue
        base = sorted(serie)[0][1]
        puntos += [{"Fecha": date.fromisoformat(fe), "Índice": v / base * 100, "Instrumento": activo} for fe, v in serie]
    if puntos:
        lineas = alt.Chart(pd.DataFrame(puntos)).mark_line(point=True).encode(
            x=alt.X("Fecha:T", title=None),
            y=alt.Y("Índice:Q", scale=alt.Scale(zero=False), title="Base 100"),
            color=alt.Color("Instrumento:N", legend=alt.Legend(orient="bottom")),
            tooltip=["Instrumento", "Fecha:T", alt.Tooltip("Índice:Q", format=".3f")],
        )
        st.altair_chart(lineas, width="stretch")

# ---------- Proyección ----------
st.subheader("¿Cuánto ganás si la dejás quieta vs. si la invertís?")
dias = st.slider("Días", 1, 90, 30)
opciones_aptas = [o for o in prop.alternativas]
proy = [{"Día": d, "Opción": "Sin invertir", "Ganancia": 0.0} for d in range(dias + 1)]
for o in opciones_aptas:
    proy += [{"Día": d, "Opción": o.instrumento, "Ganancia": ganancia(prop.monto, o.tna, d)} for d in range(dias + 1)]
chart = alt.Chart(pd.DataFrame(proy)).mark_line().encode(
    x="Día:Q", y=alt.Y("Ganancia:Q", title="Ganancia ($)"),
    color=alt.Color("Opción:N", legend=alt.Legend(orient="bottom")),
    tooltip=["Opción", "Día", alt.Tooltip("Ganancia:Q", format=",.0f")],
)
st.altair_chart(chart, width="stretch")
st.caption(f"Con la propuesta ganás {pesos(ganancia(prop.monto, prop.elegida.tna, dias))} en {dias} días "
           "(interés simple, sin reinvertir).")

with st.expander("📐 Fórmulas que usa el gestor"):
    st.markdown("Rendimiento de un FCI a partir del valor de cuotaparte (VCP) en $n$ días:")
    st.latex(r"TNA = \left(\frac{VCP_{final}}{VCP_{inicial}} - 1\right)\cdot\frac{365}{n}")
    st.markdown("Tasa efectiva anual de una caución a $d$ días renovada todo el año:")
    st.latex(r"TEA = \left(1 + TNA\cdot\frac{d}{365}\right)^{365/d} - 1")
    st.markdown("Ganancia de un monto $M$ en $d$ días:")
    st.latex(r"G = M \cdot TNA \cdot \frac{d}{365}")
