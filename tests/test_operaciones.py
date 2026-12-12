import ast
import json
from datetime import datetime
from pathlib import Path

import pytest

from notificaciones.datos import cargar_fuentes
from operaciones.agente import Registro, armar_pedido, armar_prompt, leer_resultado
from operaciones.datos import cargar_permitidos
from operaciones.ordenes import Limites, Orden, Permitidos, validar_orden, validar_pedido
from operaciones.recomendaciones import recomendar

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


def test_recomendaciones_con_los_datos_del_12_12(reales):
    fuentes, perm, saldo, ejemplo = reales
    recs = recomendar(fuentes, perm, saldo, cartera_de_ejemplo=ejemplo)
    por = {r.orden.activo: r for r in recs}
    assert por["ADRDOLA"].orden.operacion == "fci_suscripcion" and por["ADRDOLA"].basada_en == ["liquidez"]
    assert por["MELI"].orden.operacion == "venta" and set(por["MELI"].basada_en) == {"resumen", "radar", "balances"}
    assert por["NVDA"].orden.operacion == "venta"
    assert por["PAMP"].orden.operacion == "compra" and por["PAMP"].orden.monto  # compra a mercado por monto
    assert "YPFD" not in por and "YPFD" in perm.bloqueados   # precio dudoso: no se recomienda operar
    for r in recs:
        assert r.links and all(p.startswith("paginas/") and (RAIZ / p).exists() for p, _ in r.links)
    assert validar_pedido([r.orden for r in recs], perm, Limites(), saldo) == []


def test_ningun_texto_de_noticias_llega_al_pedido(reales):
    fuentes, perm, saldo, ejemplo = reales
    recs = recomendar(fuentes, perm, saldo, cartera_de_ejemplo=ejemplo)
    pedido = armar_pedido([r.orden for r in recs], Limites(), False, datetime(2026, 12, 12, 15, 0), saldo)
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
        assert not any(m.startswith(("noticias.fuentes", "noticias.buscar", "urllib", "requests", "httpx"))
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
