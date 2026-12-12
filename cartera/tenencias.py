"""Tenencias de la cuenta para los gráficos del Resumen: valor, peso, tipo y ganancia o pérdida.

Funciona con la cartera real (get_portfolio) y con la de ejemplo (snapshot del radar).
La de ejemplo no tiene precio de compra ni efectivo: esos datos quedan en None y la página lo avisa.
"""
from __future__ import annotations

from dataclasses import dataclass

from cartera.real import CarteraReal

TIPOS = {"accion": "Acciones", "cedear": "CEDEARs", "bono": "Bonos", "fci": "FCI", "efectivo": "Efectivo",
         "otro": "Otros"}
ORDEN_TIPOS = list(TIPOS.values())
# Color fijo por tipo (sigue al tipo, no al orden). Efectivo en gris: es plata sin invertir.
COLORES_TIPOS = {"Acciones": "#257de0", "CEDEARs": "#f47230", "Bonos": "#00b894", "FCI": "#f2a600",
                 "Efectivo": "#9ca3af", "Otros": "#6a4ce2"}


@dataclass
class Tenencia:
    ticker: str
    descripcion: str
    tipo: str                      # nombre para mostrar (TIPOS)
    valor: float                   # valuación actual, en pesos
    peso: float = 0.0              # parte del total (0 a 1), con el efectivo incluido
    ganancia: float | None = None  # en pesos, contra lo invertido
    invertido: float | None = None

    @property
    def ganancia_pct(self) -> float | None:
        if self.ganancia is None or not self.invertido:
            return None
        return self.ganancia / self.invertido


def _con_pesos(lista: list[Tenencia]) -> list[Tenencia]:
    total = sum(t.valor for t in lista)
    for t in lista:
        t.peso = t.valor / total if total else 0.0
    return sorted(lista, key=lambda t: t.valor, reverse=True)


def de_real(real: CarteraReal) -> list[Tenencia]:
    out = []
    for p in real.posiciones.values():
        invertido = p.valuacion - p.ganancia if p.ganancia is not None else None
        out.append(Tenencia(p.ticker, p.descripcion, TIPOS.get(p.tipo, "Otros"), p.valuacion,
                            ganancia=p.ganancia, invertido=invertido))
    if real.saldo_ars and real.saldo_ars > 0:
        out.append(Tenencia("Pesos", "Pesos disponibles (T0)", "Efectivo", real.saldo_ars))
    return _con_pesos(out)


def de_ejemplo(cartera: list[dict]) -> list[Tenencia]:
    out = []
    for c in cartera:
        try:
            valor = float(c.get("cantidad") or 0) * float(c.get("precio") or 0)
        except (TypeError, ValueError):
            continue
        if valor > 0:
            out.append(Tenencia(str(c.get("ticker", "")).upper(), str(c.get("descripcion", "")),
                                TIPOS.get(str(c.get("tipo", "")), "Otros"), valor))
    return _con_pesos(out)


def por_tipo(lista: list[Tenencia]) -> list[tuple[str, float, float]]:
    """(tipo, valor, peso) en el orden fijo de los tipos, solo los que tienen valor."""
    total = sum(t.valor for t in lista)
    out = []
    for tipo in ORDEN_TIPOS:
        v = sum(t.valor for t in lista if t.tipo == tipo)
        if v > 0:
            out.append((tipo, v, v / total if total else 0.0))
    return out


def resultado(lista: list[Tenencia]) -> tuple[float, float] | None:
    """(invertido, valor actual) de las tenencias con precio de compra, o None si no hay ninguna."""
    con = [t for t in lista if t.invertido is not None]
    if not con:
        return None
    return sum(t.invertido for t in con), sum(t.valor for t in con)


def pesos_ar(x: float, dec: int = 0) -> str:
    """$ 1.234.567 (formato es-AR)."""
    s = f"{abs(x):,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'−' if x < 0 else ''}${s}"
