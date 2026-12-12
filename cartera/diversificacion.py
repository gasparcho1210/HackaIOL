"""Diversificación de la cartera: concentración (HHI), número efectivo de activos y correlación entre tenencias.

Solo mira los activos con riesgo de precio (acciones, CEDEARs, bonos). Los FCI y los pesos son liquidez: bajan el
riesgo total de la cuenta, pero no diversifican entre activos. Diversificar entre activos muy correlacionados casi
no baja el riesgo; por eso el número efectivo se ajusta por la correlación promedio.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations

from cartera.tenencias import Tenencia

LIQUIDEZ = ("FCI", "Efectivo")
EXPOSICION = {"Acciones": "Argentina (pesos)", "Bonos": "Argentina (pesos)", "CEDEARs": "Exterior (CEDEAR, dólar)",
              "Otros": "Otros"}
MIN_RETORNOS = 10


@dataclass
class ConfigDiversificacion:
    peso_max: float = 0.40       # alerta si un activo pesa más que esto
    corr_alta: float = 0.80      # alerta si dos activos tienen una correlación mayor o igual
    n_min: float = 3.0           # alerta si el número efectivo es menor


@dataclass
class Diversificacion:
    pesos: dict[str, float]                       # peso de cada activo de riesgo (suman 1)
    hhi: float
    n_ef: float                                   # 1 / HHI
    corr: dict[tuple[str, str], float] = field(default_factory=dict)   # pares (a, b) con a < b
    rho_medio: float | None = None                # correlación promedio ponderada por pesos
    n_ef_corr: float | None = None                # número efectivo ajustado por correlación
    puntaje: float | None = None                  # −1 (concentrada) a +1 (diversificada)
    exposicion: dict[str, float] = field(default_factory=dict)
    liquidez: float = 0.0                         # parte de la cuenta en FCI y pesos
    sin_precio: list[str] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)
    a_favor: list[str] = field(default_factory=list)


def retornos(serie: list[tuple[str, float]]) -> dict[str, float]:
    s = sorted((f, p) for f, p in serie if p and p > 0)
    return {f: math.log(p / q) for (_, q), (f, p) in zip(s, s[1:])}


def correlacion(a: dict[str, float], b: dict[str, float]) -> float | None:
    fechas = sorted(set(a) & set(b))
    if len(fechas) < MIN_RETORNOS:
        return None
    x, y = [a[f] for f in fechas], [b[f] for f in fechas]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxy = sum((i - mx) * (j - my) for i, j in zip(x, y))
    sx = math.sqrt(sum((i - mx) ** 2 for i in x))
    sy = math.sqrt(sum((j - my) ** 2 for j in y))
    return None if sx == 0 or sy == 0 else sxy / (sx * sy)


def _c(x: float, dec: int = 1) -> str:
    return f"{x:.{dec}f}".replace(".", ",")


def _recortar(x: float) -> float:
    return max(-1.0, min(1.0, x))


def analizar(lista: list[Tenencia], precios: dict[str, list[tuple[str, float]]],
             cfg: ConfigDiversificacion | None = None) -> Diversificacion | None:
    """None si no hay activos de riesgo."""
    cfg = cfg or ConfigDiversificacion()
    total_cuenta = sum(t.valor for t in lista)
    riesgo = [t for t in lista if t.tipo not in LIQUIDEZ and t.valor > 0]
    total = sum(t.valor for t in riesgo)
    if not riesgo or total <= 0:
        return None
    pesos = {t.ticker: t.valor / total for t in riesgo}
    hhi = sum(w * w for w in pesos.values())
    d = Diversificacion(pesos, hhi, 1 / hhi)
    d.liquidez = 1 - total / total_cuenta if total_cuenta else 0.0
    for t in riesgo:
        g = EXPOSICION.get(t.tipo, "Otros")
        d.exposicion[g] = d.exposicion.get(g, 0.0) + pesos[t.ticker]

    rets = {t: retornos(precios[t]) for t in pesos if t in precios}
    d.sin_precio = sorted(t for t in pesos if t not in rets)
    for a, b in combinations(sorted(rets), 2):
        r = correlacion(rets[a], rets[b])
        if r is not None:
            d.corr[(a, b)] = r
    if d.corr:
        num = sum(pesos[a] * pesos[b] * r for (a, b), r in d.corr.items())
        den = sum(pesos[a] * pesos[b] for a, b in d.corr)
        d.rho_medio = num / den if den else None
    if d.rho_medio is not None:
        # Con volatilidades parecidas: σ²_cartera / σ² = HHI + ρ̄ (1 − HHI).
        d.n_ef_corr = 1 / max(hhi + d.rho_medio * (1 - hhi), 0.05)
    n = d.n_ef_corr if d.n_ef_corr is not None else d.n_ef
    d.puntaje = _recortar((n - cfg.n_min) / 2)

    # Para mal
    for t, w in sorted(pesos.items(), key=lambda x: -x[1]):
        if w > cfg.peso_max:
            d.alertas.append(f"{t} pesa {w:.0%} de los activos (más del {cfg.peso_max:.0%}): si cae, arrastra "
                             "a toda la cartera")
    if d.n_ef < cfg.n_min:
        d.alertas.append(f"La cartera equivale a solo {_c(d.n_ef)} activos iguales (menos de {cfg.n_min:.0f})")
    elif d.n_ef_corr is not None and d.n_ef_corr < cfg.n_min:
        d.alertas.append(f"Por la correlación entre ellos, los {len(pesos)} activos equivalen a solo "
                         f"{_c(d.n_ef_corr)} activos independientes (menos de {cfg.n_min:.0f})")
    for (a, b), r in sorted(d.corr.items(), key=lambda x: -x[1]):
        if r >= cfg.corr_alta:
            d.alertas.append(f"{a} y {b} se mueven casi igual (correlación {_c(r, 2)}): tenerlos a los dos "
                             "diversifica poco")
    grupo, w = max(d.exposicion.items(), key=lambda x: x[1])
    if len(pesos) > 1 and w >= 0.9:
        d.alertas.append(f"El {w:.0%} de los activos está en {grupo}: un problema de ese mercado los toca a todos")
    # Para bien
    if d.n_ef >= cfg.n_min:
        d.a_favor.append(f"Ningún activo domina: la cartera equivale a {_c(d.n_ef)} activos iguales")
    if d.rho_medio is not None and d.rho_medio < 0.3:
        d.a_favor.append(f"Correlación promedio baja ({_c(d.rho_medio, 2)}): cuando uno cae, los otros no "
                         "suelen caer igual")
    if len(d.exposicion) > 1 and w < 0.9:
        d.a_favor.append("Mezcla activos de Argentina y del exterior: un problema local no toca a todos")
    if d.liquidez >= 0.2:
        d.a_favor.append(f"El {d.liquidez:.0%} de la cuenta está en FCI y pesos: amortigua una caída de los activos")
    return d
