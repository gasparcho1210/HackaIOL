"""Corre el análisis de balances sobre un snapshot JSON.

Uso:
    python -m balances.cli datos/balances/snapshot_2026-12-12_14h12.json
"""
from __future__ import annotations

import argparse
from pathlib import Path

from .analisis import analizar, leer_snapshot


def _f(x: float | None, fmt: str) -> str:
    """Formatea x con fmt; si falta el dato pone un guion con el mismo ancho."""
    if x is None:
        ancho = "".join(c for c in fmt.split(".")[0] if c.isdigit())
        return "-".rjust(int(ancho)) if ancho else "-"
    return format(x, fmt)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Análisis de balances de la cartera (solo lectura)")
    p.add_argument("snapshot")
    a = p.parse_args(argv)

    r = analizar(leer_snapshot(Path(a.snapshot).read_text(encoding="utf-8")))
    print(f"Balances al {r.fecha:%d/%m/%Y}. Dólar CCL: {_f(r.ccl, ',.2f')}. P/E de la cartera: {_f(r.pe_cartera, '.1f')}")
    print(f"{'Ticker':<7}{'Mon':<4}{'Cierre':<11}{'Peso':>6}{'ROE':>8}{'M.neto':>8}{'Pas/PN':>7}"
          f"{'P/E':>7}{'P/VL':>7}{'Brecha':>8}")
    for e in r.empresas:
        x = e.ratios
        print(f"{e.ticker:<7}{e.moneda:<4}{e.cierre:%Y-%m-%d} {e.peso:>6.1%}{_f(x.roe, '>8.1%')}"
              f"{_f(x.margen_neto, '>8.1%')}{_f(x.deuda_patrimonio, '>7.2f')}{_f(x.pe, '>7.1f')}"
              f"{_f(x.pvl, '>7.2f')}{_f(e.precio.brecha, '>+8.1%')}")
    for b in r.bonos:
        d = b.datos
        print(f"{b.ticker:<7}bono  peso {b.peso:.1%}  TIR {_f(d.get('tir'), '.1%')}  "
              f"duration mod. {_f(d.get('duration_modificada'), '.2f')}  ({b.motivo})")
    for e in r.empresas:
        for aviso in e.avisos:
            print(f"Aviso {e.ticker}: {aviso}")
    for aviso in r.avisos:
        print(f"Aviso: {aviso}")


if __name__ == "__main__":
    main()
