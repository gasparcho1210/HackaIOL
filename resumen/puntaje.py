"""Puntaje por tenencia: noticias + balance + precio.

Une los resultados de los otros módulos (no vuelve a llamar al MCP ni a la web):
- noticias: puntaje del radar, de −1 a +1 (`noticias.radar.armar_radar`).
- balance: semáforo de ratios del análisis de balances (`balances.analisis.analizar`), pasado a −1 / 0 / +1.
- precio: variación de los últimos días con los cierres de `get_price_history` (snapshot de precios).

Es SOLO LECTURA y no es una recomendación de compra o venta: dice qué tenencia mirar primero.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date

from balances.analisis import Analisis
from noticias.radar import Radar

COMPONENTES = ("noticias", "balance", "precio")
VALOR_SEMAFORO = {"bueno": 1.0, "medio": 0.0, "flojo": -1.0}


@dataclass
class ConfigResumen:
    peso_noticias: float = 0.4
    peso_balance: float = 0.3
    peso_precio: float = 0.3
    escala_precio: float = 0.10       # una suba (baja) de 10% en la ventana da +1 (−1)
    ventana_dias: int = 30            # días corridos para medir la variación de precio
    umbral_alerta: float = -0.25      # puntaje total a partir del cual hay alerta
    peso_minimo_alerta: float = 0.05  # solo alertar si la tenencia pesa al menos 5%
    caida_alerta: float = -0.10       # alerta si el precio cae 10% o más en la ventana

    def pesos(self) -> dict[str, float]:
        return {"noticias": self.peso_noticias, "balance": self.peso_balance, "precio": self.peso_precio}


@dataclass
class Tenencia:
    ticker: str
    descripcion: str
    tipo: str
    peso: float
    componentes: dict[str, float | None]   # puntaje de cada fuente, de −1 a +1 (None = sin dato)
    total: float | None                    # promedio ponderado de los componentes con dato
    variacion: float | None = None         # variación del precio en la ventana
    volatilidad: float | None = None       # volatilidad anual (desvío de los retornos diarios × √252)
    motivos: list[str] = field(default_factory=list)  # por qué hay alerta

    @property
    def alerta(self) -> bool:
        return bool(self.motivos)

    @property
    def aporte(self) -> float:
        """Aporte al puntaje de la cartera: peso × total."""
        return self.peso * (self.total or 0.0)


@dataclass
class Resumen:
    fecha: date
    tenencias: list[Tenencia]
    puntaje_cartera: float
    avisos: list[str] = field(default_factory=list)

    @property
    def alertas(self) -> list[Tenencia]:
        return [t for t in self.tenencias if t.alerta]


# ---------- Fórmulas ----------

def recortar(x: float, lim: float = 1.0) -> float:
    return max(-lim, min(lim, x))


def puntaje_balance(semaforo: dict[str, str]) -> float | None:
    """Promedio del semáforo de ratios: bueno = +1, medio = 0, flojo = −1. None si no hay ratios calificados."""
    valores = [VALOR_SEMAFORO[s] for s in semaforo.values() if s in VALOR_SEMAFORO]
    return sum(valores) / len(valores) if valores else None


def variacion_precio(serie: list[tuple[str, float]], ventana_dias: int) -> float | None:
    """P_final / P_inicial − 1, con P_inicial = último cierre con fecha <= (última fecha − ventana).

    Si la serie es más corta que la ventana, usa el primer cierre.
    """
    if len(serie) < 2:
        return None
    serie = sorted(serie)
    fin = date.fromisoformat(serie[-1][0])
    inicio = serie[0]
    for f, p in serie:
        if (fin - date.fromisoformat(f)).days >= ventana_dias:
            inicio = (f, p)
    if inicio[1] <= 0:
        return None
    return serie[-1][1] / inicio[1] - 1


def volatilidad_anual(serie: list[tuple[str, float]]) -> float | None:
    """σ anual = desvío estándar de ln(P_t / P_{t−1}) × √252."""
    precios = [p for _, p in sorted(serie) if p > 0]
    if len(precios) < 3:
        return None
    r = [math.log(b / a) for a, b in zip(precios, precios[1:])]
    m = sum(r) / len(r)
    var = sum((x - m) ** 2 for x in r) / (len(r) - 1)
    return math.sqrt(var) * math.sqrt(252)


def puntaje_precio(variacion: float | None, escala: float) -> float | None:
    """s_p = recortar(variación / escala) a [−1, 1]."""
    if variacion is None or escala <= 0:
        return None
    return recortar(variacion / escala)


def combinar(componentes: dict[str, float | None], pesos: dict[str, float]) -> float | None:
    """S = Σ w_k · s_k / Σ w_k, solo con los componentes que tienen dato y peso > 0."""
    usados = [(pesos[k], v) for k, v in componentes.items() if v is not None and pesos.get(k, 0) > 0]
    total = sum(w for w, _ in usados)
    return sum(w * v for w, v in usados) / total if total > 0 else None


# ---------- Snapshot de precios ----------

def leer_snapshot_precios(texto: str) -> dict:
    """Valida el snapshot de precios: {"fecha", "precios": {ticker: [[fecha, cierre], ...]}}."""
    try:
        snap = json.loads(texto)
    except json.JSONDecodeError as e:
        raise ValueError(f"el archivo no es un JSON válido ({e.msg}, línea {e.lineno})") from e
    if not isinstance(snap, dict) or "fecha" not in snap or not isinstance(snap.get("precios"), dict):
        raise ValueError("falta 'fecha' o 'precios' (un diccionario ticker → lista de [fecha, cierre])")
    try:
        date.fromisoformat(snap["fecha"])
        for t, serie in snap["precios"].items():
            for f, p in serie:
                date.fromisoformat(f)
                float(p)
    except (TypeError, ValueError) as e:
        raise ValueError(f"precio mal armado: cada punto tiene que ser [\"AAAA-MM-DD\", número] ({e})") from e
    return snap


def series(snap_precios: dict | None) -> dict[str, list[tuple[str, float]]]:
    if not snap_precios:
        return {}
    return {t.upper(): [(f, float(p)) for f, p in s] for t, s in snap_precios["precios"].items()}


# ---------- Armar el resumen ----------

def armar_resumen(radar: Radar, analisis: Analisis | None, snap_precios: dict | None,
                  cfg: ConfigResumen | None = None) -> Resumen:
    """La cartera y sus pesos salen del radar. Balance y precio se agregan si están en sus snapshots."""
    cfg = cfg or ConfigResumen()
    pesos = cfg.pesos()
    empresas = {e.ticker: e for e in analisis.empresas} if analisis else {}
    precios = series(snap_precios)
    avisos: list[str] = []

    fechas = {"radar de noticias": radar.fecha}
    if analisis:
        fechas["análisis de balances"] = analisis.fecha
    if snap_precios:
        fechas["precios"] = date.fromisoformat(snap_precios["fecha"])
    if len(set(fechas.values())) > 1:
        avisos.append("Los snapshots son de días distintos: " +
                      ", ".join(f"{k} {v:%d/%m/%Y}" for k, v in fechas.items()) + ".")

    tenencias = []
    for a in radar.activos:
        emp = empresas.get(a.ticker)
        var = variacion_precio(precios[a.ticker], cfg.ventana_dias) if a.ticker in precios else None
        comp = {
            "noticias": a.puntaje if a.n_noticias else None,
            "balance": puntaje_balance(emp.semaforo) if emp else None,
            "precio": puntaje_precio(var, cfg.escala_precio),
        }
        t = Tenencia(a.ticker, a.descripcion, a.tipo, a.peso, comp, combinar(comp, pesos), var,
                     volatilidad_anual(precios[a.ticker]) if a.ticker in precios else None)

        if t.total is not None and t.total <= cfg.umbral_alerta and t.peso >= cfg.peso_minimo_alerta:
            t.motivos.append(f"puntaje total {t.total:+.2f}".replace(".", ","))
        if a.alerta:
            t.motivos.append("alerta del radar de noticias")
        if var is not None and var <= cfg.caida_alerta:
            t.motivos.append(f"el precio cayó {-var:.0%} en {cfg.ventana_dias} días")
        if emp and emp.precio_dudoso:
            t.motivos.append("precio local y del exterior no coinciden")
        tenencias.append(t)

    sin_precio = [t.ticker for t in tenencias if t.variacion is None]
    if snap_precios and sin_precio:
        avisos.append(f"Sin serie de precios: {', '.join(sin_precio)}.")
    tenencias.sort(key=lambda t: (t.total is None, t.total if t.total is not None else 0))
    return Resumen(radar.fecha, tenencias, sum(t.aporte for t in tenencias), avisos)
