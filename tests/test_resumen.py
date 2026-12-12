from pathlib import Path

import pytest

from balances.analisis import analizar, leer_snapshot as leer_balances
from noticias.radar import armar_radar, leer_snapshot as leer_radar
from resumen.puntaje import (ConfigResumen, armar_resumen, combinar, leer_snapshot_precios, puntaje_balance,
                             puntaje_precio, variacion_precio, volatilidad_anual)

DATOS = Path(__file__).parent.parent / "datos"


def _ultimo(carpeta: Path) -> str:
    return sorted(carpeta.glob("snapshot_*.json"))[-1].read_text(encoding="utf-8")


@pytest.fixture
def real():
    radar = armar_radar(leer_radar(_ultimo(DATOS / "noticias")))
    analisis = analizar(leer_balances(_ultimo(DATOS / "balances")))
    precios = leer_snapshot_precios(_ultimo(DATOS / "precios"))
    return radar, analisis, precios


# ---------- Fórmulas ----------

def test_puntaje_balance():
    assert puntaje_balance({"roe": "bueno", "pe": "flojo", "pvl": "medio"}) == 0
    assert puntaje_balance({"roe": "bueno", "margen_neto": "bueno"}) == 1
    assert puntaje_balance({}) is None


def test_variacion_precio_usa_la_ventana():
    serie = [("2026-11-01", 100.0), ("2026-11-10", 110.0), ("2026-12-01", 121.0)]
    assert variacion_precio(serie, 20) == pytest.approx(0.10)       # desde el 10/11
    assert variacion_precio(serie, 30) == pytest.approx(0.21)       # desde el 01/11
    assert variacion_precio(serie, 90) == pytest.approx(0.21)       # serie corta: primer cierre
    assert variacion_precio(serie[:1], 30) is None


def test_volatilidad_anual():
    assert volatilidad_anual([("2026-12-01", 100.0)] * 2) is None
    plana = [(f"2026-12-0{i}", 100.0) for i in range(1, 6)]
    assert volatilidad_anual(plana) == 0


def test_puntaje_precio_recorta():
    assert puntaje_precio(0.05, 0.10) == pytest.approx(0.5)
    assert puntaje_precio(-0.30, 0.10) == -1
    assert puntaje_precio(None, 0.10) is None


def test_combinar_ignora_faltantes_y_renormaliza():
    pesos = {"noticias": 0.4, "balance": 0.3, "precio": 0.3}
    assert combinar({"noticias": -1, "balance": None, "precio": 1}, pesos) == pytest.approx((-0.4 + 0.3) / 0.7)
    assert combinar({"noticias": None, "balance": None, "precio": None}, pesos) is None
    assert combinar({"noticias": 1, "balance": -1, "precio": 0}, {**pesos, "balance": 0}) == pytest.approx(0.4 / 0.7)


def test_snapshot_precios_mal_armado():
    with pytest.raises(ValueError):
        leer_snapshot_precios("no es json")
    with pytest.raises(ValueError):
        leer_snapshot_precios('{"fecha": "2026-12-12"}')
    with pytest.raises(ValueError):
        leer_snapshot_precios('{"fecha": "2026-12-12", "precios": {"AAA": [["12/12/2026", 1]]}}')


# ---------- Con los snapshots reales ----------

def test_resumen_real(real):
    r = armar_resumen(*real)
    tickers = {t.ticker for t in r.tenencias}
    assert tickers == {"GGAL", "YPFD", "PAMP", "AL30", "MELI", "AAPL", "NVDA", "KO"}
    assert sum(t.peso for t in r.tenencias) == pytest.approx(1)
    for t in r.tenencias:
        assert t.total is None or -1 <= t.total <= 1
    al30 = next(t for t in r.tenencias if t.ticker == "AL30")
    assert al30.componentes["balance"] is None            # un bono no tiene balance
    nvda = next(t for t in r.tenencias if t.ticker == "NVDA")
    assert nvda.componentes["precio"] == -1               # cayó más de 10% en 30 días
    assert nvda.alerta
    ypfd = next(t for t in r.tenencias if t.ticker == "YPFD")
    assert any("exterior" in m for m in ypfd.motivos)     # precio dudoso en balances
    assert r.puntaje_cartera == pytest.approx(sum(t.peso * (t.total or 0) for t in r.tenencias))


def test_resumen_sin_balances_ni_precios(real):
    radar, _, _ = real
    r = armar_resumen(radar, None, None)
    for t in r.tenencias:
        assert t.componentes["balance"] is None and t.componentes["precio"] is None


def test_pesos_cambian_el_resultado(real):
    solo_precio = armar_resumen(*real, ConfigResumen(peso_noticias=0, peso_balance=0, peso_precio=1))
    nvda = next(t for t in solo_precio.tenencias if t.ticker == "NVDA")
    assert nvda.total == -1
