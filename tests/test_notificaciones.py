import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from notificaciones.alertas import Alerta, ConfigAlertas, armar_alertas
from notificaciones.datos import cargar_fuentes
from notificaciones.destinatarios import (Destinatario, cargar, enmascarar, enmascarar_destino, filtrar, guardar,
                                         validar_chat_id, validar_destino, validar_numero)
from notificaciones.envio import (LIMITE_CARACTERES, Credenciales, Registro, a_html, armar_mensaje, buscar_chats,
                                  credenciales, credenciales_telegram, enviar, huella, leer_env, pedido_meta,
                                  pedido_telegram, pedido_twilio)

RAIZ = Path(__file__).parent.parent
DATOS = RAIZ / "datos"
AHORA = datetime(2026, 12, 12, 15, 0)


@pytest.fixture(scope="module")
def alertas():
    fuentes, avisos = cargar_fuentes(DATOS)
    assert avisos == []
    return armar_alertas(fuentes)


def _alerta(**kw) -> Alerta:
    base = dict(clave="x", evento="resumen", prioridad="alta", tipo_inversion="cedear", titulo="t", accion="a",
                ticker="NVDA")
    return Alerta(**{**base, **kw})


# ---------- Números ----------

@pytest.mark.parametrize("texto, esperado", [
    ("+54 9 11 1234-5678", "+5491112345678"),
    ("+54 (9) 351 123.4567", "+5493511234567"),
    ("+1 415 523 8886", "+14155238886"),
    ("+34 612 345 678", "+34612345678"),
])
def test_numeros_validos(texto, esperado):
    assert validar_numero(texto) == (esperado, None)


@pytest.mark.parametrize("texto", ["", "11 1234 5678", "+0123456789", "+54 11 1234 5678", "+54 9 11 1234",
                                   "+12", "+54 9 11 1234 5678 99999", "+54 9 11 abcd 5678"])
def test_numeros_invalidos(texto):
    numero, error = validar_numero(texto)
    assert numero is None and error


def test_enmascarar_no_muestra_el_numero():
    m = enmascarar("+5491112345678")
    assert m.endswith("5678") and "1112" not in m


def test_config_ida_y_vuelta(tmp_path):
    ruta = tmp_path / "config.json"
    guardar(ruta, [Destinatario("+5491112345678", "yo", tickers=["nvda"])])
    leidos = cargar(ruta)
    assert leidos[0].numero == "+5491112345678" and leidos[0].tickers == ["NVDA"]


def test_config_rechaza_numero_malo_y_saca_duplicados(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps({"destinatarios": [{"numero": "12345"}]}))
    with pytest.raises(ValueError):
        cargar(ruta)
    ruta.write_text(json.dumps({"destinatarios": [{"numero": "+5491112345678"}, {"numero": "+54 9 11 1234 5678"}]}))
    assert len(cargar(ruta)) == 1


def test_config_ignora_opciones_desconocidas(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps({"destinatarios": [{"numero": "+5491112345678", "prioridades": ["alta", "urgente"]}]}))
    assert cargar(ruta)[0].prioridades == ["alta"]


def test_ejemplo_del_repo_es_valido_y_ficticio():
    dests = cargar(DATOS / "notificaciones" / "config.ejemplo.json")
    assert {d.canal for d in dests} == {"whatsapp", "telegram"}
    assert all(d.numero.startswith("+54911000000") for d in dests if d.canal == "whatsapp")
    assert all(d.numero.startswith("10000000") for d in dests if d.canal == "telegram")


def test_numeros_reales_fuera_de_git():
    ignorados = (RAIZ / ".gitignore").read_text()
    for ruta in (".env", "datos/notificaciones/config.json", "datos/notificaciones/enviadas*.json"):
        assert ruta in ignorados


# ---------- Alertas ----------

def test_alertas_con_los_datos_de_hoy(alertas):
    por_evento = {a.evento for a in alertas}
    assert por_evento == {"resumen", "noticia_negativa", "liquidez", "evento_corporativo", "balance"}
    resumen = {a.ticker for a in alertas if a.evento == "resumen"}
    assert resumen == {"NVDA", "YPFD"}   # MELI salió: su nota de Reuters tiene paywall y pesa menos
    liq = next(a for a in alertas if a.evento == "liquidez")
    assert liq.tipo_inversion == "fci_caucion" and "$10.000.000" in liq.titulo
    assert any(a.ticker == "KO" and a.evento == "evento_corporativo" for a in alertas)
    # ordenadas: primero las de prioridad alta
    assert [a.prioridad for a in alertas] == sorted((a.prioridad for a in alertas),
                                                   key=["alta", "media", "baja"].index)


def test_ids_estables_y_unicos(alertas):
    ids = [a.id for a in alertas]
    assert len(set(ids)) == len(ids)
    assert ids == [a.id for a in armar_alertas(cargar_fuentes(DATOS)[0])]


def test_umbrales_cambian_las_alertas():
    fuentes, _ = cargar_fuentes(DATOS)
    sin_liq = armar_alertas(fuentes, ConfigAlertas(liquidez_minima=50_000_000))
    assert not any(a.evento == "liquidez" for a in sin_liq)
    solo_fuertes = armar_alertas(fuentes, ConfigAlertas(intensidad_minima_noticia=3))
    assert all(a.evento != "noticia_negativa" or a.prioridad == "alta" for a in solo_fuertes)


# ---------- Filtros ----------

def test_filtro_por_preferencias():
    alertas = [_alerta(clave="1"), _alerta(clave="2", prioridad="baja"), _alerta(clave="3", ticker="KO"),
               _alerta(clave="4", tipo_inversion="bono", ticker="AL30"),
               _alerta(clave="5", evento="liquidez", tipo_inversion="fci_caucion", ticker="ADRDOLA")]
    d = Destinatario("+5491112345678", prioridades=["alta"], tickers=["NVDA"],
                     tipos_inversion=["cedear", "fci_caucion"])
    assert [a.clave for a in filtrar(alertas, d)] == ["1", "5"]  # la liquidez no se filtra por empresa
    d.eventos = ["resumen"]
    assert [a.clave for a in filtrar(alertas, d)] == ["1"]


def test_filtro_noticia_con_varios_tickers():
    a = _alerta(ticker="GGAL, NVDA")
    assert Destinatario("+5491112345678", tickers=["nvda"]).quiere(a)


# ---------- Mensaje ----------

def test_mensaje_un_solo_texto_con_todo(alertas):
    m = armar_mensaje(alertas, AHORA, "https://ejemplo.app")
    assert m.startswith("*MCP IOL*") and f"{len(alertas)} alertas" in m
    assert "👉" in m and "https://ejemplo.app" in m and "No es una recomendación" in m
    assert len(m) <= LIMITE_CARACTERES


def test_mensaje_largo_se_corta():
    muchas = [_alerta(clave=str(i), titulo="x" * 100, detalle="y" * 150) for i in range(30)]
    m = armar_mensaje(muchas, AHORA)
    assert len(m) <= LIMITE_CARACTERES and "más. Miralas en la app" in m


# ---------- Anti-spam ----------

def test_registro_no_repite(tmp_path):
    reg = Registro(tmp_path / "enviadas.json")
    n, a, b = "+5491112345678", _alerta(clave="a"), _alerta(clave="b")
    reg.marcar(n, [a], AHORA)
    assert reg.nuevas(n, [a, b], AHORA + timedelta(hours=2), 7) == [b]
    assert reg.nuevas(n, [a, b], AHORA + timedelta(days=8), 7) == [a, b]   # pasó la ventana
    assert reg.nuevas("+5491187654321", [a], AHORA, 7) == [a]              # otro número
    # se guarda en disco, sin el número
    texto = (tmp_path / "enviadas.json").read_text()
    assert n not in texto and huella(n) in texto
    assert Registro(tmp_path / "enviadas.json").nuevas(n, [a], AHORA, 7) == []
    reg.olvidar(n)
    assert reg.nuevas(n, [a], AHORA, 7) == [a]


def test_registro_roto_no_rompe(tmp_path):
    ruta = tmp_path / "enviadas.json"
    ruta.write_text("{no es json")
    assert Registro(ruta).nuevas("+5491112345678", [_alerta()], AHORA, 7)


# ---------- Credenciales y envío ----------

def test_leer_env(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# comentario\nTWILIO_ACCOUNT_SID='AC123'\nexport TWILIO_AUTH_TOKEN=\"tok\"\nVACIA=\n")
    assert leer_env(p) == {"TWILIO_ACCOUNT_SID": "AC123", "TWILIO_AUTH_TOKEN": "tok", "VACIA": ""}


def test_credenciales():
    assert credenciales(entorno={}).demo
    t = credenciales(entorno={"TWILIO_ACCOUNT_SID": "AC1", "TWILIO_AUTH_TOKEN": "x"})
    assert t.proveedor == "twilio" and t.datos["desde"] == "+14155238886"
    m = credenciales(entorno={"META_WHATSAPP_TOKEN": "x", "META_PHONE_NUMBER_ID": "123"})
    assert m.proveedor == "meta"
    assert credenciales(entorno={"WHATSAPP_PROVEEDOR": "meta", "TWILIO_ACCOUNT_SID": "a",
                                 "TWILIO_AUTH_TOKEN": "b"}).demo  # pidió meta y no hay datos de meta
    assert credenciales(entorno={"WHATSAPP_PROVEEDOR": "demo", "TWILIO_ACCOUNT_SID": "a",
                                 "TWILIO_AUTH_TOKEN": "b"}).demo


def test_env_del_entorno_gana_al_archivo(tmp_path):
    p = tmp_path / ".env"
    p.write_text("WHATSAPP_PROVEEDOR=twilio\nTWILIO_ACCOUNT_SID=AC1\nTWILIO_AUTH_TOKEN=x\n")
    assert credenciales(p, entorno={}).proveedor == "twilio"
    assert credenciales(p, entorno={"WHATSAPP_PROVEEDOR": "demo"}).demo


def test_demo_no_usa_la_red():
    def prohibido(_):
        raise AssertionError("en demo no se llama a la red")
    r = enviar(Credenciales("demo", {}), "+5491112345678", "hola", prohibido)
    assert r.ok and r.demo and "1112" not in r.detalle


def test_pedido_twilio():
    c = Credenciales("twilio", {"sid": "AC1", "token": "tok", "desde": "+14155238886"})
    req = pedido_twilio(c, "+5491112345678", "hola")
    assert req.full_url == "https://api.twilio.com/2010-04-01/Accounts/AC1/Messages.json"
    cuerpo = req.data.decode()
    assert "To=whatsapp%3A%2B5491112345678" in cuerpo and "From=whatsapp%3A%2B14155238886" in cuerpo
    assert req.get_header("Authorization").startswith("Basic ")


def test_pedido_meta():
    c = Credenciales("meta", {"token": "tok", "phone_id": "123", "version": "v23.0"})
    req = pedido_meta(c, "+5491112345678", "hola")
    assert req.full_url == "https://graph.facebook.com/v23.0/123/messages"
    j = json.loads(req.data)
    assert j["to"] == "5491112345678" and j["text"]["body"] == "hola" and j["messaging_product"] == "whatsapp"
    assert req.get_header("Authorization") == "Bearer tok"


def test_envio_ok_y_error_sin_filtrar_datos():
    c = Credenciales("twilio", {"sid": "AC1", "token": "secreto", "desde": "+14155238886"})
    assert enviar(c, "+5491112345678", "x", lambda req: (201, "{}")).ok
    r = enviar(c, "+5491112345678", "x",
               lambda req: (400, json.dumps({"message": "Not a valid WhatsApp sandbox participant", "sid": "AC1"})))
    assert not r.ok and "sandbox participant" in r.detalle
    assert "secreto" not in r.detalle and "1112" not in r.detalle


# ---------- Telegram ----------

TOKEN = "123456789:AAH_ejemplo-de-token-falso_0123456789"
TG = Credenciales("telegram", {"token": TOKEN})


@pytest.mark.parametrize("texto, esperado", [("123456789", "123456789"), (" -1001234567890 ", "-1001234567890"),
                                             ("@mi_canal_iol", "@mi_canal_iol")])
def test_chat_id_valido(texto, esperado):
    assert validar_chat_id(texto) == (esperado, None)


@pytest.mark.parametrize("texto", ["", "0", "abc", "+5491112345678", "@ab", "12.5", "https://t.me/x"])
def test_chat_id_invalido(texto):
    numero, error = validar_chat_id(texto)
    assert numero is None and error


def test_validar_destino_por_canal():
    assert validar_destino("telegram", "123456789")[0] == "123456789"
    assert validar_destino("whatsapp", "123456789")[0] is None
    assert validar_destino("sms", "123")[0] is None


def test_enmascarar_chat():
    assert enmascarar_destino("telegram", "987654321") == "chat ••••4321"
    assert enmascarar_destino("telegram", "@canal_publico") == "@canal_publico"


def test_config_con_canales(tmp_path):
    ruta = tmp_path / "config.json"
    guardar(ruta, [Destinatario("+5491112345678"), Destinatario("123456789", canal="telegram")])
    leidos = cargar(ruta)
    assert [d.canal for d in leidos] == ["whatsapp", "telegram"]
    ruta.write_text(json.dumps({"destinatarios": [{"numero": "123456789", "canal": "telegram"},
                                                  {"numero": "123456789", "canal": "telegram"}]}))
    assert len(cargar(ruta)) == 1
    ruta.write_text(json.dumps({"destinatarios": [{"numero": "123", "canal": "fax"}]}))
    with pytest.raises(ValueError):
        cargar(ruta)
    # una config vieja, sin canal, sigue siendo WhatsApp
    ruta.write_text(json.dumps({"destinatarios": [{"numero": "+5491112345678"}]}))
    assert cargar(ruta)[0].canal == "whatsapp"


def test_clave_antispam_separa_canales(tmp_path):
    wa, tg = Destinatario("+5491112345678"), Destinatario("5491112345678", canal="telegram")
    assert wa.clave == "+5491112345678" and wa.clave != tg.clave
    reg = Registro(tmp_path / "enviadas.json")
    reg.marcar(wa.clave, [_alerta()], AHORA)
    assert reg.nuevas(tg.clave, [_alerta()], AHORA, 7)


def test_credenciales_telegram():
    assert credenciales_telegram(entorno={}).demo
    assert credenciales_telegram(entorno={"TELEGRAM_BOT_TOKEN": "cualquiera"}).demo  # formato inválido
    assert credenciales_telegram(entorno={"TELEGRAM_BOT_TOKEN": TOKEN}).proveedor == "telegram"
    assert credenciales_telegram(entorno={"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_MODO": "demo"}).demo


def test_a_html_escapa_y_formatea():
    assert a_html("*Hola* <b>x</b> & _chau_") == "<b>Hola</b> &lt;b&gt;x&lt;/b&gt; &amp; <i>chau</i>"
    assert a_html("NVDA_USD") == "NVDA_USD"


def test_pedido_telegram():
    req = pedido_telegram(TG, "123456789", "*MCP IOL* <script>")
    assert req.full_url == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    j = json.loads(req.data)
    assert j["chat_id"] == "123456789" and j["parse_mode"] == "HTML"
    assert j["text"] == "<b>MCP IOL</b> &lt;script&gt;"


def test_mensaje_real_entra_en_telegram(alertas):
    texto = a_html(armar_mensaje(alertas, AHORA))
    assert len(texto) <= 4096 and "<b>" in texto


def test_envio_telegram_sin_filtrar_el_token():
    assert enviar(TG, "123456789", "x", lambda req: (200, '{"ok": true}'), etiqueta="chat ••••6789").ok
    r = enviar(TG, "123456789", "x", lambda req: (400, json.dumps(
        {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})), etiqueta="chat ••••6789")
    assert not r.ok and "chat not found" in r.detalle and TOKEN not in r.detalle

    def cae(req):
        raise OSError(f"no conecta con {req.full_url}")
    r = enviar(TG, "123456789", "x", cae)
    assert not r.ok and TOKEN not in r.detalle


def test_demo_telegram_no_usa_la_red():
    def prohibido(_):
        raise AssertionError("en demo no se llama a la red")
    r = enviar(credenciales_telegram(entorno={}), "123456789", "hola", prohibido, etiqueta="chat ••••6789")
    assert r.ok and r.demo
    assert buscar_chats(credenciales_telegram(entorno={}), prohibido)[1]


def test_buscar_chats():
    respuesta = {"ok": True, "result": [
        {"update_id": 1, "message": {"chat": {"id": 111222333, "type": "private", "first_name": "Chino",
                                              "last_name": "Pérez"}, "text": "/start"}},
        {"update_id": 2, "message": {"chat": {"id": 111222333, "type": "private", "first_name": "Chino"}}},
        {"update_id": 3, "my_chat_member": {"chat": {"id": -100555, "type": "supergroup", "title": "Inversiones"}}},
        {"update_id": 4, "callback_query": {"id": "x"}},
        {"update_id": 5, "message": {"chat": {"id": "no es número", "type": "private"}}},
    ]}
    pedidos = []

    def transporte(req):
        pedidos.append(req)
        return 200, json.dumps(respuesta)
    chats, error = buscar_chats(TG, transporte)
    assert error is None
    assert [(c.chat_id, c.tipo) for c in chats] == [("111222333", "private"), ("-100555", "supergroup")]
    assert chats[1].nombre == "Inversiones"
    assert "offset" not in pedidos[0].full_url  # no marca los mensajes como leídos


def test_buscar_chats_error_sin_token():
    chats, error = buscar_chats(TG, lambda req: (409, json.dumps(
        {"ok": False, "description": "Conflict: can't use getUpdates method while webhook is active"})))
    assert chats == [] and "webhook" in error and TOKEN not in error
