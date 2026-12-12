"""Regla de decisión del gestor de liquidez ociosa.

El gestor NO opera. Solo propone. La ejecución queda a cargo del usuario
(o de Claude con confirmación explícita, si el MCP está en modo operación).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .rendimiento import ganancia, tea_desde_tna, tna_de_serie

# Instrumentos permitidos: solo money market y caución corta.
TIPOS_FCI_PERMITIDOS = {"plazo_fijo_pesos"}


@dataclass
class Config:
    reserva_minima: float = 0.0          # plata que nunca se mueve
    monto_maximo: float = 5_000_000.0    # tope por operación
    umbral_caucion_pp: float = 0.015     # la caución debe ganar por 1,5 pp de TNA
    plazo_max_caucion: int = 3           # días
    arancel_caucion_tna: float = 0.0     # costo anualizado estimado (se confirma con validate_caucion)
    ventana_fci_dias: int = 30
    ventana_estabilidad_dias: int = 7
    max_desvio_estabilidad_pp: float = 0.03  # TNA 7d vs 30d: si difiere más, el fondo es inestable


@dataclass
class Opcion:
    instrumento: str
    tipo: str                 # "caucion" o "fci"
    tna: float
    dias: int = 1
    tea: float = 0.0
    nota: str = ""


@dataclass
class Propuesta:
    monto: float
    elegida: Opcion | None
    alternativas: list[Opcion] = field(default_factory=list)
    motivo: str = ""
    ganancia_diaria: float = 0.0
    herramienta_validacion: str = ""


def evaluar_fcis(fcis: list[dict], historias: dict[str, list[tuple[str, float]]], cfg: Config) -> list[Opcion]:
    """Convierte la lista de get_fci_funds + historias de cuotaparte en opciones comparables."""
    opciones = []
    for f in fcis:
        if f.get("fciType") not in TIPOS_FCI_PERMITIDOS or not f.get("operable", False):
            continue
        serie = historias.get(f["asset"], [])
        tna_larga = tna_de_serie(serie, cfg.ventana_fci_dias)
        tna_corta = tna_de_serie(serie, cfg.ventana_estabilidad_dias)
        if tna_larga is None:
            continue
        if tna_corta is not None and abs(tna_corta - tna_larga) > cfg.max_desvio_estabilidad_pp:
            continue  # fondo inestable: no sirve para liquidez
        nota = f"TNA 7d {tna_corta:.2%}" if tna_corta is not None else ""
        # Para comparar con la caución usamos la menor de las dos ventanas (criterio conservador).
        tna = min(tna_larga, tna_corta) if tna_corta is not None else tna_larga
        opciones.append(Opcion(f["asset"], "fci", tna, 1, tea_desde_tna(tna, 1), nota))
    return sorted(opciones, key=lambda o: o.tna, reverse=True)


def evaluar_cauciones(tasas: list[dict], cfg: Config) -> list[Opcion]:
    """Convierte get_caucion_rates en opciones netas de arancel. Las tasas de IOL vienen en %."""
    opciones = []
    for t in tasas:
        if t.get("rate") is None or t["days"] > cfg.plazo_max_caucion:
            continue
        tna_neta = t["rate"] / 100 - cfg.arancel_caucion_tna
        opciones.append(Opcion(f"CAUCION_{t['days']}D", "caucion", tna_neta, t["days"],
                               tea_desde_tna(tna_neta, t["days"]), f"mínimo ${t['min_amount']:,.0f}"))
    return sorted(opciones, key=lambda o: o.tna, reverse=True)


def monto_libre(balance: dict, cfg: Config) -> float:
    """Saldo en pesos disponible hoy (T0) menos la reserva, con tope por operación."""
    disponible = balance["arg_ars"]["available"]["t0"]
    return max(0.0, min(disponible - cfg.reserva_minima, cfg.monto_maximo))


def proponer(balance: dict, tasas_caucion: list[dict], fcis: list[dict],
             historias: dict[str, list[tuple[str, float]]], cfg: Config | None = None,
             monto: float | None = None) -> Propuesta:
    """Arma la propuesta del día. `monto` permite simular con un saldo de ejemplo."""
    cfg = cfg or Config()
    monto = monto_libre(balance, cfg) if monto is None else monto
    fci = evaluar_fcis(fcis, historias, cfg)
    cau = evaluar_cauciones(tasas_caucion, cfg)
    alternativas = cau + fci

    if monto <= 0:
        return Propuesta(0.0, None, alternativas, "No hay saldo libre para invertir.")
    if not fci and not cau:
        return Propuesta(monto, None, alternativas, "No hay instrumentos con datos válidos.")

    mejor_fci = fci[0] if fci else None
    mejor_cau = next((c for c in cau if monto >= _minimo(tasas_caucion, c.dias)), None)

    if mejor_cau and (mejor_fci is None or mejor_cau.tna - mejor_fci.tna > cfg.umbral_caucion_pp):
        elegida, motivo, tool = mejor_cau, "La caución gana por más del umbral.", "validate_caucion"
    elif mejor_fci:
        elegida, tool = mejor_fci, "validate_fci_subscription"
        if not cau:
            motivo = "Sin tasas de caución (mercado cerrado o monto bajo): money market."
        elif mejor_cau is None:
            motivo = "El monto no llega al mínimo de la caución: money market."
        else:
            motivo = "La caución no supera al money market por el umbral: money market (liquidez inmediata)."
    else:
        elegida, motivo, tool = mejor_cau, "Solo hay caución disponible.", "validate_caucion"

    return Propuesta(monto, elegida, alternativas, motivo, ganancia(monto, elegida.tna, 1), tool)


def _minimo(tasas: list[dict], dias: int) -> float:
    return next((t["min_amount"] for t in tasas if t["days"] == dias), float("inf"))
