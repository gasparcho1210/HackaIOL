"""Página del gestor de liquidez (la abre app.py)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from cartera.real import real_activa
from liquidez.gestor import TIPOS_FCI_PERMITIDOS, Config, proponer
from liquidez.presentacion import agrupar_iguales, separar_etiquetas
from liquidez.rendimiento import diferencia_porcentual, ganancia, tna_de_serie

DATOS = Path(__file__).parent.parent / "datos"
AZUL, VERDE, GRIS, ROJO = "#2563eb", "#16a34a", "#9ca3af", "#dc2626"

def pesos(x: float) -> str:
    return f"${x:,.0f}".replace(",", ".")


def pct(x: float | None) -> str:
    return "-" if x is None else f"{x:.2%}".replace(".", ",")


def pct_signo(x: float) -> str:
    return f"{x:+.2%}".replace(".", ",").replace("-", "−")


def pesos_signo(x: float) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + pesos(abs(x))


# ---------- Datos ----------
st.sidebar.header("1. Datos de IOL")
snapshots = sorted(DATOS.glob("snapshot_*.json"), reverse=True)


def etiqueta_snapshot(p: Path) -> str:
    """snapshot_2026-12-12_12h23 -> '12/12/2026 12:23 hs'."""
    fecha, _, hora = p.stem.removeprefix("snapshot_").partition("_")
    try:
        fecha = date.fromisoformat(fecha).strftime("%d/%m/%Y")
    except ValueError:
        pass
    return f"{fecha} {hora.replace('h', ':')} hs" if hora else fecha

def leer_snapshot(texto: str) -> tuple[dict, dict, float]:
    """Valida el snapshot y devuelve (snapshot, historias, saldo T0). Lanza ValueError si está mal."""
    try:
        snap = json.loads(texto)
        faltan = [k for k in ("get_balance", "get_caucion_rates", "get_fci_funds", "historias_fci") if k not in snap]
        if faltan:
            raise ValueError(f"le faltan las claves {', '.join(faltan)}")
        historias = {k: [tuple(x) for x in v] for k, v in snap["historias_fci"].items()}
        saldo = float(snap["get_balance"]["arg_ars"]["available"]["t0"])
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"no tiene el formato esperado ({e!r})") from e
    return snap, historias, saldo


subido = st.sidebar.file_uploader("Subir snapshot JSON", type="json")
try:
    if subido:
        snap, historias, saldo_real = leer_snapshot(subido.getvalue().decode("utf-8"))
    elif snapshots:
        elegido = st.sidebar.selectbox("Snapshot guardado (fecha y hora)", snapshots, format_func=etiqueta_snapshot)
        snap, historias, saldo_real = leer_snapshot(elegido.read_text(encoding="utf-8"))
    else:
        st.error("No hay snapshots en datos/. Generá uno con el prompt de prompts/gestor_liquidez.md.")
        st.stop()
except (ValueError, UnicodeDecodeError) as e:  # json.JSONDecodeError es un ValueError
    st.error(f"No pude leer el snapshot: {e}")
    st.stop()

# Con la cartera real activa, el saldo sale de get_portfolio (más nuevo que el del snapshot del gestor).
real = real_activa(st.session_state)
saldo_de_real = real is not None and bool(real.balances) and real.saldo_ars is not None
if saldo_de_real:
    snap = {**snap, "get_balance": real.balances}
    saldo_real = real.saldo_ars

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


def minimo_caucion(dias: int) -> float:
    return next((t.get("min_amount", 0) for t in tasas if t["days"] == dias), 0)


def alcanzable(o) -> bool:
    """Una caución solo es opción real si el monto llega a su mínimo (mismo criterio que el gestor)."""
    return o.tipo != "caucion" or prop.monto >= minimo_caucion(o.dias)

# ---------- Encabezado ----------
st.title("💸 Gestor de liquidez")
momento = " ".join(x for x in (snap.get("fecha"), f"{snap['hora']} hs" if snap.get("hora") else None) if x) or "?"
st.caption(f"Datos del MCP de IOL del {momento} (hora de Buenos Aires). "
           "Este gestor **solo propone**: para ejecutar, usá *Operar con el agente*.")
if saldo_de_real:
    # El saldo sale de la cartera real; la nota del snapshot habla del saldo viejo, así que va aparte.
    st.info(f"**Saldo de tu cartera real** (get_portfolio, {real.cuando}): **{pesos(saldo_real)}**. Las tasas de "
            "caución y los FCI son del snapshot del gestor.", icon="💼")
    if snap.get("nota"):
        with st.expander("Nota del snapshot del gestor (su saldo ya no se usa)"):
            st.caption(snap["nota"])
elif snap.get("nota"):
    st.info(snap["nota"])

if prop.elegida is None:
    st.warning(prop.motivo)
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Monto a invertir", pesos(prop.monto))
# Los deltas son texto explicativo, no variaciones: sin flecha ni color.
c2.metric("Propuesta", prop.elegida.instrumento, "caución" if prop.elegida.tipo == "caucion" else "FCI money market",
          delta_color="off", delta_arrow="off")
c3.metric("TNA / TEA", pct(prop.elegida.tna), f"TEA {pct(prop.elegida.tea)}", delta_color="off", delta_arrow="off")
c4.metric("Ganancia por día", pesos(prop.ganancia_diaria), f"{pesos(ganancia(prop.monto, prop.elegida.tna, 30))} en 30 días",
          delta_color="off", delta_arrow="off")
st.success(f"**Por qué:** {prop.motivo}  \n**Siguiente paso:** validar con `{prop.herramienta_validacion}` "
           "y ejecutar. Lo podés hacer con el agente (la propuesta aparece en *Recomendaciones*) o a mano en IOL.")
st.page_link("paginas/operaciones.py", label="Hacerlo con el agente: Operar con el agente", icon="🤖")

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
    elif not f.get("operable", False):
        estado = "⛔ No operable en IOL"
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
                      "Tipo": "caucion", "TNA 30d": o.tna, "TNA 7d": o.tna,
                      "Estado": "✅ Apto" if alcanzable(o)
                      else f"⚠️ El monto no llega al mínimo ({pesos(minimo_caucion(o.dias))})"})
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
            x=alt.X("Fecha:T", title=None, axis=alt.Axis(format="%d/%m")),
            y=alt.Y("Índice:Q", scale=alt.Scale(zero=False), title="Base 100"),
            color=alt.Color("Instrumento:N", legend=alt.Legend(orient="bottom")),
            tooltip=["Instrumento", "Fecha:T", alt.Tooltip("Índice:Q", format=".3f")],
        )
        st.altair_chart(lineas, width="stretch")

# ---------- Proyección ----------
st.subheader("¿Cuánto ganás si la dejás quieta vs. si la invertís?")
MAX_DIAS = 90
dias = st.slider("Días", 1, MAX_DIAS, 30)
opciones_aptas = [o for o in prop.alternativas if alcanzable(o)]
# Las rectas se dibujan siempre hasta MAX_DIAS con ejes fijos: así, al mover el slider,
# se mueve la marca de "día N" sobre las rectas en lugar de reescalar el gráfico entero
# (con interés simple la ganancia es lineal y un eje que se ajusta a N la hace ver idéntica).
proy = [{"Día": d, "Opción": "Sin invertir", "Ganancia": 0.0} for d in range(MAX_DIAS + 1)]
for o in opciones_aptas:
    proy += [{"Día": d, "Opción": o.instrumento, "Ganancia": ganancia(prop.monto, o.tna, d)}
             for d in range(MAX_DIAS + 1)]
df_proy = pd.DataFrame(proy)
df_proy["Ganancia ($)"] = df_proy["Ganancia"].map(pesos)
y_max = max(df_proy["Ganancia"].max(), 1.0)
# La propuesta en verde, "Sin invertir" en gris y el resto en tonos de azul.
otros = [o.instrumento for o in opciones_aptas if o.instrumento != prop.elegida.instrumento]
nombres_proy = [prop.elegida.instrumento, *otros, "Sin invertir"]
colores_proy = [VERDE, *["#60a5fa", AZUL, "#93c5fd", "#1e40af"][:len(otros)], GRIS]
eje_pesos = alt.Axis(labelExpr="replace(format(datum.value, ',.0f'), /,/g, '.')")
base = alt.Chart(df_proy).encode(
    x=alt.X("Día:Q", scale=alt.Scale(domain=[0, MAX_DIAS]), title="Días"),
    y=alt.Y("Ganancia:Q", scale=alt.Scale(domain=[0, y_max * 1.1]), title="Ganancia ($)", axis=eje_pesos),
    color=alt.Color("Opción:N", legend=alt.Legend(orient="bottom"),
                    scale=alt.Scale(domain=nombres_proy, range=colores_proy)),
    tooltip=["Opción", "Día", "Ganancia ($)"],
)
marca_dia = alt.Chart(pd.DataFrame({"Día": [dias]})).mark_rule(color=GRIS, strokeDash=[4, 4]).encode(x="Día:Q")
puntos_n = base.transform_filter(alt.datum["Día"] == dias).mark_point(filled=True, size=80)

# Etiquetas de TODAS las opciones en el día elegido. Las opciones con la misma ganancia (ej. cauciones
# a 1, 2 y 3 días con la misma tasa) van en una sola etiqueta, y las etiquetas se separan en vertical
# para que no se encimen. Cada etiqueta tiene el color de su línea.
g_prop = ganancia(prop.monto, prop.elegida.tna, dias)
valores_n = [(o.instrumento, ganancia(prop.monto, o.tna, dias)) for o in opciones_aptas] + [("Sin invertir", 0.0)]
grupos = agrupar_iguales(valores_n, tolerancia=0.5)
y_tope = y_max * 1.1
# El mínimo deja la etiqueta de "Sin invertir" apenas arriba de su línea (que está en 0).
pos_y = separar_etiquetas([g for _, g in grupos], separacion=y_tope * 0.075, minimo=y_tope * 0.04,
                          maximo=y_tope * 0.97)


def nombre_grupo(nombres: list[str]) -> str:
    """['CAUCION_1D', 'CAUCION_2D'] -> 'CAUCION 1D/2D' (más corto que repetir el prefijo)."""
    if len(nombres) > 1 and all(n.startswith("CAUCION_") for n in nombres):
        return "CAUCION " + "/".join(n.removeprefix("CAUCION_") for n in nombres)
    return " / ".join(nombres)


def texto_etiqueta(nombres: list[str], g: float) -> str:
    nombre = nombre_grupo(nombres)
    if prop.elegida.instrumento in nombres:
        return f"{nombre}: {pesos(g)} (propuesta)"
    dif = diferencia_porcentual(g, g_prop)
    return f"{nombre}: {pesos(g)}" + (f" ({pct_signo(dif)})" if dif is not None else "")


# Las rectas suben hacia la derecha, así que a la izquierda del día elegido el espacio de arriba
# está libre: ahí van las etiquetas. Con pocos días no entran y van a la derecha.
a_la_izquierda = dias >= 35
df_etq = pd.DataFrame([{"Día": dias, "y": y, "Opción": nombres[0], "texto": texto_etiqueta(nombres, g)}
                       for (nombres, g), y in zip(grupos, pos_y)])
estilo = dict(align="right" if a_la_izquierda else "left", dx=-10 if a_la_izquierda else 10, dy=-6, fontSize=12,
              fontWeight="bold")
etq_base = alt.Chart(df_etq).encode(x="Día:Q", y="y:Q", text="texto:N")
# Primero un borde blanco grueso (halo) y arriba el texto de color: se lee aunque pase sobre una línea.
halo = etq_base.mark_text(**estilo, stroke="white", strokeWidth=5, strokeJoin="round")
etiquetas_n = halo + etq_base.mark_text(**estilo).encode(
    color=alt.Color("Opción:N", scale=alt.Scale(domain=nombres_proy, range=colores_proy), legend=None))
st.altair_chart((base.mark_line() + marca_dia + puntos_n + etiquetas_n).properties(height=420), width="stretch")
st.caption(f"Con la propuesta ganás {pesos(g_prop)} en {dias} días (interés simple, sin reinvertir). "
           "Entre paréntesis, cuánto más (+) o menos (−) gana cada opción comparada con la propuesta.")

# Tabla con todas las opciones en el día elegido.
def dif_texto(g: float) -> str:
    d = diferencia_porcentual(g, g_prop)
    return "-" if d is None else pct_signo(d)


filas_dif = []
for o in sorted(opciones_aptas, key=lambda o: o.tna, reverse=True):
    g = ganancia(prop.monto, o.tna, dias)
    es_prop = o.instrumento == prop.elegida.instrumento
    filas_dif.append({"Opción": ("⭐ " if es_prop else "") + o.instrumento,
                      "TNA": o.tna, f"Ganancia en {dias} días": pesos(g),
                      "Diferencia vs. propuesta ($)": "propuesta" if es_prop else pesos_signo(g - g_prop),
                      "Diferencia vs. propuesta (%)": "propuesta" if es_prop else dif_texto(g)})
filas_dif.append({"Opción": "Sin invertir", "TNA": 0.0, f"Ganancia en {dias} días": pesos(0),
                  "Diferencia vs. propuesta ($)": pesos_signo(-g_prop),
                  "Diferencia vs. propuesta (%)": dif_texto(0.0)})
st.dataframe(pd.DataFrame(filas_dif), hide_index=True, width="stretch", column_config={
    "TNA": st.column_config.NumberColumn(format="percent"),
})
st.markdown(
    "La **diferencia porcentual** compara la ganancia de cada opción con la de la propuesta en el mismo plazo. "
    "Por ejemplo, +2% quiere decir que esa opción gana 2% **más** que la propuesta (no 2 puntos de tasa). "
    "Como el interés es simple, el porcentaje es el mismo para cualquier cantidad de días: solo depende de las TNA."
)
st.latex(r"\Delta\% = \frac{G_{opción} - G_{propuesta}}{G_{propuesta}} = \frac{TNA_{opción} - TNA_{propuesta}}{TNA_{propuesta}}")
st.caption("Una opción puede ganar un poco más que la propuesta y no ser elegida: la caución tiene que superar "
           "al money market por el umbral, porque inmoviliza la plata durante el plazo.")

with st.expander("📐 Fórmulas que usa el gestor"):
    st.markdown("Rendimiento de un FCI a partir del valor de cuotaparte (VCP) en $n$ días:")
    st.latex(r"TNA = \left(\frac{VCP_{final}}{VCP_{inicial}} - 1\right)\cdot\frac{365}{n}")
    st.markdown("Tasa efectiva anual de una caución a $d$ días renovada todo el año:")
    st.latex(r"TEA = \left(1 + TNA\cdot\frac{d}{365}\right)^{365/d} - 1")
    st.markdown("Ganancia de un monto $M$ en $d$ días:")
    st.latex(r"G = M \cdot TNA \cdot \frac{d}{365}")
