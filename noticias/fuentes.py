"""Búsqueda de noticias por RSS, filtrada por una lista blanca de fuentes.

Pasos (ver noticias/README.md):
1. Una consulta por tenencia, con el ticker y el nombre de la empresa.
2. Fuentes que se leen fácil: RSS de Google Noticias por consulta y, para CEDEARs, los 8-K de la SEC.
3. Solo quedan las noticias cuyo dominio está en `lista_blanca.json`.
4. La misma noticia publicada en varios medios cuenta una sola vez.
5. Recién después Claude clasifica impacto e intensidad (no se hace acá).

Este módulo solo LEE: baja RSS por https y devuelve datos. El texto que baja es información
no confiable: nunca se ejecuta ni se usa como instrucción.
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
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
    oficial: bool
    titulo: str
    url: str
    otras_fuentes: list[str] = field(default_factory=list)


# ---------- Lista blanca ----------

def cargar_lista_blanca(path: Path | str = LISTA_BLANCA) -> dict[str, tuple[str, bool]]:
    """{dominio: (nombre, es_oficial)}."""
    datos = json.loads(Path(path).read_text(encoding="utf-8"))
    lista: dict[str, tuple[str, bool]] = {}
    for grupo, dominios in datos.items():
        if grupo.startswith("_"):
            continue
        for dominio, nombre in dominios.items():
            lista[dominio.lower()] = (nombre, grupo == "oficiales")
    return lista


def host_de(url_o_host: str) -> str:
    texto = (url_o_host or "").strip().lower()
    if "://" in texto:
        texto = urllib.parse.urlsplit(texto).hostname or ""
    return texto.removeprefix("www.")


def en_lista_blanca(url_o_host: str, lista: dict[str, tuple[str, bool]]) -> tuple[str, bool] | None:
    """(nombre, es_oficial) si el dominio o un dominio padre está en la lista. Si no, None.

    'es.finance.yahoo.com' no pasa por tener 'yahoo.com' parecido: tiene que terminar en '.<dominio>'.
    """
    host = host_de(url_o_host)
    if not host:
        return None
    for dominio, valor in lista.items():
        if host == dominio or host.endswith("." + dominio):
            return valor
    return None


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


def url_sec_8k(ticker: str) -> str:
    """Feed Atom con los últimos 8-K (hechos relevantes) de una empresa de EE.UU."""
    return ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&type=8-K&dateb=&owner=include"
            f"&count=10&output=atom&CIK={urllib.parse.quote(ticker)}")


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


def parsear_rss(xml: bytes | str) -> list[dict]:
    """Ítems de un RSS de Google Noticias: título (sin el ' - Medio' del final), link, fecha, medio y dominio."""
    raiz = ET.fromstring(xml)
    items = []
    for it in raiz.iter("item"):
        fuente = it.find("source")
        nombre = (fuente.text or "").strip() if fuente is not None else ""
        titulo = (it.findtext("title") or "").strip()
        if nombre and titulo.endswith(f" - {nombre}"):
            titulo = titulo[: -len(nombre) - 3].strip()
        items.append({
            "titulo": titulo,
            "url": (it.findtext("link") or "").strip(),
            "fecha": _fecha_iso(it.findtext("pubDate")),
            "fuente": nombre,
            "dominio": host_de(fuente.get("url", "")) if fuente is not None else host_de(it.findtext("link") or ""),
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
            "fuente": "SEC",
            "dominio": "sec.gov",
        })
    return items


def bajar(url: str, user_agent: str = USER_AGENT) -> bytes:
    """GET por https con tiempo y tamaño máximos."""
    if not url.startswith("https://"):
        raise ValueError("solo se aceptan URLs https")
    pedido = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(pedido, timeout=TIMEOUT_S) as r:  # noqa: S310 (https verificado arriba)
        datos = r.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise ValueError(f"respuesta demasiado grande ({url})")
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


def filtrar_y_deduplicar(items_por_ticker: dict[str, list[dict]], lista: dict[str, tuple[str, bool]],
                         hoy: date, dias: int = 30, consultas: dict[str, str] | None = None,
                         ) -> tuple[list[Candidata], dict[str, int]]:
    """Deja solo fuentes de la lista blanca y de los últimos `dias`, y junta las repetidas.

    Si la misma noticia aparece en varios medios queda una sola: primero la fuente oficial,
    después la más vieja (la que la publicó primero). Los otros medios quedan en `otras_fuentes`.
    Si la misma noticia sale para dos tickers, queda una con los dos tickers.
    Dos notas son la misma si los títulos se parecen (`similares`), salen con 1 día o menos de diferencia
    y son de medios distintos (un medio no publica dos veces la misma nota; y dos 8-K de la SEC
    con el mismo título son hechos distintos).
    """
    consultas = consultas or {}
    palabras_busqueda = {t: normalizar(consultas.get(t, t)) for t in items_por_ticker}
    desde = hoy - timedelta(days=dias)
    est = {"leidas": 0, "fuera_de_lista": 0, "viejas_o_sin_fecha": 0, "duplicadas": 0, "quedan": 0}
    candidatas: list[Candidata] = []
    for ticker, items in items_por_ticker.items():
        for it in items:
            est["leidas"] += 1
            permitido = en_lista_blanca(it.get("dominio") or it.get("url", ""), lista)
            if permitido is None:
                est["fuera_de_lista"] += 1
                continue
            fecha = it.get("fecha")
            if not fecha or not desde <= date.fromisoformat(fecha) <= hoy:
                est["viejas_o_sin_fecha"] += 1
                continue
            nombre, oficial = permitido
            nueva = Candidata([ticker], fecha, nombre, host_de(it.get("dominio") or it.get("url", "")), oficial,
                              it.get("titulo", ""), it.get("url", ""))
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
            if (nueva.oficial, igual.fecha) > (igual.oficial, nueva.fecha):  # la nueva es mejor: se queda ella
                otras = [igual.fuente, *igual.otras_fuentes]
                igual.fecha, igual.fuente, igual.dominio, igual.oficial = nueva.fecha, nueva.fuente, nueva.dominio, nueva.oficial
                igual.titulo, igual.url, igual.otras_fuentes = nueva.titulo, nueva.url, otras
            elif nueva.fuente != igual.fuente and nueva.fuente not in igual.otras_fuentes:
                igual.otras_fuentes.append(nueva.fuente)
    candidatas.sort(key=lambda c: (c.fecha, c.oficial), reverse=True)
    est["quedan"] = len(candidatas)
    return candidatas, est


# ---------- Todo junto ----------

def buscar(cartera: list[dict], hoy: date, dias: int = 30, lista: dict | None = None,
           sec_user_agent: str | None = None) -> tuple[list[Candidata], dict[str, int], list[str]]:
    """Baja los RSS de cada tenencia y devuelve (candidatas, estadísticas, avisos).

    La SEC pide un User-Agent con un contacto: si `sec_user_agent` es None, los 8-K no se bajan.
    """
    lista = lista or cargar_lista_blanca()
    avisos: list[str] = []
    items: dict[str, list[dict]] = {}
    for p in cartera:
        ticker = p["ticker"].upper()
        texto, edicion = consulta_para(ticker, p.get("descripcion", ""), p.get("tipo", ""))
        try:
            items[ticker] = parsear_rss(bajar(url_google_news(texto, edicion, dias)))
        except Exception as e:  # una fuente caída no frena al resto
            avisos.append(f"No pude leer Google Noticias para {ticker}: {e}")
            items[ticker] = []
        if p.get("tipo") == "cedear":
            if sec_user_agent:
                try:
                    items[ticker] += parsear_atom_sec(bajar(url_sec_8k(ticker), sec_user_agent))
                except Exception as e:
                    avisos.append(f"No pude leer los 8-K de la SEC para {ticker}: {e}")
    if not sec_user_agent and any(p.get("tipo") == "cedear" for p in cartera):
        avisos.append("Sin SEC_USER_AGENT: no se bajaron los 8-K de la SEC (la SEC pide un contacto en el User-Agent).")
    consultas = {p["ticker"].upper(): consulta_para(p["ticker"].upper(), p.get("descripcion", ""), p.get("tipo", ""))[0]
                 for p in cartera}
    candidatas, est = filtrar_y_deduplicar(items, lista, hoy, dias, consultas)
    return candidatas, est, avisos


def a_dict(c: Candidata) -> dict:
    return asdict(c)
