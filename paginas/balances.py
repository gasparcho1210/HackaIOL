"""Página del análisis de balances de las tenencias (la abre app.py)."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from cartera.pagina import avisar_sin_datos
from cartera.real import aplicar_balances, real_activa
from balances.analisis import REFERENCIAS, ConfigBalances, analizar, leer_snapshot

DATOS = Path(__file__).parent.parent / "datos" / "balances"
VERDE, AMARILLO, ROJO, GRIS, AZUL = "#16a34a", "#f59e0b", "#dc2626", "#9ca3af", "#2563eb"
COLOR_SEMAFORO = alt.Scale(domain=["bueno", "medio", "flojo", "sin calificar"], range=[VERDE, AMARILLO, ROJO, GRIS])
NOMBRES = {"margen_bruto": "M. bruto", "margen_operativo": "M. operativo", "margen_neto": "M. neto",
           "roe": "ROE", "roa": "ROA", "deuda_patrimonio": "Pasivo / PN", "pe": "P/E", "pvl": "P/VL"}
PORCENTAJES = {"margen_bruto", "margen_operativo", "margen_neto", "roe", "roa"}


def pct(x: float | None, dec: int = 1) -> str:
    return "-" if x is None else f"{x:.{dec}%}".replace(".", ",")


def veces(x: float | None) -> str:
    return "-" if x is None else f"{x:,.1f}x".replace(",", "@").replace(".", ",").replace("@", ".")


def num(x: float, dec: int = 2) -> str:
    """Número con formato argentino: 1.234,56."""
    return f"{x:,.{dec}f}".replace(",", "@").replace(".", ",").replace("@", ".")


def pct_signo(x: float) -> str:
    return f"{x:+.1%}".replace(".", ",")


def formato(nombre: str, x: float | None) -> str:
    return pct(x) if nombre in PORCENTAJES else veces(x)


def millones(x: float | None, moneda: str) -> str:
    if x is None:
        return "-"
    return f"{moneda} {x / 1e6:,.0f} M".replace(",", ".")


def seguro(texto: str) -> str:
    """Escapa Markdown: el texto del snapshot (que puede subir cualquiera) se muestra tal cual."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$])", r"\\\1", " ".join(str(texto).split()))


def etiqueta_snapshot(p: Path) -> str:
    fecha, _, hora = p.stem.removeprefix("snapshot_").partition("_")
    try:
        fecha = date.fromisoformat(fecha).strftime("%d/%m/%Y")
    except ValueError:
        pass
    return f"{fecha} {hora.replace('h', ':')} hs" if hora else fecha


# ---------- Datos ----------
st.sidebar.header("1. Datos de balances")
snapshots = sorted(DATOS.glob("snapshot_*.json"), reverse=True)
subido = st.sidebar.file_uploader("Subir snapshot JSON de balances", type="json", key="balances_upload")
try:
    if subido:
        snap = leer_snapshot(subido.getvalue().decode("utf-8"))
    elif snapshots:
        elegido = st.sidebar.selectbox("Snapshot guardado (fecha y hora)", snapshots, format_func=etiqueta_snapshot,
                                       key="balances_snapshot")
        snap = leer_snapshot(elegido.read_text(encoding="utf-8"))
    else:
        st.error("No hay snapshots en datos/balances/. Generá uno con el prompt de prompts/analisis_balances.md.")
        st.stop()
except (ValueError, UnicodeDecodeError) as e:
    st.error(f"No pude leer el snapshot: {e}")
    st.stop()
# Cartera real (si está activa): solo las empresas que tenés, con tus cantidades.
real = real_activa(st.session_state)
avisar_sin_datos(real, None, snap, ("balances",))
snap = aplicar_balances(snap, real)
if real is not None and not snap["empresas"] and not snap.get("bonos"):
    st.info("Ninguna tenencia de tu cartera real tiene balance en el snapshot todavía.")
    st.stop()

st.sidebar.header("2. Controles")
umbral = st.sidebar.slider("Avisar si precio local y exterior difieren más de (%)", 5, 50, 15,
                           help="Control del ratio de conversión y del tipo de cambio.") / 100
meses_viejo = st.sidebar.slider("Balance viejo después de (meses)", 6, 24, 15)
r = analizar(snap, ConfigBalances(umbral_brecha=umbral, meses_balance_viejo=meses_viejo))

# ---------- Encabezado ----------
st.title("📊 Análisis de balances de la cartera")
momento = f"{r.fecha:%d/%m/%Y}" + (f" {snap['hora']} hs" if snap.get("hora") else "")
st.caption(f"Datos del {momento} (hora de Buenos Aires). Esta página **solo lee**: no opera ni sugiere órdenes. "
           "Los colores son referencias generales, no una recomendación.")
if snap.get("nota"):
    st.info(seguro(snap["nota"]))

st.markdown(
    "Para cada acción de la cartera se toma el **último balance anual** (estados contables) y se calculan "
    "ratios de **rentabilidad** (márgenes, ROE, ROA), de **endeudamiento** (pasivo / patrimonio) y de "
    "**precio** (P/E y P/VL). El precio sale de **IOL**. Como IOL da el precio en pesos y muchos balances están "
    "en dólares, el precio se pasa a la moneda del balance con el **dólar CCL**. En los CEDEARs también se usa el "
    "**ratio de conversión** (cuántos CEDEARs hacen una acción)."
)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Dólar CCL", f"$ {num(r.ccl)}" if r.ccl else "-", "implícito en IOL", delta_color="off", delta_arrow="off",
          help=(snap.get("tipo_cambio") or {}).get("fuente"))
c2.metric("P/E de la cartera", veces(r.pe_cartera), "acciones con balance", delta_color="off", delta_arrow="off")
c3.metric("Empresas analizadas", len(r.empresas), f"+ {len(r.bonos)} bono(s) aparte", delta_color="off",
          delta_arrow="off")
n_avisos = sum(len(e.avisos) for e in r.empresas) + len(r.avisos)
c4.metric("Avisos", n_avisos, "ver abajo de cada empresa", delta_color="off", delta_arrow="off")
for aviso in r.avisos:
    st.warning(seguro(aviso))

# ---------- Semáforo ----------
st.subheader("Semáforo de ratios")
st.caption("Cada celda es un ratio del último balance. Verde = bueno, amarillo = medio, rojo = flojo, gris = sin "
           "calificar (no aplica o no hay referencia). Pasá el mouse para ver la referencia usada.")
ref_txt = {k: (f"bueno ≥ {formato(k, b)}, flojo < {formato(k, f)}" if mas else
               f"bueno ≤ {formato(k, b)}, flojo > {formato(k, f)}") for k, (b, f, mas) in REFERENCIAS.items()}
filas = []
for e in r.empresas:
    for k, nombre in NOMBRES.items():
        v = getattr(e.ratios, k)
        filas.append({"Ticker": e.ticker, "Ratio": nombre, "Valor": formato(k, v),
                      "Calificación": e.semaforo.get(k, "sin calificar"),
                      "Referencia": ref_txt.get(k, "sin referencia") + (" (no se califica en bancos)"
                                                                         if e.es_banco and k == "deuda_patrimonio"
                                                                         else "")})
df_s = pd.DataFrame(filas)
orden_x, orden_y = list(NOMBRES.values()), [e.ticker for e in r.empresas]
base = alt.Chart(df_s).encode(x=alt.X("Ratio:N", sort=orden_x, title=None, axis=alt.Axis(orient="top", labelAngle=0, labelOverlap=False)),
                              y=alt.Y("Ticker:N", sort=orden_y, title=None))
celdas = base.mark_rect(stroke="white", strokeWidth=2, opacity=0.85).encode(
    color=alt.Color("Calificación:N", scale=COLOR_SEMAFORO, legend=alt.Legend(orient="bottom", title=None)),
    tooltip=["Ticker", "Ratio", "Valor", "Calificación", "Referencia"])
textos = base.mark_text(fontWeight="bold", color="black").encode(text="Valor:N")
st.altair_chart((celdas + textos).properties(height=40 * len(orden_y) + 60), width="stretch")

# ---------- Calidad vs. precio ----------
df = pd.DataFrame([{
    "Ticker": e.ticker, "Empresa": e.nombre, "Tipo": e.tipo, "Moneda": e.moneda, "Peso": e.peso,
    "ROE": e.ratios.roe, "P/E": e.ratios.pe, "P/VL": e.ratios.pvl, "Margen bruto": e.ratios.margen_bruto,
    "Margen operativo": e.ratios.margen_operativo, "Margen neto": e.ratios.margen_neto,
    "Pasivo / PN": e.ratios.deuda_patrimonio, "Brecha": e.precio.brecha, "Dudoso": e.precio_dudoso,
} for e in r.empresas])
for col in ["ROE", "P/E", "P/VL", "Margen bruto", "Margen operativo", "Margen neto", "Pasivo / PN", "Brecha"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")

g1, g2 = st.columns(2)
with g1:
    st.markdown("**Rentabilidad vs. precio: ROE contra P/E**")
    st.caption("Arriba a la izquierda: empresas que ganan mucho sobre su patrimonio y no cuestan caro. Las "
               "empresas con pérdidas (sin P/E) no aparecen. El tamaño es el peso en la cartera.")
    d = df.dropna(subset=["ROE", "P/E"])
    d = d[~d["Dudoso"]]
    if not d.empty:
        y_max = min(max(d["ROE"].max() * 1.1, 0.3), 1.6)
        x_max = max(d["P/E"].max() * 1.1, 30)
        zona = alt.Chart(pd.DataFrame({"x": [0], "x2": [15], "y": [0.15], "y2": [y_max]})).mark_rect(
            color=VERDE, opacity=0.08).encode(x="x:Q", x2="x2:Q", y="y:Q", y2="y2:Q")
        pts = alt.Chart(d).mark_circle(opacity=0.85, color=AZUL).encode(
            x=alt.X("P/E:Q", scale=alt.Scale(domain=[0, x_max]), title="P/E (veces la ganancia)"),
            y=alt.Y("ROE:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, y_max], clamp=True),
                    title="ROE"),
            size=alt.Size("Peso:Q", scale=alt.Scale(range=[80, 700]), legend=None),
            tooltip=["Ticker", "Empresa", alt.Tooltip("ROE:Q", format=".1%"), alt.Tooltip("P/E:Q", format=".1f"),
                     alt.Tooltip("Peso:Q", format=".1%")])
        nombres = pts.mark_text(dy=-14, fontWeight="bold", color="black").encode(text="Ticker:N", size=alt.value(12))
        st.altair_chart(zona + pts + nombres, width="stretch")
    if (y := df["ROE"].max()) and y > 1.6:
        st.caption("El eje del ROE se corta en 160%. Apple tiene un ROE muy alto porque recompra acciones y "
                   "tiene poco patrimonio.")

with g2:
    st.markdown("**Márgenes: de cada 100 que vende, cuánto le queda**")
    st.caption("Bruto: después del costo de lo vendido. Operativo: después de los gastos. Neto: después de todo "
               "(intereses e impuestos). Los bancos no tienen ventas y no aparecen.")
    orden_m = ["Margen bruto", "Margen operativo", "Margen neto"]
    m = df.melt(id_vars=["Ticker"], value_vars=["Margen bruto", "Margen operativo", "Margen neto"],
                var_name="Margen", value_name="Valor").dropna()
    if not m.empty:
        barras = alt.Chart(m).mark_bar().encode(
            y=alt.Y("Ticker:N", title=None, sort=orden_y), yOffset=alt.YOffset("Margen:N", sort=orden_m),
            x=alt.X("Valor:Q", axis=alt.Axis(format="%"), title=None),
            color=alt.Color("Margen:N", scale=alt.Scale(domain=orden_m, range=["#93c5fd", "#3b82f6", "#1e3a8a"]),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["Ticker", "Margen", alt.Tooltip("Valor:Q", format=".1%")])
        cero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="black").encode(x="x:Q")
        st.altair_chart(barras + cero, width="stretch")

# ---------- Control de conversión ----------
st.subheader("Control del precio: IOL en pesos vs. el exterior")
st.caption(f"Se compara el precio por acción que sale de IOL en pesos (pasado con el CCL y el ratio del CEDEAR) "
           f"con la cotización en NYSE/NASDAQ. Si difieren más de {umbral:.0%}, el ratio de conversión o el precio "
           "están mal y los ratios de precio (P/E, P/VL) no son confiables. Una brecha chica y pareja entre todos "
           "es normal: es la diferencia entre el CCL usado y el de cada papel.")
b = df.dropna(subset=["Brecha"]).copy()
b["Estado"] = b["Dudoso"].map({True: "revisar", False: "ok"})
if not b.empty:
    lim = max(0.3, b["Brecha"].abs().max() * 1.1)
    franja = alt.Chart(pd.DataFrame({"x": [-umbral], "x2": [umbral]})).mark_rect(color=VERDE, opacity=0.08).encode(
        x="x:Q", x2="x2:Q")
    bb = alt.Chart(b).mark_bar().encode(
        y=alt.Y("Ticker:N", sort=orden_y, title=None),
        x=alt.X("Brecha:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[-lim, lim]),
                title="Precio local / precio exterior − 1"),
        color=alt.Color("Estado:N", scale=alt.Scale(domain=["ok", "revisar"], range=[AZUL, ROJO]),
                        legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["Ticker", alt.Tooltip("Brecha:Q", format="+.1%"), "Estado"])
    st.altair_chart((franja + bb).properties(height=40 * len(b) + 40), width="stretch")

# ---------- Tabla y detalle ----------
st.subheader("Tabla de ratios")
tabla = df[["Ticker", "Empresa", "Tipo", "Moneda", "Peso", "ROE", "Margen neto", "Pasivo / PN", "P/E", "P/VL",
            "Brecha"]]
st.dataframe(tabla, hide_index=True, width="stretch", column_config={
    "Peso": st.column_config.NumberColumn(format="percent"),
    "ROE": st.column_config.NumberColumn(format="percent"),
    "Margen neto": st.column_config.NumberColumn(format="percent"),
    "Pasivo / PN": st.column_config.NumberColumn(format="%.2f"),
    "P/E": st.column_config.NumberColumn(format="%.1f"),
    "P/VL": st.column_config.NumberColumn(format="%.2f"),
    "Brecha": st.column_config.NumberColumn(format="percent"),
})

st.subheader("Detalle por empresa")
snap_por_ticker = {s["ticker"].upper(): s for s in snap["empresas"]}
for e in r.empresas:
    icono = "⚠️ " if e.avisos else ""
    with st.expander(f"{icono}{e.ticker} · {e.nombre} · balance al {e.cierre:%d/%m/%Y} ({e.moneda})"):
        a = e.datos["actual"]
        x = e.ratios
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Ingresos", millones(a.get("ingresos"), e.moneda), pct(x.crecimiento_ingresos) + " vs. año anterior"
                  if x.crecimiento_ingresos is not None else None, delta_arrow="off")
        k2.metric("Resultado neto", millones(a["resultado_neto"], e.moneda),
                  pct(x.crecimiento_resultado) + " vs. año anterior" if x.crecimiento_resultado is not None else None,
                  delta_arrow="off")
        k3.metric("Patrimonio neto", millones(a["patrimonio_neto"], e.moneda))
        k4.metric("Capitalización", millones(x.capitalizacion, e.moneda), "con el precio de IOL", delta_color="off",
                  delta_arrow="off")
        ratio = snap_por_ticker[e.ticker].get("cedears_por_accion")
        precio_txt = (f"Precio por acción con IOL: **{e.moneda} {num(e.precio.local)}**"
                      + (f" (precio del CEDEAR × {ratio})" if ratio else "")
                      + (f" · en el exterior: **{e.moneda} {num(e.precio.exterior)}**" if e.precio.exterior else "")
                      + (f" · brecha {pct_signo(e.precio.brecha)}" if e.precio.brecha is not None else ""))
        st.markdown(precio_txt)
        st.markdown(f"P/E con precio del exterior: **{veces(x.pe_exterior)}** · P/VL con precio del exterior: "
                    f"**{veces(x.pvl_exterior)}** · ROA: **{pct(x.roa)}**")
        st.caption(f"Fuente: {seguro(e.fuente)} · acciones: {e.datos['acciones']:,.0f}".replace(",", ".")
                   + (f" · {seguro(e.datos['acciones_nota'])}" if e.datos.get("acciones_nota") else ""))
        if e.datos.get("nota"):
            st.caption(seguro(e.datos["nota"]))
        for aviso in e.avisos:
            st.warning(seguro(aviso))
        if str(e.url).startswith("https://"):
            st.link_button("Ver presentaciones en SEC EDGAR", e.url)

# ---------- Bonos ----------
if r.bonos:
    st.subheader("Bonos: no tienen balance")
    st.markdown("Un bono soberano no es una empresa: no tiene ventas ni patrimonio. Lo que importa es **cuánto "
                "rinde** si lo tenés hasta el final (TIR), **cuánto se mueve el precio** si cambian las tasas "
                "(duration) y **cuánto paga** y cuándo. Los datos salen de `get_fixed_income_analytics` del MCP de IOL.")
    for bono in r.bonos:
        d = bono.datos
        st.markdown(f"**{bono.ticker} · {seguro(bono.nombre)}** · pesa {pct(bono.peso)} de la cartera")
        dm = d.get("duration_modificada")
        try:
            prox = date.fromisoformat(d.get("proximo_pago", "")).strftime("%d/%m/%Y")
        except ValueError:
            prox = "-"
        b1, b2, b3, b4 = st.columns(4)
        b1.metric("TIR", pct(d.get("tir")))
        b2.metric("Duration modificada", num(dm) if dm is not None else "-")
        b3.metric("Paridad", pct(d.get("paridad")))
        b4.metric("Próximo pago", prox)
        st.markdown(
            f"- **TIR {pct(d.get('tir'))}:** es lo que rinde por año si lo comprás hoy y lo tenés hasta el final "
            "(y el país paga).\n"
            + (f"- **Duration {num(dm)}:** si la TIR sube 1 punto, el precio baja cerca de {num(dm, 1)}%.\n" if dm else "")
            + f"- **Paridad {pct(d.get('paridad'))}:** precio / valor técnico. Menos de 100% = cotiza con descuento.\n"
            + (f"- **Próximo pago {prox}:** USD {num(d['proximo_flujo'])} cada 100 de valor nominal original "
               "(interés + amortización)." if d.get("proximo_flujo") else ""))

# ---------- Fórmulas ----------
with st.expander("📐 Fórmulas que usa esta página"):
    st.markdown("**Rentabilidad.** El ROE usa el patrimonio promedio entre el cierre y el cierre anterior:")
    st.latex(r"\text{Margen} = \frac{\text{Resultado (bruto, operativo o neto)}}{\text{Ingresos}}, \qquad "
             r"ROE = \frac{\text{Resultado neto}}{\tfrac{1}{2}\,(PN_t + PN_{t-1})}, \qquad "
             r"ROA = \frac{\text{Resultado neto}}{\text{Activo}}")
    st.markdown("**Endeudamiento.** Si la empresa no informa el pasivo, se calcula como activo − patrimonio neto:")
    st.latex(r"\frac{\text{Pasivo}}{PN}")
    st.markdown("**Precio por acción en la moneda del balance.** $P_{IOL}$ es el precio en pesos, $r$ los CEDEARs "
                "por acción ($r = 1$ en una acción local) y $CCL$ el dólar cable:")
    st.latex(r"P_{acción} = \begin{cases} \dfrac{P_{IOL}\cdot r}{CCL} & \text{balance en USD} \\[2mm] "
             r"P_{IOL}\cdot r & \text{balance en ARS} \end{cases}, \qquad "
             r"CCL = \frac{P_{AAPL}\ (\$)}{P_{AAPLC}\ (USD)}")
    st.markdown("**Valuación.** $N$ es la cantidad de acciones:")
    st.latex(r"\text{Cap} = P_{acción}\cdot N, \qquad P/E = \frac{\text{Cap}}{\text{Resultado neto}}, \qquad "
             r"P/VL = \frac{\text{Cap}}{PN}")
    st.markdown("**Control de conversión.** Con el precio en el exterior por acción ($P_{ext}$ = precio del ADR / "
                "acciones por ADR):")
    st.latex(r"\text{Brecha} = \frac{P_{acción}}{P_{ext}} - 1")
    st.markdown("**P/E de la cartera.** Se promedia el rendimiento de las ganancias $E/P$ con el peso $w_i$ de cada "
                "acción (sin las de precio dudoso). Así una empresa con pérdidas resta en vez de romper la cuenta:")
    st.latex(r"P/E_{cartera} = \frac{1}{\sum_i \tilde w_i \cdot \dfrac{E_i}{\text{Cap}_i}}, \qquad "
             r"\tilde w_i = \frac{w_i}{\sum_j w_j}")
