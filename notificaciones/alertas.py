"""Arma las alertas a partir de los otros módulos (resumen, radar, liquidez y balances).

Solo genera alertas que piden que el usuario haga algo: revisar una tenencia, leer una noticia fuerte,
mover plata quieta, prepararse para un evento corporativo o revisar un balance flojo.
No opera ni recomienda comprar o vender.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date

from balances.analisis import Analisis
from liquidez.gestor import Propuesta
from noticias.radar import Radar
from resumen.puntaje import Resumen, puntaje_balance

PRIORIDADES = {"alta": "🔴 Alta", "media": "🟠 Media", "baja": "🟢 Baja"}
TIPOS_INVERSION = {"accion": "Acciones", "cedear": "CEDEARs", "bono": "Bonos", "fci_caucion": "FCI / caución"}
EVENTOS = {
    "resumen": "Alertas del resumen",
    "noticia_negativa": "Noticias negativas",
    "liquidez": "Liquidez ociosa",
    "evento_corporativo": "Eventos corporativos",
    "balance": "Balances",
}
# Página de la app donde se ve el detalle de cada tipo de alerta.
PAGINAS = {
    "resumen": "paginas/resumen.py",
    "noticia_negativa": "paginas/radar.py",
    "liquidez": "paginas/liquidez.py",
    "evento_corporativo": "paginas/radar.py",
    "balance": "paginas/balances.py",
}
NOMBRE_PAGINA = {
    "paginas/resumen.py": "Resumen de cartera",
    "paginas/radar.py": "Radar de noticias",
    "paginas/liquidez.py": "Gestor de liquidez",
    "paginas/balances.py": "Análisis de balances",
}
ORDEN_PRIORIDAD = {"alta": 0, "media": 1, "baja": 2}


@dataclass
class ConfigAlertas:
    intensidad_minima_noticia: int = 2      # 1 = leve, 2 = media, 3 = fuerte
    dias_noticia: int = 7                   # solo noticias de los últimos N días
    dias_evento: int = 7                    # eventos corporativos de los próximos N días
    liquidez_minima: float = 100_000.0      # avisar si hay al menos esta plata quieta
    balance_minimo: float = -0.34           # avisar si el semáforo promedio es este o peor


@dataclass
class Alerta:
    clave: str              # identifica la alerta para no mandarla dos veces
    evento: str             # clave de EVENTOS
    prioridad: str          # alta / media / baja
    tipo_inversion: str     # clave de TIPOS_INVERSION
    titulo: str
    accion: str             # qué tiene que hacer el usuario
    ticker: str = ""
    detalle: str = ""
    pagina: str = ""

    @property
    def id(self) -> str:
        return hashlib.sha256(self.clave.encode()).hexdigest()[:16]


@dataclass
class Fuentes:
    """Lo que ya calcularon los otros módulos. Cualquiera puede faltar."""
    fecha: date
    resumen: Resumen | None = None
    radar: Radar | None = None
    analisis: Analisis | None = None
    propuesta: Propuesta | None = None
    tipos: dict[str, str] = field(default_factory=dict)   # ticker -> accion / cedear / bono
    saldo_libre: float | None = None                       # pesos disponibles hoy (T0), sin el tope por operación


def _tipo(ticker: str, fuentes: Fuentes) -> str:
    t = fuentes.tipos.get(ticker, "")
    return t if t in TIPOS_INVERSION else "accion"


def _pesos(x: float) -> str:
    return f"${x:,.0f}".replace(",", ".")


def _corto(texto: str, largo: int = 160) -> str:
    """Texto de la web para el mensaje: una sola línea, sin caracteres de control y con largo máximo."""
    t = " ".join("".join(c if c.isprintable() else " " for c in (texto or "")).split())
    return t if len(t) <= largo else t[: largo - 1] + "…"


def _pct(x: float) -> str:
    return f"{x:.1%}".replace(".", ",")


def alertas_resumen(res: Resumen, fuentes: Fuentes) -> list[Alerta]:
    out = []
    for t in res.alertas:
        alta = t.peso >= 0.10 or len(t.motivos) >= 2 or (t.total is not None and t.total <= -0.5)
        out.append(Alerta(
            clave=f"resumen|{res.fecha}|{t.ticker}|{'|'.join(sorted(t.motivos))}",
            evento="resumen", prioridad="alta" if alta else "media", tipo_inversion=_tipo(t.ticker, fuentes),
            ticker=t.ticker, titulo=f"{t.ticker} ({t.peso:.0%} de la cartera) está en alerta".replace(".", ","),
            detalle="; ".join(t.motivos).capitalize() + ".",
            accion="Revisá la tenencia y decidí si mantenerla.", pagina=PAGINAS["resumen"]))
    return out


def alertas_noticias(radar: Radar, fuentes: Fuentes, cfg: ConfigAlertas) -> list[Alerta]:
    out = []
    en_alerta = {a.ticker for a in radar.alertas}
    for n in radar.noticias:
        if not n.cuenta or n.impacto != "negativo" or n.intensidad < cfg.intensidad_minima_noticia:
            continue
        if n.edad_dias > cfg.dias_noticia:
            continue
        tickers = [t.upper() for t in n.tickers]
        fuerte = n.intensidad >= 3 or any(t in en_alerta for t in tickers)
        out.append(Alerta(
            clave=f"noticia|{n.url or n.titulo}", evento="noticia_negativa",
            prioridad="alta" if fuerte else "media", tipo_inversion=_tipo(tickers[0], fuentes) if tickers else "accion",
            ticker=", ".join(tickers), titulo=f"Noticia negativa sobre {', '.join(tickers)}",
            detalle=f"{_corto(n.titulo)} ({_corto(n.fuente, 40)}, {n.fecha:%d/%m})",
            accion="Leé la nota y revisá si cambia tu idea sobre el activo.", pagina=PAGINAS["noticia_negativa"]))
    return out


def alertas_liquidez(prop: Propuesta, fecha: date, cfg: ConfigAlertas, saldo: float | None = None) -> list[Alerta]:
    if prop.elegida is None or prop.monto < cfg.liquidez_minima:
        return []
    g30 = prop.ganancia_diaria * 30
    saldo = max(saldo or 0.0, prop.monto)
    tope = f" Por el tope por operación, la propuesta mueve {_pesos(prop.monto)}." if saldo > prop.monto + 1 else ""
    return [Alerta(
        clave=f"liquidez|{fecha}|{prop.elegida.instrumento}", evento="liquidez",
        prioridad="alta" if prop.monto >= 1_000_000 else "media", tipo_inversion="fci_caucion",
        ticker=prop.elegida.instrumento,
        titulo=f"Tenés {_pesos(saldo)} sin invertir",
        detalle=(f"En {prop.elegida.instrumento} (TNA {_pct(prop.elegida.tna)}) ganarías {_pesos(prop.ganancia_diaria)} "
                 f"por día, unos {_pesos(g30)} en 30 días.{tope}"),
        accion=f"Validá con {prop.herramienta_validacion} y operá vos en IOL.", pagina=PAGINAS["liquidez"])]


def alertas_eventos(radar: Radar, fuentes: Fuentes, cfg: ConfigAlertas) -> list[Alerta]:
    out = []
    for e in radar.agenda:
        dias = (e.fecha - fuentes.fecha).days
        if not 0 <= dias <= cfg.dias_evento:
            continue
        cuando = "hoy" if dias == 0 else "mañana" if dias == 1 else f"en {dias} días"
        out.append(Alerta(
            clave=f"evento|{e.ticker}|{e.tipo}|{e.fecha}", evento="evento_corporativo",
            prioridad="media" if dias <= 3 else "baja", tipo_inversion=_tipo(e.ticker, fuentes), ticker=e.ticker,
            titulo=f"{e.ticker}: {e.tipo} {cuando} ({e.fecha:%d/%m})", detalle=_corto(e.detalle, 200),
            accion="Revisá si tenés que hacer algo antes de esa fecha (por ejemplo, tener la tenencia o la plata).",
            pagina=PAGINAS["evento_corporativo"]))
    return out


def alertas_balances(an: Analisis, fuentes: Fuentes, cfg: ConfigAlertas) -> list[Alerta]:
    out = []
    for e in an.empresas:
        pb = puntaje_balance(e.semaforo)
        flojos = [k for k, v in e.semaforo.items() if v == "flojo"]
        if pb is not None and pb <= cfg.balance_minimo:
            out.append(Alerta(
                clave=f"balance|{e.ticker}|{e.cierre}|flojo", evento="balance",
                prioridad="media" if e.peso >= 0.10 else "baja", tipo_inversion=_tipo(e.ticker, fuentes),
                ticker=e.ticker, titulo=f"{e.ticker}: balance flojo (semáforo {pb:+.2f})".replace(".", ","),
                detalle=f"Ratios flojos: {', '.join(flojos)}. Cierre {e.cierre:%m/%Y}.",
                accion="Revisá los ratios antes de sumar más de esta empresa.", pagina=PAGINAS["balance"]))
        if any("no cuadra" in a for a in e.avisos):
            out.append(Alerta(
                clave=f"balance|{e.ticker}|{e.cierre}|cuadre", evento="balance", prioridad="baja",
                tipo_inversion=_tipo(e.ticker, fuentes), ticker=e.ticker,
                titulo=f"{e.ticker}: el balance no cuadra", detalle="Puede haber un dato mal copiado.",
                accion="Revisá el dato en la fuente.", pagina=PAGINAS["balance"]))
    return out


def armar_alertas(fuentes: Fuentes, cfg: ConfigAlertas | None = None) -> list[Alerta]:
    cfg = cfg or ConfigAlertas()
    out: list[Alerta] = []
    if fuentes.resumen:
        out += alertas_resumen(fuentes.resumen, fuentes)
    if fuentes.radar:
        out += alertas_noticias(fuentes.radar, fuentes, cfg)
        out += alertas_eventos(fuentes.radar, fuentes, cfg)
    if fuentes.propuesta:
        out += alertas_liquidez(fuentes.propuesta, fuentes.fecha, cfg, fuentes.saldo_libre)
    if fuentes.analisis:
        out += alertas_balances(fuentes.analisis, fuentes, cfg)
    return sorted(out, key=lambda a: (ORDEN_PRIORIDAD[a.prioridad], a.evento, a.ticker))
