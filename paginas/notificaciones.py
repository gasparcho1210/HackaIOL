"""Página de notificaciones por WhatsApp (la abre app.py).

Arma alertas con los snapshots de los otros módulos, las filtra según lo que quiere cada número,
saca las que ya se mandaron y las envía por Twilio o Meta. Sin credenciales, todo es en modo demo.
"""
from __future__ import annotations

import html
import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from notificaciones.alertas import (EVENTOS, NOMBRE_PAGINA, ORDEN_PRIORIDAD, PRIORIDADES, TIPOS_INVERSION,
                                    ConfigAlertas, armar_alertas)
from notificaciones.datos import cargar_fuentes
from notificaciones.destinatarios import Destinatario, cargar, enmascarar, filtrar, guardar, validar_numero
from notificaciones.envio import Registro, armar_mensaje, credenciales, enviar, leer_env, mensaje_prueba

RAIZ = Path(__file__).parent.parent
DATOS = RAIZ / "datos"
CARPETA = DATOS / "notificaciones"
CONFIG, EJEMPLO = CARPETA / "config.json", CARPETA / "config.ejemplo.json"
BA = ZoneInfo("America/Argentina/Buenos_Aires")
COLOR_PRIORIDAD = alt.Scale(domain=["alta", "media", "baja"], range=["#dc2626", "#f59e0b", "#16a34a"])


def ahora() -> datetime:
    return datetime.now(BA).replace(tzinfo=None)


def etiqueta(d: Destinatario) -> str:
    estado = "" if d.activo else " (pausado)"
    return f"{d.nombre or 'Sin nombre'} · {enmascarar(d.numero)}{estado}"


def burbuja(texto: str) -> str:
    """Mensaje con formato de WhatsApp (*negrita*, _cursiva_). Todo el texto se escapa antes."""
    t = html.escape(texto)
    t = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"<i>\1</i>", t)
    return ("<div style='background:#dcf8c6;color:#111;border-radius:10px;padding:12px 14px;max-width:560px;"
            "font-family:system-ui,sans-serif;font-size:14px;line-height:1.4;white-space:pre-wrap;"
            f"box-shadow:0 1px 1px rgba(0,0,0,.15)'>{t}</div>")


# ---------- Estado: números guardados ----------
if "destinatarios" not in st.session_state:
    try:
        st.session_state.destinatarios = cargar(CONFIG, EJEMPLO)
        st.session_state.es_ejemplo = not CONFIG.exists()
    except ValueError as e:
        st.error(f"No pude leer la configuración de notificaciones: {e}")
        st.stop()
dests: list[Destinatario] = st.session_state.destinatarios


def persistir() -> None:
    guardar(CONFIG, dests)
    st.session_state.es_ejemplo = False


def avisar(texto: str) -> None:
    """Mensaje que se muestra después del st.rerun()."""
    st.session_state.aviso = texto


# ---------- Barra lateral ----------
st.sidebar.header("1. Qué cuenta como alerta")
intensidad = st.sidebar.select_slider("Noticia negativa: intensidad mínima", options=[1, 2, 3], value=2,
                                      help="1 = leve, 2 = media, 3 = fuerte (la pone Claude en el radar).")
dias_noticia = st.sidebar.slider("Noticias de los últimos (días)", 1, 30, 7)
dias_evento = st.sidebar.slider("Eventos corporativos de los próximos (días)", 1, 30, 7)
liq_min = st.sidebar.number_input("Liquidez ociosa: avisar desde ($)", 0, 100_000_000, 100_000, 50_000)
bal_min = st.sidebar.slider("Balance flojo: semáforo promedio menor o igual a", -1.0, 0.0, -0.34, 0.01)
st.sidebar.header("2. Anti-spam")
dias_repetir = st.sidebar.slider("No repetir la misma alerta durante (días)", 1, 30, 7,
                                 help="Si una alerta ya se mandó a un número, no se vuelve a mandar en estos días.")

cfg = ConfigAlertas(intensidad, dias_noticia, dias_evento, float(liq_min), bal_min)
fuentes, avisos_datos = cargar_fuentes(DATOS)
alertas = armar_alertas(fuentes, cfg)
cred = credenciales(RAIZ / ".env")
url_app = os.environ.get("APP_URL") or leer_env(RAIZ / ".env").get("APP_URL", "")
# En modo demo se usa otro registro, así una prueba no bloquea el envío real después.
registro = Registro(CARPETA / ("enviadas_demo.json" if cred.demo else "enviadas.json"))
momento = ahora()

# ---------- Encabezado ----------
st.title("📲 Notificaciones por WhatsApp")
st.caption(f"Alertas con los datos del {fuentes.fecha:%d/%m/%Y}. Esta página **no opera**: solo avisa cuando hay "
           "algo que conviene que hagas vos.")
st.markdown(
    "La app revisa los resultados de las otras secciones y arma **alertas que piden una acción**: una tenencia en "
    "alerta, una noticia negativa fuerte, plata sin invertir, un evento corporativo cercano o un balance flojo. "
    "Cada número recibe **solo lo que eligió** (prioridad, tipo de inversión, empresas y tipo de evento) y "
    "**nunca la misma alerta dos veces** dentro de la ventana anti-spam. Todas las alertas de un envío van en "
    "**un solo mensaje**."
)
st.graphviz_chart("""
digraph {
  rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#f3f4f6", fontname="sans-serif", fontsize=11];
  edge [color="#6b7280"];
  R [label="Resumen"]; N [label="Radar de noticias"]; L [label="Gestor de liquidez"]; B [label="Balances"];
  A [label="Alertas que piden\\nuna acción", fillcolor="#fde68a"];
  F [label="Filtro por número\\n(prioridad, tipo,\\nempresas, evento)"];
  D [label="Anti-spam\\n(¿ya se mandó?)"];
  W [label="WhatsApp\\n(Twilio / Meta / demo)", fillcolor="#bbf7d0"];
  R -> A; N -> A; L -> A; B -> A; A -> F -> D -> W;
}
""", width="stretch")

if cred.demo:
    st.warning(f"**Modo demo:** {cred.motivo} Los botones muestran lo que se mandaría, pero no sale nada a "
               "internet. Para enviar de verdad, mirá *Cómo configurar el envío* al final de la página.")
else:
    st.success(f"**Envío activo por {'Twilio' if cred.proveedor == 'twilio' else 'WhatsApp Cloud API (Meta)'}.** "
               "Las credenciales salen del entorno o de `.env` y no se muestran.")
for a in avisos_datos:
    st.info(a)

if aviso := st.session_state.pop("aviso", None):
    st.toast(aviso, icon="✅")
    st.success(aviso)

# ---------- 1. Números ----------
st.subheader("1. Números de WhatsApp")
if st.session_state.get("es_ejemplo"):
    st.info("Estos son **números de ejemplo** (ficticios). Agregá el tuyo; cuando guardes un cambio se crea "
            "`datos/notificaciones/config.json`, que queda fuera de git.")
if dests:
    st.dataframe(pd.DataFrame([{
        "Nombre": d.nombre or "—", "Número": enmascarar(d.numero), "Estado": "✅ activo" if d.activo else "⏸️ pausado",
        "Prioridades": ", ".join(PRIORIDADES[p].split(" ", 1)[1] for p in d.prioridades) or "ninguna",
        "Empresas": ", ".join(d.tickers) or "todas",
        "Alertas hoy": len(filtrar(alertas, d)),
    } for d in dests]), hide_index=True, width="stretch")
    st.caption("Los números se muestran tapados. El archivo local tiene el número completo; el registro de envíos "
               "guarda solo un hash.")
else:
    st.info("Todavía no hay números. Agregá uno abajo.")

c_alta, c_baja = st.columns(2)
with c_alta:
    with st.form("alta"):
        st.markdown("**Agregar un número**")
        nombre = st.text_input("Nombre (opcional)", max_chars=60, placeholder="Ej.: mi celular")
        numero = st.text_input("Número con código de país", placeholder="+54 9 11 1234 5678",
                               help="Formato E.164: +, código de país y número. En Argentina va el 9 y sin el 15.")
        if st.form_submit_button("Agregar", type="primary"):
            n, error = validar_numero(numero)
            if error:
                st.error(error)
            elif any(d.numero == n for d in dests):
                st.warning("Ese número ya está cargado.")
            else:
                if st.session_state.get("es_ejemplo"):
                    dests.clear()  # el primer número real reemplaza a los de ejemplo
                dests.append(Destinatario(n, nombre.strip()))
                persistir()
                avisar(f"Agregado {enmascarar(n)}.")
                st.rerun()
with c_baja:
    if dests:
        with st.form("baja"):
            st.markdown("**Quitar un número**")
            quitar = st.selectbox("Número", range(len(dests)), format_func=lambda i: etiqueta(dests[i]))
            confirmar = st.checkbox("Sí, quiero quitarlo")
            if st.form_submit_button("Quitar"):
                if not confirmar:
                    st.warning("Marcá la confirmación para quitarlo.")
                else:
                    registro.olvidar(dests[quitar].numero)
                    avisar(f"Quitado {enmascarar(dests.pop(quitar).numero)}.")
                    persistir()
                    st.rerun()

if not dests:
    st.stop()

# ---------- 2. Preferencias ----------
st.subheader("2. Qué recibe cada número")
i = st.selectbox("Número", range(len(dests)), format_func=lambda k: etiqueta(dests[k]), key="pref_numero")
d = dests[i]
tickers_cartera = sorted({t for a in alertas for t in a.ticker.split(", ") if t} | set(fuentes.tipos) | set(d.tickers))
with st.form(f"prefs_{d.numero}"):
    activo = st.toggle("Recibir notificaciones", value=d.activo)
    p1, p2 = st.columns(2)
    prioridades = p1.multiselect("Prioridad", list(PRIORIDADES), d.prioridades, format_func=PRIORIDADES.get)
    tipos = p2.multiselect("Tipo de inversión", list(TIPOS_INVERSION), d.tipos_inversion,
                           format_func=TIPOS_INVERSION.get)
    eventos = p1.multiselect("Tipo de evento", list(EVENTOS), d.eventos, format_func=EVENTOS.get)
    tickers = p2.multiselect("Solo estas empresas (vacío = todas)", tickers_cartera, d.tickers,
                             help="La liquidez ociosa no es de una empresa: llega igual si la elegiste en el tipo de evento.")
    if st.form_submit_button("Guardar preferencias", type="primary"):
        d.activo, d.prioridades, d.tipos_inversion, d.eventos, d.tickers = activo, prioridades, tipos, eventos, tickers
        persistir()
        avisar("Preferencias guardadas.")
        st.rerun()
if not (d.prioridades and d.tipos_inversion and d.eventos):
    st.warning("Con alguna lista vacía, este número no recibe ninguna alerta.")

# ---------- 3. Alertas ----------
st.subheader("3. Alertas de hoy")
st.markdown("Estas son **todas** las alertas que salen de los datos, antes de filtrar por número. Cada una dice qué "
            "hacer y en qué sección ver el detalle.")
m = st.columns(4)
m[0].metric("Alertas", len(alertas))
for col, p in zip(m[1:], PRIORIDADES):
    col.metric(PRIORIDADES[p], sum(a.prioridad == p for a in alertas))

if alertas:
    df = pd.DataFrame([{
        "Prioridad": a.prioridad, "Orden": ORDEN_PRIORIDAD[a.prioridad], "Evento": EVENTOS[a.evento],
        "Tipo": TIPOS_INVERSION[a.tipo_inversion], "Activo": a.ticker, "Alerta": a.titulo, "Detalle": a.detalle,
        "Qué hacer": a.accion, "Sección": NOMBRE_PAGINA.get(a.pagina, ""),
        "Para este número": "✅" if d.quiere(a) else "—",
    } for a in alertas])
    st.markdown("**Alertas por tipo de evento y prioridad**")
    st.altair_chart(alt.Chart(df).mark_bar(size=22).encode(
        y=alt.Y("Evento:N", title=None, sort=list(EVENTOS.values()),
                axis=alt.Axis(labelOverlap=False, labelLimit=220)),
        x=alt.X("count():Q", title="Cantidad de alertas", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("Prioridad:N", scale=COLOR_PRIORIDAD, legend=alt.Legend(orient="top")),
        order=alt.Order("Orden:Q"), tooltip=["Evento", "Prioridad", "count():Q"],
    ).properties(height=alt.Step(34)), width="stretch")
    st.caption(f"La columna *Para este número* marca las que recibiría **{etiqueta(d)}** con sus preferencias.")
    st.dataframe(df.drop(columns=["Orden"]), hide_index=True, width="stretch",
                 column_config={"Prioridad": st.column_config.TextColumn(width="small"),
                                "Detalle": st.column_config.TextColumn(width="large")})
    st.markdown("**Ver el detalle en:**")
    paginas = sorted({a.pagina for a in alertas if a.pagina})
    for col, p in zip(st.columns(len(paginas)), paginas):
        col.page_link(p, label=NOMBRE_PAGINA[p], icon="➡️")
else:
    st.success("No hay nada que requiera una acción tuya con los datos de hoy.")

# ---------- 4. Vista previa y envío ----------
st.subheader("4. Vista previa y envío")
suyas = filtrar(alertas, d)
nuevas = registro.nuevas(d.numero, suyas, momento, dias_repetir)
repetidas = len(suyas) - len(nuevas)
st.markdown(f"A **{etiqueta(d)}** le corresponden **{len(suyas)}** alertas: **{len(nuevas)} nuevas** y "
            f"**{repetidas} ya enviadas** en los últimos {dias_repetir} días (esas no se repiten).")

v1, v2 = st.columns([3, 2])
with v1:
    if nuevas:
        texto = armar_mensaje(nuevas, momento, url_app)
        st.html(burbuja(texto))
        st.caption(f"{len(texto)} caracteres. Si no entra todo, el mensaje lo dice y manda a la app.")
    else:
        st.info("No hay alertas nuevas para este número: no se mandaría nada.")
with v2:
    sufijo = " (demo)" if cred.demo else ""
    if st.button(f"Enviar alertas nuevas a este número{sufijo}", type="primary", disabled=not (nuevas and d.activo),
                 width="stretch"):
        r = enviar(cred, d.numero, armar_mensaje(nuevas, momento, url_app))
        if r.ok:
            registro.marcar(d.numero, nuevas, momento)
            avisar(r.detalle + (" Quedaron registradas como enviadas (registro de demo)." if r.demo else ""))
            st.rerun()
        else:
            st.error(r.detalle)
    if not d.activo:
        st.caption("Este número está pausado.")
    if st.button(f"Enviar a todos los números activos{sufijo}", width="stretch"):
        for x in dests:
            nx = registro.nuevas(x.numero, filtrar(alertas, x), momento, dias_repetir)
            if not x.activo or not nx:
                st.write(f"⏭️ {etiqueta(x)}: nada nuevo.")
                continue
            r = enviar(cred, x.numero, armar_mensaje(nx, momento, url_app))
            if r.ok:
                registro.marcar(x.numero, nx, momento)
            st.write(("✅ " if r.ok else "❌ ") + r.detalle)
    if st.button(f"Mandar mensaje de prueba{sufijo}", width="stretch"):
        r = enviar(cred, d.numero, mensaje_prueba(momento))
        (st.success if r.ok else st.error)(r.detalle)
        if r.demo:
            st.html(burbuja(mensaje_prueba(momento)))
    if repetidas and st.button("Olvidar los envíos a este número", width="stretch",
                               help="Borra el registro anti-spam de este número: las alertas vuelven a ser nuevas."):
        registro.olvidar(d.numero)
        st.rerun()

# ---------- 5. Configuración ----------
with st.expander("Cómo configurar el envío (Twilio o Meta)"):
    st.markdown("""
Copiá `.env.example` a `.env` (está en `.gitignore`) y completá **una** de las dos opciones. Reiniciá la app.

**Opción 1: sandbox de WhatsApp de Twilio (lo más rápido para probar)**
1. Creá una cuenta en Twilio y abrí *Messaging → Try it out → Send a WhatsApp message*.
2. **Cada número que quiera recibir** tiene que unirse al sandbox: desde ese WhatsApp, mandá el mensaje
   `join <tu-código>` al número del sandbox (+1 415 523 8886). El código lo muestra la consola de Twilio.
   Un número que no se unió no recibe nada y Twilio devuelve un error.
3. Poné `TWILIO_ACCOUNT_SID` y `TWILIO_AUTH_TOKEN` en `.env`. `TWILIO_WHATSAPP_FROM` ya viene con el número del sandbox.
4. WhatsApp deja mandar mensajes libres solo dentro de las **24 horas** desde el último mensaje del usuario. Para
   probar, mandá cualquier mensaje al sandbox antes. La unión al sandbox también vence después de un tiempo:
   si deja de llegar, volvé a mandar `join <tu-código>`.

**Opción 2: WhatsApp Cloud API de Meta**
1. Creá una app en developers.facebook.com con el producto WhatsApp.
2. Copiá el *token de acceso* y el *Phone number ID* a `META_WHATSAPP_TOKEN` y `META_PHONE_NUMBER_ID`.
3. Con el número de prueba de Meta, agregá cada destinatario a la lista de números permitidos.
4. Fuera de la ventana de 24 horas, Meta solo acepta **plantillas aprobadas**; esta versión manda texto libre.

En producción, el número que envía tiene que estar aprobado por WhatsApp Business y los destinatarios tienen que
haber aceptado recibir mensajes.
""")
    st.markdown("**Prioridad de cada alerta:**")
    st.dataframe(pd.DataFrame([
        {"Evento": EVENTOS["resumen"], "Alta": "pesa ≥ 10%, 2 motivos o puntaje ≤ −0,5", "Media": "el resto"},
        {"Evento": EVENTOS["noticia_negativa"], "Alta": "intensidad 3 o activo en alerta", "Media": "intensidad 2"},
        {"Evento": EVENTOS["liquidez"], "Alta": "≥ $1.000.000 quietos", "Media": "menos"},
        {"Evento": EVENTOS["evento_corporativo"], "Alta": "—", "Media": "en 3 días o menos (si no, baja)"},
        {"Evento": EVENTOS["balance"], "Alta": "—", "Media": "semáforo flojo y pesa ≥ 10% (si no, baja)"},
    ]), hide_index=True, width="stretch")
    st.markdown("La ganancia de la liquidez ociosa usa la TNA de la propuesta del gestor, con interés simple:")
    st.latex(r"G_{30} = monto \cdot TNA \cdot \frac{30}{365}")
