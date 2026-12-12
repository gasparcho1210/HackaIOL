"""Junta los resultados de los otros módulos a partir de sus snapshots (no llama al MCP ni a la web)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from balances.analisis import analizar, leer_snapshot as leer_balances
from cartera.real import CarteraReal, aplicar_balances, aplicar_radar
from liquidez.gestor import Config, proponer
from noticias.radar import armar_radar, leer_snapshot as leer_radar
from resumen.puntaje import armar_resumen, leer_snapshot_precios

from .alertas import Fuentes


def ultimo(carpeta: Path) -> Path | None:
    opciones = sorted(carpeta.glob("snapshot_*.json"))
    return opciones[-1] if opciones else None


def _texto(p: Path | None) -> str | None:
    return p.read_text(encoding="utf-8") if p else None


def cargar_fuentes(datos: Path, radar: Path | None = None, balances: Path | None = None,
                   precios: Path | None = None, liquidez: Path | None = None,
                   real: CarteraReal | None = None) -> tuple[Fuentes, list[str]]:
    """Usa el último snapshot de cada módulo, salvo que se pase otro. Devuelve (fuentes, avisos).

    Con `real` (la cartera real de IOL), los pesos, puntajes y alertas son solo de lo que tenés, y el saldo libre
    sale de get_portfolio.
    """
    radar = radar or ultimo(datos / "noticias")
    balances = balances or ultimo(datos / "balances")
    precios = precios or ultimo(datos / "precios")
    liquidez = liquidez or ultimo(datos)
    avisos: list[str] = []
    r = an = pre = prop = saldo = None
    try:
        r = armar_radar(aplicar_radar(leer_radar(_texto(radar)), real)) if radar else None
    except ValueError as e:
        avisos.append(f"Radar de noticias: {e}")
    try:
        an = analizar(aplicar_balances(leer_balances(_texto(balances)), real)) if balances else None
    except ValueError as e:
        avisos.append(f"Análisis de balances: {e}")
    try:
        pre = leer_snapshot_precios(_texto(precios)) if precios else None
    except ValueError as e:
        avisos.append(f"Precios: {e}")
    if liquidez:
        try:
            snap = json.loads(_texto(liquidez))
            historias = {k: [tuple(x) for x in v] for k, v in snap["historias_fci"].items()}
            balance = real.balances if real is not None and real.balances else snap["get_balance"]
            saldo = float(balance["arg_ars"]["available"]["t0"])
            prop = proponer(balance, snap["get_caucion_rates"], snap["get_fci_funds"], historias, Config())
        except (ValueError, KeyError, TypeError) as e:
            avisos.append(f"Gestor de liquidez: no pude leer el snapshot ({e!r})")
    res = armar_resumen(r, an, pre) if r else None
    fecha = r.fecha if r else an.fecha if an else date.today()
    tipos = {a.ticker: a.tipo for a in r.activos} if r else {}
    if an:
        tipos.update({e.ticker: e.tipo for e in an.empresas if e.ticker not in tipos})
        tipos.update({b.ticker: "bono" for b in an.bonos if b.ticker not in tipos})
    for falta, nombre in ((r, "radar de noticias"), (an, "análisis de balances"), (prop, "gestor de liquidez")):
        if falta is None:
            avisos.append(f"No hay datos del {nombre}: sus alertas no se generan.")
    return Fuentes(fecha, res, r, an, prop, tipos, saldo), avisos
