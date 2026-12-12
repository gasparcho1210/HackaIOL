"""Gráficos de las tenencias de la cuenta (página Resumen). Solo leen: no llaman al MCP."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from cartera.diversificacion import ConfigDiversificacion, analizar as analizar_div
from cartera.real import CarteraReal
from cartera.tenencias import (COLORES_TIPOS, ORDEN_TIPOS, Tenencia, de_ejemplo, de_real, pesos_ar, por_tipo,
                               resultado)

VERDE, ROJO, GRIS = "#16a34a", "#dc2626", "#9ca3af"
# Ejes en formato es-AR: punto de miles, coma decimal.
EJE_PESOS = "replace(format(datum.value, ',.0f'), /,/g, '.')"
EJE_MILLONES = "replace(format(datum.value / 1e6, '.1f'), '.', ',')"


def _pct(x: float | None, dec: int = 1, signo: bool = False) -> str:
    return "—" if x is None else f"{x:{'+' if signo else ''}.{dec}%}".replace(".", ",")


def _dec(x: float) -> str:
    return f"{x:+.2f}".replace(".", ",")


def _color_tipo(tipos: list[str]) -> alt.Color:
    dominio = [t for t in ORDEN_TIPOS if t in tipos]
    return alt.Color("Tipo:N", scale=alt.Scale(domain=dominio, range=[COLORES_TIPOS[t] for t in dominio]),
                     legend=alt.Legend(title=None, orient="bottom"))


def _alto(n: int) -> int:
    return 34 * n + 110   # en Streamlit el alto incluye ejes y leyenda


def mostrar_tenencias(real: CarteraReal | None, cartera_ejemplo: list[dict]) -> list[Tenencia]:
    """Dibuja la sección y devuelve las tenencias (para la diversificación)."""
    lista = de_real(real) if real is not None else de_ejemplo(cartera_ejemplo)
    st.subheader("Tenencias de la cuenta")
    if not lista:
        st.info("La cuenta no tiene tenencias ni pesos disponibles para graficar.")
        return lista
    origen = (f"`get_portfolio` del {real.cuando}" if real is not None
              else "cartera de ejemplo (cantidades inventadas × precio del snapshot del radar)")
    st.caption(f"Fuente: {origen}. Valores en pesos.")

    total = sum(t.valor for t in lista)
    res = resultado(lista)
    liquido = sum(t.valor for t in lista if t.tipo in ("FCI", "Efectivo"))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Valor total", pesos_ar(total))
    c2.metric("Invertido (con precio de compra)", pesos_ar(res[0]) if res else "sin dato")
    if res:
        gan = res[1] - res[0]
        c3.metric("Resultado", pesos_ar(gan), _pct(gan / res[0] if res[0] else None, 2, True),
                  delta_color="normal" if gan else "off")
    else:
        c3.metric("Resultado", "sin dato")
    c4.metric("Liquidez (FCI + pesos)", _pct(liquido / total if total else None))

    df = pd.DataFrame([{"Ticker": t.ticker, "Activo": t.descripcion, "Tipo": t.tipo, "Valor": t.valor,
                        "Peso": t.peso, "Texto": f"{pesos_ar(t.valor)} · {_pct(t.peso)}",
                        "Valor $": pesos_ar(t.valor), "Peso %": _pct(t.peso)} for t in lista])
    orden = list(df["Ticker"])

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Composición por tenencia**")
        barras = alt.Chart(df).mark_bar(cornerRadiusEnd=4, height={"band": 0.75}).encode(
            y=alt.Y("Ticker:N", sort=orden, title=None),
            x=alt.X("Valor:Q", title="Millones de $", axis=alt.Axis(labelExpr=EJE_MILLONES, tickCount=5),
                    scale=alt.Scale(domainMax=total * max(df["Peso"].max(), 0.01) * 1.45)),
            color=_color_tipo(list(df["Tipo"])),
            tooltip=["Ticker", "Activo", "Tipo", "Valor $", "Peso %"])
        textos = barras.mark_text(align="left", dx=4, color="#374151").encode(text="Texto:N", color=alt.value("#374151"))
        st.altair_chart((barras + textos).properties(height=_alto(len(df))), width="stretch")
        mayor = lista[0]
        st.caption(f"Cada barra es lo que vale hoy una tenencia, con su parte del total. La más grande es "
                   f"**{mayor.ticker}** ({_pct(mayor.peso)} de la cuenta). El color dice el tipo de activo.")

    tipos = por_tipo(lista)
    dt = pd.DataFrame([{"Tipo": t, "Valor": v, "Peso": p, "Texto": f"{pesos_ar(v)} · {_pct(p)}",
                        "Valor $": pesos_ar(v), "Peso %": _pct(p)} for t, v, p in tipos])
    with g2:
        st.markdown("**Distribución por tipo de activo**")
        barras = alt.Chart(dt).mark_bar(cornerRadiusEnd=4, height={"band": 0.75}).encode(
            y=alt.Y("Tipo:N", sort=[t for t, _, _ in tipos], title=None),
            x=alt.X("Peso:Q", title="Parte del total", axis=alt.Axis(format="%", tickCount=5),
                    scale=alt.Scale(domain=[0, min(1.0, dt["Peso"].max() * 1.45)])),
            color=alt.Color("Tipo:N", scale=alt.Scale(domain=list(dt["Tipo"]),
                                                      range=[COLORES_TIPOS[t] for t in dt["Tipo"]]), legend=None),
            tooltip=["Tipo", "Valor $", "Peso %"])
        textos = barras.mark_text(align="left", dx=4).encode(text="Texto:N", color=alt.value("#374151"))
        st.altair_chart((barras + textos).properties(height=_alto(len(dt))), width="stretch")
        mayor_tipo = max(tipos, key=lambda x: x[1])
        st.caption(f"Suma las tenencias por tipo. Los FCI y los pesos son la plata líquida: se pueden usar "
                   f"rápido. Hoy el tipo que más pesa es **{mayor_tipo[0]}** ({_pct(mayor_tipo[2])}).")

    con_precio = [t for t in lista if t.invertido is not None]
    g3, g4 = st.columns(2)
    if not con_precio:
        with g3:
            st.markdown("**Ganancia o pérdida por tenencia**")
            st.info("Sin dato: la cartera de ejemplo no tiene precio de compra. Con la cartera real, este gráfico "
                    "usa la ganancia que informa IOL.")
        return lista
    _ganancias(g3, con_precio)
    _invertido_vs_actual(g4, con_precio)
    return lista


def _ganancias(col, lista: list[Tenencia]) -> None:
    lista = sorted(lista, key=lambda t: t.ganancia or 0)
    dg = pd.DataFrame([{"Ticker": t.ticker, "Ganancia": t.ganancia, "Signo": "gana" if t.ganancia > 0
                        else "pierde" if t.ganancia < 0 else "igual",
                        "Texto": f"{pesos_ar(t.ganancia)} ({_pct(t.ganancia_pct, 2, True)})",
                        "Ganancia $": pesos_ar(t.ganancia), "Ganancia %": _pct(t.ganancia_pct, 2, True),
                        "Invertido $": pesos_ar(t.invertido or 0), "Valor $": pesos_ar(t.valor)} for t in lista])
    tope = max(abs(dg["Ganancia"]).max(), 1) * 1.9
    with col:
        st.markdown("**Ganancia o pérdida por tenencia**")
        base = alt.Chart(dg).encode(y=alt.Y("Ticker:N", sort=list(dg["Ticker"]), title=None))
        barras = base.mark_bar(cornerRadiusEnd=4, height={"band": 0.75}).encode(
            x=alt.X("Ganancia:Q", title="Pesos", axis=alt.Axis(labelExpr=EJE_PESOS, tickCount=5),
                    scale=alt.Scale(domain=[-tope, tope])),
            color=alt.Color("Signo:N", scale=alt.Scale(domain=["gana", "igual", "pierde"],
                                                       range=[VERDE, GRIS, ROJO]), legend=None),
            tooltip=["Ticker", "Ganancia $", "Ganancia %", "Invertido $", "Valor $"])
        textos = (base.transform_filter("datum.Ganancia >= 0").mark_text(align="left", dx=4, color="#374151")
                  .encode(x="Ganancia:Q", text="Texto:N")
                  + base.transform_filter("datum.Ganancia < 0").mark_text(align="right", dx=-4, color="#374151")
                  .encode(x="Ganancia:Q", text="Texto:N"))
        cero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#374151").encode(x="x:Q")
        st.altair_chart((barras + cero + textos).properties(height=_alto(len(dg))), width="stretch")
        gan = [t for t in lista if (t.ganancia or 0) > 0]
        pie = [t for t in lista if (t.ganancia or 0) < 0]
        st.caption("Valor de hoy menos lo que pagaste (dato de IOL, con comisiones). Verde gana, rojo pierde; "
                   f"entre paréntesis, el % sobre lo invertido. Ganan {len(gan)} y pierden {len(pie)}"
                   + (f"; la peor es **{pie[0].ticker}**." if pie else "."))


def _invertido_vs_actual(col, lista: list[Tenencia]) -> None:
    lista = sorted(lista, key=lambda t: t.valor, reverse=True)
    filas = []
    for t in lista:
        for medida, v in (("Invertido", t.invertido), ("Valor actual", t.valor)):
            filas.append({"Ticker": t.ticker, "Medida": medida, "Pesos": v, "Pesos $": pesos_ar(v or 0),
                          "Resultado %": _pct(t.ganancia_pct, 2, True)})
    dv = pd.DataFrame(filas)
    with col:
        st.markdown("**Invertido vs. valor actual**")
        barras = alt.Chart(dv).mark_bar(cornerRadiusEnd=4).encode(
            y=alt.Y("Ticker:N", sort=[t.ticker for t in lista], title=None),
            yOffset=alt.YOffset("Medida:N", sort=["Invertido", "Valor actual"]),
            x=alt.X("Pesos:Q", title="Millones de $", axis=alt.Axis(labelExpr=EJE_MILLONES, tickCount=5)),
            color=alt.Color("Medida:N", scale=alt.Scale(domain=["Invertido", "Valor actual"],
                                                        range=["#b6d5f8", "#257de0"]),
                            legend=alt.Legend(title=None, orient="bottom")),
            tooltip=["Ticker", "Medida", "Pesos $", "Resultado %"])
        st.altair_chart(barras.properties(height=44 * len(lista) + 110), width="stretch")
        inv = sum(t.invertido or 0 for t in lista)
        val = sum(t.valor for t in lista)
        st.caption(f"Por tenencia, lo que pusiste (celeste) al lado de lo que vale hoy (azul). En total: "
                   f"{pesos_ar(inv)} invertidos y {pesos_ar(val)} hoy ({_pct((val - inv) / inv if inv else None, 2, True)}). "
                   "Si las barras casi no difieren, el precio se movió poco desde la compra.")


def mostrar_diversificacion(lista: list[Tenencia], precios: dict[str, list[tuple[str, float]]],
                            cfg: ConfigDiversificacion) -> None:
    st.subheader("Diversificación y riesgo")
    st.markdown(
        "La diversificación cambia el riesgo **para bien y para mal**. Repartir la plata entre activos que no se "
        "mueven juntos **baja** el riesgo: si uno cae, los otros amortiguan. Concentrarla en pocos activos, o en "
        "activos que suben y bajan a la vez, lo **sube**. Acá se miden las dos cosas sobre los activos con riesgo "
        "de precio (acciones, CEDEARs y bonos). Los FCI y los pesos se cuentan aparte, como liquidez.")
    d = analizar_div(lista, precios, cfg)
    if d is None:
        st.info("No hay acciones, CEDEARs ni bonos: no hay riesgo de precio que diversificar.")
        return
    n = len(d.pesos)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Número efectivo de activos", f"{d.n_ef:.1f}".replace(".", ","), f"de {n} activos",
              delta_color="off", delta_arrow="off")
    c2.metric("Ajustado por correlación", "sin dato" if d.n_ef_corr is None else f"{d.n_ef_corr:.1f}".replace(".", ","),
              delta_color="off")
    c3.metric("Correlación promedio", "sin dato" if d.rho_medio is None else f"{d.rho_medio:+.2f}".replace(".", ","))
    c4.metric("Puntaje de diversificación", f"{d.puntaje:+.2f}".replace(".", ","),
              "diversificada" if d.puntaje > 0 else "concentrada" if d.puntaje < 0 else "en el medio",
              delta_color="off", delta_arrow="off")
    if d.alertas:
        st.warning("**Suma riesgo (para mal):**\n" + "\n".join(f"- {a}." for a in d.alertas))
    if d.a_favor:
        st.success("**Baja el riesgo (para bien):**\n" + "\n".join(f"- {a}." for a in d.a_favor))
    if d.sin_precio:
        st.info(f"Sin datos de precio todavía: {', '.join(d.sin_precio)}. No entran en la correlación. "
                "Para sumarlos, sacá un snapshot nuevo con prompts/precios.md.")

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Peso de cada activo de riesgo**")
        dp = pd.DataFrame([{"Ticker": t, "Peso": w, "Texto": _pct(w),
                            "Estado": "pesa demasiado" if w > cfg.peso_max else "dentro del límite"}
                           for t, w in sorted(d.pesos.items(), key=lambda x: -x[1])])
        barras = alt.Chart(dp).mark_bar(cornerRadiusEnd=4, height={"band": 0.75}).encode(
            y=alt.Y("Ticker:N", sort=list(dp["Ticker"]), title=None),
            x=alt.X("Peso:Q", title="Parte de los activos de riesgo", axis=alt.Axis(format="%"),
                    scale=alt.Scale(domain=[0, max(1.0 if dp["Peso"].max() > 0.7 else 0.8, cfg.peso_max + 0.1)])),
            color=alt.Color("Estado:N", scale=alt.Scale(domain=["dentro del límite", "pesa demasiado"],
                                                        range=["#257de0", ROJO]),
                            legend=alt.Legend(title=None, orient="bottom")),
            tooltip=["Ticker", alt.Tooltip("Texto:N", title="Peso"), "Estado"])
        textos = barras.mark_text(align="left", dx=4).encode(text="Texto:N", color=alt.value("#374151"))
        limite = alt.Chart(pd.DataFrame({"x": [cfg.peso_max]})).mark_rule(color=ROJO, strokeDash=[4, 3]).encode(
            x="x:Q")
        st.altair_chart((barras + textos + limite).properties(height=_alto(len(dp))), width="stretch")
        st.caption(f"Sin contar FCI ni pesos. La línea roja punteada es el límite de {_pct(cfg.peso_max, 0)}: "
                   f"una barra que la pasa concentra el riesgo en un activo. Con pesos iguales, cada uno sería "
                   f"{_pct(1 / n)}.")
    with g2:
        st.markdown("**Correlación entre activos (precios de 30 días)**")
        if not d.corr:
            st.info("Sin dato: hacen falta al menos 2 activos con precios en el snapshot de get_price_history.")
        else:
            orden = sorted(d.pesos, key=lambda t: -d.pesos[t])
            orden = [t for t in orden if t not in d.sin_precio]
            filas = []
            for a in orden:
                for b in orden:
                    r = 1.0 if a == b else d.corr.get((min(a, b), max(a, b)))
                    filas.append({"A": a, "B": b, "Correlación": r,
                                  "Texto": "—" if r is None else f"{r:+.2f}".replace(".", ",")})
            dc = pd.DataFrame(filas)
            base = alt.Chart(dc).encode(x=alt.X("A:N", sort=orden, title=None, axis=alt.Axis(orient="top", labelAngle=0)),
                                        y=alt.Y("B:N", sort=orden, title=None))
            celdas = base.mark_rect(stroke="white", strokeWidth=2).encode(
                color=alt.Color("Correlación:Q", scale=alt.Scale(domain=[-1, 0, 1], range=["#257de0", "#f3f4f6", "#f47230"],
                                                 interpolate="rgb"),
                                legend=alt.Legend(title="ρ", orient="bottom", gradientLength=160)),
                tooltip=["A", "B", alt.Tooltip("Texto:N", title="Correlación")])
            textos = base.mark_text(fontWeight="bold", color="#374151").encode(text="Texto:N")
            st.altair_chart((celdas + textos).properties(height=40 * len(orden) + 110), width="stretch")
            alto = max(d.corr.items(), key=lambda x: x[1])
            bajo = min(d.corr.items(), key=lambda x: x[1])
            st.caption("Cuánto se mueven juntos los retornos diarios: +1 = igual, 0 = sin relación, −1 = al revés. "
                       f"Naranja suma riesgo, azul lo baja. El par más parecido es {alto[0][0]}–{alto[0][1]} "
                       f"({_dec(alto[1])}) y el más distinto, {bajo[0][0]}–{bajo[0][1]} ({_dec(bajo[1])}).")

    with st.expander("Cómo se mide la diversificación"):
        st.markdown("**Concentración** con el índice de Herfindahl-Hirschman, con $w_i$ = peso del activo $i$ "
                    "entre los activos de riesgo:")
        st.latex(r"HHI = \sum_{i=1}^{n} w_i^2 \qquad N_{ef} = \frac{1}{HHI}")
        st.markdown("$N_{ef}$ dice a cuántos activos **del mismo peso** equivale la cartera. Con $n$ activos iguales, "
                    "$N_{ef} = n$; con todo en uno, $N_{ef} = 1$.")
        st.markdown("**Correlación** $\\rho_{ij}$ entre los retornos diarios $r_t = \\ln(P_t / P_{t-1})$, y su "
                    "promedio ponderado por pesos:")
        st.latex(r"\bar\rho = \frac{\sum_{i \neq j} w_i w_j \rho_{ij}}{\sum_{i \neq j} w_i w_j}")
        st.markdown("Si los activos tienen una volatilidad parecida, la varianza de la cartera relativa a la de un "
                    "activo es $HHI + \\bar\\rho\\,(1 - HHI)$. Su inversa es el **número efectivo ajustado**:")
        st.latex(r"N_{ef,\rho} = \frac{1}{HHI + \bar\rho\,(1 - HHI)}")
        st.markdown("Con $\\bar\\rho = 0$ vale $N_{ef}$; con $\\bar\\rho = 1$ vale 1 (tener muchos activos no "
                    "ayuda). Una correlación negativa lo sube: ese es el lado bueno.")
        st.markdown(f"**Puntaje de diversificación**, de −1 a +1 ({cfg.n_min:.0f} activos efectivos dan 0):")
        st.latex(rf"s_{{div}} = \operatorname{{recortar}}\left(\frac{{N_{{ef,\rho}} - {cfg.n_min:.0f}}}{{2}},\ -1,\ 1\right)")
        st.caption("Es una guía simple: no mira sectores ni monedas en detalle, y 30 días de precios es poco. "
                   "No es una recomendación de inversión.")
