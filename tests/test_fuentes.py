import json
from datetime import date
from pathlib import Path

import pytest

from noticias import buscar as cli_buscar
from noticias import fuentes
from noticias.fuentes import (cargar_lista_blanca, consulta_para, en_lista_blanca, filtrar_y_deduplicar,
                              parsear_atom_sec, parsear_rss, similares, url_google_news)

DATOS = Path(__file__).parent / "datos"
HOY = date(2026, 12, 12)
LISTA = cargar_lista_blanca()


def _it(titulo, dominio, fecha="2026-12-10", url=None):
    return {"titulo": titulo, "dominio": dominio, "fecha": fecha, "url": url or f"https://{dominio}/x"}


# ---------- Lista blanca por niveles ----------

def _nom_nivel(host):
    f = en_lista_blanca(host, LISTA)
    return (f.nombre, f.nivel) if f else None


@pytest.mark.parametrize("host, esperado", [
    ("https://www.sec.gov/Archives/edgar/data/1", ("SEC EDGAR", 1)),
    ("https://www.prnewswire.com/news-releases/x.html", ("PR Newswire", 1)),
    ("https://investors.coca-colacompany.com", ("Coca-Cola (inversores)", 1)),
    ("https://www.reuters.com/markets/x", ("Reuters", 2)),
    ("bloomberglinea.com", ("Bloomberg Línea", 2)),
    ("https://finance.yahoo.com/news/x.html", ("Yahoo Finance", 3)),
    ("https://es.finance.yahoo.com/noticias/x.html", ("Yahoo Finance", 3)),   # subdominio
    ("https://finance.yahoo.com.noticias-falsas.ru/x", None),                 # parecido, pero es otro dominio
    ("https://falsoreuters.com/x", None),                                     # tiene que ser el dominio o un subdominio
    ("https://es-us.noticias.yahoo.com/x", None),                             # Yahoo Noticias no es Yahoo Finance
    ("", None),
])
def test_lista_blanca(host, esperado):
    assert _nom_nivel(host) == esperado


@pytest.mark.parametrize("dominio", ["ambito.com", "infobae.com", "lanacion.com.ar", "clarin.com", "cronista.com",
                                     "iprofesional.com", "forbesargentina.com"])
def test_diarios_generalistas_afuera(dominio):
    assert en_lista_blanca(f"https://www.{dominio}/economia/nota", LISTA) is None


def test_paywall():
    assert fuentes.factor_paywall(LISTA) == 0.7
    for d in ("bloomberg.com", "ft.com", "wsj.com", "barrons.com", "reuters.com", "seekingalpha.com"):
        assert LISTA[d].paywall, d
    for d in ("sec.gov", "businesswire.com", "bloomberglinea.com", "apnews.com", "finance.yahoo.com"):
        assert not LISTA[d].paywall, d
    assert LISTA["bloomberg.com"].peso_efectivo() == pytest.approx(0.8 * 0.7)
    assert LISTA["bloomberg.com"].peso_efectivo(1.0) == 0.8      # sin castigo
    assert LISTA["apnews.com"].peso_efectivo(0.3) == 0.8         # sin paywall no cambia


def test_factor_paywall_mal_armado(tmp_path):
    archivo = tmp_path / "lista.json"
    archivo.write_text(json.dumps({"factor_paywall": 0, "niveles": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="factor_paywall"):
        cargar_lista_blanca(archivo)


def test_a_igual_nivel_gana_la_que_no_tiene_paywall():
    items = {"AAPL": [
        _it("Apple beats estimates as iPhone sales hit record", "bloomberg.com", "2026-12-03"),
        _it("Apple beats estimates as iPhone sales hit record", "apnews.com", "2026-12-04"),
    ]}
    cands, _ = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"AAPL": '"Apple" AAPL'})
    assert len(cands) == 1 and cands[0].fuente == "AP" and not cands[0].paywall
    assert cands[0].otras_fuentes == ["Bloomberg"] and cands[0].peso_nivel == 0.8


def test_pesos_por_nivel():
    assert fuentes.pesos_por_nivel(LISTA) == {1: 1.0, 2: 0.8, 3: 0.5}
    assert all(LISTA[d].oficial for d in ("sec.gov", "cnv.gov.ar", "byma.com.ar", "businesswire.com"))


@pytest.mark.parametrize("url, pasa", [
    ("https://seekingalpha.com/news/4500000-apple-beats-estimates", True),
    ("https://seekingalpha.com/article/4790000-apple-inc-aapl-q4-2026-earnings-call-transcript", True),
    ("https://seekingalpha.com/article/4800000-apple-is-a-buy-my-take", False),   # opinión de un autor
    ("seekingalpha.com", False),                                                  # sin ruta no se sabe la sección
    ("https://www.marketwatch.com/bulletins/x", True),
    ("https://www.marketwatch.com/story/why-i-love-this-stock", False),
    ("https://www.bloomberg.com/news/articles/2026-12-10/x", True),
    ("https://www.bloomberg.com/opinion/articles/2026-12-10/x", False),
    ("https://www.wsj.com/opinion/x", False),
    ("https://www.wsj.com/finance/stocks/x", True),
])
def test_filtro_por_ruta(url, pasa):
    assert (en_lista_blanca(url, LISTA) is not None) == pasa


def test_gana_el_dominio_mas_especifico(tmp_path):
    archivo = tmp_path / "lista.json"
    archivo.write_text(json.dumps({"niveles": {
        "1": {"nombre": "a", "peso": 1, "fuentes": {"investor.nvidia.com": "Nvidia (inversores)"}},
        "3": {"nombre": "c", "peso": 0.5, "fuentes": {"nvidia.com": "Nvidia (blog)"}}}}), encoding="utf-8")
    lista = cargar_lista_blanca(archivo)
    assert en_lista_blanca("https://investor.nvidia.com/x", lista).nivel == 1
    assert en_lista_blanca("https://blogs.nvidia.com/x", lista).nivel == 3


@pytest.mark.parametrize("contenido, error", [
    ({"niveles": {"1": {"peso": 1.5, "fuentes": {}}}}, "entre 0 y 1"),
    ({"niveles": {"1": {"peso": 1, "fuentes": {"a.com": "A"}}, "2": {"peso": 0.8, "fuentes": {"a.com": "A"}}}},
     "dos niveles"),
])
def test_lista_mal_armada(tmp_path, contenido, error):
    archivo = tmp_path / "lista.json"
    archivo.write_text(json.dumps(contenido), encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        cargar_lista_blanca(archivo)


def test_google_noticias_usa_el_dominio_del_medio():
    """El link de Google Noticias redirige: se usa el dominio del medio, sin ruta."""
    it = {"url": "https://news.google.com/rss/articles/X", "dominio": "reuters.com"}
    assert fuentes.fuente_de_item(it, LISTA).nombre == "Reuters"
    it = {"url": "https://news.google.com/rss/articles/X", "dominio": "seekingalpha.com"}
    assert fuentes.fuente_de_item(it, LISTA) is None


# ---------- Consultas ----------

def test_consultas():
    assert consulta_para("GGAL") == ('"GGAL" OR "Grupo Galicia"', "ar")
    assert consulta_para("TSLA", "Tesla (CEDEAR)", "cedear") == ('"TSLA" OR "Tesla"', "us")
    assert consulta_para("TXAR", "", "accion") == ('"TXAR"', "ar")
    url = url_google_news('"GGAL" OR "Grupo Galicia"', "ar", 30)
    assert url.startswith("https://news.google.com/rss/search?q=") and "when%3A30d" in url and "gl=AR" in url


# ---------- Lectura ----------

def test_parsear_rss_real():
    items = parsear_rss((DATOS / "google_news_ggal.xml").read_bytes())
    assert len(items) == 5
    assert items[0] == {"titulo": "Grupo Galicia volvió a obtener ganancias y redujo la presión de la morosidad "
                                  "en su último balance",
                        "url": "https://news.google.com/rss/articles/AAA1?oc=5", "fecha": "2026-11-24",
                        "fuente": "Yahoo", "dominio": "es-us.noticias.yahoo.com", "resumen": ""}
    assert items[2]["dominio"] == "forbesargentina.com"


def test_parsear_atom_sec_real():
    items = parsear_atom_sec((DATOS / "sec_8k_nvda.xml").read_bytes())
    assert [i["fecha"] for i in items] == ["2026-12-09", "2026-11-17"]
    assert items[0]["titulo"].startswith("8-K: Item 5.02: Departure of Directors")
    assert items[1]["titulo"] == ("8-K: Item 2.02: Results of Operations and Financial Condition | "
                                  "Item 9.01: Financial Statements and Exhibits")
    assert all(i["dominio"] == "sec.gov" and i["tipo"] == "8-K" for i in items)


def test_parsear_rss_yahoo():
    items = parsear_rss((DATOS / "yahoo_aapl.xml").read_bytes())
    assert len(items) == 5
    assert items[0]["dominio"] == "finance.yahoo.com"
    assert items[0]["resumen"].startswith("Shares of Apple suppliers rose")
    assert items[1]["dominio"] == "businesswire.com"


def test_parsear_finnhub():
    texto = json.dumps([
        {"headline": "Apple hits record", "url": "https://finnhub.io/api/news?id=abc", "source": "Reuters",
         "datetime": 1765540800, "summary": "<b>Apple</b> shares hit a record."},
        {"headline": "Nota rara", "url": "https://finnhub.io/api/news?id=def", "source": "BlogX", "datetime": "x"},
    ])
    a, b = fuentes.parsear_finnhub(texto)
    assert a == {"titulo": "Apple hits record", "url": "https://finnhub.io/api/news?id=abc", "fecha": "2025-12-12",
                 "fuente": "Reuters", "dominio": "reuters.com", "resumen": "Apple shares hit a record."}
    assert b["dominio"] == "" and b["fecha"] is None
    assert fuentes.fuente_de_item(a, LISTA).nombre == "Reuters"
    assert fuentes.fuente_de_item(b, LISTA) is None


def test_parsear_marketaux():
    texto = json.dumps({"data": [{"title": "NVDA sube", "url": "https://www.reuters.com/x", "source": "reuters.com",
                                  "published_at": "2026-12-10T14:00:00.000000Z", "description": "Resumen"}]})
    assert fuentes.parsear_marketaux(texto) == [{"titulo": "NVDA sube", "url": "https://www.reuters.com/x",
                                                 "fecha": "2026-12-10", "fuente": "reuters.com",
                                                 "dominio": "reuters.com", "resumen": "Resumen"}]


def test_urls_de_las_fuentes():
    assert fuentes.url_yahoo("AAPL").startswith("https://feeds.finance.yahoo.com/rss/2.0/headline?s=AAPL")
    assert fuentes.url_nasdaq("NVDA") == "https://www.nasdaq.com/feed/rssoutbound?symbol=NVDA"
    assert "type=6-K" in fuentes.url_sec("YPF", "6-K") and "CIK=YPF" in fuentes.url_sec("YPF", "6-K")
    assert "token" not in fuentes.url_finnhub("AAPL", HOY, HOY)       # la clave va en un encabezado
    assert "domains=reuters.com" in fuentes.url_marketaux("AAPL", HOY, ["reuters.com"])
    assert fuentes.simbolo_eeuu("YPFD") == "YPF" and fuentes.formulario_sec("YPFD") == "6-K"
    assert fuentes.simbolo_eeuu("NVDA", "cedear") == "NVDA" and fuentes.formulario_sec("NVDA") == "8-K"
    assert fuentes.simbolo_eeuu("AL30", "bono") is None


def test_xml_peligroso_se_rechaza():
    bomba = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
             "<rss><channel><item><title>&b;</title></item></channel></rss>")
    with pytest.raises(Exception):
        parsear_rss(bomba)


def test_bajar_solo_https():
    with pytest.raises(ValueError):
        fuentes.bajar("http://news.google.com/rss")


# ---------- Duplicados ----------

def test_similares_con_titulos_reales():
    assert similares("YPF obtuvo un préstamo de u$s1.700 millones de bancos internacionales para financiar su plan",
                     "YPF obtuvo un préstamo de bancos internacionales por US$1700 millones")
    assert not similares("YPF lanzó colección de pelotas de verano", "YPF cierra crédito internacional récord")


def test_las_palabras_de_la_busqueda_no_cuentan():
    a = "El riesgo país volvió a subir y rozó los 1.000 puntos"
    b = "El riesgo país volvió a superar los 1.000 puntos"
    assert similares(a, b)  # sin ignorar nada, parecen la misma nota
    assert not similares(a, b, ignorar=fuentes.normalizar("riesgo país 1000 puntos"))


def test_google_noticias_real_queda_vacio_sin_diarios_generalistas():
    """El RSS real de GGAL solo traía Yahoo Noticias, Agroempresario, Forbes, iProfesional e Infobae: ninguno pasa."""
    items = {"GGAL": parsear_rss((DATOS / "google_news_ggal.xml").read_bytes())}
    cands, est = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"GGAL": consulta_para("GGAL")[0]})
    assert est["leidas"] == 5 and est["fuera_de_lista"] == 5 and cands == []


def test_filtra_por_lista_ruta_y_fecha():
    items = {"AAPL": parsear_rss((DATOS / "yahoo_aapl.xml").read_bytes())}
    cands, est = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"AAPL": '"Apple" AAPL'})
    assert est["fuera_de_lista"] == 2   # la opinión de Seeking Alpha y el dominio falso
    assert [(c.fuente, c.nivel, c.peso_nivel) for c in cands] == [
        ("Yahoo Finance", 3, 0.5), ("Seeking Alpha", 3, pytest.approx(0.35)), ("Business Wire", 1, 1.0)]
    assert [c.paywall for c in cands] == [False, True, False]   # Seeking Alpha: 0,5 x 0,7
    assert est["nivel_1"] == 1 and est["nivel_3"] == 2
    assert cands[2].oficial and cands[0].resumen


def test_junta_la_misma_noticia_y_gana_el_mejor_nivel():
    items = {"AAPL": [
        _it("Apple beats estimates as iPhone sales hit record in fourth quarter", "finance.yahoo.com", "2026-12-03",
            "https://finance.yahoo.com/news/a.html"),
        _it("Apple beats estimates as iPhone sales hit a record in the fourth quarter", "reuters.com", "2026-12-03"),
        _it("Apple reports record fourth quarter: iPhone sales beat estimates", "businesswire.com", "2026-12-04"),
    ]}
    cands, est = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"AAPL": '"Apple" AAPL'})
    assert len(cands) == 1 and est["duplicadas"] == 2
    assert cands[0].fuente == "Business Wire" and cands[0].nivel == 1 and cands[0].oficial  # nivel 1 gana
    assert set(cands[0].otras_fuentes) == {"Yahoo Finance", "Reuters"}


def test_entre_iguales_gana_la_primera():
    items = {"AAPL": [
        _it("Apple beats estimates as iPhone sales hit record", "reuters.com", "2026-12-04"),
        _it("Apple beats estimates as iPhone sales hit record", "apnews.com", "2026-12-03"),
    ]}
    cands, _ = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"AAPL": '"Apple" AAPL'})
    assert cands[0].fuente == "AP" and cands[0].otras_fuentes == ["Reuters"]


def test_misma_url_de_dos_fuentes_se_lee_una_vez():
    it = _it("Apple beats estimates", "reuters.com", "2026-12-04")
    cands, est = filtrar_y_deduplicar({"AAPL": [it, dict(it)]}, LISTA, HOY, 30)
    assert est["leidas"] == 1 and len(cands) == 1


def test_no_junta_notas_del_mismo_medio_ni_de_dias_distintos():
    items = {"NVDA": [
        _it("Nvidia closes below market cap record after Huang news", "apnews.com", "2026-11-13"),
        _it("Nvidia closes below market cap record after Huang news", "reuters.com", "2026-11-20"),
        _it("Nvidia unveils new chip for data centers", "reuters.com", "2026-12-09", "https://reuters.com/a"),
        _it("Nvidia unveils new chip for data centers", "reuters.com", "2026-12-09", "https://reuters.com/b"),
    ]}
    cands, _ = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"NVDA": '"Nvidia" NVDA'})
    assert len(cands) == 4


def test_misma_noticia_en_dos_tickers():
    t = "YPF and Pampa Energia lead the race for artificial intelligence data centers"
    items = {"YPFD": [_it(t, "reuters.com")], "PAMP": [_it(t, "bloomberglinea.com")]}
    cands, _ = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"YPFD": '"YPF"', "PAMP": '"Pampa Energía"'})
    assert len(cands) == 1 and cands[0].tickers == ["YPFD", "PAMP"]


def test_hechos_de_la_sec_por_fecha():
    sec = {"NVDA": parsear_atom_sec((DATOS / "sec_8k_nvda.xml").read_bytes())}
    hechos = fuentes.filtrar_hechos(sec, HOY, 30)
    assert [(h.ticker, h.fecha, h.tipo) for h in hechos] == [("NVDA", "2026-12-09", "8-K"), ("NVDA", "2026-11-17", "8-K")]
    assert fuentes.filtrar_hechos(sec, HOY, 10)[0].fecha == "2026-12-09" and len(fuentes.filtrar_hechos(sec, HOY, 10)) == 1


# ---------- Todo junto, sin red ----------

def test_buscar_sin_red(monkeypatch):
    yahoo = (DATOS / "yahoo_aapl.xml").read_bytes()
    sec = (DATOS / "sec_8k_nvda.xml").read_bytes()
    vacio = b'<?xml version="1.0"?><rss><channel></channel></rss>'
    pedidos = []

    def falso_bajar(url, user_agent=fuentes.USER_AGENT, encabezados=None):
        pedidos.append((url, user_agent, encabezados or {}))
        if "sec.gov" in url:
            return sec
        if "finnhub" in url:
            return b"[]"
        if "marketaux" in url:
            return b'{"data": []}'
        return yahoo if "yahoo" in url else vacio

    monkeypatch.setattr(fuentes, "bajar", falso_bajar)
    cartera = [{"ticker": "AL30", "tipo": "bono"}, {"ticker": "AAPL", "tipo": "cedear"}, {"ticker": "YPFD"}]
    cands, est, avisos, hechos = fuentes.buscar(cartera, HOY, 30, LISTA)
    assert not any("sec.gov" in u for u, _, _ in pedidos) and hechos == []
    assert any("SEC_USER_AGENT" in a for a in avisos)
    assert not any("yahoo" in u and "AL30" in u for u, _, _ in pedidos)    # AL30 no cotiza en EE.UU.
    assert any("yahoo" in u and "s=YPF&" in u for u, _, _ in pedidos)       # YPFD se busca como YPF
    assert {c.fuente for c in cands} == {"Yahoo Finance", "Seeking Alpha", "Business Wire"}

    pedidos.clear()
    claves = fuentes.Claves(sec_user_agent="prueba contacto@ejemplo.com", finnhub="CLAVE_F", marketaux="CLAVE_M",
                            google_noticias=False)
    cands, est, avisos, hechos = fuentes.buscar(cartera, HOY, 30, LISTA, claves=claves)
    assert not any("news.google.com" in u for u, _, _ in pedidos)
    assert any("type=6-K" in u and "CIK=YPF" in u for u, _, _ in pedidos)
    assert any("type=8-K" in u and ua == "prueba contacto@ejemplo.com" for u, ua, _ in pedidos)
    assert any(e.get("X-Finnhub-Token") == "CLAVE_F" and "CLAVE_F" not in u for u, _, e in pedidos)
    assert {h.ticker for h in hechos} == {"AAPL", "YPFD"} and est["hechos_sec"] == len(hechos)
    assert not any(c.dominio == "sec.gov" for c in cands)    # los hechos van por su carril, no como noticias


def test_una_fuente_caida_no_frena_al_resto_ni_muestra_claves(monkeypatch):
    def falso_bajar(url, user_agent=fuentes.USER_AGENT, encabezados=None):
        raise TimeoutError("sin respuesta")
    monkeypatch.setattr(fuentes, "bajar", falso_bajar)
    claves = fuentes.Claves(marketaux="SECRETO123")
    cands, _, avisos, _ = fuentes.buscar([{"ticker": "AAPL", "tipo": "cedear"}], HOY, 30, LISTA, claves=claves)
    assert cands == [] and any("AAPL" in a and "Marketaux" in a for a in avisos)
    assert not any("SECRETO123" in a for a in avisos)


def test_bajar_no_muestra_la_url_en_el_error(monkeypatch):
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"x" * n
    monkeypatch.setattr(fuentes.urllib.request, "urlopen", lambda *a, **k: Resp())
    with pytest.raises(ValueError) as e:
        fuentes.bajar("https://api.marketaux.com/v1/news/all?api_token=SECRETO123")
    assert "SECRETO123" not in str(e.value)


def test_cli_con_items(tmp_path):
    cartera = tmp_path / "cartera.json"
    cartera.write_text(json.dumps({"cartera": [{"ticker": "YPFD"}]}), encoding="utf-8")
    items = tmp_path / "items.json"
    items.write_text(json.dumps({"YPFD": [_it(f"Nota número {i} sobre YPF y Vaca Muerta {i}", "reuters.com",
                                              f"2026-12-{i:02d}", f"https://reuters.com/{i}") for i in range(1, 11)]}), encoding="utf-8")
    salida = tmp_path / "candidatas.json"
    hoy = date.today()
    cli_buscar.main([str(cartera), "--items", str(items), "--max-por-ticker", "3", "--salida", str(salida),
                     "--dias", str((hoy - date(2026, 12, 1)).days + 1)])
    out = json.loads(salida.read_text(encoding="utf-8"))
    assert len(out["candidatas"]) == 3
    assert [c["fecha"] for c in out["candidatas"]] == ["2026-12-10", "2026-12-09", "2026-12-08"]
    assert "impacto" not in out["candidatas"][0]  # sin clasificar: eso lo hace Claude
    assert out["candidatas"][0]["nivel"] == 2 and out["hechos"] == []
