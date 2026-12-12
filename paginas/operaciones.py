"""Página de operaciones con el agente (la abre app.py).

Arma pedidos de orden (manuales o desde las recomendaciones), los controla con límites fijos y genera el prompt
para que Claude los valide y ejecute con el MCP de IOL. La app no llama al MCP ni opera.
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
from operaciones.agente import Registro, armar_pedido, armar_prompt, leer_resultado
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
    if any(x.id == o.id for x in st.session_state.pedido):
        st.session_state.aviso_op = ("warning", f"{o.id} ya está en el pedido.")
    else:
        st.session_state.pedido.append(o)
        st.session_state.aviso_op = ("success", f"Agregada al pedido: {describir(o)}.")


if "pedido" not in st.session_state:
    st.session_state.pedido = []
pedido: list[Orden] = st.session_state.pedido

# ---------- Datos ----------
fuentes, avisos_datos = cargar_fuentes(DATOS)
perm, saldo, cartera_ejemplo, avisos_perm = cargar_permitidos(DATOS, fuentes)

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
    "La app no se conecta a IOL: arma el pedido, le aplica los controles de seguridad y te da el texto para "
    "pegar en una sesión de Claude que tenga el MCP. Claude valida cada orden con `validate_*`, te muestra el "
    "costo y **ejecuta solo lo que vos confirmás**, una orden por vez. Después pegás acá el resultado y queda "
    "en el registro.")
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
  M -> P; R -> P; P -> C [label="prompt + JSON"]; C -> U; U -> E [label="sí"]; U -> G [label="no"]; E -> G;
}
""", width="stretch")
st.info("**Estado del MCP:** la cuenta conectada es el **simulador de IOL** y el MCP está en **solo lectura**. "
        "Con ese modo, Claude valida las órdenes y te muestra el resultado, pero no puede ejecutar. Para ejecutar "
        "hay que cambiar el modo de acceso del MCP a operación (lo hacés vos, en IOL o pidiéndoselo a Claude).")
for a in avisos_datos + avisos_perm:
    st.warning(a)
if cartera_ejemplo:
    st.warning("**Cartera de ejemplo:** la cuenta del simulador no tiene posiciones. Las compras, cauciones y FCI se "
               "pueden validar con el saldo real del simulador; las **ventas** las va a rechazar IOL.")
if "aviso_op" in st.session_state:
    tipo, texto = st.session_state.pop("aviso_op")
    getattr(st, tipo)(texto)

tab_manual, tab_rec, tab_auto = st.tabs(["1. Pedir una operación", "2. Recomendaciones", "3. Que el agente opere solo"])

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
            errores = validar_orden(o, perm, lim)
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
            a.markdown(f"**{PRIORIDAD[r.prioridad]} · {r.titulo}**")
            a.markdown("\n".join(f"- {m}" for m in r.motivos))
            for av in r.avisos:
                a.caption(f"⚠️ {av}")
            cols = a.columns(len(r.links))
            for col, (pag, nombre) in zip(cols, r.links):
                col.page_link(pag, label=f"Ver en {nombre}", icon="➡️")
            ya = any(x.id == r.orden.id for x in pedido)
            if b.button("✓ En el pedido" if ya else "Agregar al pedido", key=f"rec_{i}", disabled=ya,
                        width="stretch"):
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
                 if r.prioridad in auto_prio and r.orden.operacion in auto_ops]
        st.caption(f"{len(aptas)} recomendación(es) entran en estos límites.")
        if st.button("Agregar al pedido las recomendaciones que entran", disabled=not aptas):
            for r in aptas[:auto_ordenes]:
                agregar(r.orden)
            st.rerun()
    else:
        autonomo = False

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
    if errores:
        st.error("**El pedido no pasa los controles:**\n\n- " + "\n- ".join(errores))
    else:
        st.success("El pedido pasa los controles de la app. Falta que IOL lo valide.")
        if st.button("Generar el pedido para el agente", type="primary"):
            momento = ahora()
            st.session_state.ultimo_pedido = armar_pedido(pedido, lim, autonomo, momento, saldo)
            registro.anotar("pedido", {"pedido": st.session_state.ultimo_pedido["pedido"],
                                       "modo": st.session_state.ultimo_pedido["modo"],
                                       "ordenes": st.session_state.ultimo_pedido["ordenes"]}, momento)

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

# ---------- 5. Resultado y registro ----------
st.divider()
st.subheader("Resultado del agente y registro")
st.markdown("Cuando Claude termine, te devuelve un bloque JSON con el estado de cada orden. Pegalo acá para que "
            "quede en el registro (`datos/operaciones/registro.jsonl`, fuera de git).")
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
    elif ev.get("evento") == "resultado":
        for r in ev.get("resultados", []):
            filas.append({"Momento": ev["momento"], "Pedido": ev.get("pedido"), "Evento": "resultado",
                          "Orden": r.get("id"), "Estado": r.get("estado"), "Detalle": r.get("mensaje", "")})
if filas:
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
else:
    st.caption("Todavía no hay pedidos en el registro.")

with st.expander("Cómo se hace llegar la orden al agente, y por qué así"):
    st.markdown(
        "- **El MCP lo usa Claude, no la app.** Por eso la app no ejecuta: arma un pedido en JSON y un prompt con "
        "reglas. Así no hace falta guardar usuario y contraseña de IOL en la app.\n"
        "- **Cada orden trae la llamada exacta** (`validar_con`): herramienta y argumentos. Claude no tiene que "
        "interpretar texto libre, solo copiar esos argumentos.\n"
        "- **Primero valida, después ejecuta.** `validate_order`, `validate_caucion`, `validate_fci_subscription` y "
        "`validate_fci_redemption` muestran el costo y si IOL acepta la orden. Solo con el `validation_id` se "
        "ejecuta (`place_order`, `place_caucion`, `subscribe_fci`, `redeem_fci`).\n"
        "- **Sesión separada del radar.** El agente que opera nunca lee noticias: recibe solo números ya filtrados.\n"
        "- Detalle en `docs/seguridad.md` y en `prompts/operar_con_agente.md`.")
