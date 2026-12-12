"""Búsqueda de noticias por RSS y APIs, filtrada por una lista blanca de fuentes por niveles.

Dos carriles (ver docs/modulos/noticias.md):
- Verdad dura: hechos relevantes de la SEC (8-K de empresas de EE.UU., 6-K de ADRs argentinos).
  Son hechos: no se clasifican por sentimiento.
- Contexto: RSS de Yahoo Finance y Nasdaq por ticker, Google Noticias por consulta y, si hay clave,
  Finnhub y Marketaux. Solo quedan las noticias de `lista_blanca.json`, con el nivel de su fuente.

La misma noticia publicada en varios medios cuenta una sola vez: queda la de mejor nivel.
Recién después Claude clasifica impacto e intensidad (no se hace acá).

Este módulo solo LEE: baja RSS y JSON por https y devuelve datos. El texto que baja es información
no confiable: nunca se ejecuta ni se usa como instrucción. No baja artículos completos ni saltea paywalls:
de los medios pagos usa solo el título y el resumen que ellos mismos publican en el RSS o la API.
"""
from __future__ import annotations

import fnmatch
import json
import re
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from defusedxml import ElementTree as ET  # parser de XML seguro para contenido de internet

LISTA_BLANCA = Path(__file__).parent / "lista_blanca.json"
MAX_BYTES = 3_000_000          # un RSS más grande que esto se descarta
TIMEOUT_S = 15
USER_AGENT = "radar-noticias/0.1 (lector RSS)"

EDICIONES = {
    "ar": "hl=es-419&gl=AR&ceid=AR:es-419",   # medios argentinos, en español
    "us": "hl=en-US&gl=US&ceid=US:en",        # medios de EE.UU., en inglés
}

# Consultas para los tickers de la cartera de ejemplo. Para otros tickers se usa la descripción de la cartera.
CONSULTAS = {
    "GGAL": ('"GGAL" OR "Grupo Galicia"', "ar"),
    "YPFD": ('"YPF"', "ar"),
    "PAMP": ('"Pampa Energía"', "ar"),
    "AL30": ('"AL30" OR "bonos soberanos" OR "riesgo país"', "ar"),
    "MELI": ('"MercadoLibre" OR "MELI"', "us"),
    "AAPL": ('"Apple" AAPL', "us"),
    "NVDA": ('"Nvidia" NVDA', "us"),
    "KO": ('"Coca-Cola" KO', "us"),
}


@dataclass
class Candidata:
    tickers: list[str]
    fecha: str               # AAAA-MM-DD
    fuente: str
    dominio: str
    nivel: int               # 1 = fuente primaria, 2 = agencia, 3 = plataforma o bróker
    peso_nivel: float        # w del nivel (1,0 / 0,8 / 0,5 por defecto), ya multiplicado por el factor de paywall
    titulo: str
    url: str
    resumen: str = ""        # el resumen que publica el propio medio en su RSS o API (puede estar vacío)
    otras_fuentes: list[str] = field(default_factory=list)
    paywall: bool = False    # el medio cobra por la nota completa: solo se leyó título y resumen

    @property
    def oficial(self) -> bool:
        return self.nivel == 1


@dataclass
class Hecho:
    """Carril de verdad dura: un hecho relevante presentado ante un regulador. No lleva sentimiento."""
    ticker: str
    fecha: str
    tipo: str                # 8-K, 6-K
    titulo: str
    url: str
    fuente: str = "SEC EDGAR"
    nivel: int = 1


@dataclass(frozen=True)
class Fuente:
    nombre: str
    nivel: int
    peso: float
    solo_rutas: tuple[str, ...] = ()      # si hay, solo pasan URLs con estas rutas
    excluir_rutas: tuple[str, ...] = ()   # rutas que no pasan (opinión, por ejemplo)
    paywall: bool = False                 # cobra por la nota completa: solo se lee título y resumen
    factor_paywall: float = 1.0           # p: multiplica el peso si hay paywall

    @property
    def oficial(self) -> bool:
        return self.nivel == 1

    def peso_efectivo(self, factor_paywall: float | None = None) -> float:
        """w_nivel, o w_nivel * p si el medio tiene paywall. `factor_paywall` reemplaza al de la lista."""
        p = self.factor_paywall if factor_paywall is None else factor_paywall
        return self.peso * (p if self.paywall else 1.0)


# ---------- Lista blanca ----------

def cargar_lista_blanca(path: Path | str = LISTA_BLANCA) -> dict[str, Fuente]:
    """{dominio: Fuente}. Cada fuente sabe su nivel, el peso del nivel y sus reglas de ruta."""
    datos = json.loads(Path(path).read_text(encoding="utf-8"))
    factor = float(datos.get("factor_paywall", 1.0))
    if not 0 < factor <= 1:
        raise ValueError("factor_paywall tiene que estar entre 0 y 1")
    lista: dict[str, Fuente] = {}
    for nivel, grupo in datos["niveles"].items():
        peso = float(grupo["peso"])
        if not 0 < peso <= 1:
            raise ValueError(f"el peso del nivel {nivel} tiene que estar entre 0 y 1")
        for dominio, valor in grupo["fuentes"].items():
            if isinstance(valor, str):
                valor = {"nombre": valor}
            dominio = dominio.lower()
            if dominio in lista:
                raise ValueError(f"{dominio} está en dos niveles")
            lista[dominio] = Fuente(valor["nombre"], int(nivel), peso, tuple(valor.get("solo_rutas", ())),
                                    tuple(valor.get("excluir_rutas", ())), bool(valor.get("paywall", False)), factor)
    return lista


def pesos_por_nivel(lista: dict[str, Fuente]) -> dict[int, float]:
    return {f.nivel: f.peso for f in lista.values()}


def factor_paywall(lista: dict[str, Fuente]) -> float:
    return next((f.factor_paywall for f in lista.values()), 1.0)


def host_de(url_o_host: str) -> str:
    texto = (url_o_host or "").strip().lower()
    if "://" in texto:
        texto = urllib.parse.urlsplit(texto).hostname or ""
    return texto.removeprefix("www.").rstrip(".")


def _ruta_permitida(fuente: Fuente, ruta: str | None) -> bool:
    """ruta None = no se conoce (por ejemplo, un link de Google Noticias que redirige)."""
    coincide = lambda patrones: any(fnmatch.fnmatchcase(ruta, p + "*") for p in patrones)  # noqa: E731
    if fuente.solo_rutas:
        return ruta is not None and coincide(fuente.solo_rutas)
    if fuente.excluir_rutas and ruta is not None:
        return not coincide(fuente.excluir_rutas)
    return True


def en_lista_blanca(url_o_host: str, lista: dict[str, Fuente]) -> Fuente | None:
    """La fuente si el dominio (o un dominio padre) está en la lista y la ruta está permitida. Si no, None.

    'finance.yahoo.com.falso.ru' no pasa: el host tiene que ser el dominio o terminar en '.<dominio>'.
    Si hay varios dominios posibles, gana el más largo (el más específico).
    Si se pasa solo un host (sin ruta), las fuentes con `solo_rutas` no pasan: no se puede saber la sección.
    """
    host = host_de(url_o_host)
    if not host:
        return None
    candidatos = [d for d in lista if host == d or host.endswith("." + d)]
    if not candidatos:
        return None
    fuente = lista[max(candidatos, key=len)]
    ruta = urllib.parse.urlsplit(url_o_host.strip()).path or "/" if "://" in (url_o_host or "") else None
    return fuente if _ruta_permitida(fuente, ruta) else None


def fuente_de_item(item: dict, lista: dict[str, Fuente]) -> Fuente | None:
    """Usa el link si es del mismo medio (así se puede mirar la ruta). Si el link es de otro lado
    (Google Noticias, Finnhub), usa el campo 'dominio' del medio, sin ruta."""
    url, dominio = item.get("url") or "", item.get("dominio") or ""
    if url and (not dominio or host_de(url) == host_de(dominio)):
        return en_lista_blanca(url, lista)
    return en_lista_blanca(dominio, lista)


# ---------- Consultas ----------

def consulta_para(ticker: str, descripcion: str = "", tipo: str = "") -> tuple[str, str]:
    """(texto de búsqueda, edición). CEDEARs en la edición de EE.UU.; el resto en la argentina."""
    if ticker in CONSULTAS:
        return CONSULTAS[ticker]
    nombre = re.sub(r"\(.*?\)", "", descripcion).strip()
    texto = f'"{ticker}" OR "{nombre}"' if nombre and nombre.upper() != ticker else f'"{ticker}"'
    return texto, "us" if tipo == "cedear" else "ar"


def url_google_news(consulta: str, edicion: str, dias: int = 30) -> str:
    q = urllib.parse.quote(f"{consulta} when:{dias}d")
    return f"https://news.google.com/rss/search?q={q}&{EDICIONES[edicion]}"


# Acciones argentinas con ADR en EE.UU.: ticker local -> (ticker en EE.UU.). Presentan 6-K ante la SEC.
ADR_ARGENTINOS = {
    "GGAL": "GGAL", "YPFD": "YPF", "PAMP": "PAM", "BMA": "BMA", "BBAR": "BBAR", "SUPV": "SUPV",
    "CRES": "CRESY", "IRSA": "IRS", "LOMA": "LOMA", "TGSU2": "TGS", "CEPU": "CEPU", "EDN": "EDN",
    "VIST": "VIST", "TEO": "TEO",
}


def simbolo_eeuu(ticker: str, tipo: str = "") -> str | None:
    """Ticker en EE.UU. (para la SEC, Yahoo y Nasdaq). None si el activo cotiza solo en Argentina."""
    if ticker in ADR_ARGENTINOS:
        return ADR_ARGENTINOS[ticker]
    if tipo == "cedear" or ticker in {"MELI", "AAPL", "NVDA", "KO"}:
        return ticker
    return None


def formulario_sec(ticker: str) -> str:
    """6-K para emisores extranjeros (ADRs argentinos); 8-K para empresas de EE.UU."""
    return "6-K" if ticker in ADR_ARGENTINOS else "8-K"


def url_sec(simbolo: str, formulario: str = "8-K") -> str:
    """Feed Atom con los últimos hechos relevantes (8-K o 6-K) de una empresa en la SEC."""
    return (f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&type={formulario}&dateb=&owner=include"
            f"&count=10&output=atom&CIK={urllib.parse.quote(simbolo)}")


def url_sec_8k(ticker: str) -> str:
    return url_sec(ticker, "8-K")


def url_yahoo(simbolo: str) -> str:
    return f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={urllib.parse.quote(simbolo)}&region=US&lang=en-US"


def url_nasdaq(simbolo: str) -> str:
    return f"https://www.nasdaq.com/feed/rssoutbound?symbol={urllib.parse.quote(simbolo)}"


def url_finnhub(simbolo: str, desde: date, hasta: date) -> str:
    """La clave va en el encabezado X-Finnhub-Token, no en la URL."""
    return (f"https://finnhub.io/api/v1/company-news?symbol={urllib.parse.quote(simbolo)}"
            f"&from={desde.isoformat()}&to={hasta.isoformat()}")


def url_marketaux(simbolo: str, desde: date, dominios: list[str]) -> str:
    """Marketaux filtra por dominio del lado del servidor. La clave se agrega al bajar (no se guarda en avisos)."""
    q = urllib.parse.urlencode({"symbols": simbolo, "filter_entities": "true", "language": "en,es",
                                "published_after": desde.isoformat(), "domains": ",".join(dominios)})
    return f"https://api.marketaux.com/v1/news/all?{q}"


# ---------- Lectura de RSS / Atom ----------

_SUFIJO_FUENTE = re.compile(r"\s+-\s+[^-]{1,60}$")


def _fecha_iso(texto: str | None) -> str | None:
    if not texto:
        return None
    try:
        return parsedate_to_datetime(texto).date().isoformat()   # RSS: "Tue, 24 Nov 2026 08:00:00 GMT"
    except (TypeError, ValueError):
        pass
    try:
        return date.fromisoformat(texto[:10]).isoformat()        # Atom: "2026-12-04T16:05:11-05:00"
    except ValueError:
        return None


def _texto_plano(html: str, maximo: int = 500) -> str:
    texto = re.sub(r"<[^>]+>", " ", html or "")
    texto = texto.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    return " ".join(texto.split())[:maximo]


def parsear_rss(xml: bytes | str) -> list[dict]:
    """Ítems de un RSS (Google Noticias, Yahoo Finance, Nasdaq): título (sin el ' - Medio' del final),
    link, fecha, medio, dominio y el resumen que publica el medio."""
    raiz = ET.fromstring(xml)
    items = []
    for it in raiz.iter("item"):
        fuente = it.find("source")
        nombre = (fuente.text or "").strip() if fuente is not None else ""
        titulo = (it.findtext("title") or "").strip()
        if nombre and titulo.endswith(f" - {nombre}"):
            titulo = titulo[: -len(nombre) - 3].strip()
        resumen = _texto_plano(it.findtext("description") or "")
        if fuente is not None or resumen.startswith(titulo[:40]):  # Google Noticias repite el título: no sirve
            resumen = ""
        items.append({
            "titulo": titulo,
            "url": (it.findtext("link") or "").strip(),
            "fecha": _fecha_iso(it.findtext("pubDate")),
            "fuente": nombre,
            "dominio": host_de(fuente.get("url", "")) if fuente is not None else host_de(it.findtext("link") or ""),
            "resumen": resumen,
        })
    return items


def parsear_atom_sec(xml: bytes | str) -> list[dict]:
    """Entradas del feed Atom de 8-K de la SEC."""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    raiz = ET.fromstring(xml)
    items = []
    for e in raiz.findall("a:entry", ns):
        link = e.find("a:link", ns)
        resumen = re.sub(r"<[^>]+>", " ", e.findtext("a:summary", default="", namespaces=ns) or "")
        partes = re.findall(r"Item \d+\.\d+:.*?(?=Item \d+\.\d+:|$)", " ".join(resumen.split()))
        detalle = " | ".join(x.strip() for x in partes)
        tipo = e.find("a:category", ns).get("term", "8-K") if e.find("a:category", ns) is not None else "8-K"
        titulo = f"{tipo}: {detalle}" if detalle else (e.findtext("a:title", default="", namespaces=ns) or "").strip()
        items.append({
            "titulo": titulo[:300],
            "url": link.get("href", "") if link is not None else "",
            "fecha": _fecha_iso(e.findtext("a:updated", default="", namespaces=ns)),
            "fuente": "SEC EDGAR",
            "dominio": "sec.gov",
            "tipo": tipo,
        })
    return items


# Finnhub a veces devuelve links propios (finnhub.io/api/news?id=...): el medio sale del campo 'source'.
_ALIAS_FINNHUB = {
    "reuters": "reuters.com", "yahoo": "finance.yahoo.com", "bloomberg": "bloomberg.com",
    "marketwatch": "marketwatch.com", "seekingalpha": "seekingalpha.com", "businesswire": "businesswire.com",
    "globenewswire": "globenewswire.com", "prnewswire": "prnewswire.com", "nasdaq": "nasdaq.com",
    "barrons": "barrons.com", "wsj": "wsj.com", "ft": "ft.com", "investing.com": "investing.com",
}


def parsear_finnhub(texto: bytes | str) -> list[dict]:
    items = []
    for n in json.loads(texto):
        url = str(n.get("url") or "")
        fuente = str(n.get("source") or "")
        dominio = host_de(url)
        if dominio.endswith("finnhub.io"):
            dominio = _ALIAS_FINNHUB.get(fuente.lower().replace(" ", ""), "")
        try:
            fecha = datetime.fromtimestamp(int(n["datetime"]), tz=timezone.utc).date().isoformat()
        except (KeyError, TypeError, ValueError, OverflowError):
            fecha = None
        items.append({"titulo": str(n.get("headline") or "").strip(), "url": url, "fecha": fecha,
                      "fuente": fuente, "dominio": dominio, "resumen": _texto_plano(str(n.get("summary") or ""))})
    return items


def parsear_marketaux(texto: bytes | str) -> list[dict]:
    return [{"titulo": str(n.get("title") or "").strip(), "url": str(n.get("url") or ""),
             "fecha": _fecha_iso(str(n.get("published_at") or "")), "fuente": str(n.get("source") or ""),
             "dominio": host_de(str(n.get("source") or n.get("url") or "")),
             "resumen": _texto_plano(str(n.get("description") or ""))}
            for n in json.loads(texto).get("data", [])]


def bajar(url: str, user_agent: str = USER_AGENT, encabezados: dict[str, str] | None = None) -> bytes:
    """GET por https con tiempo y tamaño máximos. Los errores no incluyen la URL (puede llevar una clave)."""
    if not url.startswith("https://"):
        raise ValueError("solo se aceptan URLs https")
    pedido = urllib.request.Request(url, headers={"User-Agent": user_agent, **(encabezados or {})})
    with urllib.request.urlopen(pedido, timeout=TIMEOUT_S) as r:  # noqa: S310 (https verificado arriba)
        datos = r.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise ValueError(f"respuesta demasiado grande ({host_de(url)})")
    return datos


# ---------- Filtro y duplicados ----------

_VACIAS = set(
    "los las que por con del una uno unos unas para sus como mas pero sin sobre tras entre hasta desde este esta "
    "esto ese esa hay fue son ser the and for with its from that this into after over will says said".split())


def normalizar(titulo: str) -> set[str]:
    """Raíces de las palabras del título: minúscula, sin acentos ni signos, sin palabras vacías.

    '1.700' y '1700' quedan iguales, y cada palabra se corta a 6 letras para juntar
    'préstamo' con 'préstamos' o 'inversión' con 'inversiones'.
    """
    t = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(?<=\d)[.,](?=\d)", "", t)
    return {p[:6] for p in re.findall(r"[a-z0-9$]+", t) if len(p) > 2 and p not in _VACIAS and p != "or"}


def similares(a: str, b: str, ignorar: set[str] = frozenset(), umbral: float = 0.6, minimo: int = 3) -> bool:
    """Mismo hecho contado por dos medios.

    Se sacan las palabras de la búsqueda (`ignorar`, ej. 'riesgo país'), porque todas las notas las tienen.
    Son la misma noticia si comparten al menos `minimo` palabras y al menos el 60% del título más corto
    (coeficiente de superposición: |A ∩ B| / min(|A|, |B|)).
    """
    pa, pb = normalizar(a) - ignorar, normalizar(b) - ignorar
    if not pa or not pb:
        return False
    comunes = len(pa & pb)
    return comunes >= minimo and comunes / min(len(pa), len(pb)) >= umbral


def filtrar_y_deduplicar(items_por_ticker: dict[str, list[dict]], lista: dict[str, Fuente],
                         hoy: date, dias: int = 30, consultas: dict[str, str] | None = None,
                         ) -> tuple[list[Candidata], dict[str, int]]:
    """Deja solo fuentes de la lista blanca y de los últimos `dias`, y junta las repetidas.

    Si la misma noticia aparece en varios medios queda una sola: primero la de mejor nivel (1 antes que 3),
    a igual nivel la que no tiene paywall (se puede leer entera), y después la más vieja (la que la publicó primero). Los otros medios quedan en `otras_fuentes`.
    Si la misma noticia sale para dos tickers, queda una con los dos tickers.
    Dos notas son la misma si los títulos se parecen (`similares`), salen con 1 día o menos de diferencia
    y son de medios distintos (un medio no publica dos veces la misma nota; y dos 8-K de la SEC
    con el mismo título son hechos distintos).
    """
    consultas = consultas or {}
    palabras_busqueda = {t: normalizar(consultas.get(t, t)) for t in items_por_ticker}
    desde = hoy - timedelta(days=dias)
    est = {"leidas": 0, "fuera_de_lista": 0, "viejas_o_sin_fecha": 0, "duplicadas": 0, "quedan": 0,
           "nivel_1": 0, "nivel_2": 0, "nivel_3": 0}
    candidatas: list[Candidata] = []
    vistas: set[str] = set()   # la misma URL bajada de dos fuentes (ej. Yahoo y Finnhub) se lee una vez
    for ticker, items in items_por_ticker.items():
        for it in items:
            clave = f"{ticker}|{it.get('url', '')}"
            if it.get("url") and clave in vistas:
                continue
            vistas.add(clave)
            est["leidas"] += 1
            fuente = fuente_de_item(it, lista)
            if fuente is None:
                est["fuera_de_lista"] += 1
                continue
            fecha = it.get("fecha")
            if not fecha or not desde <= date.fromisoformat(fecha) <= hoy:
                est["viejas_o_sin_fecha"] += 1
                continue
            dominio = host_de(it.get("dominio") or it.get("url", ""))
            nueva = Candidata([ticker], fecha, fuente.nombre, dominio, fuente.nivel, fuente.peso_efectivo(),
                              it.get("titulo", ""), it.get("url", ""), it.get("resumen", "") or "",
                              paywall=fuente.paywall)
            ignorar = set(palabras_busqueda[ticker])
            igual = next((c for c in candidatas
                          if c.dominio != nueva.dominio
                          and abs((date.fromisoformat(c.fecha) - date.fromisoformat(fecha)).days) <= 1
                          and similares(c.titulo, nueva.titulo,
                                        ignorar.union(*(palabras_busqueda.get(t, set()) for t in c.tickers)))),
                         None)
            if igual is None:
                candidatas.append(nueva)
                continue
            est["duplicadas"] += 1
            if ticker not in igual.tickers:
                igual.tickers.append(ticker)
            # La nueva es mejor si tiene mejor nivel; a igual nivel, si no tiene paywall; después, si salió antes.
            if (nueva.nivel, nueva.paywall, nueva.fecha) < (igual.nivel, igual.paywall, igual.fecha):
                otras = [igual.fuente, *igual.otras_fuentes]
                for k in ("fecha", "fuente", "dominio", "nivel", "peso_nivel", "titulo", "url", "paywall"):
                    setattr(igual, k, getattr(nueva, k))
                igual.resumen = nueva.resumen or igual.resumen
                igual.otras_fuentes = [f for f in otras if f != nueva.fuente]
            elif nueva.fuente != igual.fuente and nueva.fuente not in igual.otras_fuentes:
                igual.otras_fuentes.append(nueva.fuente)
                igual.resumen = igual.resumen or nueva.resumen
    candidatas.sort(key=lambda c: (c.fecha, -c.nivel), reverse=True)
    est["quedan"] = len(candidatas)
    for c in candidatas:
        est[f"nivel_{c.nivel}"] += 1
    return candidatas, est


def filtrar_hechos(items_por_ticker: dict[str, list[dict]], hoy: date, dias: int = 30) -> list[Hecho]:
    """Carril de verdad dura: hechos de la SEC de los últimos `dias`, del más nuevo al más viejo."""
    desde = hoy - timedelta(days=dias)
    hechos = [Hecho(t, it["fecha"], it.get("tipo", "8-K"), it.get("titulo", ""), it.get("url", ""))
              for t, items in items_por_ticker.items() for it in items
              if it.get("fecha") and desde <= date.fromisoformat(it["fecha"]) <= hoy]
    return sorted(hechos, key=lambda h: h.fecha, reverse=True)


# ---------- Todo junto ----------

@dataclass
class Claves:
    """Datos opcionales. Salen de variables de entorno; nunca se guardan en archivos ni en avisos."""
    sec_user_agent: str | None = None
    finnhub: str | None = None
    marketaux: str | None = None
    google_noticias: bool = True


def buscar(cartera: list[dict], hoy: date, dias: int = 30, lista: dict | None = None,
           sec_user_agent: str | None = None, claves: Claves | None = None,
           ) -> tuple[list[Candidata], dict[str, int], list[str], list[Hecho]]:
    """Baja las fuentes de cada tenencia y devuelve (candidatas, estadísticas, avisos, hechos).

    La SEC pide un User-Agent con un contacto: sin él, no se bajan los 8-K / 6-K.
    """
    lista = lista or cargar_lista_blanca()
    claves = claves or Claves(sec_user_agent=sec_user_agent)
    if sec_user_agent and not claves.sec_user_agent:
        claves.sec_user_agent = sec_user_agent
    avisos: list[str] = []
    items: dict[str, list[dict]] = {}
    sec: dict[str, list[dict]] = {}
    desde = hoy - timedelta(days=dias)
    dominios = sorted(lista)

    def leer(nombre: str, ticker: str, funcion) -> list[dict]:
        try:
            return funcion()
        except Exception as e:  # una fuente caída no frena al resto
            avisos.append(f"No pude leer {nombre} para {ticker}: {type(e).__name__}: {e}")
            return []

    for p in cartera:
        ticker = p["ticker"].upper()
        simbolo = simbolo_eeuu(ticker, p.get("tipo", ""))
        items[ticker] = []
        if claves.google_noticias:
            texto, edicion = consulta_para(ticker, p.get("descripcion", ""), p.get("tipo", ""))
            items[ticker] += leer("Google Noticias", ticker,
                                  lambda: parsear_rss(bajar(url_google_news(texto, edicion, dias))))
        if simbolo:
            items[ticker] += leer("Yahoo Finance", ticker, lambda: parsear_rss(bajar(url_yahoo(simbolo))))
            items[ticker] += leer("Nasdaq", ticker, lambda: parsear_rss(bajar(url_nasdaq(simbolo))))
            if claves.finnhub:
                items[ticker] += leer("Finnhub", ticker, lambda: parsear_finnhub(bajar(
                    url_finnhub(simbolo, desde, hoy), encabezados={"X-Finnhub-Token": claves.finnhub})))
            if claves.marketaux:
                items[ticker] += leer("Marketaux", ticker, lambda: parsear_marketaux(bajar(
                    url_marketaux(simbolo, desde, dominios) + "&api_token=" + urllib.parse.quote(claves.marketaux))))
            if claves.sec_user_agent:
                formulario = formulario_sec(ticker)
                sec[ticker] = leer(f"los {formulario} de la SEC", ticker,
                                   lambda: parsear_atom_sec(bajar(url_sec(simbolo, formulario), claves.sec_user_agent)))
    if not claves.sec_user_agent and any(simbolo_eeuu(p["ticker"].upper(), p.get("tipo", "")) for p in cartera):
        avisos.append("Sin SEC_USER_AGENT: no se bajaron los 8-K / 6-K de la SEC (la SEC pide un contacto en el "
                      "User-Agent).")
    consultas = {p["ticker"].upper(): consulta_para(p["ticker"].upper(), p.get("descripcion", ""), p.get("tipo", ""))[0]
                 for p in cartera}
    candidatas, est = filtrar_y_deduplicar(items, lista, hoy, dias, consultas)
    hechos = filtrar_hechos(sec, hoy, dias)
    est["hechos_sec"] = len(hechos)
    return candidatas, est, avisos, hechos


def a_dict(c: Candidata | Hecho) -> dict:
    d = asdict(c)
    if isinstance(c, Candidata):
        d["oficial"] = c.oficial
    return d
