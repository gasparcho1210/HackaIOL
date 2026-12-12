"""Humo: cada página de la app abre sin errores, con la cartera real y con la de ejemplo.

Usa el AppTest de Streamlit (corre la app sin navegador). Claude Code queda apagado para que el test no llame al
agente ni a la red.
"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from operaciones import agente_cli

RAIZ = Path(__file__).parent.parent
PAGINAS = ["paginas/resumen.py", "paginas/liquidez.py", "paginas/radar.py", "paginas/balances.py",
           "paginas/notificaciones.py", "paginas/operaciones.py"]


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(agente_cli, "binario", lambda: None)   # sin Claude Code: no se llama al agente
    monkeypatch.chdir(RAIZ)
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60)
    at.run()
    return at


@pytest.mark.parametrize("pagina", PAGINAS)
@pytest.mark.parametrize("cartera", ["auto", "real", "ejemplo"])
def test_cada_pagina_abre_sin_errores(app, pagina, cartera):
    app.sidebar.radio(key="cartera_modo").set_value(cartera).run()
    app.switch_page(pagina).run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.title, f"{pagina} no mostró el título"


def test_sin_claude_code_no_hay_boton_de_actualizar_activo(app):
    assert app.sidebar.button[0].disabled
