"""Corre el gestor sobre un snapshot JSON de las herramientas del MCP de IOL.

Uso:
    python -m liquidez.cli datos/snapshot_2026-12-12_12h23.json [--monto 1000000] [--reserva 200000]
"""
from __future__ import annotations

import argparse
import json

from .gestor import Config, proponer


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Gestor de liquidez ociosa (solo propone, no opera)")
    p.add_argument("snapshot")
    p.add_argument("--monto", type=float, help="simular con este saldo en vez del real")
    p.add_argument("--reserva", type=float, default=0.0)
    a = p.parse_args(argv)

    with open(a.snapshot, encoding="utf-8") as fh:
        s = json.load(fh)
    historias = {k: [tuple(x) for x in v] for k, v in s["historias_fci"].items()}
    prop = proponer(s["get_balance"], s["get_caucion_rates"], s["get_fci_funds"],
                    historias, Config(reserva_minima=a.reserva), monto=a.monto)

    print(f"Monto a invertir: ${prop.monto:,.0f}")
    print(f"{'Instrumento':<14}{'Tipo':<9}{'TNA':>8}{'TEA':>8}  Nota")
    for o in prop.alternativas:
        print(f"{o.instrumento:<14}{o.tipo:<9}{o.tna:>8.2%}{o.tea:>8.2%}  {o.nota}")
    print(f"\nPropuesta: {prop.elegida.instrumento if prop.elegida else '-'}")
    print(f"Motivo: {prop.motivo}")
    if prop.elegida:
        print(f"Ganancia estimada por día: ${prop.ganancia_diaria:,.0f}")
        print(f"Siguiente paso: {prop.herramienta_validacion} (solo validar; ejecuta el usuario)")


if __name__ == "__main__":
    main()
