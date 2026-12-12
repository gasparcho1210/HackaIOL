"""Tests de la llamada a Claude Code. El subprocess está simulado: no se llama a Claude ni a IOL."""
import json
import subprocess
from datetime import datetime

import pytest

from operaciones import agente_cli as ac
from operaciones.agente import armar_pedido
from operaciones.ordenes import Limites, Orden, a_dict


def pedido(*ordenes):
    return armar_pedido(list(ordenes), Limites(), False, datetime(2026, 12, 12, 16, 0), 10_000_000)


CAU = Orden("caucion", "CAUCION", monto=1_000_000, dias=1)
PAMP = Orden("compra", "PAMP", monto=900_000, precio_ref=4447.0)


class Falso:
    """Reemplaza subprocess.run y guarda con qué se llamó."""

    def __init__(self, resultado=None, stdout=None, returncode=0, stderr="", error=None):
        self.llamadas = []
        self.resultado, self.stdout, self.returncode, self.stderr, self.error = (
            resultado, stdout, returncode, stderr, error)

    def __call__(self, cmd, **kw):
        self.llamadas.append((cmd, kw))
        if self.error:
            raise self.error
        out = self.stdout if self.stdout is not None else json.dumps(
            {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01,
             "result": "Hecho.\n```json\n" + json.dumps(self.resultado) + "\n```"})
        return subprocess.CompletedProcess(cmd, self.returncode, out, self.stderr)


@pytest.fixture
def falso(monkeypatch):
    def poner(**kw):
        f = Falso(**kw)
        monkeypatch.setattr(ac.subprocess, "run", f)
        monkeypatch.setattr(ac, "binario", lambda: "/usr/bin/claude")
        return f
    return poner


def test_validar_usa_solo_herramientas_de_lectura_y_validacion(falso):
    f = falso(resultado={"modo_mcp": "read_only", "resultados": [
        {"id": CAU.id, "estado": "validada", "mensaje": "ok"},
        {"id": PAMP.id, "estado": "rechazada", "mensaje": "sin saldo"}]})
    resp = ac.validar(pedido(CAU, PAMP))
    cmd, kw = f.llamadas[0]
    assert cmd[cmd.index("--tools") + 1] == ""                 # sin herramientas propias (ni Bash ni archivos)
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
    assert "--no-session-persistence" in cmd and "--output-format" in cmd
    permitidas = next(a for a in cmd if a.startswith("--allowedTools=")).split("=", 1)[1].split(",")
    assert all(p.startswith("mcp__iol__") for p in permitidas)
    assert not any(p.endswith(("place_order", "place_caucion", "subscribe_fci", "redeem_fci", "accept_ddjj"))
                   for p in permitidas)
    assert "solo validás" in kw["input"] and CAU.id in kw["input"]   # el prompt va por la entrada estándar
    assert kw["timeout"] == ac.TIEMPO_VALIDAR
    assert resp.modo_mcp == "read_only" and resp.costo_usd == 0.01
    assert [r["estado"] for r in resp.resultados] == ["validada", "rechazada"]


def test_ejecutar_da_solo_las_herramientas_de_esa_orden(falso):
    f = falso(resultado={"modo_mcp": "trading", "resultados": [{"id": CAU.id, "estado": "ejecutada"}]})
    resp = ac.ejecutar(a_dict(CAU), "ped-1")
    cmd, kw = f.llamadas[0]
    permitidas = next(a for a in cmd if a.startswith("--allowedTools=")).split("=", 1)[1].split(",")
    assert permitidas == ["mcp__iol__get_access_mode", "mcp__iol__validate_caucion", "mcp__iol__place_caucion"]
    assert "ejecuta UNA orden" in kw["input"] and PAMP.id not in kw["input"]
    assert resp.resultados[0]["estado"] == "ejecutada"


def test_resultados_raros_se_descartan_y_los_que_faltan_quedan_rechazados(falso):
    falso(resultado={"resultados": [
        {"id": "op-deotro00", "estado": "ejecutada"},             # no estaba en el pedido
        {"id": CAU.id, "estado": "comprado"},                    # estado inventado
        {"id": PAMP.id, "estado": "pendiente_confirmacion", "mensaje": "Confirmá\nen IOL",
         "link_confirmacion": "https://micuenta.invertironline.com/confirmar/abc"}]})
    resp = ac.validar(pedido(CAU, PAMP))
    por = {r["id"]: r for r in resp.resultados}
    assert len(resp.avisos) == 2 and "op-deotro00" not in por
    assert por[CAU.id]["estado"] == "rechazada" and "no informó" in por[CAU.id]["mensaje"]
    assert por[PAMP.id]["mensaje"] == "Confirmá en IOL"
    assert por[PAMP.id]["link_confirmacion"].startswith("https://micuenta.invertironline.com/")


@pytest.mark.parametrize("url, ok", [
    ("https://micuenta.invertironline.com/x", True),
    ("https://invertironline.com/x", True),
    ("https://iolinversiones.com/mcp/documentacion/fci", True),
    ("http://invertironline.com/x", False),
    ("https://invertironline.com.falso.ru/x", False),
    ("javascript:alert(1)", False),
    (None, False),
])
def test_solo_links_https_de_iol(url, ok):
    assert ac.link_seguro(url) is ok


@pytest.mark.parametrize("kw, texto", [
    ({"error": subprocess.TimeoutExpired("claude", 5)}, "no respondió"),
    ({"error": FileNotFoundError()}, "No encontré Claude Code"),
    ({"stdout": "", "returncode": 1, "stderr": "Error: not logged in"}, "not logged in"),
    ({"stdout": json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True})}, "error_max_turns"),
    ({"stdout": json.dumps({"type": "result", "subtype": "success", "result": "No tengo el MCP de IOL."})},
     "bloque JSON"),
])
def test_errores_pasan_al_flujo_del_prompt(falso, kw, texto):
    falso(**kw)
    with pytest.raises(ac.AgenteNoDisponible, match=texto):
        ac.validar(pedido(CAU))


def test_claude_code_sin_sesion_da_un_mensaje_claro(falso):
    falso(stdout=json.dumps({"type": "result", "subtype": "success", "is_error": True,
                             "result": "Authentication error · Claude Code isn't signed in"}))
    with pytest.raises(ac.AgenteNoDisponible, match="no tiene la sesión iniciada") as e:
        ac.leer_portfolio()
    assert "(success)" not in str(e.value)


def test_claude_bin_que_no_existe_cuenta_como_sin_claude_code(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_BIN", str(tmp_path / "no_existe"))
    assert ac.binario() is None
    exe = tmp_path / "claude"
    exe.write_text("")
    monkeypatch.setenv("CLAUDE_BIN", str(exe))
    assert ac.binario() == str(exe)


def test_ninguna_llamada_puede_cambiar_el_modo_de_acceso():
    todas = ac.LECTURA + ac.VALIDACION + [ac.DDJJ_LEER, ac.DDJJ_ACEPTAR, "get_portfolio"] + list(ac.EJECUTAR.values())
    assert "update_access_mode" not in todas


def test_encuentra_el_claude_de_la_app_de_escritorio(tmp_path):
    assert ac.claude_de_escritorio(str(tmp_path)) is None
    viejo = tmp_path / "Claude-Data/x/claude-code/1.0/win32-x64/claude.exe"
    nuevo = tmp_path / "Claude-Data/x/claude-code/2.0/win32-x64/claude.exe"
    for i, p in enumerate((viejo, nuevo)):
        p.parent.mkdir(parents=True)
        p.write_text("")
        import os
        os.utime(p, (1000 + i, 1000 + i))
    assert ac.claude_de_escritorio(str(tmp_path)) == str(nuevo)


def test_sin_claude_code(monkeypatch):
    monkeypatch.setattr(ac, "binario", lambda: None)
    with pytest.raises(ac.AgenteNoDisponible):
        ac.validar(pedido(CAU))
    assert ac.comprobar_mcp()[0] is False


@pytest.mark.parametrize("salida, codigo, ok", [
    ("iol:\n  Status: ✓ Connected\n", 0, True),
    ("iol:\n  Status: ⚠ Needs authentication\n", 0, False),
    ("iol:\n  Status: ✗ Failed to connect\n", 0, False),
    ("No MCP server found with name: iol", 1, False),
])
def test_comprobar_mcp(falso, salida, codigo, ok):
    falso(stdout=salida, returncode=codigo)
    assert ac.comprobar_mcp()[0] is ok


FCI = Orden("fci_suscripcion", "ADRDOLA", monto=5_000_000)


def test_validar_puede_leer_el_reglamento_pero_no_aceptarlo(falso):
    # Prueba real del 12/12: IOL pidió aceptar el reglamento de ADRDOLA y el agente no tenía get_ddjj.
    f = falso(resultado={"modo_mcp": "read_only", "resultados": [
        {"id": FCI.id, "estado": "pendiente_confirmacion", "mensaje": "Hay que aceptar el reglamento.",
         "link_reglamento": "https://iolinversiones.com/mcp/documentacion/fci"}]})
    resp = ac.validar(pedido(FCI))
    cmd, kw = f.llamadas[0]
    permitidas = next(a for a in cmd if a.startswith("--allowedTools=")).split("=", 1)[1].split(",")
    assert "mcp__iol__get_ddjj" in permitidas and "mcp__iol__accept_ddjj" not in permitidas
    assert "NO llames a accept_ddjj" in kw["input"]
    assert resp.resultados[0]["link_reglamento"] == "https://iolinversiones.com/mcp/documentacion/fci"


def test_aceptar_ddjj_solo_si_el_usuario_lo_acepto(falso):
    f = falso(resultado={"modo_mcp": "trading", "resultados": [{"id": FCI.id, "estado": "ejecutada"}]})
    ac.ejecutar(a_dict(FCI), "ped-1")
    ac.ejecutar(a_dict(FCI), "ped-1", ddjj_aceptada=True)
    sin, con = ([a for a in c if a.startswith("--allowedTools=")][0] for c, _ in f.llamadas)
    assert "accept_ddjj" not in sin and "get_ddjj" not in sin
    assert "mcp__iol__accept_ddjj" in con and con.endswith("mcp__iol__subscribe_fci")
    assert "ACEPTÓ el reglamento" in f.llamadas[1][1]["input"] and '"side": "buy"' in f.llamadas[1][1]["input"]
    assert "No aceptes DDJJ" in f.llamadas[0][1]["input"]


def test_links_de_reglamento_raros_se_descartan(falso):
    falso(resultado={"resultados": [{"id": FCI.id, "estado": "pendiente_confirmacion",
                                     "link_reglamento": "https://iolinversiones.com.falso.ru/fci"}]})
    assert "link_reglamento" not in ac.validar(pedido(FCI)).resultados[0]


def test_leer_portfolio_solo_tiene_get_portfolio(falso, tmp_path):
    from cartera.real import cargar, guardar
    pf = {"positions": [{"quantity": 3, "valuation": 300, "unit_price": 100,
                         "asset": {"symbol": "KO", "type": "CEDEARS"}}],
          "balances": {"arg_ars": {"available": {"t0": 1000}}}}
    f = falso(stdout=json.dumps({"type": "result", "subtype": "success",
                                 "result": "```json\n" + json.dumps(pf) + "\n```"}))
    assert ac.leer_portfolio() == pf
    cmd, _ = f.llamadas[0]
    assert next(a for a in cmd if a.startswith("--allowedTools=")) == "--allowedTools=mcp__iol__get_portfolio"
    guardar(tmp_path, pf, datetime(2026, 12, 12, 17, 30))
    c = cargar(tmp_path)
    assert c.archivo == "snapshot_2026-12-12_17h30.json" and c.posiciones["KO"].cantidad == 3


@pytest.mark.parametrize("resultado", ['{"error": "no autorizado"}', '{"sin": "positions"}', "nada"])
def test_leer_portfolio_con_errores(falso, resultado):
    falso(stdout=json.dumps({"type": "result", "subtype": "success", "result": resultado}))
    with pytest.raises(ac.AgenteNoDisponible):
        ac.leer_portfolio()
