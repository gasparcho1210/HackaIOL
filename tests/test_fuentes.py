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


# ---------- Lista blanca ----------

@pytest.mark.parametrize("host, esperado", [
    ("https://www.infobae.com/economia/nota", ("Infobae", False)),
    ("infobae.com", ("Infobae", False)),
    ("https://investors.coca-colacompany.com", ("Coca-Cola (inversores)", True)),
    ("sec.gov", ("SEC", True)),
    ("https://es.finance.yahoo.com", None),        # no está en la lista
    ("https://infobae.com.falso.net", None),       # parecido, pero es otro dominio
    ("https://falsoinfobae.com", None),            # tiene que ser el dominio o un subdominio
    ("", None),
])
def test_lista_blanca(host, esperado):
    assert en_lista_blanca(host, LISTA) == esperado


def test_lista_blanca_tiene_las_fuentes_acordadas():
    for d in ("ambito.com", "infobae.com", "cronista.com", "lanacion.com.ar", "cnv.gov.ar", "byma.com.ar",
              "reuters.com", "bloomberglinea.com", "cnbc.com", "sec.gov"):
        assert d in LISTA, d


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
                        "fuente": "Yahoo", "dominio": "es-us.noticias.yahoo.com"}
    assert items[2]["dominio"] == "forbesargentina.com"


def test_parsear_atom_sec_real():
    items = parsear_atom_sec((DATOS / "sec_8k_nvda.xml").read_bytes())
    assert [i["fecha"] for i in items] == ["2026-12-09", "2026-11-17"]
    assert items[0]["titulo"].startswith("8-K: Item 5.02: Departure of Directors")
    assert items[1]["titulo"] == ("8-K: Item 2.02: Results of Operations and Financial Condition | "
                                  "Item 9.01: Financial Statements and Exhibits")
    assert all(i["dominio"] == "sec.gov" for i in items)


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


def test_filtra_por_lista_y_fecha():
    items = {"GGAL": parsear_rss((DATOS / "google_news_ggal.xml").read_bytes())}
    cands, est = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"GGAL": consulta_para("GGAL")[0]})
    assert est["leidas"] == 5
    assert est["fuera_de_lista"] == 2      # Yahoo y Agroempresario
    assert est["viejas_o_sin_fecha"] == 1  # la de Infobae es del 2/11: más de 30 días
    assert {c.fuente for c in cands} == {"Forbes Argentina", "iProfesional"}


def test_junta_la_misma_noticia_de_varios_medios():
    items = {"YPFD": [
        _it("YPF obtuvo un préstamo de u$s1.700 millones de bancos internacionales", "ambito.com", "2026-12-03"),
        _it("YPF obtuvo un préstamo de bancos internacionales por US$1700 millones", "lanacion.com.ar", "2026-12-03"),
        _it("YPF obtuvo un préstamo de bancos internacionales por USD 1.700 millones", "ypf.com", "2026-12-04"),
    ]}
    cands, est = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"YPFD": '"YPF"'})
    assert len(cands) == 1 and est["duplicadas"] == 2
    assert cands[0].fuente == "YPF" and cands[0].oficial  # la oficial gana
    assert set(cands[0].otras_fuentes) == {"Ámbito", "La Nación"}


def test_no_junta_notas_del_mismo_medio_ni_de_dias_distintos():
    items = {"NVDA": [
        _it("8-K: Item 5.02: Departure of Directors", "sec.gov", "2026-12-09", "https://sec.gov/a"),
        _it("8-K: Item 5.02: Departure of Directors", "sec.gov", "2026-11-23", "https://sec.gov/b"),
        _it("Nvidia closes below market cap record after Huang news", "cnbc.com", "2026-11-13"),
        _it("Nvidia closes below market cap record after Huang news", "reuters.com", "2026-11-20"),
    ]}
    cands, _ = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"NVDA": '"Nvidia" NVDA'})
    assert len(cands) == 4


def test_misma_noticia_en_dos_tickers():
    t = "YPF y Pampa Energía lideran la carrera por los data centers de inteligencia artificial"
    items = {"YPFD": [_it(t, "infobae.com")], "PAMP": [_it(t, "clarin.com")]}
    cands, _ = filtrar_y_deduplicar(items, LISTA, HOY, 30, {"YPFD": '"YPF"', "PAMP": '"Pampa Energía"'})
    assert len(cands) == 1 and cands[0].tickers == ["YPFD", "PAMP"]


# ---------- Todo junto, sin red ----------

def test_buscar_sin_red(monkeypatch):
    xml = (DATOS / "google_news_ggal.xml").read_bytes()
    sec = (DATOS / "sec_8k_nvda.xml").read_bytes()
    pedidos = []

    def falso_bajar(url, user_agent=fuentes.USER_AGENT):
        pedidos.append((url, user_agent))
        return sec if "sec.gov" in url else xml

    monkeypatch.setattr(fuentes, "bajar", falso_bajar)
    cartera = [{"ticker": "GGAL", "tipo": "accion"}, {"ticker": "NVDA", "tipo": "cedear"}]
    cands, est, avisos = fuentes.buscar(cartera, HOY, 30, LISTA, sec_user_agent=None)
    assert not any("sec.gov" in u for u, _ in pedidos)
    assert any("SEC_USER_AGENT" in a for a in avisos)

    pedidos.clear()
    cands, est, avisos = fuentes.buscar(cartera, HOY, 30, LISTA, sec_user_agent="prueba contacto@ejemplo.com")
    assert any("sec.gov" in u and ua == "prueba contacto@ejemplo.com" for u, ua in pedidos)
    assert any(c.dominio == "sec.gov" for c in cands)


def test_una_fuente_caida_no_frena_al_resto(monkeypatch):
    def falso_bajar(url, user_agent=fuentes.USER_AGENT):
        raise TimeoutError("sin respuesta")
    monkeypatch.setattr(fuentes, "bajar", falso_bajar)
    cands, _, avisos = fuentes.buscar([{"ticker": "GGAL"}], HOY, 30, LISTA)
    assert cands == [] and any("GGAL" in a for a in avisos)


def test_cli_con_items(tmp_path):
    cartera = tmp_path / "cartera.json"
    cartera.write_text(json.dumps({"cartera": [{"ticker": "YPFD"}]}), encoding="utf-8")
    items = tmp_path / "items.json"
    items.write_text(json.dumps({"YPFD": [_it(f"Nota número {i} sobre YPF y Vaca Muerta {i}", "infobae.com",
                                              f"2026-12-{i:02d}") for i in range(1, 11)]}), encoding="utf-8")
    salida = tmp_path / "candidatas.json"
    hoy = date.today()
    cli_buscar.main([str(cartera), "--items", str(items), "--max-por-ticker", "3", "--salida", str(salida),
                     "--dias", str((hoy - date(2026, 12, 1)).days + 1)])
    out = json.loads(salida.read_text(encoding="utf-8"))
    assert len(out["candidatas"]) == 3
    assert [c["fecha"] for c in out["candidatas"]] == ["2026-12-10", "2026-12-09", "2026-12-08"]
    assert "impacto" not in out["candidatas"][0]  # sin clasificar: eso lo hace Claude
