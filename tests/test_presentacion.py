import pytest

from liquidez.presentacion import agrupar_iguales, separar_etiquetas
from liquidez.rendimiento import diferencia_porcentual, ganancia


def test_agrupa_opciones_con_el_mismo_valor():
    g = agrupar_iguales([("C1", 10.0), ("FCI", 9.0), ("C2", 10.0), ("C3", 10.0)])
    assert g == [(["C1", "C2", "C3"], 10.0), (["FCI"], 9.0)]


def test_etiquetas_no_se_enciman_y_respetan_limites():
    valores = [50, 51, 52, 0, 100]
    pos = separar_etiquetas(valores, separacion=10, minimo=0, maximo=100)
    ordenadas = sorted(pos)
    assert all(b - a >= 10 - 1e-9 for a, b in zip(ordenadas, ordenadas[1:]))
    assert min(pos) >= 0 and max(pos) <= 100
    assert pos[3] == 0 and pos[4] == 100  # las que no chocan quedan en su lugar


def test_etiquetas_lejanas_no_se_mueven():
    assert separar_etiquetas([10, 50, 90], 5, 0, 100) == [10, 50, 90]


def test_diferencia_porcentual():
    assert diferencia_porcentual(110, 100) == pytest.approx(0.10)
    assert diferencia_porcentual(0, 100) == pytest.approx(-1)
    assert diferencia_porcentual(5, 0) is None


def test_diferencia_porcentual_no_depende_de_los_dias():
    d30 = diferencia_porcentual(ganancia(1e6, 0.20, 30), ganancia(1e6, 0.1975, 30))
    d90 = diferencia_porcentual(ganancia(1e6, 0.20, 90), ganancia(1e6, 0.1975, 90))
    assert d30 == pytest.approx(d90) == pytest.approx(0.0025 / 0.1975)
