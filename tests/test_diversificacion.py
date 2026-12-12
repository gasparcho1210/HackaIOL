import json
import math
from pathlib import Path

import pytest

from cartera.diversificacion import ConfigDiversificacion, analizar, correlacion, retornos
from cartera.real import leer_cartera_real
from cartera.tenencias import Tenencia, de_real
from resumen.puntaje import series

DATOS = Path(__file__).parent.parent / "datos"


def t(ticker, tipo, valor):
    return Tenencia(ticker, "", tipo, valor)


def serie(valores):
    return [(f"2026-11-{i + 1:02d}", v) for i, v in enumerate(valores)]


SUBE = serie([100 * 1.01 ** i * (1 + 0.02 * (-1) ** i) for i in range(20)])
IGUAL = serie([2 * p for _, p in SUBE])
AL_REVES = serie([10000 / p for _, p in SUBE])


def test_correlacion_basica():
    a, b, c = retornos(SUBE), retornos(IGUAL), retornos(AL_REVES)
    assert correlacion(a, b) == pytest.approx(1)
    assert correlacion(a, c) == pytest.approx(-1)
    assert correlacion(a, dict(list(b.items())[:5])) is None   # pocos datos


def test_concentrada_suma_riesgo():
    lista = [t("A", "Acciones", 800), t("B", "Acciones", 200), t("ADRDOLA", "FCI", 5000)]
    d = analizar(lista, {"A": SUBE, "B": IGUAL})
    assert d.pesos == {"A": 0.8, "B": 0.2}                  # el FCI no entra en los pesos
    assert d.hhi == pytest.approx(0.68) and d.n_ef == pytest.approx(1 / 0.68)
    assert d.rho_medio == pytest.approx(1)
    assert d.n_ef_corr == pytest.approx(1)                  # todo se mueve junto: equivale a 1 activo
    assert d.puntaje == -1
    texto = " ".join(d.alertas)
    assert "A pesa 80%" in texto and "se mueven casi igual" in texto and "Argentina" in texto
    assert d.liquidez == pytest.approx(5000 / 6000)
    assert any("FCI y pesos" in x for x in d.a_favor)


def test_diversificada_baja_riesgo():
    lista = [t(x, tipo, 100) for x, tipo in (("A", "Acciones"), ("B", "Acciones"), ("C", "CEDEARs"),
                                             ("D", "CEDEARs"), ("E", "Bonos"))]
    d = analizar(lista, {"A": SUBE, "B": AL_REVES})
    assert d.n_ef == pytest.approx(5)
    assert d.rho_medio == pytest.approx(-1)
    assert d.n_ef_corr == 20                                # tope: 1 / 0,05
    assert d.puntaje == 1 and not d.alertas
    assert d.sin_precio == ["C", "D", "E"]
    assert len(d.a_favor) >= 3


def test_sin_activos_de_riesgo():
    assert analizar([t("ADRDOLA", "FCI", 100), t("Pesos", "Efectivo", 50)], {}) is None


def test_umbral_configurable():
    lista = [t("A", "Acciones", 60), t("B", "CEDEARs", 40)]
    assert not any("pesa" in a for a in analizar(lista, {}, ConfigDiversificacion(peso_max=0.7)).alertas)
    assert any("A pesa 60%" in a for a in analizar(lista, {}, ConfigDiversificacion(peso_max=0.5)).alertas)


def test_con_la_cartera_real_y_los_precios():
    real = leer_cartera_real((DATOS / "cartera" / "snapshot_2026-12-12_17h08.json").read_text(encoding="utf-8"))
    precios = series(json.loads((DATOS / "precios" / "snapshot_2026-12-12_14h25.json").read_text(encoding="utf-8")))
    d = analizar(de_real(real), precios)
    assert set(d.pesos) == {"KO", "MELI", "NVDA", "PAMP"}
    assert sum(d.pesos.values()) == pytest.approx(1)
    assert d.pesos["PAMP"] == pytest.approx(943474.2 / (485425.65 + 490222 + 497588.52 + 943474.2))
    assert len(d.corr) == 6 and d.sin_precio == []
    assert all(-1 <= r <= 1 for r in d.corr.values())
    assert d.exposicion["Exterior (CEDEAR, dólar)"] == pytest.approx(1 - d.pesos["PAMP"])
    assert 1 <= d.n_ef_corr and -1 <= d.puntaje <= 1 and math.isfinite(d.puntaje)
