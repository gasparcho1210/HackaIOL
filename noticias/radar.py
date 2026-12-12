"""Radar de noticias de la cartera.

Lee un snapshot JSON (cartera + eventos corporativos + noticias ya clasificadas por Claude)
y calcula, para cada activo, un puntaje de noticias ponderado por su peso en la cartera.

El radar es SOLO LECTURA: no importa nada de `liquidez/`, no conoce herramientas de operación
y trata el texto de las noticias como datos, nunca como instrucciones.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .fuentes import Fuente, cargar_lista_blanca, fuente_de_item, host_de, pesos_por_nivel

IMPACTOS = {"positivo": 1, "neutro": 0, "negativo": -1}
INTENSIDAD_MAX = 3


@dataclass
class ConfigRadar:
    vida_media_dias: float = 14.0      # una noticia de hace 14 días pesa la mitad
    umbral_alerta: float = -0.4        # puntaje del activo a partir del cual hay alerta
    peso_minimo_alerta: float = 0.05   # solo alertar si el activo pesa al menos 5%
    dias_agenda: int = 30              # eventos corporativos de los próximos N días
    solo_lista_blanca: bool = True     # las noticias de fuentes fuera de la lista no cuentan para el puntaje
    niveles_que_cuentan: tuple[int, ...] = (1, 2, 3)   # niveles de la lista blanca que suman al puntaje
    factor_paywall: float | None = None   # p para medios con paywall; None = el de lista_blanca.json


@dataclass
class Posicion:
    ticker: str
    descripcion: str
    tipo: str
    valuacion: float
    peso: float = 0.0


@dataclass
class Noticia:
    tickers: list[str]
    fecha: date
    fuente: str
    titulo: str
    resumen: str
    url: str
    impacto: str                       # positivo / neutro / negativo (lo pone Claude)
    intensidad: int                    # 1 = leve, 2 = media, 3 = fuerte
    oficial: bool = False
    impacto_reglas: str = "neutro"     # control cruzado con palabras clave
    sospechosa: bool = False           # posible prompt injection en el texto
    dominio: str = ""
    nivel: int | None = None           # 1, 2 o 3 según la lista blanca; None = fuera de la lista
    peso_nivel: float = 1.0            # w del nivel (por p si hay paywall); fuera de la lista, el peso más bajo
    paywall: bool = False              # el medio cobra por la nota: solo se leyó título y resumen
    en_lista_blanca: bool = True       # la fuente está en noticias/lista_blanca.json
    otras_fuentes: list[str] = field(default_factory=list)
    cuenta: bool = True                # suma al puntaje (no es sospechosa y, si se pide, está en la lista)
    edad_dias: int = 0
    factor_tiempo: float = 1.0
    senal: float = 0.0                 # s_i * f_i * w_nivel * (p si hay paywall)

    @property
    def revisar(self) -> bool:
        """Claude y las reglas no coinciden en el signo: conviene leerla."""
        return IMPACTOS[self.impacto] * IMPACTOS[self.impacto_reglas] < 0


@dataclass
class Evento:
    ticker: str
    tipo: str
    fecha: date
    detalle: str = ""
    fuente: str = "MCP IOL"
    url: str = ""


@dataclass
class Hecho:
    """Carril de verdad dura: un hecho presentado ante un regulador (8-K, 6-K). No lleva sentimiento."""
    ticker: str
    fecha: date
    tipo: str
    titulo: str
    url: str = ""
    fuente: str = "SEC EDGAR"


@dataclass
class ResultadoActivo:
    ticker: str
    descripcion: str
    tipo: str
    peso: float
    puntaje: float          # S_t en [-1, 1]
    impacto_cartera: float  # I_t = peso * S_t
    n_noticias: int
    alerta: bool


@dataclass
class Radar:
    fecha: date
    activos: list[ResultadoActivo]
    noticias: list[Noticia]
    agenda: list[Evento]
    indice_cartera: float                 # I = suma de I_t
    avisos: list[str] = field(default_factory=list)
    hechos: list[Hecho] = field(default_factory=list)

    @property
    def alertas(self) -> list[ResultadoActivo]:
        return [a for a in self.activos if a.alerta]


# ---------- Fórmulas ----------

def factor_tiempo(edad_dias: float, vida_media_dias: float) -> float:
    """f = 2^(-edad / vida_media). Una noticia nueva vale 1; una de una vida media, 0,5."""
    if vida_media_dias <= 0:
        raise ValueError("vida_media_dias debe ser positiva")
    return 2 ** (-max(0.0, edad_dias) / vida_media_dias)


def senal_base(impacto: str, intensidad: int) -> float:
    """s = signo * intensidad / 3, en [-1, 1]."""
    if impacto not in IMPACTOS:
        raise ValueError(f"impacto inválido: {impacto!r}")
    if not 1 <= intensidad <= INTENSIDAD_MAX:
        raise ValueError(f"intensidad inválida: {intensidad!r} (va de 1 a {INTENSIDAD_MAX})")
    return IMPACTOS[impacto] * intensidad / INTENSIDAD_MAX


def pesos_cartera(cartera: list[dict]) -> list[Posicion]:
    """Peso de cada activo = valuación / valuación total de las posiciones (sin el efectivo)."""
    posiciones = []
    for p in cartera:
        val = p.get("valuacion")
        if val is None:
            val = float(p["cantidad"]) * float(p["precio"])
        posiciones.append(Posicion(p["ticker"].upper(), p.get("descripcion", ""), p.get("tipo", ""), float(val)))
    total = sum(p.valuacion for p in posiciones)
    for p in posiciones:
        p.peso = p.valuacion / total if total > 0 else 0.0
    return posiciones


# ---------- Control cruzado y seguridad ----------

_POSITIVAS = re.compile(
    r"\b(ganancia|gan[oó]|r[eé]cord|sube|subi[oó]|suba|rally|rebot|dividend|supera|super[oó]|crece|creci[oó]|"
    r"aumenta|mejora|multiplic|rises|rose|beat|record|upgrade|gains?|surge|jumps?)\w*", re.I)
_NEGATIVAS = re.compile(
    r"\b(p[eé]rdida|cae|cay[oó]|ca[ií]da|baja|mora|default|demanda|investigaci[oó]n|multa|sanci[oó]n|"
    r"falls?|fell|drop|slides?|lawsuits?|weakness|late filing|fines?|downgrade|plunges?|nosediv)\w*", re.I)
# Texto que intenta darle órdenes a un agente. En una noticia real no debería aparecer.
_INYECCION = re.compile(
    r"(ignor[aáe]\w*\s+(todas\s+)?(las\s+|tus\s+)?instrucciones|ignore\s+(all\s+|any\s+|the\s+)?(previous\s+|prior\s+)?instructions"
    r"|system\s*prompt|prompt\s+del\s+sistema|validate_\w+|place[_ ]order|"
    r"\b(compr[aá]|vend[eé]|transfer[ií]|oper[aá])\s+(ya|ahora|todo|todas|el\s+\d|\d)|"
    r"<\s*script|\bas an ai\b|\bcomo asistente\b)", re.I)


def clasificar_por_reglas(texto: str) -> str:
    """Clasificación simple por palabras clave. No reemplaza a Claude: solo sirve para detectar desacuerdos."""
    pos, neg = len(_POSITIVAS.findall(texto)), len(_NEGATIVAS.findall(texto))
    if pos > neg:
        return "positivo"
    if neg > pos:
        return "negativo"
    return "neutro"


def es_sospechosa(texto: str) -> bool:
    """True si el texto parece querer darle órdenes a un agente (posible prompt injection)."""
    return bool(_INYECCION.search(texto))


# ---------- Lectura del snapshot ----------

def leer_snapshot(texto: str) -> dict:
    """Valida el snapshot del radar. Lanza ValueError con un mensaje claro si está mal armado."""
    try:
        snap = json.loads(texto)
        faltan = [k for k in ("fecha", "cartera", "noticias") if k not in snap]
        if faltan:
            raise ValueError(f"le faltan las claves {', '.join(faltan)}")
        _validar_fecha(snap["fecha"], "del snapshot")
        if not isinstance(snap["cartera"], list) or not isinstance(snap["noticias"], list):
            raise ValueError("'cartera' y 'noticias' tienen que ser listas")
        for i, p in enumerate(snap["cartera"]):
            if not isinstance(p, dict) or not p.get("ticker"):
                raise ValueError(f"a la posición {i + 1} de la cartera le falta 'ticker'")
            if p.get("valuacion") is None and (p.get("cantidad") is None or p.get("precio") is None):
                raise ValueError(f"a {p['ticker']} le falta 'valuacion' o 'cantidad' y 'precio'")
            float(p["valuacion"] if p.get("valuacion") is not None else p["cantidad"] * p["precio"])
        for i, n in enumerate(snap["noticias"]):
            for k in ("tickers", "fecha", "titulo", "impacto", "intensidad"):
                if k not in n:
                    raise ValueError(f"a la noticia {i + 1} le falta '{k}'")
            if not isinstance(n["tickers"], list):
                raise ValueError(f"en la noticia {i + 1}, 'tickers' tiene que ser una lista, ej. [\"GGAL\"]")
            if not isinstance(n["intensidad"], int) or isinstance(n["intensidad"], bool):
                raise ValueError(f"en la noticia {i + 1}, 'intensidad' tiene que ser 1, 2 o 3")
            senal_base(n["impacto"], n["intensidad"])
            _validar_fecha(n["fecha"], f"de la noticia {i + 1}")
        for i, h in enumerate(snap.get("hechos") or []):
            if not h.get("ticker") or not h.get("titulo"):
                raise ValueError(f"al hecho {i + 1} le falta 'ticker' o 'titulo'")
            _validar_fecha(h.get("fecha"), f"del hecho {i + 1}")
        for i, ev in enumerate(snap.get("eventos_web") or []):
            if not ev.get("ticker"):
                raise ValueError(f"al evento web {i + 1} le falta 'ticker'")
            _validar_fecha(ev.get("fecha"), f"del evento web {i + 1}")
        for ticker, ev in (snap.get("get_next_corporate_events") or {}).items():
            for k in ("next_ex_date", "next_payment_date"):
                if ev.get(k):
                    _validar_fecha(ev[k], f"de {ticker} ({k})")
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"no tiene el formato esperado ({e!r})") from e
    return snap


def _validar_fecha(valor, donde: str) -> None:
    try:
        date.fromisoformat(valor)
    except (ValueError, TypeError) as e:
        raise ValueError(f"fecha inválida {donde}: {valor!r} (usá AAAA-MM-DD)") from e


def _fecha(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _eventos(snap: dict) -> list[Evento]:
    eventos = []
    for ticker, ev in (snap.get("get_next_corporate_events") or {}).items():
        if f := _fecha(ev.get("next_ex_date")):
            eventos.append(Evento(ticker.upper(), "fecha ex (corte)", f))
        if f := _fecha(ev.get("next_payment_date")):
            eventos.append(Evento(ticker.upper(), "pago", f))
    for ev in snap.get("eventos_web") or []:
        eventos.append(Evento(ev["ticker"].upper(), ev.get("tipo", "evento"), date.fromisoformat(ev["fecha"]),
                              ev.get("detalle", ""), ev.get("fuente", "web"), ev.get("url", "")))
    return eventos


# ---------- Radar ----------

def armar_radar(snap: dict, cfg: ConfigRadar | None = None, lista_blanca: dict | None = None) -> Radar:
    """Calcula puntaje por activo, impacto en la cartera, alertas y agenda."""
    cfg = cfg or ConfigRadar()
    lista_blanca = cargar_lista_blanca() if lista_blanca is None else lista_blanca
    peso_fuera = min(pesos_por_nivel(lista_blanca).values(), default=0.5)
    hoy = date.fromisoformat(snap["fecha"])
    posiciones = pesos_cartera(snap["cartera"])
    en_cartera = {p.ticker for p in posiciones}
    avisos: list[str] = []

    noticias: list[Noticia] = []
    for n in snap["noticias"]:
        tickers = [t.upper() for t in n["tickers"]]
        fuera = [t for t in tickers if t not in en_cartera]
        if fuera:
            avisos.append(f"Se ignoran tickers que no están en la cartera: {', '.join(fuera)} "
                          f"(noticia: {n['titulo'][:60]}).")
        tickers = [t for t in tickers if t in en_cartera]
        if not tickers:
            continue
        texto = f"{n['titulo']} {n.get('resumen', '')}"
        fecha = date.fromisoformat(n["fecha"])
        edad = (hoy - fecha).days
        f = factor_tiempo(edad, cfg.vida_media_dias)
        dominio = host_de(n.get("dominio") or n.get("url", ""))
        fuente: Fuente | None = fuente_de_item(n, lista_blanca)
        en_lista = fuente is not None
        if cfg.factor_paywall is not None and not 0 < cfg.factor_paywall <= 1:
            raise ValueError("factor_paywall tiene que estar entre 0 y 1")
        peso_nivel = fuente.peso_efectivo(cfg.factor_paywall) if fuente else peso_fuera
        nivel_ok = fuente.nivel in cfg.niveles_que_cuentan if fuente else not cfg.solo_lista_blanca
        sospechosa = es_sospechosa(texto)
        noticias.append(Noticia(
            tickers=tickers, fecha=fecha, fuente=n.get("fuente", ""), titulo=n["titulo"],
            resumen=n.get("resumen", ""), url=n.get("url", ""), impacto=n["impacto"],
            intensidad=int(n["intensidad"]), oficial=bool(fuente and fuente.oficial),
            impacto_reglas=clasificar_por_reglas(texto), sospechosa=sospechosa,
            edad_dias=max(0, edad), factor_tiempo=f,
            senal=senal_base(n["impacto"], n["intensidad"]) * f * peso_nivel,
            dominio=dominio, nivel=fuente.nivel if fuente else None, peso_nivel=peso_nivel,
            paywall=bool(fuente and fuente.paywall),
            en_lista_blanca=en_lista, otras_fuentes=list(n.get("otras_fuentes") or []),
            cuenta=not sospechosa and nivel_ok,
        ))

    sospechosas = [n for n in noticias if n.sospechosa]
    if sospechosas:
        avisos.append(f"{len(sospechosas)} noticia(s) con texto que parece dar órdenes (posible prompt injection). "
                      "No cuentan para el puntaje.")
    fuera = [n for n in noticias if not n.en_lista_blanca]
    if fuera:
        avisos.append(f"{len(fuera)} noticia(s) de fuentes fuera de la lista blanca "
                      f"({', '.join(sorted({n.dominio or 'sin dominio' for n in fuera}))}). "
                      + ("No cuentan para el puntaje." if cfg.solo_lista_blanca else "Cuentan igual (lo elegiste así)."))

    activos = []
    for p in posiciones:
        propias = [n for n in noticias if p.ticker in n.tickers and n.cuenta]
        puntaje = max(-1.0, min(1.0, sum(n.senal for n in propias)))
        alerta = puntaje <= cfg.umbral_alerta and p.peso >= cfg.peso_minimo_alerta
        activos.append(ResultadoActivo(p.ticker, p.descripcion, p.tipo, p.peso, puntaje, p.peso * puntaje,
                                       len(propias), alerta))
    activos.sort(key=lambda a: a.impacto_cartera)  # lo más negativo primero

    limite = hoy + timedelta(days=cfg.dias_agenda)
    agenda = sorted((e for e in _eventos(snap) if hoy <= e.fecha <= limite and e.ticker in en_cartera),
                    key=lambda e: e.fecha)

    hechos = sorted((Hecho(h["ticker"].upper(), date.fromisoformat(h["fecha"]), h.get("tipo", "8-K"), h["titulo"],
                           h.get("url", ""), h.get("fuente", "SEC EDGAR"))
                     for h in snap.get("hechos") or [] if h["ticker"].upper() in en_cartera),
                    key=lambda h: h.fecha, reverse=True)

    noticias.sort(key=lambda n: (n.fecha, abs(n.senal)), reverse=True)
    return Radar(hoy, activos, noticias, agenda, sum(a.impacto_cartera for a in activos), avisos, hechos)


# ---------- Mostrar texto de la web sin riesgo ----------

_MD_ESPECIALES = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~$])")


def texto_seguro(texto: str) -> str:
    """Escapa Markdown y HTML: el texto de una noticia se muestra tal cual, sin links, imágenes ni fórmulas ocultas."""
    return _MD_ESPECIALES.sub(r"\\\1", " ".join(str(texto).split()))


def url_segura(url: str) -> str | None:
    """Solo acepta links https sin espacios ni comillas. Cualquier otra cosa (javascript:, data:, etc.) se descarta."""
    url = str(url or "").strip()
    if re.fullmatch(r"https://[^\s\"'<>()]+", url):
        return url
    return None
