import copy
import json
from pathlib import Path

import pytest

from balances.analisis import (ConfigBalances, analizar, calcular_ratios, dividir, leer_snapshot, meses_entre,
                               pe_ponderado, precio_por_accion, roe, semaforo, variacion)
from balances.cli import main as cli_main
from datetime import date

RAIZ = Path(__file__).parent.parent
SNAP_TXT = (RAIZ / "datos" / "balances" / "snapshot_2026-12-12_14h12.json").read_text(encoding="utf-8")


def _empresa(**cambios):
    """CEDEAR de ejemplo: 10 CEDEARs = 1 acción, balance en USD."""
    e = {
        "ticker": "XYZ", "nombre": "Empresa XYZ", "tipo": "cedear", "sector": "tecnologia",
        "precio_local_ars": 1000.0, "cedears_por_accion": 10,
        "exterior": {"ticker": "XYZ", "mercado": "NYSE", "precio_usd": 10.0, "acciones_por_unidad": 1},
        "balance": {"moneda": "USD", "cierre": "2026-06-30", "acciones": 100,
                    "actual": {"ingresos": 1000, "ganancia_bruta": 400, "resultado_operativo": 200,
                               "resultado_neto": 100, "patrimonio_neto": 500, "pasivo": 500, "activo": 1000},
                    "anterior": {"ingresos": 800, "resultado_neto": 80, "patrimonio_neto": 300}},
    }
    e.update(cambios)
    return e


def _snap(*empresas, ccl=1000.0, **extra):
    return {"fecha": "2026-12-12", "tipo_cambio": {"ccl": ccl}, "empresas": list(empresas), **extra}


# ---------- Fórmulas ----------

def test_dividir_y_variacion():
    assert dividir(1, 4) == 0.25
    assert dividir(1, 0) is None and dividir(None, 3) is None
    assert variacion(120, 100) == pytest.approx(0.2)
    assert variacion(10, -5) is None  # con base negativa el % no tiene sentido


def test_roe_usa_patrimonio_promedio():
    assert roe(100, 500, 300) == pytest.approx(100 / 400)
    assert roe(100, 500) == pytest.approx(0.2)
    assert roe(100, -50) is None  # patrimonio negativo: no aplica


def test_precio_cedear_en_usd():
    # 10 CEDEARs de $1.000 = $10.000 por acción; con CCL 1.000 son USD 10, igual que en NYSE.
    p = precio_por_accion(_empresa(), 1000)
    assert p.local_ars == 10000
    assert p.local == pytest.approx(10)
    assert p.exterior == pytest.approx(10)
    assert p.brecha == pytest.approx(0)


def test_precio_adr_en_pesos():
    # Acción local con balance en pesos; 1 ADR = 10 acciones a USD 20 → USD 2 por acción → $2.000 con CCL 1.000.
    e = _empresa(tipo="accion", cedears_por_accion=None, precio_local_ars=1900.0,
                 exterior={"precio_usd": 20.0, "acciones_por_unidad": 10})
    e["balance"]["moneda"] = "ARS"
    p = precio_por_accion(e, 1000)
    assert p.local == 1900
    assert p.exterior == pytest.approx(2000)
    assert p.brecha == pytest.approx(-0.05)


def test_ratio_de_conversion_mal_cargado_da_brecha():
    e = _empresa(cedears_por_accion=1)  # el ratio real es 10
    assert precio_por_accion(e, 1000).brecha == pytest.approx(-0.9)


def test_calcular_ratios():
    e = _empresa()
    r = calcular_ratios(e["balance"], precio_por_accion(e, 1000))
    assert r.margen_bruto == pytest.approx(0.4)
    assert r.margen_operativo == pytest.approx(0.2)
    assert r.margen_neto == pytest.approx(0.1)
    assert r.roe == pytest.approx(100 / 400)
    assert r.roa == pytest.approx(0.1)
    assert r.deuda_patrimonio == pytest.approx(1)
    assert r.crecimiento_ingresos == pytest.approx(0.25)
    assert r.crecimiento_resultado == pytest.approx(0.25)
    assert r.capitalizacion == pytest.approx(1000)  # USD 10 × 100 acciones
    assert r.pe == pytest.approx(10)
    assert r.pvl == pytest.approx(2)
    assert r.rendimiento_ganancias == pytest.approx(0.1)


def test_ratios_con_perdidas_y_datos_faltantes():
    e = _empresa()
    a = e["balance"]["actual"]
    a["resultado_neto"] = -50
    del a["pasivo"], a["ganancia_bruta"]
    a["costo_ventas"] = 700
    r = calcular_ratios(e["balance"], precio_por_accion(e, 1000))
    assert r.pe is None and r.pe_exterior is None  # con pérdidas el P/E no aplica
    assert r.pvl == pytest.approx(2)
    assert r.margen_bruto == pytest.approx(0.3)     # (1000 - 700) / 1000
    assert r.deuda_patrimonio == pytest.approx(1)   # pasivo = activo - PN
    assert r.rendimiento_ganancias == pytest.approx(-0.05)


def test_semaforo():
    assert semaforo("roe", 0.20) == "bueno"
    assert semaforo("roe", 0.10) == "medio"
    assert semaforo("roe", 0.01) == "flojo"
    assert semaforo("pe", 12) == "bueno"
    assert semaforo("pe", 40) == "flojo"
    assert semaforo("deuda_patrimonio", 5, es_banco=True) is None  # en un banco no se califica
    assert semaforo("deuda_patrimonio", 5) == "flojo"
    assert semaforo("roe", None) is None


def test_pe_ponderado():
    # Dos empresas de igual peso con P/E 10 y 20: E/P promedio = (0,1 + 0,05) / 2 → P/E = 13,33.
    assert pe_ponderado([(0.5, 0.1), (0.5, 0.05)]) == pytest.approx(1 / 0.075)
    assert pe_ponderado([(1, 0.1), (1, -0.2)]) is None  # la cartera en conjunto pierde plata
    assert pe_ponderado([]) is None


def test_meses_entre():
    assert meses_entre(date(2024, 12, 31), date(2026, 12, 12)) == 23
    assert meses_entre(date(2026, 1, 25), date(2026, 12, 12)) == 10


# ---------- Validación del snapshot ----------

@pytest.mark.parametrize("romper, mensaje", [
    (lambda s: s.pop("empresas"), "empresas"),
    (lambda s: s.update(fecha="12/12/2026"), "fecha inválida"),
    (lambda s: s["empresas"][0].update(tipo="bono"), "tipo"),
    (lambda s: s["empresas"][0].pop("cedears_por_accion"), "cedears_por_accion"),
    (lambda s: s["empresas"][0]["balance"].update(moneda="EUR"), "moneda"),
    (lambda s: s.pop("tipo_cambio"), "ccl"),
    (lambda s: s["empresas"][0]["balance"].update(acciones=0), "acciones"),
    (lambda s: s["empresas"][0]["balance"]["actual"].update(resultado_neto="mucho"), "resultado_neto"),
    (lambda s: s["empresas"][0].update(precio_local_ars=-1), "precio_local_ars"),
])
def test_snapshot_mal_armado(romper, mensaje):
    s = _snap(_empresa())
    romper(s)
    with pytest.raises(ValueError, match=mensaje):
        leer_snapshot(json.dumps(s))


def test_snapshot_que_no_es_json():
    with pytest.raises(ValueError):
        leer_snapshot("esto no es json")


# ---------- Análisis completo ----------

def test_avisos():
    viejo = _empresa(ticker="VIE")
    viejo["balance"]["cierre"] = "2024-12-31"
    pesos = _empresa(ticker="ARS1", tipo="accion", cedears_por_accion=None, exterior=None)
    pesos["balance"]["moneda"] = "ARS"
    descuadre = _empresa(ticker="DES")
    descuadre["balance"]["actual"]["pasivo"] = 100
    mal_ratio = _empresa(ticker="MAL", cedears_por_accion=1)
    r = analizar(_snap(viejo, pesos, descuadre, mal_ratio))
    av = {e.ticker: " ".join(e.avisos) for e in r.empresas}
    assert "Balance viejo" in av["VIE"]
    assert "inflación" in av["ARS1"]
    assert "no cuadra" in av["DES"]
    assert "difieren" in av["MAL"]
    assert "difieren" not in av["VIE"]


def test_pesos_y_pe_de_cartera_excluye_precio_dudoso():
    a = _empresa(ticker="AAA")
    b = _empresa(ticker="BBB", cedears_por_accion=1)  # precio local 10 veces más bajo: dudoso
    bono = {"ticker": "BON", "nombre": "Bono", "motivo": "es un bono",
            "get_fixed_income_analytics": {"precio_sucio": 10000, "tir": 0.1}}
    cartera = [{"ticker": "AAA", "cantidad": 1}, {"ticker": "BBB", "cantidad": 1}, {"ticker": "BON", "cantidad": 10}]
    r = analizar(_snap(a, b, bonos=[bono], cartera=cartera))
    # AAA $1.000, BBB $1.000, BON 10 × 10.000 / 100 = $1.000 → un tercio cada uno.
    assert [x.peso for x in r.empresas] == pytest.approx([1 / 3, 1 / 3])
    assert r.bonos[0].peso == pytest.approx(1 / 3)
    assert r.empresas[1].precio_dudoso
    assert r.pe_cartera == pytest.approx(10)  # solo AAA
    assert any("BBB" in x for x in r.avisos)


def test_snapshot_real():
    r = analizar(leer_snapshot(SNAP_TXT))
    t = {e.ticker: e for e in r.empresas}
    assert set(t) == {"GGAL", "YPFD", "PAMP", "MELI", "AAPL", "NVDA", "KO"}
    assert [b.ticker for b in r.bonos] == ["AL30"]
    assert sum(e.peso for e in r.empresas) + r.bonos[0].peso == pytest.approx(1)
    # Los CEDEARs tienen el ratio bien cargado: brecha chica contra NYSE/NASDAQ.
    for tk in ("MELI", "AAPL", "NVDA", "KO"):
        assert abs(t[tk].precio.brecha) < 0.10, tk
    # YPFD: el precio del simulador no coincide con el ADR y queda marcado.
    assert t["YPFD"].precio_dudoso and t["YPFD"].ratios.pe is None
    assert "pvl" not in t["YPFD"].semaforo  # con precio dudoso no se califica la valuación
    assert t["NVDA"].ratios.margen_neto == pytest.approx(120067 / 215938)
    assert t["GGAL"].ratios.margen_neto is None  # banco: sin ventas
    assert "deuda_patrimonio" not in t["GGAL"].semaforo
    assert r.pe_cartera is not None and r.pe_cartera > 0
    # El balance cuadra en todas (los datos se copiaron bien de EDGAR).
    assert not any("no cuadra" in a for e in r.empresas for a in e.avisos)


def test_config_cambia_umbral():
    e = _empresa(precio_local_ars=900.0)  # brecha -10%
    assert not analizar(_snap(e)).empresas[0].precio_dudoso
    assert analizar(_snap(copy.deepcopy(e)), ConfigBalances(umbral_brecha=0.05)).empresas[0].precio_dudoso


def test_cli(capsys):
    cli_main([str(RAIZ / "datos" / "balances" / "snapshot_2026-12-12_14h12.json")])
    out = capsys.readouterr().out
    assert "AAPL" in out and "AL30" in out and "P/E de la cartera" in out
