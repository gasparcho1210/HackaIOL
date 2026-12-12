"""Cartera real: lee el snapshot de get_portfolio (datos/cartera/) y lo aplica a los análisis. No llama al MCP.

La app puede usar dos carteras:
- **real**: lo que la cuenta de IOL tiene de verdad (get_portfolio del simulador).
- **ejemplo**: 8 activos reales con cantidades inventadas (está en los snapshots del radar y de balances).

Con **auto** (por defecto), la app usa la real si tiene alguna posición y la de ejemplo si está vacía.
Los FCI de la cartera real se tratan como liquidez: no entran en el radar, los balances ni el puntaje.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

MODOS = {"auto": "Auto: la real si tiene activos, si no la de ejemplo",
         "real": "Real (simulador de IOL)", "ejemplo": "De ejemplo (cantidades inventadas)"}
CLAVE = "cartera_modo"            # selector (st.session_state)
CLAVE_EFECTIVA = "cartera_real"   # CarteraReal que usan las páginas, o None si se usa la de ejemplo

# Tipo de activo de get_portfolio -> tipo de la app.
TIPOS = {"fondo común de inversión": "fci", "fondo comun de inversion": "fci", "fci": "fci",
         "cedears": "cedear", "cedear": "cedear", "acciones": "accion", "accion": "accion",
         "titulospublicos": "bono", "títulos públicos": "bono", "titulos publicos": "bono", "bonos": "bono",
         "obligacionesnegociables": "bono", "obligaciones negociables": "bono", "letras": "bono"}


@dataclass
class Posicion:
    ticker: str
    tipo: str                 # accion / cedear / bono / fci / otro
    cantidad: float
    precio: float | None      # unit_price de IOL, en pesos
    valuacion: float
    descripcion: str = ""
    mercado: str = "BCBA"
    ganancia: float | None = None   # gain_amount de IOL: valuación − lo invertido, en pesos


@dataclass
class CarteraReal:
    fecha: str = ""
    hora: str = ""
    posiciones: dict[str, Posicion] = field(default_factory=dict)
    saldo_ars: float | None = None     # pesos disponibles hoy (T0)
    balances: dict | None = None       # get_portfolio.balances (misma forma que get_balance)
    archivo: str = ""

    @property
    def vacia(self) -> bool:
        return not self.posiciones

    @property
    def activos(self) -> dict[str, Posicion]:
        """Lo que se analiza (acciones, CEDEARs, bonos): todo menos los FCI."""
        return {t: p for t, p in self.posiciones.items() if p.tipo != "fci"}

    @property
    def fcis(self) -> dict[str, Posicion]:
        return {t: p for t, p in self.posiciones.items() if p.tipo == "fci"}

    @property
    def cuando(self) -> str:
        return f"{self.fecha[8:10]}/{self.fecha[5:7]} {self.hora}" if len(self.fecha) == 10 else self.fecha


def ultimo(carpeta: Path) -> Path | None:
    opciones = sorted(carpeta.glob("snapshot_*.json"))
    return opciones[-1] if opciones else None


def _num(x: object) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _opcional(x: object) -> float | None:
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def _tipo(texto: str) -> str:
    return TIPOS.get(" ".join(str(texto or "").lower().split()), "otro")


def leer_cartera_real(texto: str) -> CarteraReal:
    """Lanza ValueError si el snapshot está mal armado."""
    try:
        snap = json.loads(texto)
        pf = snap["get_portfolio"]
        posiciones = pf.get("positions") or []
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"snapshot de cartera mal armado ({type(e).__name__})") from None
    out = CarteraReal(str(snap.get("fecha", "")), str(snap.get("hora", "")))
    bal = pf.get("balances")
    if isinstance(bal, dict):
        out.balances = bal
        try:
            out.saldo_ars = float(bal["arg_ars"]["available"]["t0"])
        except (KeyError, TypeError, ValueError):
            pass
    for p in posiciones:
        if not isinstance(p, dict):
            continue
        a = p.get("asset")
        if isinstance(a, dict):        # formato del MCP: asset = {symbol, type, description, market}
            ticker, tipo, desc, mercado = a.get("symbol"), a.get("type"), a.get("description", ""), a.get("market")
        else:
            ticker, tipo, desc, mercado = a or p.get("symbol") or p.get("ticker"), p.get("type", ""), "", p.get("market")
        ticker = str(ticker or "").upper()
        cantidad = _num(p.get("quantity", p.get("cantidad")))
        if not ticker or cantidad <= 0:
            continue
        valuacion = _num(p.get("valuation"))
        precio = _num(p.get("unit_price")) or (valuacion / cantidad if valuacion else 0.0) or None
        out.posiciones[ticker] = Posicion(ticker, _tipo(tipo), cantidad, precio, valuacion or cantidad * (precio or 0),
                                          str(desc or ""), str(mercado or "BCBA"), _opcional(p.get("gain_amount")))
    return out


def cargar(datos: Path) -> CarteraReal | None:
    p = ultimo(datos / "cartera")
    if p is None:
        return None
    c = leer_cartera_real(p.read_text(encoding="utf-8"))
    c.archivo = p.name
    return c


def guardar(datos: Path, portfolio: dict, momento: datetime) -> Path:
    """Guarda la respuesta de get_portfolio como snapshot (fecha y hora de Buenos Aires)."""
    carpeta = datos / "cartera"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"snapshot_{momento:%Y-%m-%d_%Hh%M}.json"
    snap = {"fecha": f"{momento:%Y-%m-%d}", "hora": f"{momento:%H:%M}",
            "nota": "Cartera real de IOL (get_portfolio), actualizada desde la app.", "get_portfolio": portfolio}
    leer_cartera_real(json.dumps(snap))   # controla el formato antes de guardar
    ruta.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta


def efectiva(modo: str, real: CarteraReal | None) -> CarteraReal | None:
    """La cartera real que usan las páginas, o None para usar la de ejemplo."""
    if modo == "ejemplo":
        return None
    if modo == "real":
        return real or CarteraReal()
    return real if real is not None and not real.vacia else None


def modo_actual(estado: dict) -> str:
    """'real' o 'ejemplo': la cartera que se está usando (después de resolver 'auto')."""
    return "real" if estado.get(CLAVE_EFECTIVA) is not None else "ejemplo"


def real_activa(estado: dict) -> CarteraReal | None:
    return estado.get(CLAVE_EFECTIVA)


# ---------- Aplicar la cartera real a los snapshots de los análisis ----------

def aplicar_radar(snap: dict, real: CarteraReal | None) -> dict:
    """Snapshot del radar con la cartera real (sin FCI). Las noticias y eventos quedan; las de activos que no
    tenés las ignora el radar."""
    if real is None:
        return snap
    out = copy.deepcopy(snap)
    previa = {str(a.get("ticker", "")).upper(): a for a in snap.get("cartera", [])}
    out["cartera"] = [{
        "ticker": t, "descripcion": p.descripcion or previa.get(t, {}).get("descripcion", ""),
        "tipo": p.tipo, "mercado": p.mercado, "cantidad": p.cantidad,
        "precio": p.precio or previa.get(t, {}).get("precio") or 0.0, "valuacion": p.valuacion,
    } for t, p in sorted(real.activos.items())]
    out["nota"] = (f"Cartera REAL de IOL ({real.cuando}): pesos calculados con tus cantidades y los precios de "
                   f"get_portfolio. Las noticias son del snapshot del radar del {snap.get('fecha', '')} "
                   f"{snap.get('hora', '')}; las de activos que no tenés no cuentan.")
    return out


def aplicar_balances(snap: dict, real: CarteraReal | None) -> dict:
    """Snapshot de balances con las cantidades reales. Solo se analizan las empresas que tenés."""
    if real is None:
        return snap
    out = copy.deepcopy(snap)
    activos = real.activos
    out["cartera"] = [{"ticker": t, "cantidad": p.cantidad} for t, p in sorted(activos.items())]
    out["empresas"] = [e for e in snap.get("empresas", []) if str(e.get("ticker", "")).upper() in activos]
    out["bonos"] = [b for b in snap.get("bonos") or [] if str(b.get("ticker", "")).upper() in activos]
    out["nota"] = (f"Cartera REAL de IOL ({real.cuando}): solo las empresas que tenés, con tus cantidades. Los "
                   f"balances y precios son del snapshot de balances del {snap.get('fecha', '')} {snap.get('hora', '')}.")
    return out


def sin_datos(real: CarteraReal | None, snap_radar: dict | None, snap_bal: dict | None) -> dict[str, list[str]]:
    """Tenencias reales sin datos en cada análisis: {'radar': [...], 'balances': [...]}."""
    if real is None:
        return {"radar": [], "balances": []}
    en_radar = {str(a.get("ticker", "")).upper() for a in (snap_radar or {}).get("cartera", [])}
    con_noticias = {str(t).upper() for n in (snap_radar or {}).get("noticias", []) for t in n.get("tickers", [])}
    en_bal = {str(e.get("ticker", "")).upper() for e in (snap_bal or {}).get("empresas", [])}
    en_bal |= {str(b.get("ticker", "")).upper() for b in (snap_bal or {}).get("bonos") or []}
    activos = real.activos
    return {"radar": sorted(t for t in activos if t not in en_radar and t not in con_noticias),
            "balances": sorted(t for t in activos if t not in en_bal)}
