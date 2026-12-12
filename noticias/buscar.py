"""Busca noticias de la cartera por RSS y guarda las candidatas para que Claude las clasifique.

Uso:
    python -m noticias.buscar datos/noticias/snapshot_2026-12-12_14h05.json [--dias 30] [--max-por-ticker 8]

Lee la cartera del snapshot indicado (o de cualquier JSON con la clave "cartera"), baja las fuentes de los
dos carriles, filtra por la lista blanca por niveles, saca duplicados y escribe
datos/noticias/candidatas_<AAAA-MM-DD>_<HH>h<MM>.json (hora de Buenos Aires).

Variables de entorno opcionales (nunca se guardan en el archivo de salida):
    SEC_USER_AGENT="radar-noticias tu_mail@ejemplo.com"   8-K / 6-K de la SEC (la SEC pide un contacto)
    FINNHUB_API_KEY=...                                    noticias de Finnhub por ticker
    MARKETAUX_API_KEY=...                                  noticias de Marketaux, filtradas por dominio
Con --sin-google no se usa Google Noticias (sus RSS son solo para uso personal y no comercial).

Si los RSS se bajan con otra herramienta (por ejemplo, el navegador), se pueden pasar ya leídos con
--items items.json, con el formato {"GGAL": [{"titulo", "url", "fecha", "fuente", "dominio"}, ...]}.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fuentes import Claves, a_dict, buscar, cargar_lista_blanca, consulta_para, filtrar_y_deduplicar

BUENOS_AIRES = timezone(timedelta(hours=-3))  # Argentina no tiene horario de verano
CARPETA = Path(__file__).parent.parent / "datos" / "noticias"


def limitar_por_ticker(candidatas: list, maximo: int) -> list:
    """Deja las `maximo` más nuevas de cada ticker (una noticia con dos tickers cuenta para los dos)."""
    usadas: dict[str, int] = {}
    quedan = []
    for c in candidatas:  # ya vienen de la más nueva a la más vieja
        if any(usadas.get(t, 0) < maximo for t in c.tickers):
            quedan.append(c)
            for t in c.tickers:
                usadas[t] = usadas.get(t, 0) + 1
    return quedan


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Busca noticias por RSS con lista blanca (solo lectura)")
    p.add_argument("cartera", help="JSON con la clave 'cartera' (por ejemplo, el último snapshot del radar)")
    p.add_argument("--dias", type=int, default=30)
    p.add_argument("--max-por-ticker", type=int, default=8)
    p.add_argument("--items", help="ítems ya bajados, en vez de bajar los RSS")
    p.add_argument("--lista-blanca", default=None, help="otra lista blanca (por defecto noticias/lista_blanca.json)")
    p.add_argument("--sin-google", action="store_true", help="no usar Google Noticias")
    p.add_argument("--salida", help="archivo de salida (por defecto datos/noticias/candidatas_<fecha>_<hora>.json)")
    a = p.parse_args(argv)

    cartera = json.loads(Path(a.cartera).read_text(encoding="utf-8"))["cartera"]
    lista = cargar_lista_blanca(a.lista_blanca) if a.lista_blanca else cargar_lista_blanca()
    ahora = datetime.now(BUENOS_AIRES)
    hoy = ahora.date()

    if a.items:
        items = json.loads(Path(a.items).read_text(encoding="utf-8"))
        consultas = {t: consulta_para(t)[0] for t in items}
        candidatas, est = filtrar_y_deduplicar(items, lista, hoy, a.dias, consultas)
        avisos = [f"Ítems leídos de {a.items} (no se bajaron RSS)."]
        hechos = []
    else:
        claves = Claves(sec_user_agent=os.environ.get("SEC_USER_AGENT"), finnhub=os.environ.get("FINNHUB_API_KEY"),
                        marketaux=os.environ.get("MARKETAUX_API_KEY"), google_noticias=not a.sin_google)
        candidatas, est, avisos, hechos = buscar(cartera, hoy, a.dias, lista, claves=claves)

    candidatas = limitar_por_ticker(candidatas, a.max_por_ticker)
    est["quedan_despues_del_maximo"] = len(candidatas)
    salida = Path(a.salida) if a.salida else CARPETA / f"candidatas_{hoy.isoformat()}_{ahora:%Hh%M}.json"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({
        "fecha": hoy.isoformat(), "hora": f"{ahora:%H:%M}",
        "nota": "Noticias candidatas SIN clasificar. Claude agrega impacto, intensidad y resumen y arma el snapshot. "
                "Los 'hechos' (SEC) van al snapshot tal cual, sin sentimiento.",
        "consultas": {pos["ticker"]: consulta_para(pos["ticker"], pos.get("descripcion", ""), pos.get("tipo", ""))
                      for pos in cartera},
        "estadisticas": est, "avisos": avisos,
        "hechos": [a_dict(h) for h in hechos],
        "candidatas": [a_dict(c) for c in candidatas],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Leídas {est['leidas']}: {est['fuera_de_lista']} fuera de la lista blanca, "
          f"{est['viejas_o_sin_fecha']} viejas o sin fecha, {est['duplicadas']} duplicadas.")
    print(f"Quedan {len(candidatas)} candidatas (máximo {a.max_por_ticker} por ticker) en {salida}: "
          f"{est['nivel_1']} de nivel 1, {est['nivel_2']} de nivel 2 y {est['nivel_3']} de nivel 3 (antes del máximo).")
    print(f"Carril de verdad dura: {len(hechos)} hechos de la SEC.")
    for aviso in avisos:
        print(f"Aviso: {aviso}")


if __name__ == "__main__":
    main()
