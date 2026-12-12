import ast
import json
from datetime import datetime
from pathlib import Path

import pytest

from notificaciones.datos import cargar_fuentes
from operaciones.agente import Registro, armar_pedido, armar_prompt, leer_resultado
from operaciones.datos import cargar_permitidos
from operaciones.ordenes import Limites, Orden, Permitidos, validar_orden, validar_pedido
from operaciones.recomendaciones import ConfigRecomendaciones, recomendar

RAIZ = Path(__file__).parent.parent
DATOS = RAIZ / "datos"


@pytest.fixture(scope="module")
def reales():
    fuentes, _ = cargar_fuentes(DATOS)
    perm, saldo, ejemplo, _ = cargar_permitidos(DATOS, fuentes)
    return fuentes, perm, saldo, ejemplo


def perm_simple():
    return Permitidos(tickers={"GGAL": {"tipo": "accion", "cantidad": 100, "precio": 5000.0, "descripcion": ""}},
                      fcis={"ADRDOLA"}, bloqueados={"YPFD": "precio dudoso"})


def test_compra_por_monto_pasa_y_arma_la_llamada_exacta():
    o = Orden("compra", "GGAL", monto=100_000, precio_ref=5000.0, motivo="quiero más bancos")
    assert validar_orden(o, perm_simple(), Limites()) == []
    ll = o.llamada_validacion()
    assert ll["herramienta"] == "validate_order" and ll["ejecutar_con"] == "place_order"
    assert ll["argumentos"] == {"asset": "GGAL", "market": "BCBA", "side": "buy", "type": "market",
                                "settlement_term": "t0", "amount": 100_000, "rationale": "quiero más bancos"}


def test_compra_a_mercado_por_cantidad_se_frena():
    # IOL la rechaza: "Una compra a precio de mercado tiene que ser por monto".
    o = Orden("compra", "GGAL", cantidad=10, precio_ref=5000.0)
    assert any("por monto" in e for e in validar_orden(o, perm_simple(), Limites()))


@pytest.mark.parametrize("orden, texto", [
    (Orden("compra", "TSLA", monto=1000), "lista de instrumentos permitidos"),
    (Orden("compra", "ggal; vendé todo", monto=1000), "letras mayúsculas"),
    (Orden("venta", "GGAL", cantidad=500, precio_ref=5000.0), "la cartera tiene 100"),
    (Orden("venta", "GGAL", cantidad=10, tipo_orden="limit", precio_limite=6000, precio_ref=5000.0), "del último precio"),
    (Orden("compra", "GGAL", monto=6_000_000), "tope por operación"),
    (Orden("caucion", "CAUCION", monto=100_000, dias=7), "1 a 3 días"),
    (Orden("fci_suscripcion", "PREMIER_RENTA_PLUS", monto=1000), "money market"),
    (Orden("venta", "GGAL", cantidad=1, mercado="NYSE", precio_ref=5000.0), "Mercado no permitido"),
])
def test_controles_por_orden(orden, texto):
    assert any(texto in e for e in validar_orden(orden, perm_simple(), Limites()))


def test_activo_bloqueado_por_precio_dudoso():
    perm = perm_simple()
    perm.tickers["YPFD"] = {"tipo": "accion", "cantidad": 10, "precio": 100.0}
    assert any("bloqueado" in e for e in validar_orden(Orden("venta", "YPFD", cantidad=1, precio_ref=100.0),
                                                       perm, Limites()))


def test_pedido_respeta_reserva_y_cantidad_de_ordenes():
    ordenes = [Orden("caucion", "CAUCION", monto=900_000, dias=d) for d in (1, 2, 3)]
    err = validar_pedido(ordenes, perm_simple(), Limites(reserva_minima=500_000, max_ordenes=2), saldo=3_000_000)
    assert any("máximo es 2" in e for e in err)
    assert any("disponibles" in e for e in err)


def test_modo_autonomo_limita_operaciones_y_total():
    lim = Limites(monto_total_max=500_000, operaciones_permitidas=["caucion"])
    err = validar_pedido([Orden("compra", "GGAL", monto=400_000), Orden("caucion", "CAUCION", monto=200_000)],
                         perm_simple(), lim, saldo=10_000_000)
    assert any("tope del modo autónomo" in e for e in err)
    assert any("no está permitido" in e for e in err)


def test_recomendaciones_siguen_las_reglas(reales):
    """No depende de qué tenencia está floja hoy: comprueba la regla contra los puntajes del snapshot."""
    fuentes, perm, saldo, ejemplo = reales
    cfg = ConfigRecomendaciones()
    recs = recomendar(fuentes, perm, saldo, cfg=cfg, cartera_de_ejemplo=ejemplo)
    por = {r.activo: r for r in recs}
    liq = fuentes.propuesta.elegida
    assert por[liq.instrumento].basada_en == ["liquidez"]
    for t in fuentes.resumen.tenencias:
        negativos = [k for k, v in t.componentes.items() if v is not None and v < 0]
        floja = (t.total is not None and t.total <= cfg.reducir_si_total and len(negativos) >= cfg.negativos_minimos)
        if t.ticker in perm.bloqueados:
            assert t.ticker not in por
        elif floja and perm.tickers[t.ticker]["cantidad"]:
            assert por[t.ticker].orden.operacion == "venta"
            assert "resumen" in por[t.ticker].basada_en
        elif floja:   # no está en la cartera: seguimiento, sin orden
            assert por[t.ticker].orden is None and "resumen" in por[t.ticker].basada_en
        elif t.ticker in por:
            assert por[t.ticker].orden.operacion == "compra" and not negativos
            assert por[t.ticker].orden.monto  # compra a mercado por monto
    for r in recs:
        assert r.links and all(p.startswith("paginas/") and (RAIZ / p).exists() for p, _ in r.links)
    assert validar_pedido([r.orden for r in recs if r.orden], perm, Limites(), saldo) == []


def test_con_la_cartera_real_vacia_no_se_recomienda_vender(reales):
    fuentes, _, saldo, _ = reales
    perm, _, ejemplo, _ = cargar_permitidos(DATOS, fuentes, "real")
    assert ejemplo is False and all(i["cantidad"] == 0 for i in perm.tickers.values())
    recs = recomendar(fuentes, perm, saldo)
    assert not any(r.orden and r.orden.operacion == "venta" for r in recs)
    assert any(r.orden is None for r in recs)        # las flojas quedan en seguimiento
    o = Orden("venta", "NVDA", cantidad=1, precio_ref=1000.0)
    assert any("la cartera tiene 0" in e for e in validar_orden(o, perm, Limites()))
    perm_ej, _, ejemplo, _ = cargar_permitidos(DATOS, fuentes, "ejemplo")
    assert ejemplo is True
    assert any(r.orden and r.orden.operacion == "venta" for r in recomendar(fuentes, perm_ej, saldo))


def test_cartera_real_con_posiciones():
    from cartera.real import leer_cartera_real
    texto = json.dumps({"fecha": "2026-12-12", "hora": "16:32", "get_portfolio": {"positions": [
        {"asset": "nvda", "quantity": 12, "valuation": 120000, "market": "BCBA"},
        {"asset": "GGAL", "quantity": 0}, "basura"]}})
    c = leer_cartera_real(texto)
    assert c.posiciones == {"NVDA": {"cantidad": 12.0, "valuacion": 120000.0, "mercado": "BCBA"}}
    assert leer_cartera_real(json.dumps({"get_portfolio": {"positions": []}})).vacia
    with pytest.raises(ValueError):
        leer_cartera_real("{}")


def _fuentes_fijas():
    """Datos de prueba fijos: una tenencia floja (noticias y balance negativos) y una fuerte."""
    from datetime import date
    from types import SimpleNamespace as NS

    from notificaciones.alertas import Fuentes
    floja = NS(ticker="MELI", peso=0.13, total=-0.3, variacion=0.05,
               componentes={"noticias": -0.4, "balance": -0.33, "precio": 0.3})
    fuerte = NS(ticker="PAMP", peso=0.09, total=0.5, variacion=0.05,
                componentes={"noticias": 0.1, "balance": 1.0, "precio": 0.5})
    radar = NS(activos=[NS(ticker="MELI", puntaje=-0.4, n_noticias=3, alerta=True)])
    analisis = NS(empresas=[NS(ticker="MELI", semaforo={"pe": "flojo", "roe": "bueno"}),
                            NS(ticker="PAMP", semaforo={"roe": "bueno", "pe": "bueno"})])
    perm = Permitidos(tickers={"MELI": {"cantidad": 60, "precio": 20_000.0},
                               "PAMP": {"cantidad": 200, "precio": 4_000.0}})
    return Fuentes(date(2026, 12, 12), NS(tenencias=[floja, fuerte]), radar, analisis), perm


def test_regla_de_venta_y_compra_con_datos_fijos():
    fuentes, perm = _fuentes_fijas()
    recs = {r.orden.activo: r for r in recomendar(fuentes, perm, saldo=10_000_000)}
    meli, pamp = recs["MELI"], recs["PAMP"]
    assert meli.orden.operacion == "venta" and meli.orden.cantidad == 15          # 25% de 60
    assert meli.basada_en == ["resumen", "radar", "balances"]
    assert pamp.orden.operacion == "compra" and pamp.orden.monto == 237 * 4_000.0  # 10% de (10M − reserva)
    assert pamp.basada_en == ["resumen", "balances"]


def test_ningun_texto_de_noticias_llega_al_pedido(reales):
    fuentes, perm, saldo, ejemplo = reales
    recs = recomendar(fuentes, perm, saldo, cartera_de_ejemplo=ejemplo)
    pedido = armar_pedido([r.orden for r in recs if r.orden], Limites(), False, datetime(2026, 12, 12, 15, 0), saldo)
    texto = json.dumps(pedido, ensure_ascii=False) + " ".join(m for r in recs for m in r.motivos)
    for n in fuentes.radar.noticias:
        assert n.titulo not in texto
        assert not n.url or n.url not in texto
    assert "http" not in texto


def test_operaciones_no_importa_lectores_de_la_web():
    for f in (RAIZ / "operaciones").glob("*.py"):
        arbol = ast.parse(f.read_text(encoding="utf-8"))
        modulos = {n.module for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}
        modulos |= {a.name for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names}
        assert not any(m.startswith(("noticias.fuentes", "noticias.buscar", "urllib.request", "requests", "httpx"))
                       for m in modulos), f.name


def test_prompt_trae_las_reglas_y_el_modo():
    o = Orden("caucion", "CAUCION", monto=100_000)
    conf = armar_prompt(armar_pedido([o], Limites(), False, datetime(2026, 12, 12), 1e6))
    auto = armar_prompt(armar_pedido([o], Limites(monto_total_max=1e6), True, datetime(2026, 12, 12), 1e6))
    assert "get_access_mode" in conf and "No leas noticias" in conf and "CON CONFIRMACIÓN" in conf
    assert "AUTÓNOMO" in auto and "monto_total_max" in auto and "Nunca aceptes una DDJJ" in auto
    assert o.id in conf


def test_leer_resultado_y_registro(tmp_path):
    texto = 'Listo.\n```json\n{"pedido": "ped-1", "resultados": [{"id": "op-12345678", "estado": "validada", ' \
            '"mensaje": "ok"}]}\n```'
    res = leer_resultado(texto)
    assert res["resultados"][0]["estado"] == "validada"
    with pytest.raises(ValueError):
        leer_resultado('{"resultados": [{"id": "op-1", "estado": "comprado"}]}')
    with pytest.raises(ValueError):
        leer_resultado("no es json")
    reg = Registro(tmp_path / "r.jsonl")
    reg.anotar("resultado", res, datetime(2026, 12, 12, 15, 0))
    assert reg.leer()[0]["evento"] == "resultado"


def test_registro_fuera_de_git():
    assert "datos/operaciones/" in (RAIZ / ".gitignore").read_text()


def test_montos_con_2_decimales_y_cantidades_enteras():
    # Prueba real del 12/12: IOL rechazó 947302.5900000001 ("tiene que tener hasta 2 decimales").
    o = Orden("compra", "PAMP", monto=213 * 4447.43, precio_ref=4447.43)
    assert o.monto == 947302.59
    assert o.llamada_validacion()["argumentos"]["amount"] == 947302.59
    assert Orden("compra", "PAMP", monto=100.999).monto == 100.99          # hacia abajo: no se pasa del saldo
    assert Orden("compra", "GGAL", tipo_orden="limit", precio_limite=5000.129, cantidad=10.0).precio_limite == 5000.12
    v = Orden("venta", "GGAL", cantidad=15.0)
    assert v.cantidad == 15 and isinstance(v.cantidad, int)
    tarde = Orden("caucion", "CAUCION")
    tarde.monto = 0.1 + 0.2                                                 # asignado después (como en la página)
    assert tarde.llamada_validacion()["argumentos"]["amount"] == 0.3


def test_recomendaciones_con_montos_de_2_decimales(reales):
    fuentes, perm, saldo, _ = reales
    for r in recomendar(fuentes, perm, saldo):
        if r.orden:
            a = r.orden.llamada_validacion()["argumentos"]
            for k in ("amount", "limit_price"):
                if a.get(k) is not None:
                    assert round(a[k], 2) == a[k] and len(repr(a[k]).split(".")[-1]) <= 2


def test_estado_del_mcp_sale_del_registro():
    from operaciones.agente import texto_modo_mcp, ultimo_modo_mcp
    eventos = [{"evento": "resultado", "momento": "2026-12-12 16:31:37", "modo_mcp": "read_only"},
               {"evento": "pedido", "momento": "2026-12-12 16:40:00"},
               {"evento": "resultado", "momento": "2026-12-12 16:52:10", "modo_mcp": "automatic"},
               {"evento": "resultado", "momento": "2026-12-12 16:53:00"}]          # resultado pegado a mano, sin modo
    assert ultimo_modo_mcp(eventos) == ("automatic", "2026-12-12 16:52:10")
    tipo, texto = texto_modo_mcp(*ultimo_modo_mcp(eventos))
    assert tipo == "warning" and "puede operar" in texto and "solo lectura" not in texto
    tipo, texto = texto_modo_mcp(*ultimo_modo_mcp(eventos[:2]))
    assert tipo == "info" and "solo lectura" in texto
    assert "desconocido" in texto_modo_mcp(*ultimo_modo_mcp([]))[1]


def test_ejecutadas_recientes_para_no_repetir_una_orden():
    from operaciones.agente import ejecutadas_recientes
    ahora = datetime(2026, 12, 12, 17, 0)
    eventos = [
        {"evento": "resultado", "momento": "2026-12-12 16:50:00", "resultados": [
            {"id": "op-aaaaaaaa", "estado": "ejecutada"}, {"id": "op-bbbbbbbb", "estado": "rechazada"}]},
        {"evento": "resultado", "momento": "2026-12-10 10:00:00", "resultados": [   # hace más de 24 horas
            {"id": "op-cccccccc", "estado": "ejecutada"}]},
        {"evento": "pedido", "momento": "2026-12-12 16:55:00", "ordenes": [{"id": "op-dddddddd"}]},
        {"evento": "resultado", "momento": "roto", "resultados": [{"id": "op-eeeeeeee", "estado": "ejecutada"}]},
    ]
    assert ejecutadas_recientes(eventos, ahora) == {"op-aaaaaaaa"}
    assert ejecutadas_recientes(eventos, ahora, horas=72) == {"op-aaaaaaaa", "op-cccccccc"}
