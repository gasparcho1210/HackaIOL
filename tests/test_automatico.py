import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import enviar_alertas
from notificaciones.automatico import Rutas, correr, guardar_estado, leer_estado, resumen_texto
from notificaciones.destinatarios import Destinatario, guardar

RAIZ = Path(__file__).parent.parent
AHORA = datetime(2026, 12, 12, 16, 0)
TOKEN = "123456789:AAH_ejemplo-de-token-falso_0123456789"
WA, TG = "+5491112345678", "987654321"


@pytest.fixture
def raiz(tmp_path):
    shutil.copytree(RAIZ / "datos", tmp_path / "datos", ignore=shutil.ignore_patterns("notificaciones"))
    (tmp_path / "datos" / "notificaciones").mkdir()
    return tmp_path


def _config(raiz, *dests):
    guardar(raiz / "datos" / "notificaciones" / "config.json", list(dests))


def test_sin_config_no_manda(raiz):
    shutil.copy(RAIZ / "datos" / "notificaciones" / "config.ejemplo.json", raiz / "datos" / "notificaciones")
    c = correr(Rutas(raiz), AHORA, entorno={})
    assert c.codigo == 2 and "config.json" in c.error and not c.destinos  # el ejemplo nunca se usa


def test_config_rota(raiz):
    (raiz / "datos" / "notificaciones" / "config.json").write_text("{mal")
    assert correr(Rutas(raiz), AHORA, entorno={}).codigo == 2


def test_demo_y_antispam(raiz):
    _config(raiz, Destinatario(WA, "yo"), Destinatario(TG, canal="telegram"),
            Destinatario("+5491187654321", activo=False))
    def prohibido(_):
        raise AssertionError("sin credenciales no se usa la red")
    c = correr(Rutas(raiz), AHORA, entorno={}, transporte=prohibido)
    assert c.codigo == 0 and c.alertas > 0
    assert [d.estado for d in c.destinos] == ["demo", "demo", "pausado"]
    assert (raiz / "datos" / "notificaciones" / "enviadas_demo.json").exists()
    assert not (raiz / "datos" / "notificaciones" / "enviadas.json").exists()
    # segunda corrida: nada nuevo
    c2 = correr(Rutas(raiz), AHORA + timedelta(minutes=30), entorno={}, transporte=prohibido)
    assert [d.estado for d in c2.destinos] == ["nada_nuevo", "nada_nuevo", "pausado"]
    # pasada la ventana vuelve a mandar
    c3 = correr(Rutas(raiz), AHORA + timedelta(days=8), entorno={}, transporte=prohibido)
    assert c3.destinos[0].estado == "demo"


def test_envio_real_por_telegram_y_error(raiz):
    _config(raiz, Destinatario(TG, canal="telegram"))
    pedidos = []

    def ok(req):
        pedidos.append(req)
        return 200, '{"ok": true}'
    c = correr(Rutas(raiz), AHORA, entorno={"TELEGRAM_BOT_TOKEN": TOKEN}, transporte=ok)
    assert c.codigo == 0 and c.destinos[0].estado == "enviado" and len(pedidos) == 1
    assert "sendMessage" in pedidos[0].full_url
    assert correr(Rutas(raiz), AHORA, entorno={"TELEGRAM_BOT_TOKEN": TOKEN}, transporte=ok).destinos[0].estado \
        == "nada_nuevo"


def test_un_error_no_marca_como_enviada(raiz):
    _config(raiz, Destinatario(TG, canal="telegram"))
    entorno = {"TELEGRAM_BOT_TOKEN": TOKEN}
    c = correr(Rutas(raiz), AHORA, entorno=entorno,
               transporte=lambda req: (400, '{"ok": false, "description": "Bad Request: chat not found"}'))
    assert c.codigo == 1 and "chat not found" in c.destinos[0].detalle and TOKEN not in c.destinos[0].detalle
    c2 = correr(Rutas(raiz), AHORA, entorno=entorno, transporte=lambda req: (200, "{}"))
    assert c2.destinos[0].estado == "enviado"  # se reintenta en la corrida siguiente


def test_forzar_demo_aunque_haya_token(raiz):
    _config(raiz, Destinatario(TG, canal="telegram"))
    c = correr(Rutas(raiz), AHORA, forzar_demo=True, entorno={"TELEGRAM_BOT_TOKEN": TOKEN},
               transporte=lambda req: pytest.fail("no debía enviar"))
    assert c.destinos[0].estado == "demo"


def test_estado_sin_datos_personales(raiz):
    _config(raiz, Destinatario(WA), Destinatario(TG, canal="telegram"))
    rutas = Rutas(raiz)
    c = correr(rutas, AHORA, entorno={})
    guardar_estado(rutas, c, 30)
    texto = rutas.estado.read_text(encoding="utf-8")
    assert WA not in texto and TG not in texto
    e = leer_estado(rutas)
    assert e["codigo"] == 0 and e["intervalo_min"] == 30 and len(e["destinos"]) == 2
    assert all(WA not in l and TG not in l for l in resumen_texto(c))


def test_script_codigos_y_log(raiz, capsys):
    assert enviar_alertas.main(["--silencioso"], raiz=raiz) == 2  # sin destinatarios
    _config(raiz, Destinatario(WA))
    (raiz / ".env").write_text(f"TELEGRAM_BOT_TOKEN={TOKEN}\n")
    assert enviar_alertas.main(["--demo", "--intervalo", "15"], raiz=raiz) == 0
    log = (raiz / "datos" / "notificaciones" / "envio_automatico.log").read_text(encoding="utf-8")
    assert "demo" in log and WA not in log and TOKEN not in log
    assert json.loads((raiz / "datos" / "notificaciones" / "automatico.json").read_text())["intervalo_min"] == 15
    assert "alertas en total" in capsys.readouterr().out


def test_archivos_locales_fuera_de_git():
    ignorados = (RAIZ / ".gitignore").read_text()
    assert "datos/notificaciones/automatico.json" in ignorados
    assert "datos/notificaciones/envio_automatico.log" in ignorados


def test_script_de_windows_existe():
    ps1 = (RAIZ / "scripts" / "programar_alertas.ps1").read_text(encoding="utf-8")
    assert "MCP IOL - alertas" in ps1 and "Register-ScheduledTask" in ps1 and "-Quitar" in ps1
    assert "enviar_alertas.py" in ps1
