"""Análisis de balances de las tenencias.

Lee un snapshot JSON (precios de IOL + datos de los estados contables que Claude bajó de SEC EDGAR)
y calcula ratios: márgenes, ROE, ROA, deuda/patrimonio, P/E y P/VL.

Es SOLO LECTURA: no importa nada de `liquidez/` ni de `noticias/` y no conoce herramientas de operación.

Monedas:
- El balance viene en la moneda en que lo presenta la empresa (USD o ARS).
- El precio sale de IOL en pesos. Para comparar, se lleva el precio por acción a la moneda del balance:
    * CEDEAR: precio por acción = precio del CEDEAR × CEDEARs por acción.
    * Si el balance está en USD, se divide por el dólar CCL (cable), que es el dólar de los CEDEARs.
- Como control, se calcula el mismo precio con la cotización en el exterior (NYSE/NASDAQ) y se mide la brecha.
  Una brecha grande avisa que el ratio de conversión o el precio local están mal.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

TIPOS = {"accion", "cedear"}
MONEDAS = {"ARS", "USD"}


@dataclass
class ConfigBalances:
    umbral_brecha: float = 0.15        # avisar si el precio local y el exterior difieren más de 15%
    meses_balance_viejo: int = 15      # avisar si el cierre del balance tiene más de 15 meses
    tolerancia_cuadre: float = 0.05    # activo ≈ pasivo + patrimonio, con 5% de margen (minoritarios)


@dataclass
class Precio:
    """Precio de una acción (no del CEDEAR ni del ADR) en la moneda del balance."""
    local: float                 # con el precio de IOL en pesos (lo que pagás vos)
    exterior: float | None       # con la cotización en NYSE/NASDAQ
    local_ars: float             # precio por acción en pesos (CEDEAR × ratio)

    @property
    def brecha(self) -> float | None:
        """local / exterior − 1. Negativa: la acción sale más barata comprándola acá."""
        if self.exterior is None or self.exterior <= 0:
            return None
        return self.local / self.exterior - 1


@dataclass
class Ratios:
    margen_bruto: float | None = None
    margen_operativo: float | None = None
    margen_neto: float | None = None
    roe: float | None = None
    roa: float | None = None
    deuda_patrimonio: float | None = None
    crecimiento_ingresos: float | None = None
    crecimiento_resultado: float | None = None
    capitalizacion: float | None = None        # en la moneda del balance
    pe: float | None = None                    # con el precio local
    pvl: float | None = None
    pe_exterior: float | None = None           # con el precio en el exterior
    pvl_exterior: float | None = None
    rendimiento_ganancias: float | None = None  # E/P = resultado / capitalización (puede ser negativo)


@dataclass
class Empresa:
    ticker: str
    nombre: str
    tipo: str
    sector: str
    moneda: str
    cierre: date
    meses_desde_cierre: int
    fuente: str
    url: str
    precio: Precio
    ratios: Ratios
    datos: dict
    semaforo: dict[str, str] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)
    peso: float = 0.0
    precio_dudoso: bool = False    # brecha local vs. exterior mayor al umbral

    @property
    def es_banco(self) -> bool:
        return self.sector == "banco"


@dataclass
class Bono:
    ticker: str
    nombre: str
    motivo: str
    datos: dict
    peso: float = 0.0


@dataclass
class Analisis:
    fecha: date
    ccl: float | None
    empresas: list[Empresa]
    bonos: list[Bono]
    pe_cartera: float | None
    avisos: list[str] = field(default_factory=list)


# ---------- Fórmulas ----------

def dividir(a: float | None, b: float | None) -> float | None:
    """a / b, o None si falta un dato o b es 0."""
    if a is None or b is None or b == 0:
        return None
    return a / b


def variacion(actual: float | None, anterior: float | None) -> float | None:
    """actual / anterior − 1. Solo si el anterior es positivo (con base negativa el % no tiene sentido)."""
    if actual is None or anterior is None or anterior <= 0:
        return None
    return actual / anterior - 1


def roe(resultado: float, pn: float, pn_anterior: float | None = None) -> float | None:
    """ROE = resultado neto / patrimonio neto promedio (o el del cierre si no hay anterior)."""
    base = (pn + pn_anterior) / 2 if pn_anterior is not None else pn
    return dividir(resultado, base) if base and base > 0 else None


def precio_por_accion(emp: dict, ccl: float | None) -> Precio:
    """Lleva el precio de IOL (pesos) y el del exterior a precio por acción en la moneda del balance."""
    moneda = emp["balance"]["moneda"]
    por_accion_ars = float(emp["precio_local_ars"]) * float(emp.get("cedears_por_accion") or 1)
    local = por_accion_ars / ccl if moneda == "USD" else por_accion_ars

    exterior = None
    if ext := emp.get("exterior"):
        usd = float(ext["precio_usd"]) / float(ext.get("acciones_por_unidad") or 1)
        exterior = usd if moneda == "USD" else (usd * ccl if ccl else None)
    return Precio(local=local, exterior=exterior, local_ars=por_accion_ars)


def calcular_ratios(balance: dict, precio: Precio) -> Ratios:
    a, ant = balance["actual"], balance.get("anterior") or {}
    ingresos = a.get("ingresos")
    bruta = a.get("ganancia_bruta")
    if bruta is None and ingresos is not None and a.get("costo_ventas") is not None:
        bruta = ingresos - a["costo_ventas"]
    rn, pn = a["resultado_neto"], a["patrimonio_neto"]
    pasivo = a.get("pasivo")
    if pasivo is None and a.get("activo") is not None:
        pasivo = a["activo"] - pn
    acciones = float(balance["acciones"])

    cap = precio.local * acciones
    cap_ext = precio.exterior * acciones if precio.exterior else None
    return Ratios(
        margen_bruto=dividir(bruta, ingresos),
        margen_operativo=dividir(a.get("resultado_operativo"), ingresos),
        margen_neto=dividir(rn, ingresos),
        roe=roe(rn, pn, ant.get("patrimonio_neto")),
        roa=dividir(rn, a.get("activo")),
        deuda_patrimonio=dividir(pasivo, pn) if pn > 0 else None,
        crecimiento_ingresos=variacion(ingresos, ant.get("ingresos")),
        crecimiento_resultado=variacion(rn, ant.get("resultado_neto")),
        capitalizacion=cap,
        pe=dividir(cap, rn) if rn > 0 else None,
        pvl=dividir(cap, pn) if pn > 0 else None,
        pe_exterior=dividir(cap_ext, rn) if rn > 0 else None,
        pvl_exterior=dividir(cap_ext, pn) if pn > 0 else None,
        rendimiento_ganancias=dividir(rn, cap),
    )


# Referencias generales (no son una recomendación). (límite "bueno", límite "flojo", True si más alto es mejor)
REFERENCIAS = {
    "roe": (0.15, 0.05, True),
    "margen_neto": (0.15, 0.05, True),
    "margen_operativo": (0.20, 0.08, True),
    "deuda_patrimonio": (1.0, 2.0, False),
    "pe": (15.0, 25.0, False),
    "pvl": (1.5, 4.0, False),
}


def semaforo(nombre: str, valor: float | None, es_banco: bool = False) -> str | None:
    """'bueno', 'medio' o 'flojo' según REFERENCIAS. None si no hay dato o no aplica.

    En un banco el pasivo son sobre todo depósitos, así que deuda/patrimonio no se califica.
    """
    if valor is None or nombre not in REFERENCIAS or (es_banco and nombre == "deuda_patrimonio"):
        return None
    bueno, flojo, mas_es_mejor = REFERENCIAS[nombre]
    if mas_es_mejor:
        return "bueno" if valor >= bueno else "flojo" if valor < flojo else "medio"
    return "bueno" if valor <= bueno else "flojo" if valor > flojo else "medio"


def pe_ponderado(pesos_y_ey: list[tuple[float, float]]) -> float | None:
    """P/E de la cartera = 1 / Σ (w_i · E/P_i), con los pesos normalizados a 1.

    Se promedia E/P (y no P/E) porque así una empresa con pérdidas resta en vez de romper el promedio.
    """
    total = sum(w for w, _ in pesos_y_ey)
    if total <= 0:
        return None
    ey = sum(w * e for w, e in pesos_y_ey) / total
    return 1 / ey if ey > 0 else None


def meses_entre(desde: date, hasta: date) -> int:
    return (hasta.year - desde.year) * 12 + hasta.month - desde.month - (hasta.day < desde.day)


# ---------- Lectura del snapshot ----------

def leer_snapshot(texto: str) -> dict:
    """Valida el snapshot de balances. Lanza ValueError con un mensaje claro si está mal armado."""
    try:
        snap = json.loads(texto)
        faltan = [k for k in ("fecha", "empresas") if k not in snap]
        if faltan:
            raise ValueError(f"le faltan las claves {', '.join(faltan)}")
        _fecha(snap["fecha"], "del snapshot")
        if not isinstance(snap["empresas"], list):
            raise ValueError("'empresas' tiene que ser una lista")
        ccl = (snap.get("tipo_cambio") or {}).get("ccl")
        for i, e in enumerate(snap["empresas"]):
            t = e.get("ticker") or f"empresa {i + 1}"
            if e.get("tipo") not in TIPOS:
                raise ValueError(f"{t}: 'tipo' tiene que ser 'accion' o 'cedear'")
            if not _positivo(e.get("precio_local_ars")):
                raise ValueError(f"{t}: falta 'precio_local_ars' (precio de IOL en pesos) o no es positivo")
            if e["tipo"] == "cedear" and not _positivo(e.get("cedears_por_accion")):
                raise ValueError(f"{t}: un CEDEAR necesita 'cedears_por_accion' (ratio de conversión)")
            b = e.get("balance")
            if not isinstance(b, dict):
                raise ValueError(f"{t}: falta 'balance'")
            if b.get("moneda") not in MONEDAS:
                raise ValueError(f"{t}: la moneda del balance tiene que ser ARS o USD")
            if b["moneda"] == "USD" and not _positivo(ccl):
                raise ValueError(f"{t}: el balance está en USD y falta 'tipo_cambio.ccl'")
            _fecha(b.get("cierre"), f"de cierre de {t}")
            if not _positivo(b.get("acciones")):
                raise ValueError(f"{t}: falta 'acciones' (cantidad de acciones) o no es positiva")
            a = b.get("actual")
            if not isinstance(a, dict) or any(not isinstance(a.get(k), (int, float)) or isinstance(a.get(k), bool)
                                              for k in ("resultado_neto", "patrimonio_neto")):
                raise ValueError(f"{t}: 'actual' necesita 'resultado_neto' y 'patrimonio_neto' numéricos")
            if ext := e.get("exterior"):
                if not _positivo(ext.get("precio_usd")):
                    raise ValueError(f"{t}: 'exterior.precio_usd' tiene que ser positivo")
        for c in snap.get("cartera") or []:
            if not c.get("ticker") or not isinstance(c.get("cantidad"), (int, float)):
                raise ValueError("cada posición de 'cartera' necesita 'ticker' y 'cantidad'")
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"no tiene el formato esperado ({e!r})") from e
    return snap


def _positivo(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0


def _fecha(valor, donde: str) -> date:
    try:
        return date.fromisoformat(valor)
    except (ValueError, TypeError) as e:
        raise ValueError(f"fecha inválida {donde}: {valor!r} (usá AAAA-MM-DD)") from e


# ---------- Análisis ----------

def _avisos(emp: dict, precio: Precio, r: Ratios, meses: int, cfg: ConfigBalances) -> list[str]:
    b, a = emp["balance"], emp["balance"]["actual"]
    avisos = []
    if meses > cfg.meses_balance_viejo:
        avisos.append(f"Balance viejo: cerró hace {meses} meses ({b['cierre']}). Es el último disponible en la fuente.")
    if (brecha := precio.brecha) is not None and abs(brecha) > cfg.umbral_brecha:
        avisos.append(f"El precio de IOL en pesos y el del exterior difieren {brecha:+.0%}. Revisá el ratio de "
                      "conversión o el precio. Los ratios de valuación con precio local pueden estar mal.")
    if b["moneda"] == "ARS":
        avisos.append(f"Balance en pesos de {b['cierre'][:7]}: el precio de hoy tiene la inflación posterior, "
                      "así que P/E y P/VL salen más altos que con un balance actualizado.")
    if a["resultado_neto"] <= 0:
        avisos.append("Tuvo pérdidas en el ejercicio: el P/E no aplica.")
    if a.get("pasivo") is None and a.get("activo") is not None:
        avisos.append("El pasivo no viene en el balance: se calcula como activo − patrimonio neto.")
    elif a.get("pasivo") is not None and a.get("activo"):
        dif = (a["activo"] - a["pasivo"] - a["patrimonio_neto"]) / a["activo"]
        if abs(dif) > cfg.tolerancia_cuadre:
            avisos.append(f"El balance no cuadra: activo − pasivo − patrimonio = {dif:+.1%} del activo. "
                          "Puede haber un dato mal copiado.")
    return avisos


def _valuacion(ticker: str, cantidad: float, empresas: dict, bonos: dict) -> float:
    if ticker in empresas:
        return cantidad * float(empresas[ticker]["precio_local_ars"])
    if ticker in bonos:
        fi = bonos[ticker].get("get_fixed_income_analytics") or {}
        precio = fi.get("precio_sucio") or 0
        return cantidad * float(precio) / 100  # los bonos cotizan cada 100 de valor nominal
    return 0.0


def analizar(snap: dict, cfg: ConfigBalances | None = None) -> Analisis:
    cfg = cfg or ConfigBalances()
    hoy = date.fromisoformat(snap["fecha"])
    ccl = (snap.get("tipo_cambio") or {}).get("ccl")
    avisos: list[str] = []

    empresas = []
    for e in snap["empresas"]:
        b = e["balance"]
        cierre = date.fromisoformat(b["cierre"])
        meses = meses_entre(cierre, hoy)
        precio = precio_por_accion(e, ccl)
        r = calcular_ratios(b, precio)
        banco = e.get("sector") == "banco"
        emp = Empresa(
            ticker=e["ticker"].upper(), nombre=e.get("nombre", ""), tipo=e["tipo"], sector=e.get("sector", ""),
            moneda=b["moneda"], cierre=cierre, meses_desde_cierre=meses, fuente=b.get("fuente", ""),
            url=b.get("url", ""), precio=precio, ratios=r, datos=b,
            semaforo={k: s for k in REFERENCIAS if (s := semaforo(k, getattr(r, k), banco))},
            avisos=_avisos(e, precio, r, meses, cfg),
            precio_dudoso=precio.brecha is not None and abs(precio.brecha) > cfg.umbral_brecha,
        )
        if emp.precio_dudoso:  # con un precio mal cargado no se califica la valuación
            emp.semaforo.pop("pe", None)
            emp.semaforo.pop("pvl", None)
        empresas.append(emp)

    bonos = [Bono(x["ticker"].upper(), x.get("nombre", ""), x.get("motivo", ""),
                  x.get("get_fixed_income_analytics") or {}) for x in snap.get("bonos") or []]

    # Pesos en la cartera (solo si el snapshot trae cantidades).
    por_ticker_e = {e["ticker"].upper(): e for e in snap["empresas"]}
    por_ticker_b = {x["ticker"].upper(): x for x in snap.get("bonos") or []}
    cartera = snap.get("cartera") or []
    vals = {c["ticker"].upper(): _valuacion(c["ticker"].upper(), float(c["cantidad"]), por_ticker_e, por_ticker_b)
            for c in cartera}
    sin_datos = [t for t, v in vals.items() if v == 0]
    if sin_datos:
        avisos.append(f"Sin precio ni balance en el snapshot: {', '.join(sin_datos)}.")
    total = sum(vals.values())
    for x in [*empresas, *bonos]:
        x.peso = vals.get(x.ticker, 0.0) / total if total > 0 else 0.0

    # El P/E de la cartera deja afuera las empresas con precio dudoso: un precio mal cargado lo arruina.
    dudosas = [x.ticker for x in empresas if x.precio_dudoso]
    if dudosas:
        avisos.append(f"El P/E de la cartera no incluye {', '.join(dudosas)}: su precio local no coincide con el "
                      "del exterior.")
    pe_c = pe_ponderado([(x.peso, x.ratios.rendimiento_ganancias) for x in empresas
                         if x.peso > 0 and not x.precio_dudoso and x.ratios.rendimiento_ganancias is not None])
    return Analisis(hoy, ccl, empresas, bonos, pe_c, avisos)
