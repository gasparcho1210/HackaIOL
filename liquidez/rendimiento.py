"""Fórmulas de rendimiento: TNA, TEA y ganancia esperada."""
from __future__ import annotations

from datetime import date

DIAS_ANIO = 365


def tna_desde_cuotapartes(vcp_inicial: float, vcp_final: float, dias: int) -> float:
    """TNA implícita a partir de dos valores de cuotaparte separados por `dias` días corridos."""
    if vcp_inicial <= 0 or dias <= 0:
        raise ValueError("vcp_inicial y dias deben ser positivos")
    return (vcp_final / vcp_inicial - 1) * DIAS_ANIO / dias


def tea_desde_cuotapartes(vcp_inicial: float, vcp_final: float, dias: int) -> float:
    """TEA implícita: capitaliza la variación de la cuotaparte a un año."""
    if vcp_inicial <= 0 or dias <= 0:
        raise ValueError("vcp_inicial y dias deben ser positivos")
    return (vcp_final / vcp_inicial) ** (DIAS_ANIO / dias) - 1


def tea_desde_tna(tna: float, dias: int) -> float:
    """TEA de una colocación a TNA renovada cada `dias` días (ej. caución)."""
    if dias <= 0:
        raise ValueError("dias debe ser positivo")
    return (1 + tna * dias / DIAS_ANIO) ** (DIAS_ANIO / dias) - 1


def ganancia(monto: float, tna: float, dias: int) -> float:
    """Interés simple de `monto` a `tna` durante `dias` días."""
    return monto * tna * dias / DIAS_ANIO


def tna_de_serie(serie: list[tuple[str, float]], ventana_dias: int) -> float | None:
    """TNA de una serie [(fecha ISO, cuotaparte)] en los últimos `ventana_dias` días corridos.

    Toma el último valor y el valor más reciente que esté al menos `ventana_dias` antes.
    Devuelve None si la serie no alcanza.
    """
    if len(serie) < 2:
        return None
    puntos = sorted((date.fromisoformat(f), v) for f, v in serie)
    f_fin, v_fin = puntos[-1]
    candidatos = [(f, v) for f, v in puntos if (f_fin - f).days >= ventana_dias]
    if not candidatos:
        return None
    f_ini, v_ini = candidatos[-1]
    return tna_desde_cuotapartes(v_ini, v_fin, (f_fin - f_ini).days)


def diferencia_porcentual(valor: float, referencia: float) -> float | None:
    """(valor - referencia) / referencia. None si la referencia es 0 (no hay contra qué comparar).

    Con interés simple, comparar ganancias de dos opciones en el mismo plazo da lo mismo que
    comparar sus TNA: (G_o - G_p) / G_p = (TNA_o - TNA_p) / TNA_p, para cualquier cantidad de días.
    """
    if referencia == 0:
        return None
    return (valor - referencia) / abs(referencia)
