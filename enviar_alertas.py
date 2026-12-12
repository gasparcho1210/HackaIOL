"""Manda las alertas nuevas por WhatsApp o Telegram, sin abrir la app.

Uso:
    python enviar_alertas.py                 # una corrida (la usa el Programador de tareas)
    python enviar_alertas.py --demo          # muestra qué mandaría, sin enviar nada
    python enviar_alertas.py --dias-repetir 3

Códigos de salida: 0 = todo bien (aunque no haya nada nuevo), 1 = falló algún envío, 2 = no se pudo correr.
El log queda en datos/notificaciones/envio_automatico.log (sin números ni tokens).
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

from notificaciones.automatico import Rutas, correr, guardar_estado, resumen_texto

RAIZ = Path(__file__).resolve().parent
BA = ZoneInfo("America/Argentina/Buenos_Aires")


def configurar_log(ruta: Path, silencioso: bool) -> logging.Logger:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("enviar_alertas")
    log.setLevel(logging.INFO)
    log.handlers.clear()
    formato = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    archivo = RotatingFileHandler(ruta, maxBytes=500_000, backupCount=2, encoding="utf-8")
    archivo.setFormatter(formato)
    log.addHandler(archivo)
    if not silencioso:
        pantalla = logging.StreamHandler(sys.stdout)
        pantalla.setFormatter(formato)
        log.addHandler(pantalla)
    return log


def main(argv: list[str] | None = None, raiz: Path = RAIZ) -> int:
    p = argparse.ArgumentParser(description="Manda las alertas nuevas por WhatsApp o Telegram.")
    p.add_argument("--demo", action="store_true", help="no envía nada: solo registra qué mandaría")
    p.add_argument("--dias-repetir", type=int, default=7, help="no repetir la misma alerta durante N días (7)")
    p.add_argument("--intervalo", type=int, default=None,
                   help="cada cuántos minutos corre la tarea (solo para mostrarlo en la página)")
    p.add_argument("--silencioso", action="store_true", help="escribe solo en el log, no en pantalla")
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # la consola de Windows puede no tener los emojis ni "•"

    rutas = Rutas(raiz)
    log = configurar_log(rutas.log, a.silencioso)
    try:
        corrida = correr(rutas, datetime.now(BA).replace(tzinfo=None), max(1, a.dias_repetir), forzar_demo=a.demo)
    except Exception as e:  # que la tarea programada deje rastro en el log en vez de morir en silencio
        log.exception("Error inesperado: %s", e)
        return 2
    for linea in resumen_texto(corrida):
        (log.error if corrida.error or linea.endswith(")") and ", error" in linea else log.info)(linea)
    guardar_estado(rutas, corrida, a.intervalo)
    log.info("Fin: %d destinatarios con envío, código %d.", corrida.enviados, corrida.codigo)
    return corrida.codigo


if __name__ == "__main__":
    sys.exit(main())
