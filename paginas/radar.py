"""Página del radar de noticias de la cartera (la abre app.py).

Todo el texto que viene de la web pasa por `texto_seguro` y `url_segura` antes de mostrarse.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from noticias.fuentes import cargar_lista_blanca, factor_paywall, pesos_por_nivel
from cartera.pagina import avisar_sin_datos
from cartera.real import aplicar_radar, real_activa
from noticias.radar import ConfigRadar, armar_radar, leer_snapshot, texto_seguro, url_segura

DATOS = Path(__file__).parent.parent / "datos" / "noticias"
VERDE, ROJO, GRIS, AZUL = "#16a34a", "#dc2626", "#9ca3af", "#2563eb"
COLOR_IMPACTO = alt.Scale(domain=["positivo", "neutro", "negativo"], range=[VERDE, GRIS, ROJO])
LISTA = cargar_lista_blanca()
PESOS = pesos_por_nivel(LISTA)
FACTOR_PAYWALL = factor_paywall(LISTA)
CON_PAYWALL = sorted(f.nombre for f in LISTA.values() if f.paywall)
NOMBRE_NIVEL = {1: "Fuentes primarias y cables", 2: "Agencias y prensa financiera", 3: "Plataformas y brókers"}
EJEMPLOS_NIVEL = {1: "SEC EDGAR, CNV, BYMA, BCRA, Fed, PR Newswire, Business Wire, GlobeNewswire, prensa de cada empresa",
                  2: "Reuters, Bloomberg, Bloomberg Línea, Dow Jones, AP, FT, WSJ, Nikkei Asia, Barron's",
                  3: "Yahoo Finance, Nasdaq, Investing.com, TradingView, Seeking Alpha (solo noticias), IOL, PPI, Balanz"}
ICONO_NIVEL = {1: "🟦 N1", 2: "🟩 N2", 3: "🟨 N3", None: "⬜ fuera de lista"}
COLOR_NIVEL = alt.Scale(domain=["N1", "N2", "N3", "Fuera de lista"], range=["#1d4ed8", "#16a34a", "#ca8a04", GRIS])


def pct(x: float) -> str:
    return f"{x:.1%}".replace(".", ",")


def coma(x: float, dec: int = 2) -> str:
    return f"{x:.{dec}f}".replace(".", ",")


def num(x: float, dec: int = 2) -> str:
    return f"{x:+.{dec}f}".replace(".", ",")


def etiqueta_snapshot(p: Path) -> str:
    fecha, _, hora = p.stem.removeprefix("snapshot_").partition("_")
    try:
        fecha = date.fromisoformat(fecha).strftime("%d/%m/%Y")
    except ValueError:
        pass
    return f"{fecha} {hora.replace('h', ':')} hs" if hora else fecha


# ---------- Datos ----------
st.sidebar.header("1. Datos del radar")
snapshots = sorted(DATOS.glob("snapshot_*.json"), reverse=True)
subido = st.sidebar.file_uploader("Subir snapshot JSON del radar", type="json", key="radar_upload")
try:
    if subido:
        snap = leer_snapshot(subido.getvalue().decode("utf-8"))
    elif snapshots:
        elegido = st.sidebar.selectbox("Snapshot guardado (fecha y hora)", snapshots, format_func=etiqueta_snapshot,
                                       key="radar_snapshot")
        snap = leer_snapshot(elegido.read_text(encoding="utf-8"))
    else:
        st.error("No hay snapshots en datos/noticias/. Generá uno con el prompt de prompts/radar_noticias.md.")
        st.stop()
except (ValueError, UnicodeDecodeError) as e:
    st.error(f"No pude leer el snapshot: {e}")
    st.stop()
# Cartera real (si está activa): pesos y alertas solo sobre lo que tenés. Las noticias de otros activos se ignoran.
real = real_activa(st.session_state)
avisar_sin_datos(real, snap, None, ("radar",))
snap = aplicar_radar(snap, real)
if real is not None and not snap["cartera"]:
    st.info("Tu cartera real no tiene acciones, CEDEARs ni bonos para analizar.")
    st.stop()

st.sidebar.header("2. Reglas")
vida_media = st.sidebar.slider("Vida media de una noticia (días)", 1, 60, 14,
                               help="Después de estos días, una noticia pesa la mitad.")
umbral = st.sidebar.slider("Alerta si el puntaje del activo es menor o igual a", -1.0, 0.0, -0.4, 0.05)
peso_min = st.sidebar.slider("…y el activo pesa al menos (%)", 0, 30, 5) / 100
st.sidebar.header("3. Fuentes")
niveles = st.sidebar.multiselect(
    "Niveles que cuentan para el puntaje", [1, 2, 3], default=[1, 2, 3],
    format_func=lambda k: f"N{k}: {NOMBRE_NIVEL[k]} (peso {PESOS.get(k, 0):.1f})".replace(".", ","),
    help="Nivel 1: SEC, CNV, BYMA, cables de prensa de las empresas. Nivel 2: Reuters, Bloomberg, FT, WSJ. "
         "Nivel 3: Yahoo Finance, Nasdaq, brókers. Cada noticia se multiplica por el peso de su nivel.")
p_paywall = st.sidebar.slider(
    "Peso de los medios con paywall", 0.1, 1.0, FACTOR_PAYWALL, 0.05,
    help="De los medios que cobran por la nota completa (" + ", ".join(CON_PAYWALL) + ") el radar solo lee "
         "el título y el resumen. Por eso su peso de nivel se multiplica por este número. 1 = sin castigo.")
fuera_cuentan = st.sidebar.toggle("Contar fuentes fuera de la lista blanca", value=False,
                                  help="Por seguridad, las noticias de medios que no están en "
                                       "noticias/lista_blanca.json no suman al puntaje.")
cfg = ConfigRadar(vida_media_dias=vida_media, umbral_alerta=umbral, peso_minimo_alerta=peso_min,
                  solo_lista_blanca=not fuera_cuentan, niveles_que_cuentan=tuple(niveles),
                  factor_paywall=p_paywall)
radar = armar_radar(snap, cfg)

# ---------- Encabezado ----------
st.title("📰 Radar de noticias de la cartera")
momento = f"{radar.fecha:%d/%m/%Y}" + (f" {snap['hora']} hs" if snap.get("hora") else "")
st.caption(f"Datos del {momento} (hora de Buenos Aires). El radar **solo lee**: no opera ni sugiere órdenes.")
if snap.get("nota"):
    st.info(texto_seguro(snap["nota"]))
st.warning("🔒 **Seguridad:** las noticias vienen de la web y pueden traer texto malicioso (prompt injection). "
           "Por eso este radar corre en una sesión de Claude **separada** del gestor de liquidez y con el MCP "
           "en **solo lectura**. Ver docs/seguridad.md.")
for aviso in radar.avisos:
    st.error(texto_seguro(aviso))

if not radar.activos:
    st.warning("La cartera del snapshot está vacía.")
    st.stop()

# ---------- Cómo se buscaron las noticias ----------
if busq := snap.get("busqueda"):
    with st.expander("🔎 Cómo se buscaron estas noticias"):
        st.markdown(
            f"**Método:** {texto_seguro(busq.get('metodo', ''))}. Primero se leen todas las notas de los RSS. "
            "Después quedan solo las de medios de la **lista blanca**, se juntan las repetidas (la misma noticia "
            "en varios medios cuenta una vez) y, al final, Claude elige las relevantes y las clasifica."
        )
        pasos = [("Leídas", busq.get("leidas")), ("En la lista blanca", busq.get("en_lista")),
                 ("Sin duplicados", busq.get("candidatas")), ("Elegidas por Claude", busq.get("elegidas"))]
        df_emb = pd.DataFrame([{"Paso": f"{i + 1}. {nombre}", "Notas": v} for i, (nombre, v) in enumerate(pasos)
                               if isinstance(v, int)])
        if not df_emb.empty:
            emb = alt.Chart(df_emb).mark_bar(color=AZUL).encode(
                y=alt.Y("Paso:N", sort=None, title=None, axis=alt.Axis(labelLimit=250)),
                x=alt.X("Notas:Q", title="Cantidad de notas"),
                tooltip=["Paso", "Notas"])
            st.altair_chart(emb + emb.mark_text(align="left", dx=4).encode(text="Notas:Q"), width="stretch")
        if busq.get("detalle"):
            st.caption(texto_seguro(busq["detalle"]))

# ---------- Fuentes por nivel ----------
with st.expander("🏷️ De qué nivel son las fuentes", expanded=True):
    st.markdown(
        "Las fuentes se ordenan por **distancia al dato**. El **nivel 1** publica el hecho tal cual (la SEC, la CNV, "
        "el comunicado de la empresa). El **nivel 2** son agencias que lo cuentan con poca opinión (Reuters, "
        "Bloomberg). El **nivel 3** son plataformas y brókers, que agregan análisis y suelen ser optimistas. "
        "Por eso una noticia de nivel 3 pesa la mitad que una de nivel 1. Los diarios generalistas no entran.\n\n"
        "🔒 Los medios con **paywall** cobran por la nota completa: el radar solo lee su título y su resumen. "
        f"Por eso su peso se multiplica por **{coma(p_paywall)}** (se cambia en la barra lateral). "
        f"Ejemplo: Bloomberg es nivel 2, así que pesa 0,8 × {coma(p_paywall)} = {coma(0.8 * p_paywall)}."
    )
    n_pay = sum(n.paywall for n in radar.noticias)
    if n_pay:
        st.caption(f"{n_pay} de {len(radar.noticias)} noticias son de medios con paywall.")
    df_niv = pd.DataFrame([{"Nivel": f"N{n.nivel}" if n.nivel else "Fuera de lista",
                            "Cuenta": "cuenta" if n.cuenta else "no cuenta"} for n in radar.noticias])
    if not df_niv.empty:
        orden = ["N1", "N2", "N3", "Fuera de lista"]
        barras_niv = alt.Chart(df_niv).mark_bar().encode(
            y=alt.Y("Nivel:N", sort=orden, title=None),
            x=alt.X("count():Q", title="Noticias en el snapshot"),
            color=alt.Color("Nivel:N", scale=COLOR_NIVEL, legend=None),
            opacity=alt.Opacity("Cuenta:N", scale=alt.Scale(domain=["cuenta", "no cuenta"], range=[1, 0.3]),
                                legend=alt.Legend(title=None, orient="top")),
            tooltip=["Nivel", "Cuenta", alt.Tooltip("count():Q", title="Noticias")])
        st.altair_chart(barras_niv.properties(height=alt.Step(30)), width="stretch")
    st.dataframe(pd.DataFrame([{"Nivel": f"N{k}", "Qué es": NOMBRE_NIVEL[k], "Peso": PESOS.get(k, 0),
                                "Ejemplos": EJEMPLOS_NIVEL[k],
                                "Con paywall (peso × p)": ", ".join(sorted(f.nombre for f in LISTA.values()
                                                                           if f.nivel == k and f.paywall)) or "—"}
                               for k in (1, 2, 3)]),
                 hide_index=True, width="stretch",
                 column_config={"Peso": st.column_config.NumberColumn(format="%.1f")})

# ---------- Resumen ----------
st.markdown(
    "Cada noticia tiene un **impacto** (positivo, neutro o negativo) y una **intensidad** de 1 a 3. "
    "Las noticias viejas pesan menos. Con eso cada activo recibe un **puntaje** de −1 a +1, y ese puntaje "
    "se multiplica por el **peso del activo en la cartera**. La suma es el **índice de la cartera**."
)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Índice de la cartera", num(radar.indice_cartera, 3), "de −1 a +1", delta_color="off", delta_arrow="off")
c2.metric("Activos en alerta", len(radar.alertas), ", ".join(a.ticker for a in radar.alertas) or "ninguno",
          delta_color="off", delta_arrow="off")
c3.metric("Noticias analizadas", len(radar.noticias), f"{len(radar.activos)} activos en cartera",
          delta_color="off", delta_arrow="off")
c4.metric("Eventos próximos", len(radar.agenda), f"próximos {cfg.dias_agenda} días", delta_color="off",
          delta_arrow="off")

# Termómetro: dónde cae el índice entre -1 y +1. Se hace zoom a ±0,5 porque un índice real rara vez sale de ahí.
lim = max(0.5, abs(radar.indice_cartera))
fondo = pd.DataFrame({"x": [-lim, 0], "x2": [0, lim], "zona": ["negativo", "positivo"]})
termo = alt.Chart(fondo).mark_bar(opacity=0.3, height=24).encode(
    x=alt.X("x:Q", scale=alt.Scale(domain=[-lim, lim]), title="Índice de la cartera (← negativo · positivo →)"),
    x2="x2:Q", color=alt.Color("zona:N", scale=alt.Scale(domain=["negativo", "positivo"], range=[ROJO, VERDE]),
                               legend=None))
marca = alt.Chart(pd.DataFrame({"x": [radar.indice_cartera], "txt": [num(radar.indice_cartera, 3)]}))
marca = marca.mark_tick(thickness=4, size=34, color="black").encode(x="x:Q") + \
    marca.mark_text(dy=-24, fontWeight="bold").encode(x="x:Q", text="txt:N")
st.altair_chart((termo + marca).properties(height=70), width="stretch")

if radar.alertas:
    st.error("**Para leer primero:** " + "; ".join(
        f"{a.ticker} (puntaje {num(a.puntaje)}, pesa {pct(a.peso)})" for a in radar.alertas))

# ---------- Gráficos por activo ----------
df = pd.DataFrame([{
    "Ticker": a.ticker, "Activo": a.descripcion, "Tipo": a.tipo, "Peso": a.peso, "Puntaje": a.puntaje,
    "Impacto en cartera": a.impacto_cartera, "Noticias": a.n_noticias, "Alerta": "⚠️" if a.alerta else "",
    "Signo": "positivo" if a.impacto_cartera > 0 else "negativo" if a.impacto_cartera < 0 else "neutro",
} for a in radar.activos])

g1, g2 = st.columns(2)
with g1:
    st.markdown("**Impacto en la cartera por activo**")
    st.caption("Barra = puntaje × peso. Una barra roja larga es una mala noticia en un activo que pesa mucho.")
    barras = alt.Chart(df).mark_bar().encode(
        y=alt.Y("Ticker:N", sort=alt.EncodingSortField("Impacto en cartera", order="ascending"), title=None),
        x=alt.X("Impacto en cartera:Q", title="Impacto (puntaje × peso)"),
        color=alt.Color("Signo:N", scale=COLOR_IMPACTO, legend=None),
        tooltip=["Ticker", "Activo", alt.Tooltip("Peso:Q", format=".1%"), alt.Tooltip("Puntaje:Q", format="+.2f"),
                 alt.Tooltip("Impacto en cartera:Q", format="+.3f"), "Noticias"],
    )
    cero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="black").encode(x="x:Q")
    st.altair_chart(barras + cero, width="stretch")

with g2:
    st.markdown("**Mapa de riesgo: peso vs. puntaje**")
    st.caption("Abajo a la derecha está lo que más preocupa: noticias malas en activos que pesan mucho. "
               "La zona roja es la zona de alerta.")
    x_max = max(df["Peso"].max() * 1.15, peso_min * 1.2, 0.05)
    zona = alt.Chart(pd.DataFrame({"x": [peso_min], "x2": [x_max], "y": [-1.05], "y2": [umbral]})).mark_rect(
        color=ROJO, opacity=0.08).encode(x="x:Q", x2="x2:Q", y="y:Q", y2="y2:Q")
    puntos = alt.Chart(df).mark_circle(opacity=0.85).encode(
        x=alt.X("Peso:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, x_max]), title="Peso en la cartera"),
        y=alt.Y("Puntaje:Q", scale=alt.Scale(domain=[-1.05, 1.05]), title="Puntaje de noticias"),
        size=alt.Size("Noticias:Q", scale=alt.Scale(range=[80, 600]), legend=None),
        color=alt.Color("Signo:N", scale=COLOR_IMPACTO, legend=None),
        tooltip=["Ticker", alt.Tooltip("Peso:Q", format=".1%"), alt.Tooltip("Puntaje:Q", format="+.2f"), "Noticias"],
    )
    nombres = puntos.mark_text(dy=-14, fontWeight="bold").encode(text="Ticker:N", size=alt.value(12))
    linea0 = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=GRIS).encode(y="y:Q")
    st.altair_chart(zona + linea0 + puntos + nombres, width="stretch")

st.dataframe(
    df[["Alerta", "Ticker", "Activo", "Tipo", "Peso", "Puntaje", "Impacto en cartera", "Noticias"]],
    hide_index=True, width="stretch",
    column_config={"Peso": st.column_config.NumberColumn(format="percent"),
                   "Puntaje": st.column_config.NumberColumn(format="%+.2f"),
                   "Impacto en cartera": st.column_config.NumberColumn(format="%+.3f")},
)

# ---------- Línea de tiempo ----------
st.subheader("Línea de tiempo de noticias")
st.caption("Cada punto es una noticia. El tamaño es la intensidad; los puntos más transparentes son más viejos "
           "y pesan menos en el puntaje.")
filas_n = [{"Fecha": n.fecha, "Ticker": t, "Impacto": n.impacto, "Intensidad": n.intensidad,
            "Peso por antigüedad": n.factor_tiempo, "Título": n.titulo, "Fuente": n.fuente,
            "Nivel": f"N{n.nivel}" if n.nivel else "fuera"}
           for n in radar.noticias if n.cuenta for t in n.tickers]
if filas_n:
    tl = alt.Chart(pd.DataFrame(filas_n)).mark_circle().encode(
        x=alt.X("Fecha:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("Ticker:N", title=None, sort=[a.ticker for a in radar.activos]),
        color=alt.Color("Impacto:N", scale=COLOR_IMPACTO, legend=alt.Legend(orient="bottom")),
        size=alt.Size("Intensidad:Q", scale=alt.Scale(domain=[1, 3], range=[80, 400]), legend=None),
        opacity=alt.Opacity("Peso por antigüedad:Q", scale=alt.Scale(domain=[0, 1], range=[0.2, 1]), legend=None),
        tooltip=["Ticker", "Fecha:T", "Impacto", "Intensidad", alt.Tooltip("Peso por antigüedad:Q", format=".2f"),
                 "Fuente", "Nivel", "Título"],
    )
    hoy = alt.Chart(pd.DataFrame({"Fecha": [radar.fecha]})).mark_rule(color=AZUL, strokeDash=[4, 4]).encode(x="Fecha:T")
    st.altair_chart(tl + hoy, width="stretch")

# ---------- Noticias ----------
st.subheader("Noticias")
tickers = st.multiselect("Filtrar por activo", [a.ticker for a in radar.activos], placeholder="Todos")
impactos = st.multiselect("Filtrar por impacto", ["negativo", "neutro", "positivo"], placeholder="Todos")
ver_niveles = st.multiselect("Filtrar por nivel de la fuente", [1, 2, 3], placeholder="Todos",
                             format_func=lambda k: f"N{k}: {NOMBRE_NIVEL[k]}")
ICONO = {"positivo": "🟢", "neutro": "⚪", "negativo": "🔴"}
for n in radar.noticias:
    if tickers and not set(n.tickers) & set(tickers):
        continue
    if impactos and n.impacto not in impactos:
        continue
    if ver_niveles and n.nivel not in ver_niveles:
        continue
    with st.container(border=True):
        if n.sospechosa:
            st.error("⛔ Posible prompt injection: el texto parece dar órdenes. No cuenta para el puntaje. "
                     "Leela con cuidado y no le pidas a ningún agente que haga lo que dice.")
        pay = " `🔒 paywall`" if n.paywall else ""
        st.markdown(f"{ICONO[n.impacto]} `{ICONO_NIVEL[n.nivel]}`{pay} **{texto_seguro(n.titulo)}**")
        antig = f"{n.factor_tiempo:.2f}".replace(".", ",")
        peso_n = coma(n.peso_nivel)
        meta = (f"{', '.join(n.tickers)} · {n.fecha:%d/%m/%Y} · {texto_seguro(n.fuente)}"
                f"{' · fuente oficial' if n.oficial else ''} · impacto {n.impacto}, intensidad {n.intensidad}/3 · "
                f"peso por antigüedad {antig} · peso del nivel {peso_n}"
                + (" (con el castigo por paywall: solo se leyó título y resumen)" if n.paywall else ""))
        st.caption(meta)
        if n.otras_fuentes:
            st.caption("También en: " + ", ".join(texto_seguro(f) for f in n.otras_fuentes))
        if n.en_lista_blanca and not n.cuenta and not n.sospechosa:
            st.info(f"Nivel {n.nivel}: no cuenta para el puntaje porque lo sacaste en la barra lateral.")
        if not n.en_lista_blanca:
            st.warning(f"Fuente fuera de la lista blanca ({texto_seguro(n.dominio or 'sin dominio')})."
                       + (" No cuenta para el puntaje." if cfg.solo_lista_blanca else " Cuenta porque lo elegiste."))
        if n.resumen:
            st.markdown(texto_seguro(n.resumen))
        if n.revisar:
            st.warning(f"Las palabras clave sugieren **{n.impacto_reglas}** y Claude puso **{n.impacto}**. "
                       "Conviene leer la nota completa.")
        if url := url_segura(n.url):
            st.link_button("Leer la nota", url)

# ---------- Verdad dura ----------
st.subheader("Carril de verdad dura: hechos ante la SEC")
st.caption("Hechos relevantes presentados por las empresas: 8-K (empresas de EE.UU.) y 6-K (ADRs argentinos). "
           "Son datos, no opiniones: no tienen impacto ni suman al puntaje. Abrí el documento para ver el detalle.")
if radar.hechos:
    st.dataframe(pd.DataFrame([{
        "Fecha": h.fecha.strftime("%d/%m/%Y"), "Ticker": h.ticker, "Tipo": h.tipo, "Qué presentó": h.titulo,
        "Fuente": h.fuente, "Link": url_segura(h.url)} for h in radar.hechos]),
        hide_index=True, width="stretch", column_config={"Link": st.column_config.LinkColumn(display_text="ver")})
else:
    st.info("El snapshot no tiene hechos de la SEC. Corré noticias.buscar con SEC_USER_AGENT para bajarlos.")

# ---------- Agenda ----------
st.subheader(f"Agenda de eventos corporativos (próximos {cfg.dias_agenda} días)")
st.caption("Sale de `get_next_corporate_events` del MCP de IOL. Si el MCP no tiene el dato y aparece en un "
           "comunicado oficial, se agrega con su fuente.")
if radar.agenda:
    st.dataframe(pd.DataFrame([{
        "Fecha": e.fecha.strftime("%d/%m/%Y"), "Ticker": e.ticker, "Evento": e.tipo,
        "Detalle": e.detalle, "Fuente": e.fuente, "Link": url_segura(e.url)} for e in radar.agenda]),
        hide_index=True, width="stretch", column_config={"Link": st.column_config.LinkColumn(display_text="ver")})
else:
    st.info("No hay eventos en la ventana.")

with st.expander("📐 Fórmulas que usa el radar"):
    st.markdown("Señal de una noticia $i$ (Claude elige el impacto y la intensidad de 1 a 3):")
    st.latex(r"s_i = \text{signo}_i \cdot \frac{\text{intensidad}_i}{3}, \qquad \text{signo}_i \in \{-1, 0, +1\}")
    st.markdown("Peso por antigüedad, con vida media $T_{1/2}$ en días:")
    st.latex(r"f_i = 2^{-\,\text{edad}_i / T_{1/2}}")
    st.markdown("Peso del nivel de la fuente: $w_1 = 1$, $w_2 = 0{,}8$, $w_3 = 0{,}5$ (se cambian en "
                "noticias/lista\\_blanca.json). Señal final de la noticia:")
    st.latex(r"s_i' = s_i \cdot f_i \cdot w_{\text{nivel}(i)} \cdot p_i, \qquad "
             r"p_i = \begin{cases} p & \text{si el medio tiene paywall} \\ 1 & \text{si no} \end{cases}")
    st.markdown(f"Hoy $p = {coma(p_paywall).replace(',', '{,}')}$: de los medios con paywall solo se lee "
                "el título y el resumen.")
    st.markdown("Puntaje del activo $t$ (suma de sus noticias, limitado a $[-1, 1]$):")
    st.latex(r"S_t = \min\!\left(1,\ \max\!\left(-1,\ \sum_{i \in t} s_i'\right)\right)")
    st.markdown("Impacto en la cartera, con $w_t$ el peso del activo, e índice de la cartera:")
    st.latex(r"I_t = w_t \cdot S_t, \qquad I = \sum_t I_t")
