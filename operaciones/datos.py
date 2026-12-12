"""Arma la lista de instrumentos permitidos y el saldo a partir de los snapshots (no llama al MCP ni a la web)."""
from __future__ import annotations

import json
from pathlib import Path

from notificaciones.alertas import Fuentes
from notificaciones.datos import ultimo

from cartera.real import cargar as cargar_real
from liquidez.gestor import TIPOS_FCI_PERMITIDOS

from .ordenes import Permitidos


def cargar_permitidos(datos: Path, fuentes: Fuentes, modo: str = "real") -> tuple[Permitidos, float, bool, list[str]]:
    """Devuelve (permitidos, saldo en pesos T0, cartera de ejemplo, avisos).

    La lista de permitidos son los activos que se analizan (la lista del radar) más lo que haya en la cartera real.
    Las cantidades salen de la cartera elegida: con la **real** (por defecto) son las de `get_portfolio`, así que
    no se puede vender lo que la cuenta no tiene; con la de **ejemplo**, las inventadas del snapshot del radar.
    Del snapshot del radar solo toma la cartera (ticker, tipo, cantidad, precio); nunca las noticias.
    """
    avisos: list[str] = []
    perm, saldo, ejemplo = Permitidos(), 0.0, False
    radar = ultimo(datos / "noticias")
    if radar:
        try:
            snap = json.loads(radar.read_text(encoding="utf-8"))
            ejemplo = "EJEMPLO" in snap.get("nota", "").upper()
            for a in snap.get("cartera", []):
                perm.tickers[str(a["ticker"]).upper()] = {
                    "tipo": a.get("tipo", ""), "descripcion": a.get("descripcion", ""),
                    "cantidad": float(a.get("cantidad") or 0), "precio": float(a.get("precio") or 0) or None}
        except (ValueError, KeyError, TypeError) as e:
            avisos.append(f"No pude leer la cartera ({e!r}).")
    else:
        avisos.append("No hay snapshot de la cartera: no se pueden armar compras ni ventas.")
    if modo == "real":
        ejemplo = False
        try:
            real = cargar_real(datos)
        except ValueError as e:
            real = None
            avisos.append(f"Cartera real: {e}.")
        if real is None:
            avisos.append("No hay snapshot de la cartera real (get_portfolio): se toma como vacía, sin ventas posibles.")
        for t, info in perm.tickers.items():
            info["cantidad"] = 0.0
        for t, pos in (real.posiciones.items() if real else []):
            info = perm.tickers.setdefault(t, {"tipo": "", "descripcion": "", "precio": None})
            info["cantidad"] = pos["cantidad"]
            if not info.get("precio") and pos["valuacion"]:
                info["precio"] = pos["valuacion"] / pos["cantidad"]
    liq = ultimo(datos)
    if liq:
        try:
            snap = json.loads(liq.read_text(encoding="utf-8"))
            saldo = float(snap["get_balance"]["arg_ars"]["available"]["t0"])
            perm.fcis = {f["asset"] for f in snap["get_fci_funds"]
                         if f.get("fciType") in TIPOS_FCI_PERMITIDOS and f.get("operable")}
        except (ValueError, KeyError, TypeError) as e:
            avisos.append(f"No pude leer el saldo ({e!r}).")
    if fuentes.analisis:
        for e in fuentes.analisis.empresas:
            if e.precio_dudoso:
                perm.bloqueados[e.ticker] = ("el precio local no coincide con el del exterior "
                                             "(ver Análisis de balances). Revisalo antes de operar.")
    return perm, saldo, ejemplo, avisos
