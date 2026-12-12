"""Ayudas para mostrar resultados en la app (sin lógica de decisión)."""
from __future__ import annotations


def agrupar_iguales(items: list[tuple[str, float]], tolerancia: float = 1e-9) -> list[tuple[list[str], float]]:
    """Junta las opciones con el mismo valor (ej. cauciones a 1, 2 y 3 días con la misma tasa).

    Devuelve [(nombres, valor)] en el orden de la primera aparición.
    """
    grupos: list[tuple[list[str], float]] = []
    for nombre, valor in items:
        for nombres, v in grupos:
            if abs(v - valor) <= tolerancia:
                nombres.append(nombre)
                break
        else:
            grupos.append(([nombre], valor))
    return grupos


def separar_etiquetas(valores: list[float], separacion: float, minimo: float, maximo: float) -> list[float]:
    """Posición vertical de cada etiqueta para que no se encimen.

    Cada etiqueta queda lo más cerca posible de su valor, con al menos `separacion` entre vecinas
    y dentro de [minimo, maximo]. Devuelve las posiciones en el mismo orden que `valores`.
    """
    if not valores:
        return []
    orden = sorted(range(len(valores)), key=lambda i: valores[i])
    pos = [0.0] * len(valores)
    anterior = None
    for i in orden:  # de abajo hacia arriba: empuja para arriba
        y = max(valores[i], minimo)
        if anterior is not None:
            y = max(y, anterior + separacion)
        pos[i] = anterior = y
    siguiente = None
    for i in reversed(orden):  # de arriba hacia abajo: si se pasó del techo, baja
        y = min(pos[i], maximo)
        if siguiente is not None:
            y = min(y, siguiente - separacion)
        pos[i] = siguiente = y
    return pos
