"""Cartera real: lee el snapshot de get_portfolio (datos/cartera/). No llama al MCP.

La app puede mostrar dos carteras:
- **real**: lo que la cuenta de IOL tiene de verdad (get_portfolio). Es la que viene por defecto.
- **ejemplo**: 8 activos reales con cantidades inventadas (está en el snapshot del radar). Sirve para ver
  los análisis con una cartera armada, pero no es tuya: no se puede vender.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

MODOS = {"real": "Real (simulador de IOL)", "ejemplo": "De ejemplo (cantidades inventadas)"}
CLAVE = "cartera_modo"   # clave en st.session_state


@dataclass
class CarteraReal:
    fecha: str = ""
    hora: str = ""
    posiciones: dict[str, dict] = field(default_factory=dict)   # ticker -> {cantidad, valuacion, mercado}
    archivo: str = ""

    @property
    def vacia(self) -> bool:
        return not self.posiciones


def ultimo(carpeta: Path) -> Path | None:
    opciones = sorted(carpeta.glob("snapshot_*.json"))
    return opciones[-1] if opciones else None


def _num(x: object) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def leer_cartera_real(texto: str) -> CarteraReal:
    """Lanza ValueError si el snapshot está mal armado."""
    try:
        snap = json.loads(texto)
        pf = snap["get_portfolio"]
        posiciones = pf.get("positions") or []
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"snapshot de cartera mal armado ({type(e).__name__})") from None
    out = CarteraReal(str(snap.get("fecha", "")), str(snap.get("hora", "")))
    for p in posiciones:
        if not isinstance(p, dict):
            continue
        ticker = str(p.get("asset") or p.get("symbol") or p.get("ticker") or "").upper()
        cantidad = _num(p.get("quantity", p.get("cantidad")))
        if ticker and cantidad > 0:
            out.posiciones[ticker] = {"cantidad": cantidad, "valuacion": _num(p.get("valuation")),
                                      "mercado": p.get("market", "BCBA")}
    return out


def cargar(datos: Path) -> CarteraReal | None:
    p = ultimo(datos / "cartera")
    if p is None:
        return None
    c = leer_cartera_real(p.read_text(encoding="utf-8"))
    c.archivo = p.name
    return c


def modo_actual(estado: dict) -> str:
    m = estado.get(CLAVE, "real")
    return m if m in MODOS else "real"
