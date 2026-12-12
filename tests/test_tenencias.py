import json
from pathlib import Path

import pytest

from cartera.real import CarteraReal, leer_cartera_real
from cartera.tenencias import de_ejemplo, de_real, pesos_ar, por_tipo, resultado

SNAP = Path(__file__).parent.parent / "datos" / "cartera" / "snapshot_2026-12-12_17h08.json"


def real():
    return leer_cartera_real(SNAP.read_text(encoding="utf-8"))


def test_tenencias_reales_suman_el_total_con_efectivo():
    lista = de_real(real())
    assert [t.ticker for t in lista][:2] == ["ADRDOLA", "Pesos"]   # ordenadas por valor
    total = sum(t.valor for t in lista)
    assert total == pytest.approx(5000151.006 + 485425.65 + 490222 + 497588.52 + 943474.2 + 2568594.84, abs=0.01)
    assert sum(t.peso for t in lista) == pytest.approx(1)
    assert {t.ticker: t.tipo for t in lista}["ADRDOLA"] == "FCI"
    assert {t.ticker: t.tipo for t in lista}["PAMP"] == "Acciones"


def test_ganancia_usa_el_dato_de_iol():
    t = {t.ticker: t for t in de_real(real())}
    assert t["PAMP"].ganancia == pytest.approx(-3555.24)
    assert t["PAMP"].invertido == pytest.approx(943474.2 + 3555.24)
    assert t["KO"].ganancia_pct == pytest.approx(0.0020374, rel=1e-3)   # IOL informa 0,2037 %
    assert t["Pesos"].ganancia is None and t["Pesos"].ganancia_pct is None


def test_por_tipo_y_resultado():
    lista = de_real(real())
    tipos = dict((n, v) for n, v, _ in por_tipo(lista))
    assert list(tipos) == ["Acciones", "CEDEARs", "FCI", "Efectivo"]   # orden fijo
    assert tipos["CEDEARs"] == pytest.approx(485425.65 + 490222 + 497588.52)
    invertido, actual = resultado(lista)
    assert actual - invertido == pytest.approx(151.0052 + 987 + 483.23 - 513.24 - 3555.24, abs=0.01)


def test_cartera_de_ejemplo_sin_precio_de_compra():
    lista = de_ejemplo([{"ticker": "ggal", "tipo": "accion", "cantidad": 10, "precio": 100},
                        {"ticker": "AL30", "tipo": "bono", "cantidad": 0, "precio": 50},
                        {"ticker": "X", "tipo": "raro", "cantidad": "a", "precio": 1}])
    assert [(t.ticker, t.tipo, t.valor, t.peso) for t in lista] == [("GGAL", "Acciones", 1000, 1)]
    assert resultado(lista) is None


def test_cartera_vacia_sin_saldo():
    assert de_real(CarteraReal()) == []
    assert por_tipo([]) == [] and resultado([]) is None


def test_ganancia_ausente_queda_sin_dato():
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    for p in snap["get_portfolio"]["positions"]:
        p.pop("gain_amount")
    assert all(t.invertido is None for t in de_real(leer_cartera_real(json.dumps(snap))))


def test_pesos_ar():
    assert pesos_ar(2568594.84) == "$2.568.595"
    assert pesos_ar(-3555.24, 2) == "−$3.555,24"
