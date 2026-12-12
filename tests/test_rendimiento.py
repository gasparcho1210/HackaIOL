import pytest

from liquidez.rendimiento import ganancia, tea_desde_tna, tna_de_serie, tna_desde_cuotapartes


def test_tna_desde_cuotapartes():
    assert tna_desde_cuotapartes(100, 101, 365) == pytest.approx(0.01)


def test_tea_mayor_que_tna_si_renueva():
    assert tea_desde_tna(0.30, 1) > 0.30
    assert tea_desde_tna(0.30, 365) == pytest.approx(0.30)


def test_ganancia_un_dia():
    assert ganancia(1_000_000, 0.365, 1) == pytest.approx(1000)


def test_tna_de_serie_sin_datos():
    assert tna_de_serie([("2026-12-11", 1.0)], 7) is None


def test_errores():
    with pytest.raises(ValueError):
        tna_desde_cuotapartes(0, 1, 1)
