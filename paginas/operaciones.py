"""Página de operaciones con el agente (la abre app.py).

Arma pedidos de orden (manuales o desde las recomendaciones) y los controla con límites fijos. Con **Enviar al
agente** se los pasa a Claude Code (`claude -p`, ver operaciones/agente_cli.py), que valida con el MCP de IOL; cada
orden se ejecuta recién cuando el usuario toca **Confirmar y ejecutar**. Sin Claude Code, genera el prompt para copiar.
La app nunca habla directo con la API de IOL ni guarda credenciales.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from notificaciones.datos import cargar_fuentes
from cartera.real import real_activa
from operaciones import agente_cli
from operaciones.agente import (HORAS_REEJECUCION, Registro, armar_pedido, armar_prompt, ejecutadas_recientes,
                                es_solo_lectura, leer_resultado, texto_modo_mcp, ultimo_modo_mcp)
from operaciones.datos import cargar_permitidos
from operaciones.ordenes import (OPERACIONES, PLAZOS, TIPOS_ORDEN, USA_PLATA, Limites, Orden, limpiar, pesos,
                                 validar_orden, validar_pedido)
from operaciones.recomendaciones import ConfigRecomendaciones, recomendar

RAIZ = Path(__file__).parent.parent
DATOS = RAIZ / "datos"
BA = ZoneInfo("America/Argentina/Buenos_Aires")
PRIORIDAD = {"alta": "🔴 Alta", "media": "🟠 Media", "baja": "🟢 Baja"}
registro = Registro(DATOS / "operaciones" / "registro.jsonl")


def ahora() -> datetime:
    return datetime.now(BA).replace(tzinfo=None)


def describir(o: Orden) -> str:
    if o.operacion == "caucion":
        return f"Caución colocadora a {o.dias} día(s) por {pesos(o.monto or 0)}"
    if o.operacion == "fci_suscripcion":
        return f"Suscribir {pesos(o.monto or 0)} en {o.activo}"
    if o.operacion == "fci_rescate":
        return f"Rescatar {'todo' if not o.cantidad else f'{o.cantidad:g} cuotapartes'} de {o.activo}"
    cuanto = f"{o.cantidad:g}" if o.cantidad else pesos(o.monto or 0)
    precio = f" a {pesos(o.precio_limite)}" if o.tipo_orden == "limit" and o.precio_limite else " a mercado"
    return f"{'Comprar' if o.operacion == 'compra' else 'Vender'} {cuanto} {o.activo}{precio} ({o.plazo.upper()})"


def agregar(o: Orden) -> None:
    o.normalizar()
    if any(x.id == o.id for x in st.session_state.pedido):
        st.session_state.aviso_op = ("warning", f"{o.id} ya está en el pedido.")
    elif o.id in ejecutadas_recientes(registro.leer(), ahora()):
        st.session_state.aviso_op = ("warning", f"{o.id} ({describir(o)}) ya se ejecutó en las últimas "
                                     f"{HORAS_REEJECUCION} horas: no la agrego para no repetirla. Si querés "
                                     "repetirla a propósito, cambiá el monto o la cantidad.")
    else:
        st.session_state.pedido.append(o)
        st.session_state.aviso_op = ("success", f"Agregada al pedido: {describir(o)}.")


if "pedido" not in st.session_state:
    st.session_state.pedido = []
pedido: list[Orden] = st.session_state.pedido

# ---------- Datos ----------
hechas_al_cargar = ejecutadas_recientes(registro.leer(), ahora())   # órdenes ya ejecutadas (no se repiten)
real = real_activa(st.session_state)
fuentes, avisos_datos = cargar_fuentes(DATOS, real=real)
perm, saldo, cartera_ejemplo, avisos_perm = cargar_permitidos(DATOS, fuentes, real)

# ---------- Barra lateral: límites ----------
st.sidebar.header("1. Límites de cada pedido")
tope = st.sidebar.number_input("Tope por operación ($)", 10_000, 50_000_000, 5_000_000, 100_000,
                               help="Ninguna orden puede mover más que esto.")
reserva = st.sidebar.number_input("Reserva mínima ($)", 0, 50_000_000, 500_000, 100_000,
                                  help="Pesos que nunca se usan, ni en modo autónomo.")
max_ordenes = st.sidebar.slider("Máximo de órdenes por pedido", 1, 10, 5)
desvio = st.sidebar.slider("Precio límite: desvío máximo contra el último precio", 0.01, 0.20, 0.05, 0.01,
                           format="%.2f", help="0,05 = 5%. Si el precio límite se aleja más, la orden se frena.")
st.sidebar.header("2. Recomendaciones")
parte_venta = st.sidebar.slider("Vender qué parte de una tenencia floja", 0.05, 1.0, 0.25, 0.05, format="%.2f")
parte_compra = st.sidebar.slider("Comprar con qué parte del saldo libre", 0.01, 0.5, 0.10, 0.01, format="%.2f")
lim = Limites(float(tope), float(reserva), max_ordenes, desvio)
cfg_rec = ConfigRecomendaciones(parte_a_vender=parte_venta, parte_saldo_compra=parte_compra)
recs = recomendar(fuentes, perm, saldo, lim, cfg_rec, cartera_ejemplo)

# ---------- Encabezado ----------
st.title("🤖 Operar con el agente")
st.caption(f"Datos del {fuentes.fecha:%d/%m/%Y}. Saldo en pesos (T0) del snapshot: **{pesos(saldo)}**.")
st.markdown(
    "Esta sección arma **pedidos de orden** para que Claude los valide y los ejecute con el **MCP de IOL**. "
    "La app arma el pedido, le aplica los controles de seguridad y, con **Enviar al agente**, se lo pasa a "
    "**Claude Code** en esta compu. El agente valida cada orden con `validate_*` y la app te muestra el resultado. "
    "Tocás **Confirmar y ejecutar** en cada orden que quieras, y recién ahí el agente la ejecuta. Todo queda en el "
    "registro. Si esta compu no tiene Claude Code, la app te da el prompt para pegarlo a mano.")
st.graphviz_chart("""
digraph {
  rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#f3f4f6", fontname="sans-serif", fontsize=11];
  edge [color="#6b7280", fontname="sans-serif", fontsize=9];
  M [label="Orden manual"]; R [label="Recomendaciones\\n(resumen, radar,\\nbalances, liquidez)"];
  P [label="Pedido + controles\\n(tope, reserva, lista\\nde permitidos)", fillcolor="#fde68a"];
  C [label="Claude + MCP IOL\\nvalidate_*", fillcolor="#bfdbfe"];
  U [label="¿Confirmás\\nesta orden?", shape=diamond, fillcolor="#fecaca"];
  E [label="place_order /\\nsubscribe_fci /\\nplace_caucion", fillcolor="#bbf7d0"];
  G [label="Registro"];
  M -> P; R -> P; P -> C [label="Enviar al agente\\n(claude -p)"]; C -> U [label="validación"]; U -> E [label="Confirmar"]; U -> G [label="no"]; E -> G;
}
""", width="stretch")
tipo_modo, texto_modo = texto_modo_mcp(*ultimo_modo_mcp(registro.leer()))
getattr(st, tipo_modo)(texto_modo)
for a in avisos_datos + avisos_perm:
    st.warning(a)
# Lugar fijo para el aviso: así el layout no cambia cuando aparece y las pestañas no vuelven solas a la primera.
aviso_slot = st.empty()
if "aviso_op" in st.session_state:
    tipo, texto = st.session_state.pop("aviso_op")
    getattr(aviso_slot, tipo)(texto)

PESTANAS = ["1. Pedir una operación", "2. Recomendaciones", "3. Que el agente opere solo"]
try:   # Streamlit nuevo: la pestaña elegida queda guardada y no vuelve sola a la primera.
    tab_manual, tab_rec, tab_auto = st.tabs(PESTANAS, key="op_pestana")
except TypeError:   # Streamlit sin `key` en st.tabs: alcanza con el layout estable de arriba.
    tab_manual, tab_rec, tab_auto = st.tabs(PESTANAS)

# ---------- 1. Orden manual ----------
with tab_manual:
    st.markdown("Elegí la operación y el activo. Solo se pueden operar los activos de la **lista de permitidos**: "
                "las tenencias de la cartera y los FCI money market que IOL deja operar. La caución es colocadora "
                "(prestás pesos), de 1 a 3 días.")
    operacion = st.selectbox("Operación", list(OPERACIONES), format_func=OPERACIONES.get)
    with st.form("orden_manual", clear_on_submit=False):
        c1, c2, c3 = st.columns(3)
        o = Orden(operacion, "")
        if operacion in ("compra", "venta"):
            tickers = sorted(perm.tickers)
            o.activo = c1.selectbox("Activo", tickers, format_func=lambda t: f"{t} · {perm.tickers[t]['descripcion']}"
                                    + (" (bloqueado)" if t in perm.bloqueados else ""))
            info = perm.tickers.get(o.activo, {})
            o.precio_ref = info.get("precio")
            por = c2.radio("Por", ["Cantidad", "Monto en pesos"], horizontal=True,
                           help="IOL pide que una compra a mercado sea por monto en pesos.")
            valor = c3.number_input("Cantidad o monto", min_value=0.0, step=1.0)
            o.cantidad, o.monto = (valor or None, None) if por == "Cantidad" else (None, valor or None)
            o.tipo_orden = c1.selectbox("Tipo de orden", list(TIPOS_ORDEN), format_func=TIPOS_ORDEN.get)
            o.precio_limite = c2.number_input("Precio límite ($)", min_value=0.0, value=float(o.precio_ref or 0),
                                              help="Solo cuenta en una orden con precio límite.") or None
            o.plazo = c3.selectbox("Plazo", list(PLAZOS), format_func=PLAZOS.get)
            st.caption(f"Último precio del snapshot: {pesos(o.precio_ref) if o.precio_ref else 'sin dato'}. "
                       f"En cartera: {info.get('cantidad', 0):g}.")
        elif operacion == "caucion":
            o.activo = "CAUCION"
            o.monto = c1.number_input("Monto ($)", min_value=0.0, step=100_000.0) or None
            o.dias = c2.selectbox("Días", [1, 2, 3])
        else:
            o.activo = c1.selectbox("FCI money market", sorted(perm.fcis))
            if operacion == "fci_suscripcion":
                o.monto = c2.number_input("Monto ($)", min_value=0.0, step=100_000.0) or None
            else:
                o.cantidad = c2.number_input("Cuotapartes (0 = todo)", min_value=0.0) or None
        o.motivo = limpiar(st.text_input("¿Por qué? (opcional, tus palabras)", max_chars=140,
                                         help="Va como 'rationale' al MCP. Sin nombres ni números de cuenta."), 140)
        if st.form_submit_button("Agregar al pedido", type="primary"):
            errores = validar_orden(o.normalizar(), perm, lim)
            if errores:
                st.error("No se puede agregar:\n\n- " + "\n- ".join(errores))
            else:
                agregar(o)
                st.rerun()

# ---------- 2. Recomendaciones ----------
with tab_rec:
    st.markdown(
        "Estas operaciones salen de **reglas fijas** sobre los resultados de las otras secciones. No son un consejo "
        "de inversión: son un punto de partida que vos revisás. Cada una tiene el link a la sección en la que se basa.")
    with st.expander("Cómo se arman"):
        st.markdown(
            f"- **Plata quieta:** si el gestor de liquidez tiene propuesta, invertir ese monto (con tope y reserva).\n"
            f"- **Vender una parte** ({parte_venta:.0%}) de una tenencia si su puntaje total es "
            f"{cfg_rec.reducir_si_total:+.2f} o peor **y** al menos {cfg_rec.negativos_minimos} fuentes (noticias, "
            "balance, precio) dan negativo.\n"
            f"- **Comprar un poco más** ({parte_compra:.0%} del saldo libre) si el puntaje total es "
            f"{cfg_rec.comprar_si_total:+.2f} o mejor, el balance da {cfg_rec.balance_minimo_compra:+.2f} o mejor y "
            "ninguna fuente da negativo.\n"
            "- **No operar** un activo con precio dudoso (el precio local no coincide con el del exterior).\n\n"
            "Del radar solo se usan números (puntaje, cantidad de notas, alerta), **nunca el texto de una noticia**. "
            "Así un texto de la web no llega al agente que opera.")
        st.latex(r"\text{vender si } S_t \le -0{,}15 \;\wedge\; \#\{k : s_{t,k} < 0\} \ge 2 \qquad "
                 r"\text{comprar si } S_t \ge 0{,}40 \;\wedge\; s_{t,\text{balance}} \ge 0{,}5 \;\wedge\; "
                 r"\forall k:\ s_{t,k} \ge 0")
    if not recs:
        st.success("Hoy no hay recomendaciones con estas reglas.")
    for i, r in enumerate(recs):
        with st.container(border=True):
            a, b = st.columns([4, 1])
            a.markdown(f"**{'👀 Seguimiento' if r.orden is None else PRIORIDAD[r.prioridad]} · {r.titulo}**")
            a.markdown("\n".join(f"- {m}" for m in r.motivos))
            for av in r.avisos:
                a.caption(f"⚠️ {av}")
            cols = a.columns(len(r.links))
            for col, (pag, nombre) in zip(cols, r.links):
                col.page_link(pag, label=f"Ver en {nombre}", icon="➡️")
            if r.orden is None:
                b.caption("Sin operación: no está en tu cartera.")
                continue
            ya = any(x.id == r.orden.id for x in pedido)
            hecha = r.orden.id in hechas_al_cargar
            etiqueta_boton = "✓ Ejecutada hoy" if hecha else "✓ En el pedido" if ya else "Agregar al pedido"
            if b.button(etiqueta_boton, key=f"rec_{i}", disabled=ya or hecha, width="stretch"):
                agregar(r.orden)
                st.rerun()
            b.caption(f"`{r.orden.id}` · {r.orden.herramienta}")
    for t, motivo in sorted(perm.bloqueados.items()):
        st.error(f"**No operar {t}:** {motivo}")
        st.page_link("paginas/balances.py", label="Ver en Análisis de balances", icon="➡️")

# ---------- 3. Modo autónomo ----------
with tab_auto:
    st.error(
        "**Dejar que el agente opere solo es peligroso.** Leé esto antes de prenderlo:\n\n"
        "- **Ejecuta sin preguntarte cada orden.** Si una regla o un dato está mal, la orden sale igual.\n"
        "- **Los datos pueden estar viejos.** Las recomendaciones usan snapshots; el precio puede haber cambiado.\n"
        "- **Un error de precio cuesta plata.** Por ejemplo, un ratio de CEDEAR mal cargado o un precio dudoso.\n"
        "- **Un texto malicioso podría intentar dar órdenes** (prompt injection). Por eso el agente que opera no lee "
        "noticias, pero ninguna defensa es perfecta.\n"
        "- **Una orden ejecutada no se deshace:** para salir hay que hacer la operación contraria, con su costo.\n"
        "- **No es asesoramiento financiero.** Las reglas son simples y no conocen tu situación.")
    st.markdown("El modo autónomo viene **apagado**. Si lo prendés, el agente puede ejecutar sin preguntarte, pero "
                "**solo** dentro de estos límites, y sigue validando cada orden primero:")
    a1, a2 = st.columns(2)
    auto_total = a1.number_input("Tope del pedido completo ($)", 10_000, 50_000_000, 1_000_000, 100_000)
    auto_ordenes = a2.slider("Máximo de órdenes", 1, 5, 2)
    auto_ops = a1.multiselect("Operaciones que puede hacer solo", list(OPERACIONES), ["caucion", "fci_suscripcion"],
                              format_func=OPERACIONES.get,
                              help="Por defecto, solo poner plata quieta a rendir (caución y money market).")
    auto_prio = a2.multiselect("Recomendaciones de prioridad", list(PRIORIDAD), ["alta"], format_func=PRIORIDAD.get)
    st.caption("Ojo: suscribir un FCI pide aceptar su reglamento (DDJJ) la primera vez. El agente nunca lo acepta "
               "solo, así que esa orden queda pendiente hasta que lo aceptes vos.")
    acepto = st.checkbox("Leí los riesgos y acepto que el agente ejecute órdenes sin pedirme confirmación, "
                         "dentro de estos límites.")
    autonomo = st.toggle("Prender el modo autónomo", value=False, disabled=not acepto)
    if autonomo and acepto:
        lim.monto_total_max, lim.max_ordenes = float(auto_total), auto_ordenes
        lim.operaciones_permitidas = auto_ops
        st.warning("**Modo autónomo prendido.** El prompt que se genere abajo le permite a Claude ejecutar sin "
                   "preguntarte, dentro de estos límites. Si el MCP sigue en solo lectura, igual solo va a validar.")
        # Las recomendaciones se rearman con el tope del modo autónomo, así entran en el pedido.
        lim_auto = Limites(min(float(tope), float(auto_total)), float(reserva), auto_ordenes, desvio)
        aptas = [r for r in recomendar(fuentes, perm, saldo, lim_auto, cfg_rec, cartera_ejemplo)
                 if r.orden and r.prioridad in auto_prio and r.orden.operacion in auto_ops]
        st.caption(f"{len(aptas)} recomendación(es) entran en estos límites.")
        if st.button("Agregar al pedido las recomendaciones que entran", disabled=not aptas):
            for r in aptas[:auto_ordenes]:
                agregar(r.orden)
            st.rerun()
    else:
        autonomo = False


ICONO = {"validada": "✅", "ejecutada": "🟢", "rechazada": "❌", "no_ejecutada": "⏸️", "pendiente_confirmacion": "🔗"}


def anotar_resultados(id_pedido: str, paso: str, resp: agente_cli.Respuesta) -> None:
    """Al registro: estado y mensaje de cada orden. Sin links de confirmación ni validation_id."""
    registro.anotar("resultado", {"pedido": id_pedido, "paso": paso, "modo_mcp": resp.modo_mcp,
                                  "resultados": [{k: r[k] for k in ("id", "estado", "mensaje")} for r in resp.resultados]},
                    ahora())


def actualizar(val: dict, resp: agente_cli.Respuesta) -> None:
    nuevos = {r["id"]: r for r in resp.resultados}
    val["resp"].resultados = [nuevos.get(r["id"], r) for r in val["resp"].resultados]
    val["resp"].modo_mcp = resp.modo_mcp or val["resp"].modo_mcp


def solo_lectura(modo: str) -> bool:
    return es_solo_lectura(modo)


def ya_ejecutadas() -> set[str]:
    return ejecutadas_recientes(registro.leer(), ahora())


def ejecutar_una(o: dict, ped: dict, paso: str, ddjj_aceptada: bool = False) -> agente_cli.Respuesta:
    """Ejecuta UNA orden con el agente, salvo que ya se haya ejecutado. Si queda ejecutada, sale del carrito."""
    if o["id"] in ya_ejecutadas():
        r2 = agente_cli.Respuesta([{"id": o["id"], "estado": "no_ejecutada",
                                    "mensaje": f"No la mandé: {o['id']} ya figura como ejecutada en el registro "
                                               f"(últimas {HORAS_REEJECUCION} horas)."}])
    else:
        try:
            r2 = agente_cli.ejecutar(o, ped["pedido"], cwd=RAIZ, ddjj_aceptada=ddjj_aceptada)
        except agente_cli.AgenteNoDisponible as e:
            r2 = agente_cli.Respuesta([{"id": o["id"], "estado": "no_ejecutada", "mensaje": str(e)[:300]}])
        anotar_resultados(ped["pedido"], paso, r2)
    actualizar(st.session_state.validacion, r2)
    quitar_ejecutadas(r2)
    return r2


def quitar_ejecutadas(resp: agente_cli.Respuesta) -> None:
    """Saca del carrito las órdenes ejecutadas: quedan solo en el registro."""
    hechas = {r["id"] for r in resp.resultados if r["estado"] == "ejecutada"}
    if hechas:
        st.session_state.refrescar_cartera = True   # app.py vuelve a leer get_portfolio en el próximo rerun
        st.session_state.pedido[:] = [x for x in st.session_state.pedido if x.id not in hechas]
        st.session_state.aviso_op = ("success", f"Ejecutada{'s' if len(hechas) > 1 else ''} y fuera del pedido: "
                                     f"{', '.join(sorted(hechas))}. Quedan en el registro.")


def ejecutar_autonomo(ped: dict, resp: agente_cli.Respuesta) -> None:
    """Modo autónomo: ejecuta las órdenes validadas, una por vez. Si fallan dos, para."""
    if solo_lectura(resp.modo_mcp):
        return
    fallas = 0
    ordenes = {o["id"]: o for o in ped["ordenes"]}
    for r in [r for r in resp.resultados if r["estado"] == "validada"]:
        if fallas >= 2:
            break
        r2 = ejecutar_una(ordenes[r["id"]], ped, "ejecucion_autonoma")
        fallas += r2.resultados[0]["estado"] != "ejecutada"


def mostrar_validacion(val: dict) -> None:
    ped, resp = val["pedido"], val["resp"]
    ordenes = {o["id"]: o for o in ped["ordenes"]}
    st.markdown(f"**Respuesta del agente · pedido `{ped['pedido']}`** · modo del MCP: `{resp.modo_mcp or 'sin dato'}`"
                + (f" · costo de la llamada: US$ {resp.costo_usd:.3f}" if resp.costo_usd else ""))
    for a in resp.avisos:
        st.warning(a)
    lectura = solo_lectura(resp.modo_mcp)
    if lectura:
        st.info("El MCP está en **solo lectura**: el agente validó, pero no puede ejecutar. Para ejecutar, cambiá el "
                "modo de acceso del MCP a operación (lo decidís vos) y volvé a enviar el pedido.")
    for r in resp.resultados:
        o = ordenes.get(r["id"], {})
        with st.container(border=True):
            c1, c2 = st.columns([4, 1])
            c1.markdown(f"{ICONO.get(r['estado'], '•')} **{r['id']}** · {o.get('operacion', '')} {o.get('activo', '')}"
                        f" · *{r['estado'].replace('_', ' ')}*")
            c1.caption(r.get("mensaje") or "")
            if r.get("costo_estimado"):
                c1.caption(f"Costo estimado según IOL: {r['costo_estimado']}")
            if r.get("link_confirmacion"):
                c1.link_button("Confirmar en IOL", r["link_confirmacion"])
            if r.get("link_reglamento") and r["estado"] == "pendiente_confirmacion":
                # El agente nunca acepta un reglamento solo: lo lee el usuario y lo acepta acá, para esta orden.
                c1.markdown("IOL pide **leer y aceptar el reglamento del fondo** (DDJJ) antes de operar.")
                c1.link_button("📄 Leer el reglamento", r["link_reglamento"])
                acepto = c1.checkbox("Leí el reglamento y lo acepto para esta orden",
                                     key=f"ddjj_{ped['pedido']}_{r['id']}")
                if lectura:
                    c1.caption("Con el MCP en solo lectura, el agente no puede aceptarlo ni ejecutar la orden.")
                if c2.button("Aceptar y ejecutar", key=f"ejd_{ped['pedido']}_{r['id']}", type="primary",
                             disabled=lectura or not acepto, width="stretch"):
                    registro.anotar("ddjj_aceptada", {"pedido": ped["pedido"], "orden": r["id"],
                                                      "link": r["link_reglamento"]}, ahora())
                    with st.spinner(f"Aceptando el reglamento y ejecutando {r['id']}…"):
                        ejecutar_una(o, ped, "ejecucion_con_ddjj", ddjj_aceptada=True)
                    st.rerun()
            if r["estado"] == "validada" and ped["modo"] != "autonomo":
                if c2.button("Confirmar y ejecutar", key=f"ej_{ped['pedido']}_{r['id']}", type="primary",
                             disabled=lectura, width="stretch"):
                    with st.spinner(f"Ejecutando {r['id']}…"):
                        ejecutar_una(o, ped, "ejecucion")
                    st.rerun()


# ---------- 4. Pedido ----------
st.divider()
st.subheader(f"Tu pedido · modo {'autónomo ⚠️' if autonomo else 'con confirmación'}")
if not pedido:
    st.info("El pedido está vacío. Agregá una orden manual o una recomendación.")
else:
    df = pd.DataFrame([{"id": o.id, "Operación": describir(o), "Origen": o.origen,
                        "Monto estimado": o.monto_estimado, "Valida con": o.herramienta,
                        "Usa pesos": "sí" if o.operacion in USA_PLATA else "no"} for o in pedido])
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"Monto estimado": st.column_config.NumberColumn(format="dollar")})
    q1, q2 = st.columns([3, 1])
    quitar = q1.selectbox("Quitar una orden", range(len(pedido)), format_func=lambda k: f"{pedido[k].id} · "
                          f"{describir(pedido[k])}", label_visibility="collapsed")
    if q2.button("Quitar", width="stretch"):
        pedido.pop(quitar)
        st.rerun()

    # Visual: cuánto usa cada orden contra el tope, y cómo queda el saldo.
    g1, g2 = st.columns(2)
    base = alt.Chart(df).encode(y=alt.Y("id:N", title=None, sort=None))
    barras = base.mark_bar(size=18).encode(
        x=alt.X("Monto estimado:Q", title="Pesos", scale=alt.Scale(domain=[0, max(tope, df["Monto estimado"].max())])),
        color=alt.Color("Usa pesos:N", scale=alt.Scale(domain=["sí", "no"], range=["#2563eb", "#9ca3af"]),
                        legend=alt.Legend(orient="top", title="Usa pesos")),
        tooltip=["id", "Operación", alt.Tooltip("Monto estimado:Q", format=",.0f")])
    regla = alt.Chart(pd.DataFrame({"x": [tope]})).mark_rule(color="#dc2626", strokeDash=[4, 3]).encode(x="x:Q")
    g1.markdown("**Cada orden contra el tope por operación** (línea roja)")
    g1.altair_chart((barras + regla).properties(height=alt.Step(30)), width="stretch")
    usa = float(df.loc[df["Usa pesos"] == "sí", "Monto estimado"].sum())
    partes = pd.DataFrame([
        {"Parte": "Usa el pedido", "Pesos": min(usa, saldo), "o": 0},
        {"Parte": "Reserva mínima", "Pesos": min(reserva, saldo), "o": 1},
        {"Parte": "Queda libre", "Pesos": max(0.0, saldo - usa - reserva), "o": 2}])
    g2.markdown(f"**Cómo queda el saldo de {pesos(saldo)}**")
    g2.altair_chart(alt.Chart(partes).mark_bar(size=40).encode(
        x=alt.X("sum(Pesos):Q", title="Pesos", stack="zero"),
        color=alt.Color("Parte:N", scale=alt.Scale(domain=list(partes["Parte"]),
                                                    range=["#2563eb", "#f59e0b", "#d1d5db"]),
                        legend=alt.Legend(orient="top", title=None)),
        order="o:Q", tooltip=["Parte", alt.Tooltip("Pesos:Q", format=",.0f")]).properties(height=90),
        width="stretch")

    errores = validar_pedido(pedido, perm, lim, saldo)
    errores += [f"{o.id} ({o.activo}) ya se ejecutó: quitala del pedido." for o in pedido if o.id in ya_ejecutadas()]
    if errores:
        st.error("**El pedido no pasa los controles:**\n\n- " + "\n- ".join(errores))
    else:
        st.success("El pedido pasa los controles de la app. Falta que IOL lo valide.")
        hay_cli = agente_cli.binario() is not None
        b1, b2 = st.columns(2)
        enviar = b1.button("🤖 Enviar al agente", type="primary", disabled=not hay_cli, width="stretch",
                           help="Claude Code valida el pedido con el MCP de IOL. No ejecuta nada hasta que confirmes.")
        generar = b2.button("Generar el prompt para copiar", width="stretch",
                            help="Para usar el pedido en otra sesión de Claude, a mano.")
        if not hay_cli:
            st.info("**No encontré Claude Code en esta compu**, así que el envío automático está apagado. Podés usar el "
                    "prompt para copiar, o instalar Claude Code y conectarle el MCP de IOL (ver *Cómo conectar el "
                    "agente*, más abajo).")
        if enviar or generar:
            momento = ahora()
            nuevo = armar_pedido(pedido, lim, autonomo, momento, saldo)
            registro.anotar("pedido", {"pedido": nuevo["pedido"], "modo": nuevo["modo"], "ordenes": nuevo["ordenes"]},
                            momento)
            st.session_state.pop("ultimo_pedido", None)
            st.session_state.pop("validacion", None)
            if generar:
                st.session_state.ultimo_pedido = nuevo
            else:
                try:
                    with st.spinner("El agente está validando el pedido con el MCP de IOL (puede tardar un minuto)…"):
                        resp = agente_cli.validar(nuevo, cwd=RAIZ)
                    st.session_state.validacion = {"pedido": nuevo, "resp": resp}
                    anotar_resultados(nuevo["pedido"], "validacion", resp)
                    if nuevo["modo"] == "autonomo":
                        ejecutar_autonomo(nuevo, resp)
                except agente_cli.AgenteNoDisponible as e:
                    st.session_state.ultimo_pedido = nuevo
                    st.session_state.aviso_op = ("error", f"**No pude hablar con el agente:** {e} Te dejé el prompt "
                                                 "para copiar en una sesión de Claude.")
                st.rerun()


    ped = st.session_state.get("ultimo_pedido")
    if ped and {o["id"] for o in ped["ordenes"]} == {o.id for o in pedido}:
        prompt = armar_prompt(ped)
        st.markdown(f"**Pedido `{ped['pedido']}` listo.** Abrí una **sesión nueva de Claude** con el MCP de IOL "
                    "conectado (no la del radar de noticias) y pegá este texto. Tiene las reglas y el pedido en JSON.")
        st.code(prompt, language="markdown", wrap_lines=True)
        d1, d2 = st.columns(2)
        d1.download_button("Bajar el prompt (.md)", prompt, f"{ped['pedido']}.md", "text/markdown")
        d2.download_button("Bajar solo el pedido (.json)", json.dumps(ped, ensure_ascii=False, indent=2),
                          f"{ped['pedido']}.json", "application/json")

# La respuesta del agente se sigue viendo aunque las órdenes ejecutadas ya hayan salido del carrito.
# Si se agregan órdenes nuevas, hay que volver a enviar el pedido.
val = st.session_state.get("validacion")
if val and {o.id for o in pedido} <= {o["id"] for o in val["pedido"]["ordenes"]}:
    mostrar_validacion(val)

with st.expander("Cómo conectar el agente (Claude Code + MCP de IOL)"):
    st.markdown(
        "El botón **Enviar al agente** ejecuta **Claude Code** en esta compu, sin ventana (`claude -p`). Claude Code "
        "tiene que tener el MCP de IOL agregado y con la sesión de IOL iniciada:\n\n"
        "1. Instalá Claude Code y entrá con tu cuenta: `claude`.\n"
        f"2. Agregá el MCP para todos tus proyectos: `claude mcp add --transport http --scope user {agente_cli.SERVIDOR} "
        "https://mcp.invertironline.com`\n"
        "3. Abrí `claude`, escribí `/mcp`, elegí el MCP y entrá a IOL.\n"
        "4. Volvé acá y tocá **Comprobar conexión**.\n\n"
        "Cada llamada corre **sin herramientas propias** (no lee archivos, no usa la terminal ni la web) y solo puede "
        "usar las herramientas del MCP que necesita ese paso. Detalle en `docs/modulos/operaciones.md`.")
    if st.button("Comprobar conexión"):
        with st.spinner("Consultando Claude Code…"):
            st.session_state.estado_mcp = agente_cli.comprobar_mcp()
    if "estado_mcp" in st.session_state:
        ok, texto = st.session_state.estado_mcp
        (st.success if ok else st.warning)(texto)

# ---------- 5. Resultado y registro ----------
st.divider()
st.subheader("Resultado del agente y registro")
st.markdown("Con **Enviar al agente**, cada resultado se guarda solo. Si usaste el prompt a mano, pegá acá el bloque "
            "JSON que te devolvió Claude. Todo queda en `datos/operaciones/registro.jsonl` (fuera de git).")
with st.form("resultado"):
    texto = st.text_area("Resultado del agente", height=120,
                         placeholder='{"pedido": "ped-...", "resultados": [{"id": "op-...", "estado": "validada", '
                                     '"mensaje": "..."}]}')
    if st.form_submit_button("Guardar resultado"):
        try:
            res = leer_resultado(texto)
            registro.anotar("resultado", {"pedido": limpiar(str(res.get("pedido", "")), 40),
                                          "resultados": [{"id": limpiar(r["id"], 20), "estado": r["estado"],
                                                          "mensaje": limpiar(str(r.get("mensaje", "")), 300)}
                                                         for r in res["resultados"]]}, ahora())
            st.session_state.aviso_op = ("success", f"Guardé {len(res['resultados'])} resultado(s).")
            st.rerun()
        except ValueError as e:
            st.error(f"No pude leer el resultado: {e}")

filas = []
for ev in reversed(registro.leer()):
    if ev.get("evento") == "pedido":
        for o in ev.get("ordenes", []):
            filas.append({"Momento": ev["momento"], "Pedido": ev.get("pedido"), "Evento": f"pedido ({ev.get('modo')})",
                          "Orden": o.get("id"), "Estado": "enviado al agente", "Detalle": o.get("operacion", "") + " "
                          + o.get("activo", "")})
    elif ev.get("evento") == "ddjj_aceptada":
        filas.append({"Momento": ev["momento"], "Pedido": ev.get("pedido"), "Evento": "reglamento aceptado",
                      "Orden": ev.get("orden"), "Estado": "aceptado por el usuario", "Detalle": ev.get("link", "")})
    elif ev.get("evento") == "resultado":
        for r in ev.get("resultados", []):
            filas.append({"Momento": ev["momento"], "Pedido": ev.get("pedido"), "Evento": "resultado" + (f" ({ev['paso']})" if ev.get("paso") else ""),
                          "Orden": r.get("id"), "Estado": r.get("estado"), "Detalle": r.get("mensaje", "")})
if filas:
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
else:
    st.caption("Todavía no hay pedidos en el registro.")

with st.expander("Cómo se hace llegar la orden al agente, y por qué así"):
    st.markdown(
        "- **El MCP lo usa Claude, no la app.** La app arma un pedido en JSON y se lo pasa a Claude Code en esta "
        "compu (`claude -p`). Así no hace falta guardar usuario y contraseña de IOL en la app.\n"
        "- **Cada llamada tiene lo mínimo.** Sin herramientas propias (ni terminal, ni archivos, ni web) y solo con "
        "las herramientas del MCP de ese paso: validar no puede ejecutar, y ejecutar solo tiene las de una orden.\n"
        "- **Cada orden trae la llamada exacta** (`validar_con`): herramienta y argumentos. Claude no tiene que "
        "interpretar texto libre, solo copiar esos argumentos.\n"
        "- **Primero valida, después ejecuta.** `validate_order`, `validate_caucion`, `validate_fci_subscription` y "
        "`validate_fci_redemption` muestran el costo y si IOL acepta la orden. Solo con el `validation_id` se "
        "ejecuta (`place_order`, `place_caucion`, `subscribe_fci`, `redeem_fci`).\n"
        "- **Sesión separada del radar.** El agente que opera nunca lee noticias: recibe solo números ya filtrados.\n"
        "- Detalle en `docs/seguridad.md` y en `prompts/operar_con_agente.md`.")
