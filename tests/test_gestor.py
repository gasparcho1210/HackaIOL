import json
from pathlib import Path

from liquidez.gestor import Config, proponer

SNAP = json.loads((Path(__file__).parent.parent / "datos" / "snapshot_2026-12-12_12h23.json").read_text())
HIST = {k: [tuple(x) for x in v] for k, v in SNAP["historias_fci"].items()}


def _tasas(rate):
    return [{"days": 1, "rate": rate, "min_amount": 100000}]


def test_saldo_cero_no_propone():
    p = proponer(SNAP["get_balance"], [], SNAP["get_fci_funds"], HIST)
    assert p.elegida is None


def test_mercado_cerrado_elige_money_market():
    p = proponer(SNAP["get_balance"], SNAP["get_caucion_rates"], SNAP["get_fci_funds"], HIST, monto=1_000_000)
    assert p.elegida.tipo == "fci"
    assert p.elegida.instrumento == "ADRDOLA"


def test_fondos_no_permitidos_quedan_afuera():
    p = proponer(SNAP["get_balance"], [], SNAP["get_fci_funds"], HIST, monto=1_000_000)
    assert {o.instrumento for o in p.alternativas} <= {"PRCPPEB", "ADRDOLA", "BAVPESA"}


def test_caucion_alta_gana():
    p = proponer(SNAP["get_balance"], _tasas(30.0), SNAP["get_fci_funds"], HIST, monto=1_000_000)
    assert p.elegida.tipo == "caucion"
    assert p.herramienta_validacion == "validate_caucion"


def test_caucion_por_debajo_del_umbral_no_gana():
    p = proponer(SNAP["get_balance"], _tasas(20.5), SNAP["get_fci_funds"], HIST, monto=1_000_000)
    assert p.elegida.tipo == "fci"


def test_monto_menor_al_minimo_de_caucion():
    p = proponer(SNAP["get_balance"], _tasas(30.0), SNAP["get_fci_funds"], HIST, monto=50_000)
    assert p.elegida.tipo == "fci"


def test_reserva_y_tope():
    bal = {"arg_ars": {"available": {"t0": 10_000_000}}}
    p = proponer(bal, [], SNAP["get_fci_funds"], HIST, Config(reserva_minima=1_000_000, monto_maximo=2_000_000))
    assert p.monto == 2_000_000
