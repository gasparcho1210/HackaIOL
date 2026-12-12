"""Envío automático: lo que hace el botón "Enviar a todos", pero sin abrir la app.

Lo corre `enviar_alertas.py` (por ejemplo, desde el Programador de tareas de Windows cada 30 minutos).
Usa los destinatarios guardados en `datos/notificaciones/config.json`, el último snapshot de cada módulo y el
mismo registro anti-spam que la página, así una alerta nunca llega dos veces.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .alertas import ConfigAlertas, armar_alertas
from cartera.real import cargar as cargar_real, efectiva

from .datos import cargar_fuentes
from .destinatarios import CANALES, Destinatario, cargar, filtrar
from .envio import Credenciales, Registro, Transporte, armar_mensaje, credenciales, credenciales_telegram, enviar, leer_env

NOMBRE_TAREA = "MCP IOL - alertas"


@dataclass
class Rutas:
    raiz: Path

    @property
    def datos(self) -> Path:
        return self.raiz / "datos"

    @property
    def carpeta(self) -> Path:
        return self.datos / "notificaciones"

    @property
    def config(self) -> Path:
        return self.carpeta / "config.json"

    @property
    def estado(self) -> Path:
        return self.carpeta / "automatico.json"

    @property
    def log(self) -> Path:
        return self.carpeta / "envio_automatico.log"

    @property
    def env(self) -> Path:
        return self.raiz / ".env"

    def registro(self, demo: bool) -> Registro:
        # Mismo criterio que la página: el modo demo lleva su propio registro.
        return Registro(self.carpeta / ("enviadas_demo.json" if demo else "enviadas.json"))


@dataclass
class ResultadoDestino:
    destino: str          # enmascarado
    canal: str
    alertas: int          # nuevas que le tocaban
    estado: str           # enviado / demo / nada_nuevo / pausado / error
    detalle: str = ""


@dataclass
class Corrida:
    inicio: str
    fecha_datos: str
    alertas: int
    destinos: list[ResultadoDestino] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def codigo(self) -> int:
        """0 = todo bien (aunque no haya nada nuevo), 1 = falló algún envío, 2 = no se pudo correr."""
        if self.error:
            return 2
        return 1 if any(d.estado == "error" for d in self.destinos) else 0

    @property
    def enviados(self) -> int:
        return sum(d.estado in ("enviado", "demo") for d in self.destinos)


def credenciales_por_canal(rutas: Rutas, forzar_demo: bool = False,
                           entorno: dict[str, str] | None = None) -> dict[str, Credenciales]:
    if forzar_demo:
        demo = Credenciales("demo", {}, "Se pidió --demo.")
        return {"whatsapp": demo, "telegram": demo}
    return {"whatsapp": credenciales(rutas.env, entorno), "telegram": credenciales_telegram(rutas.env, entorno)}


def correr(rutas: Rutas, ahora: datetime, dias_repetir: int = 7, cfg: ConfigAlertas | None = None,
           forzar_demo: bool = False, entorno: dict[str, str] | None = None,
           transporte: Transporte | None = None) -> Corrida:
    """Calcula las alertas, filtra por destinatario, saca las ya enviadas y manda el resto."""
    corrida = Corrida(ahora.isoformat(timespec="seconds"), "", 0)
    if not rutas.config.exists():
        # El ejemplo del repo tiene números ficticios: nunca se usa para mandar de verdad.
        corrida.error = ("No hay destinatarios guardados (datos/notificaciones/config.json). Agregá uno en la "
                         "página de Notificaciones.")
        return corrida
    try:
        dests = cargar(rutas.config)
    except ValueError as e:
        corrida.error = f"La configuración de notificaciones está mal: {e}"
        return corrida

    try:   # misma regla que la app en "auto": la cartera real si tiene activos, si no la de ejemplo
        real = efectiva("auto", cargar_real(rutas.datos))
    except ValueError:
        real = None
    fuentes, avisos = cargar_fuentes(rutas.datos, real=real)
    corrida.avisos = avisos
    corrida.fecha_datos = fuentes.fecha.isoformat()
    alertas = armar_alertas(fuentes, cfg)
    corrida.alertas = len(alertas)
    creds = credenciales_por_canal(rutas, forzar_demo, entorno)
    env = {**leer_env(rutas.env), **(os.environ if entorno is None else entorno)}
    url_app = env.get("APP_URL", "")

    for d in dests:
        corrida.destinos.append(_mandar(d, alertas, creds[d.canal], rutas, ahora, dias_repetir, url_app, transporte))
    return corrida


def _mandar(d: Destinatario, alertas, cred: Credenciales, rutas: Rutas, ahora: datetime, dias: int, url_app: str,
            transporte: Transporte | None) -> ResultadoDestino:
    if not d.activo:
        return ResultadoDestino(d.enmascarado, d.canal, 0, "pausado")
    registro = rutas.registro(cred.demo)
    nuevas = registro.nuevas(d.clave, filtrar(alertas, d), ahora, dias)
    if not nuevas:
        return ResultadoDestino(d.enmascarado, d.canal, 0, "nada_nuevo")
    r = enviar(cred, d.numero, armar_mensaje(nuevas, ahora, url_app), transporte, etiqueta=d.enmascarado)
    if r.ok:
        registro.marcar(d.clave, nuevas, ahora)
    return ResultadoDestino(d.enmascarado, d.canal, len(nuevas), "demo" if r.demo else "enviado" if r.ok else "error",
                            r.detalle)


def guardar_estado(rutas: Rutas, corrida: Corrida, intervalo_min: int | None = None) -> None:
    """Guarda la última corrida para que la página la muestre. Solo datos tapados."""
    rutas.carpeta.mkdir(parents=True, exist_ok=True)
    datos = asdict(corrida) | {"codigo": corrida.codigo, "intervalo_min": intervalo_min}
    tmp = rutas.estado.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(rutas.estado)


def leer_estado(rutas: Rutas) -> dict | None:
    try:
        return json.loads(rutas.estado.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def tarea_windows(nombre: str = NOMBRE_TAREA) -> dict | None:
    """Estado de la tarea en el Programador de tareas. None si no es Windows o no se pudo consultar."""
    if os.name != "nt":
        return None
    import csv
    import io
    import subprocess
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", nombre, "/FO", "CSV", "/V"], capture_output=True,
                           text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return {"existe": False}
    filas = list(csv.DictReader(io.StringIO(r.stdout)))
    if not filas:
        return {"existe": False}
    f = filas[0]
    # Las columnas vienen en el idioma de Windows: se buscan en inglés y en castellano.
    def campo(*nombres):
        return next((f[k] for k in f if k and k.strip().lower() in nombres), "")
    return {"existe": True, "estado": campo("status", "estado"),
            "proxima": campo("next run time", "hora próxima ejecución", "próxima ejecución")}


def resumen_texto(c: Corrida) -> list[str]:
    """Líneas para el log."""
    if c.error:
        return [c.error]
    lineas = [f"Datos del {c.fecha_datos}: {c.alertas} alertas en total."]
    lineas += [f"Aviso: {a}" for a in c.avisos]
    for d in c.destinos:
        n = f"{d.alertas} alerta{'s' if d.alertas != 1 else ''}"
        txt = {"pausado": "pausado", "nada_nuevo": "nada nuevo"}.get(d.estado, f"{n}, {d.estado}")
        lineas.append(f"{CANALES[d.canal]} {d.destino}: {txt}" + (f" ({d.detalle})" if d.estado == "error" else ""))
    return lineas
