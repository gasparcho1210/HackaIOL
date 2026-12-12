"""Página de notificaciones por WhatsApp y Telegram (la abre app.py).

Arma alertas con los snapshots de los otros módulos, las filtra según lo que quiere cada destinatario,
saca las que ya se mandaron y las envía por WhatsApp (Twilio o Meta) o Telegram (bot). Sin credenciales,
cada canal queda en modo demo.
"""
from __future__ import annotations

import html
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from notificaciones.automatico import NOMBRE_TAREA, Rutas, leer_estado, tarea_windows
from notificaciones.alertas import (EVENTOS, NOMBRE_PAGINA, ORDEN_PRIORIDAD, PRIORIDADES, TIPOS_INVERSION,
                                    ConfigAlertas, armar_alertas)
from cartera.real import real_activa
from notificaciones.datos import cargar_fuentes
from notificaciones.destinatarios import CANALES, Destinatario, cargar, filtrar, guardar, validar_destino
from notificaciones.envio import (Credenciales, Registro, a_html, armar_mensaje, buscar_chats, credenciales,
                                  credenciales_telegram, enviar, leer_env, mensaje_prueba)

RAIZ = Path(__file__).parent.parent
DATOS = RAIZ / "datos"
CARPETA = DATOS / "notificaciones"
CONFIG, EJEMPLO = CARPETA / "config.json", CARPETA / "config.ejemplo.json"
BA = ZoneInfo("America/Argentina/Buenos_Aires")
ICONO_CANAL = {"whatsapp": "🟢", "telegram": "🔵"}
COLOR_PRIORIDAD = alt.Scale(domain=["alta", "media", "baja"], range=["#dc2626", "#f59e0b", "#16a34a"])


def ahora() -> datetime:
    return datetime.now(BA).replace(tzinfo=None)


def etiqueta(d: Destinatario) -> str:
    estado = "" if d.activo else " (pausado)"
    return f"{ICONO_CANAL[d.canal]} {d.nombre or 'Sin nombre'} · {d.enmascarado}{estado}"


def burbuja(texto: str, canal: str = "whatsapp") -> str:
    """Mensaje como se ve en el chat (*negrita*, _cursiva_). Todo el texto se escapa antes (a_html)."""
    t = a_html(texto)
    fondo = "#dcf8c6" if canal == "whatsapp" else "#e3f2fd"
    return (f"<div style='background:{fondo};color:#111;border-radius:10px;padding:12px 14px;max-width:560px;"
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
fuentes, avisos_datos = cargar_fuentes(DATOS, real=real_activa(st.session_state))
alertas = armar_alertas(fuentes, cfg)
CRED = {"whatsapp": credenciales(RAIZ / ".env"), "telegram": credenciales_telegram(RAIZ / ".env")}
url_app = os.environ.get("APP_URL") or leer_env(RAIZ / ".env").get("APP_URL", "")
# En modo demo se usa otro registro, así una prueba no bloquea el envío real después.
REGISTROS = {False: Registro(CARPETA / "enviadas.json"), True: Registro(CARPETA / "enviadas_demo.json")}
momento = ahora()


def cred_de(d: Destinatario) -> Credenciales:
    return CRED[d.canal]


def registro_de(d: Destinatario) -> Registro:
    return REGISTROS[cred_de(d).demo]


def mandar(d: Destinatario, texto: str):
    return enviar(cred_de(d), d.numero, texto, etiqueta=d.enmascarado)

# ---------- Encabezado ----------
st.title("📲 Notificaciones por WhatsApp y Telegram")
st.caption(f"Alertas con los datos del {fuentes.fecha:%d/%m/%Y}. Esta página **no opera**: solo avisa cuando hay "
           "algo que conviene que hagas vos.")
st.markdown(
    "La app revisa los resultados de las otras secciones y arma **alertas que piden una acción**: una tenencia en "
    "alerta, una noticia negativa fuerte, plata sin invertir, un evento corporativo cercano o un balance flojo. "
    "Cada destinatario elige su **canal** (WhatsApp o Telegram) y recibe **solo lo que eligió** (prioridad, tipo de inversión, empresas y tipo de evento) y "
    "**nunca la misma alerta dos veces** dentro de la ventana anti-spam. Todas las alertas de un envío van en "
    "**un solo mensaje**."
)
st.graphviz_chart("""
digraph {
  rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#f3f4f6", fontname="sans-serif", fontsize=11];
  edge [color="#6b7280"];
  R [label="Resumen"]; N [label="Radar de noticias"]; L [label="Gestor de liquidez"]; B [label="Balances"];
  A [label="Alertas que piden\\nuna acción", fillcolor="#fde68a"];
  F [label="Filtro por destinatario\\n(prioridad, tipo,\\nempresas, evento)"];
  D [label="Anti-spam\\n(¿ya se mandó?)"];
  W [label="WhatsApp\\n(Twilio / Meta / demo)", fillcolor="#bbf7d0"];
  T [label="Telegram\\n(bot / demo)", fillcolor="#bfdbfe"];
  R -> A; N -> A; L -> A; B -> A; A -> F -> D; D -> W; D -> T;
}
""", width="stretch")

NOMBRE_PROVEEDOR = {"twilio": "Twilio", "meta": "WhatsApp Cloud API (Meta)", "telegram": "bot de Telegram"}
e1, e2 = st.columns(2)
for col, canal in ((e1, "whatsapp"), (e2, "telegram")):
    c = CRED[canal]
    if c.demo:
        col.warning(f"**{CANALES[canal]}: modo demo.** {c.motivo} Muestra lo que se mandaría, pero no sale nada "
                    "a internet. Ver *Cómo configurar el envío* al final.")
    else:
        col.success(f"**{CANALES[canal]}: envío activo** por {NOMBRE_PROVEEDOR[c.proveedor]}. Las credenciales "
                    "salen del entorno o de `.env` y no se muestran.")
for a in avisos_datos:
    st.info(a)

if aviso := st.session_state.pop("aviso", None):
    st.toast(aviso, icon="✅")
    st.success(aviso)

# ---------- 1. Destinatarios ----------
st.subheader("1. Destinatarios")
if st.session_state.get("es_ejemplo"):
    st.info("Estos son **destinatarios de ejemplo** (ficticios). Agregá el tuyo; cuando guardes un cambio se crea "
            "`datos/notificaciones/config.json`, que queda fuera de git.")
if dests:
    st.dataframe(pd.DataFrame([{
        "Nombre": d.nombre or "—", "Canal": f"{ICONO_CANAL[d.canal]} {CANALES[d.canal]}", "Destino": d.enmascarado,
        "Estado": "✅ activo" if d.activo else "⏸️ pausado",
        "Prioridades": ", ".join(PRIORIDADES[p].split(" ", 1)[1] for p in d.prioridades) or "ninguna",
        "Empresas": ", ".join(d.tickers) or "todas",
        "Alertas hoy": len(filtrar(alertas, d)),
    } for d in dests]), hide_index=True, width="stretch")
    st.caption("Los números y chats se muestran tapados. El archivo local tiene el dato completo; el registro de "
               "envíos guarda solo un hash.")
else:
    st.info("Todavía no hay destinatarios. Agregá uno abajo.")


def agregar(canal: str, destino: str, nombre: str) -> None:
    n, error = validar_destino(canal, destino)
    if error:
        st.error(error)
        return
    nuevo = Destinatario(n, nombre.strip()[:60], canal=canal)
    if any(x.clave == nuevo.clave for x in dests):
        st.warning("Ese destinatario ya está cargado.")
        return
    if st.session_state.get("es_ejemplo"):
        dests.clear()  # el primer destinatario real reemplaza a los de ejemplo
    dests.append(nuevo)
    persistir()
    avisar(f"Agregado {nuevo.enmascarado} ({CANALES[canal]}).")
    st.rerun()


c_alta, c_baja = st.columns(2)
with c_alta:
    st.markdown("**Agregar un destinatario**")
    canal = st.segmented_control("Canal", list(CANALES), format_func=lambda c: f"{ICONO_CANAL[c]} {CANALES[c]}",
                                 default="whatsapp", key="canal_alta") or "whatsapp"
    with st.form("alta"):
        nombre = st.text_input("Nombre (opcional)", max_chars=60, placeholder="Ej.: mi celular")
        if canal == "whatsapp":
            destino = st.text_input("Número con código de país", placeholder="+54 9 11 1234 5678",
                                    help="Formato E.164: +, código de país y número. En Argentina va el 9 y sin el 15.")
        else:
            destino = st.text_input("chat_id de Telegram", placeholder="123456789",
                                    help="Mandale /start a tu bot y tocá «Buscar chats», o pegalo a mano. "
                                         "En un grupo empieza con -. Un canal público se escribe como @nombre.")
        if st.form_submit_button("Agregar", type="primary"):
            agregar(canal, destino, nombre)
    if canal == "telegram":
        tg = CRED["telegram"]
        if st.button("🔎 Buscar chats que le escribieron al bot", disabled=tg.demo, width="stretch",
                     help="Necesita TELEGRAM_BOT_TOKEN." if tg.demo else "Lee getUpdates del bot (últimas 24 h)."):
            chats, error = buscar_chats(tg)
            st.session_state.chats_tg = chats
            if error:
                st.error(error)
            elif not chats:
                st.info("No encontré chats. Abrí el bot en Telegram, mandale /start y volvé a buscar. "
                        "Telegram guarda esos mensajes unas 24 horas.")
        for ch in st.session_state.get("chats_tg", []):
            ya = any(x.canal == "telegram" and x.numero == ch.chat_id for x in dests)
            fila = st.columns([3, 1])
            fila[0].markdown(f"**{html.escape(ch.nombre) or 'Sin nombre'}** · {ch.tipo} · `{ch.chat_id}`")
            if fila[1].button("Ya está" if ya else "Agregar", key=f"tg_{ch.chat_id}", disabled=ya):
                agregar("telegram", ch.chat_id, ch.nombre)
        if tg.demo:
            st.caption("Sin token del bot no se pueden buscar chats: pegá el chat_id a mano (en demo no se envía nada).")
with c_baja:
    if dests:
        with st.form("baja"):
            st.markdown("**Quitar un destinatario**")
            quitar = st.selectbox("Destinatario", range(len(dests)), format_func=lambda i: etiqueta(dests[i]))
            if st.form_submit_button("Quitar"):
                for r in REGISTROS.values():
                    r.olvidar(dests[quitar].clave)
                avisar(f"Quitado {dests.pop(quitar).enmascarado}.")
                persistir()
                st.rerun()

if not dests:
    st.stop()

# ---------- 2. Preferencias ----------
st.subheader("2. Qué recibe cada destinatario")
i = st.selectbox("Destinatario", range(len(dests)), format_func=lambda k: etiqueta(dests[k]), key="pref_numero")
d = dests[i]
tickers_cartera = sorted({t for a in alertas for t in a.ticker.split(", ") if t} | set(fuentes.tipos) | set(d.tickers))
with st.form(f"prefs_{d.clave}"):
    activo = st.toggle("Recibir notificaciones", value=d.activo)
    st.caption(f"Canal: {ICONO_CANAL[d.canal]} **{CANALES[d.canal]}**. Para usar el otro canal, agregá un "
               "destinatario nuevo: un número de WhatsApp y un chat de Telegram son datos distintos.")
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
    st.warning("Con alguna lista vacía, este destinatario no recibe ninguna alerta.")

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
        "Para este destinatario": "✅" if d.quiere(a) else "—",
    } for a in alertas])
    st.markdown("**Alertas por tipo de evento y prioridad**")
    st.altair_chart(alt.Chart(df).mark_bar(size=22).encode(
        y=alt.Y("Evento:N", title=None, sort=list(EVENTOS.values()),
                axis=alt.Axis(labelOverlap=False, labelLimit=220)),
        x=alt.X("count():Q", title="Cantidad de alertas", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("Prioridad:N", scale=COLOR_PRIORIDAD, legend=alt.Legend(orient="top")),
        order=alt.Order("Orden:Q"), tooltip=["Evento", "Prioridad", "count():Q"],
    ).properties(height=alt.Step(34)), width="stretch")
    st.caption(f"La columna *Para este destinatario* marca las que recibiría **{etiqueta(d)}** con sus preferencias.")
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
cred, registro = cred_de(d), registro_de(d)
nuevas = registro.nuevas(d.clave, suyas, momento, dias_repetir)
repetidas = len(suyas) - len(nuevas)
st.markdown(f"A **{etiqueta(d)}** le corresponden **{len(suyas)}** alertas: **{len(nuevas)} nuevas** y "
            f"**{repetidas} ya enviadas** en los últimos {dias_repetir} días (esas no se repiten).")

v1, v2 = st.columns([3, 2])
with v1:
    if nuevas:
        texto = armar_mensaje(nuevas, momento, url_app)
        st.html(burbuja(texto, d.canal))
        st.caption(f"Así se ve en {CANALES[d.canal]}. {len(texto)} caracteres. Si no entra todo, el mensaje lo "
                   "dice y manda a la app.")
    else:
        st.info("No hay alertas nuevas para este destinatario: no se mandaría nada.")
with v2:
    sufijo = " (demo)" if cred.demo else ""
    if st.button(f"Enviar alertas nuevas por {CANALES[d.canal]}{sufijo}", type="primary",
                 disabled=not (nuevas and d.activo), width="stretch"):
        r = mandar(d, armar_mensaje(nuevas, momento, url_app))
        if r.ok:
            registro.marcar(d.clave, nuevas, momento)
            avisar(r.detalle + (" Quedaron registradas como enviadas (registro de demo)." if r.demo else ""))
            st.rerun()
        else:
            st.error(r.detalle)
    if not d.activo:
        st.caption("Este destinatario está pausado.")
    if st.button("Enviar a todos los destinatarios activos", width="stretch",
                 help="Cada uno por su canal. Un canal sin credenciales queda en demo."):
        for x in dests:
            rx = registro_de(x)
            nx = rx.nuevas(x.clave, filtrar(alertas, x), momento, dias_repetir)
            if not x.activo or not nx:
                st.write(f"⏭️ {etiqueta(x)}: nada nuevo.")
                continue
            r = mandar(x, armar_mensaje(nx, momento, url_app))
            if r.ok:
                rx.marcar(x.clave, nx, momento)
            st.write(("✅ " if r.ok else "❌ ") + r.detalle)
    if st.button(f"Mandar mensaje de prueba{sufijo}", width="stretch"):
        r = mandar(d, mensaje_prueba(momento))
        (st.success if r.ok else st.error)(r.detalle)
        if r.demo:
            st.html(burbuja(mensaje_prueba(momento), d.canal))
    if repetidas and st.button("Olvidar los envíos a este destinatario", width="stretch",
                               help="Borra el registro anti-spam de este destinatario: las alertas vuelven a ser nuevas."):
        registro.olvidar(d.clave)
        st.rerun()

# ---------- 5. Envío automático ----------
st.subheader("5. Envío automático")
st.markdown(
    "Sin abrir la app, el script `enviar_alertas.py` hace lo mismo que **Enviar a todos los destinatarios activos**: "
    "calcula las alertas, filtra por destinatario y manda **solo las nuevas** (con el mismo anti-spam). En Windows lo "
    "corre el **Programador de tareas** cada 30 minutos (se puede cambiar)."
)
estado = leer_estado(Rutas(RAIZ))
tarea = tarea_windows()
a1, a2, a3 = st.columns(3)
if tarea is None:
    a1.metric("Tarea programada", "—", "solo se ve en Windows", delta_color="off", delta_arrow="off")
elif tarea["existe"]:
    a1.metric("Tarea programada", "✅ Activa", f"próxima: {tarea.get('proxima') or '?'}", delta_color="off",
              delta_arrow="off")
else:
    a1.metric("Tarea programada", "⏸️ No programada", "ver cómo activarla abajo", delta_color="off", delta_arrow="off")
if estado:
    inicio = datetime.fromisoformat(estado["inicio"])
    minutos = max(0, int((momento - inicio).total_seconds() // 60))
    hace = f"hace {minutos} min" if minutos < 120 else f"hace {minutos // 60} h"
    a2.metric("Última corrida", f"{inicio:%d/%m %H:%M}", hace, delta_color="off", delta_arrow="off")
    texto_codigo = {0: "✅ Bien", 1: "⚠️ Falló algún envío", 2: "❌ No pudo correr"}.get(estado.get("codigo"), "?")
    enviados = sum(x["estado"] in ("enviado", "demo") for x in estado.get("destinos", []))
    a3.metric("Resultado", texto_codigo, f"{enviados} destinatarios con mensaje", delta_color="off", delta_arrow="off")
    intervalo = estado.get("intervalo_min")
    if intervalo and minutos > 2 * intervalo + 5:
        st.warning(f"La última corrida fue {hace} y la tarea corre cada {intervalo} min: puede estar detenida "
                   "(por ejemplo, si la computadora estuvo apagada o sin sesión abierta).")
    if estado.get("error"):
        st.error(estado["error"])
    if estado.get("destinos"):
        nombres = {"enviado": "✅ enviado", "demo": "🧪 demo", "nada_nuevo": "— nada nuevo", "pausado": "⏸️ pausado",
                   "error": "❌ error"}
        st.dataframe(pd.DataFrame([{
            "Canal": f"{ICONO_CANAL.get(x['canal'], '')} {CANALES.get(x['canal'], x['canal'])}", "Destino": x["destino"],
            "Alertas nuevas": x["alertas"], "Resultado": nombres.get(x["estado"], x["estado"]),
            "Detalle": x["detalle"] if x["estado"] == "error" else "",
        } for x in estado["destinos"]]), hide_index=True, width="stretch")
else:
    a2.metric("Última corrida", "nunca", "", delta_color="off", delta_arrow="off")
    a3.metric("Resultado", "—", "", delta_color="off", delta_arrow="off")

st.info(f"**Las alertas solo cambian cuando hay un snapshot nuevo.** Hoy se usan datos del "
        f"{fuentes.fecha:%d/%m/%Y}. Si nadie saca un snapshot nuevo, el envío automático no tiene nada nuevo para "
        "mandar (y el anti-spam evita repetir lo de siempre).")
with st.expander("Cómo activarlo o quitarlo"):
    st.markdown(f"""
1. Guardá al menos un destinatario en esta página (el ejemplo del repo nunca se usa para enviar).
2. Probá una corrida a mano, desde la carpeta del proyecto:
   ```
   .venv\\Scripts\\python enviar_alertas.py --demo
   ```
3. Programala (doble clic en `scripts\\programar_alertas.bat`, o en PowerShell):
   ```
   powershell -ExecutionPolicy Bypass -File scripts\\programar_alertas.ps1 -Minutos 30
   ```
   Crea la tarea **{NOMBRE_TAREA}**, que corre con tu usuario mientras tenés la sesión de Windows abierta.
4. Para quitarla: `scripts\\programar_alertas.bat quitar`.

El detalle de cada corrida queda en `datos/notificaciones/envio_automatico.log`, sin números ni tokens.
Los umbrales del envío automático son los de fábrica (los de la barra lateral no se guardan).
""")

# ---------- 6. Configuración ----------
with st.expander("Cómo configurar el envío (Telegram, Twilio o Meta)"):
    st.markdown("""
Copiá `.env.example` a `.env` (está en `.gitignore`), completá el canal que quieras usar y reiniciá la app.
Podés usar Telegram y WhatsApp a la vez: cada destinatario usa su canal.

**Telegram (gratis y sin aprobación previa)**
1. En Telegram, abrí **@BotFather**, mandá `/newbot` y elegí un nombre. BotFather te da un **token**
   (algo como `123456789:AA...`). Ponelo en `TELEGRAM_BOT_TOKEN`.
2. Cada persona que quiera recibir tiene que **abrir el bot y mandarle /start**. Un bot no puede escribirle
   primero a nadie.
3. En esta página elegí *Telegram*, tocá **Buscar chats que le escribieron al bot** y agregá el chat. La app lee
   `getUpdates`, que guarda los mensajes unas 24 horas y no anda si el bot tiene un webhook. También podés pegar
   el `chat_id` a mano. Para un grupo, agregá el bot al grupo: el `chat_id` empieza con `-`.
4. El token da control total del bot: no lo compartas. Si se filtra, pedí uno nuevo con `/revoke` en BotFather.

**WhatsApp, opción 1: sandbox de Twilio (lo más rápido para probar)**
1. Creá una cuenta en Twilio y abrí *Messaging → Try it out → Send a WhatsApp message*.
2. **Cada número que quiera recibir** tiene que unirse al sandbox: desde ese WhatsApp, mandá el mensaje
   `join <tu-código>` al número del sandbox (+1 415 523 8886). El código lo muestra la consola de Twilio.
   Un número que no se unió no recibe nada y Twilio devuelve un error.
3. Poné `TWILIO_ACCOUNT_SID` y `TWILIO_AUTH_TOKEN` en `.env`. `TWILIO_WHATSAPP_FROM` ya viene con el número del sandbox.
4. WhatsApp deja mandar mensajes libres solo dentro de las **24 horas** desde el último mensaje del usuario. Para
   probar, mandá cualquier mensaje al sandbox antes. La unión al sandbox también vence después de un tiempo:
   si deja de llegar, volvé a mandar `join <tu-código>`.

**WhatsApp, opción 2: WhatsApp Cloud API de Meta**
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
