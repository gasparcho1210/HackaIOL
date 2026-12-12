"""Corre el radar de noticias sobre un snapshot JSON.

Uso:
    python -m noticias.cli datos/noticias/snapshot_2026-12-12_13h15.json [--vida-media 14]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from .radar import ConfigRadar, armar_radar, leer_snapshot


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Radar de noticias de la cartera (solo lectura)")
    p.add_argument("snapshot")
    p.add_argument("--vida-media", type=float, default=14.0, help="días en que una noticia pierde la mitad del peso")
    a = p.parse_args(argv)

    snap = leer_snapshot(Path(a.snapshot).read_text(encoding="utf-8"))
    r = armar_radar(snap, ConfigRadar(vida_media_dias=a.vida_media))

    print(f"Radar del {r.fecha:%d/%m/%Y}. Índice de la cartera: {r.indice_cartera:+.3f} (de -1 a +1)")
    print(f"{'Ticker':<7}{'Peso':>7}{'Puntaje':>9}{'Impacto':>9}{'Notas':>6}  Alerta")
    for x in r.activos:
        print(f"{x.ticker:<7}{x.peso:>7.1%}{x.puntaje:>+9.2f}{x.impacto_cartera:>+9.3f}{x.n_noticias:>6}  "
              f"{'ALERTA' if x.alerta else ''}")
    if r.agenda:
        print("\nAgenda:")
        for e in r.agenda:
            print(f"  {e.fecha:%d/%m} {e.ticker:<6} {e.tipo}: {e.detalle}")
    if r.hechos:
        print("\nVerdad dura (hechos ante la SEC, sin sentimiento):")
        for h in r.hechos:
            print(f"  {h.fecha:%d/%m} {h.ticker:<6} {h.titulo[:90]}")
    niveles = {k: sum(1 for n in r.noticias if n.nivel == k and n.cuenta) for k in (1, 2, 3)}
    print(f"\nNoticias que cuentan por nivel: N1 = {niveles[1]}, N2 = {niveles[2]}, N3 = {niveles[3]}")
    for aviso in r.avisos:
        print(f"Aviso: {aviso}")


if __name__ == "__main__":
    main()
