"""Página de inicio: resumen de la cartera con un puntaje por tenencia (noticias + balance + precio).

Lee los snapshots de los otros módulos y del módulo de precios. No llama al MCP ni a la web.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from cartera.diversificacion import ConfigDiversificacion
from cartera.graficos import mostrar_diversificacion, mostrar_tenencias
from cartera.pagina import avisar_sin_datos
from cartera.real import aplicar_balances, aplicar_radar, real_activa
from balances.analisis import analizar, leer_snapshot as leer_balances
from noticias.radar import armar_radar, leer_snapshot as leer_radar, texto_seguro
from resumen.puntaje import COMPONENTES, ConfigResumen, armar_resumen, leer_snapshot_precios, series

DATOS = Path(__file__).parent.parent / "datos"
VERDE, ROJO, GRIS = "#16a34a", "#dc2626", "#9ca3af"
NOMBRES = {"noticias": "Noticias", "balance": "Balance", "precio": "Precio", "total": "Total"}


def num(x: float | None, dec: int = 2) -> str:
    return "—" if x is None else f"{x:+.{dec}f}".replace(".", ",")


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x:+.1%}".replace(".", ",")


def etiqueta_snapshot(p: Path) -> str:
    fecha, _, hora = p.stem.removeprefix("snapshot_").partition("_")
    try:
        fecha = date.fromisoformat(fecha).strftime("%d/%m/%Y")
    except ValueError:
        pass
    return f"{fecha} {hora.replace('h', ':')} hs" if hora else fecha


def elegir(titulo: str, carpeta: Path, clave: str) -> Path | None:
    opciones = sorted(carpeta.glob("snapshot_*.json"), reverse=True)
    if not opciones:
        return None
    return st.sidebar.selectbox(titulo, opciones, format_func=etiqueta_snapshot, key=clave)


# ---------- Datos ----------
st.sidebar.header("1. Snapshots")
p_radar = elegir("Radar de noticias", DATOS / "noticias", "res_radar")
p_bal = elegir("Análisis de balances", DATOS / "balances", "res_bal")
p_pre = elegir("Precios (get_price_history)", DATOS / "precios", "res_pre")
if p_radar is None:
    st.error("No hay snapshots del radar en datos/noticias/: la cartera y sus pesos salen de ahí.")
    st.stop()
try:
    real = real_activa(st.session_state)
    snap_radar_orig = leer_radar(p_radar.read_text(encoding="utf-8"))
    snap_bal_orig = leer_balances(p_bal.read_text(encoding="utf-8")) if p_bal else None
    snap_radar = aplicar_radar(snap_radar_orig, real)
    analisis = analizar(aplicar_balances(snap_bal_orig, real)) if snap_bal_orig else None
    snap_pre = leer_snapshot_precios(p_pre.read_text(encoding="utf-8")) if p_pre else None
except (ValueError, UnicodeDecodeError) as e:
    st.error(f"No pude leer un snapshot: {e}")
    st.stop()

avisar_sin_datos(real, snap_radar_orig, snap_bal_orig)
if real is not None and not snap_radar["cartera"]:
    st.title("🧭 Resumen de la cartera")
    mostrar_tenencias(real, [])
    st.info("Tu cartera real no tiene acciones, CEDEARs ni bonos para puntuar.")
    st.stop()

st.sidebar.header("2. Cuánto pesa cada fuente")
w_n = st.sidebar.slider("Noticias", 0.0, 1.0, 0.4, 0.05)
w_b = st.sidebar.slider("Balance", 0.0, 1.0, 0.3, 0.05)
w_p = st.sidebar.slider("Precio", 0.0, 1.0, 0.3, 0.05)
if w_n + w_b + w_p == 0:
    st.sidebar.error("Poné al menos una fuente con peso mayor a 0.")
    st.stop()

st.sidebar.header("3. Reglas")
ventana = st.sidebar.slider("Ventana de precio (días)", 7, 30, 30)
escala = st.sidebar.slider("Variación de precio que da ±1 (%)", 2, 30, 10) / 100
umbral = st.sidebar.slider("Alerta si el puntaje total es menor o igual a", -1.0, 0.0, -0.25, 0.05)
peso_min = st.sidebar.slider("…y la tenencia pesa al menos (%)", 0, 30, 5) / 100
caida = st.sidebar.slider("Alerta si el precio cae más de (%)", 1, 30, 10) / 100

st.sidebar.header("4. Diversificación")
cfg_div = ConfigDiversificacion(
    peso_max=st.sidebar.slider("Alerta si un activo pesa más de (%)", 10, 90, 40, 5) / 100,
    corr_alta=st.sidebar.slider("Alerta si dos activos tienen una correlación de al menos", 0.5, 1.0, 0.8, 0.05))

cfg = ConfigResumen(w_n, w_b, w_p, escala, ventana, umbral, peso_min, -caida)
radar = armar_radar(snap_radar)
res = armar_resumen(radar, analisis, snap_pre, cfg)

# ---------- Encabezado ----------
st.title("🧭 Resumen de la cartera")
st.caption(f"Datos del {res.fecha:%d/%m/%Y} (hora de Buenos Aires). Esta página **solo lee**: une los otros "
           "módulos y no opera ni recomienda comprar o vender.")
st.markdown(
    "Cada tenencia recibe tres puntajes de **−1 a +1**: **noticias** (del radar), **balance** (del semáforo de "
    "ratios) y **precio** (cuánto subió o bajó en la ventana). El **puntaje total** es el promedio ponderado de "
    "los que tienen dato. Sirve para saber **qué tenencia mirar primero** y en qué página seguir."
)
if snap_radar.get("nota"):
    st.info(texto_seguro(snap_radar["nota"]))
for aviso in res.avisos:
    st.warning(aviso)

peor = next((t for t in res.tenencias if t.total is not None), None)
mejor = next((t for t in reversed(res.tenencias) if t.total is not None), None)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Puntaje de la cartera", num(res.puntaje_cartera, 3), "Σ peso × total", delta_color="off",
          delta_arrow="off")
c2.metric("Tenencias en alerta", len(res.alertas), ", ".join(t.ticker for t in res.alertas) or "ninguna",
          delta_color="off", delta_arrow="off")
c3.metric("Peor puntaje", peor.ticker if peor else "—", num(peor.total) if peor else "", delta_color="off",
          delta_arrow="off")
c4.metric("Mejor puntaje", mejor.ticker if mejor else "—", num(mejor.total) if mejor else "", delta_color="off",
          delta_arrow="off")

if res.alertas:
    st.error("**Para mirar primero:**\n" + "\n".join(
        f"- **{t.ticker}** ({t.peso:.0%} de la cartera): {'; '.join(t.motivos)}." for t in res.alertas))

# ---------- Tenencias ----------
tenencias = mostrar_tenencias(real, snap_radar_orig.get("cartera") or [])
mostrar_diversificacion(tenencias, series(snap_pre), cfg_div)

# ---------- Mapa de calor ----------
st.subheader("Puntaje por tenencia y por fuente")
st.caption("Rojo = negativo, verde = positivo, gris = sin dato (por ejemplo, un bono no tiene balance). "
           "Las tenencias van de peor a mejor puntaje total.")
orden = [t.ticker for t in res.tenencias]
filas = []
for t in res.tenencias:
    for k in (*COMPONENTES, "total"):
        v = t.total if k == "total" else t.componentes[k]
        filas.append({"Ticker": t.ticker, "Fuente": NOMBRES[k], "Puntaje": v, "Texto": num(v)})
calor = pd.DataFrame(filas)
base = alt.Chart(calor).encode(
    x=alt.X("Fuente:N", sort=list(NOMBRES.values()), title=None, axis=alt.Axis(orient="top", labelAngle=0)),
    y=alt.Y("Ticker:N", sort=orden, title=None))
con_dato = base.transform_filter("isValid(datum.Puntaje)").mark_rect(stroke="white", strokeWidth=2).encode(
    color=alt.Color("Puntaje:Q", legend=None,
                    scale=alt.Scale(domain=[-1, 0, 1], range=[ROJO, "#f9fafb", VERDE], interpolate="rgb")),
    tooltip=["Ticker", "Fuente", alt.Tooltip("Puntaje:Q", format="+.2f")])
sin_dato = base.transform_filter("!isValid(datum.Puntaje)").mark_rect(
    stroke="white", strokeWidth=2, color="#e5e7eb").encode(tooltip=["Ticker", "Fuente"])
celdas = sin_dato + con_dato
textos = base.mark_text(fontWeight="bold").encode(text="Texto:N")
st.altair_chart((celdas + textos).properties(height=38 * len(orden) + 40), width="stretch")

# ---------- Aporte y precios ----------
df = pd.DataFrame([{
    "Alerta": "⚠️" if t.alerta else "", "Ticker": t.ticker, "Activo": t.descripcion, "Peso": t.peso,
    **{NOMBRES[k]: t.componentes[k] for k in COMPONENTES}, "Total": t.total, "Aporte": t.aporte,
    "Variación precio": t.variacion, "Volatilidad anual": t.volatilidad, "Motivos": "; ".join(t.motivos),
    "Signo": "positivo" if t.aporte > 0 else "negativo" if t.aporte < 0 else "neutro",
} for t in res.tenencias])

g1, g2 = st.columns(2)
with g1:
    st.markdown("**Aporte al puntaje de la cartera**")
    st.caption("Barra = peso × puntaje total. Una barra roja larga es una tenencia floja que pesa mucho.")
    barras = alt.Chart(df).mark_bar().encode(
        y=alt.Y("Ticker:N", sort=orden, title=None), x=alt.X("Aporte:Q", title="Peso × puntaje total"),
        color=alt.Color("Signo:N", scale=alt.Scale(domain=["positivo", "neutro", "negativo"],
                                                   range=[VERDE, GRIS, ROJO]), legend=None),
        tooltip=["Ticker", alt.Tooltip("Peso:Q", format=".1%"), alt.Tooltip("Total:Q", format="+.2f"),
                 alt.Tooltip("Aporte:Q", format="+.3f")])
    cero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="black").encode(x="x:Q")
    st.altair_chart(barras + cero, width="stretch")

with g2:
    st.markdown("**Precio en base 100**")
    st.caption("Todas las tenencias arrancan en 100 el primer día de la serie. Así se comparan aunque coticen "
               "en escalas distintas. Fuente: `get_price_history` del MCP de IOL.")
    pre = series(snap_pre)
    if pre:
        lineas = pd.DataFrame([{"Ticker": t, "Fecha": f, "Base 100": p / s[0][1] * 100}
                               for t, s in pre.items() for f, p in sorted(s)])
        lineas["Fecha"] = pd.to_datetime(lineas["Fecha"])
        resaltar = alt.selection_point(fields=["Ticker"], bind="legend")
        st.altair_chart(alt.Chart(lineas).mark_line().encode(
            x=alt.X("Fecha:T", title=None), y=alt.Y("Base 100:Q", scale=alt.Scale(zero=False)),
            color=alt.Color("Ticker:N", legend=alt.Legend(title="Clic para resaltar")),
            opacity=alt.condition(resaltar, alt.value(1), alt.value(0.15)),
            tooltip=["Ticker", alt.Tooltip("Fecha:T", format="%d/%m"), alt.Tooltip("Base 100:Q", format=".1f")],
        ).add_params(resaltar), width="stretch")
    else:
        st.info("No hay snapshot de precios en datos/precios/.")

st.dataframe(
    df[["Alerta", "Ticker", "Activo", "Peso", "Noticias", "Balance", "Precio", "Total", "Variación precio",
        "Volatilidad anual", "Motivos"]],
    hide_index=True, width="stretch",
    column_config={"Peso": st.column_config.NumberColumn(format="percent"),
                   **{c: st.column_config.NumberColumn(format="%+.2f") for c in ("Noticias", "Balance", "Precio",
                                                                                 "Total")},
                   "Variación precio": st.column_config.NumberColumn(format="percent"),
                   "Volatilidad anual": st.column_config.NumberColumn(format="percent")},
)

st.markdown("**Seguir en:**")
l1, l2, l3 = st.columns(3)
l1.page_link("paginas/radar.py", label="Radar de noticias: qué noticia leer", icon="📰")
l2.page_link("paginas/balances.py", label="Análisis de balances: ratios y avisos", icon="📊")
l3.page_link("paginas/liquidez.py", label="Gestor de liquidez: dónde poner la plata quieta", icon="💸")

# ---------- Fórmulas ----------
with st.expander("Cómo se calcula"):
    st.markdown("**Noticias:** el puntaje $S_t$ del radar, de −1 a +1 (ver la página del radar).")
    st.markdown("**Balance:** cada ratio del semáforo vale bueno = +1, medio = 0, flojo = −1, y se promedia:")
    st.latex(r"s_{balance} = \frac{1}{n}\sum_{j=1}^{n} v_j \qquad v_j \in \{-1, 0, +1\}")
    st.markdown("**Precio:** la variación en la ventana, dividida por la escala y recortada a ±1:")
    st.latex(r"s_{precio} = \operatorname{recortar}\left(\frac{P_{hoy}/P_{hoy-ventana} - 1}{escala},\ -1,\ 1\right)")
    st.markdown("**Total:** promedio ponderado, solo con las fuentes que tienen dato $D$:")
    st.latex(r"S = \frac{\sum_{k \in D} w_k\, s_k}{\sum_{k \in D} w_k} \qquad "
             r"S_{cartera} = \sum_t peso_t \cdot S_t")
    st.markdown("**Volatilidad anual** (solo informativa):")
    st.latex(r"\sigma = \operatorname{desvío}\left(\ln\frac{P_t}{P_{t-1}}\right)\cdot\sqrt{252}")
    st.caption("Es una guía para ordenar qué revisar. No es una recomendación de inversión.")
