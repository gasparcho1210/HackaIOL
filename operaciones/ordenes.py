"""Pedidos de orden: qué operación se quiere hacer, los controles de seguridad y la llamada al MCP que la valida.

Este módulo NO opera ni llama al MCP. Arma un pedido en JSON que Claude valida con las herramientas
`validate_*` del MCP de IOL. Solo después de la confirmación del usuario (o dentro de los límites del
modo autónomo, si está prendido) Claude ejecuta con la herramienta que corresponde.
"""
from __future__ import annotations

import hashlib
import json
import re
from decimal import ROUND_DOWN, Decimal
from dataclasses import asdict, dataclass, field

# Qué operaciones acepta la sección y con qué herramientas del MCP se validan y se ejecutan.
OPERACIONES = {
    "compra": "Comprar (acción, CEDEAR o bono)",
    "venta": "Vender (acción, CEDEAR o bono)",
    "caucion": "Colocar plata en caución",
    "fci_suscripcion": "Suscribir un FCI money market",
    "fci_rescate": "Rescatar un FCI",
}
VALIDAR = {"compra": "validate_order", "venta": "validate_order", "caucion": "validate_caucion",
           "fci_suscripcion": "validate_fci_subscription", "fci_rescate": "validate_fci_redemption"}
EJECUTAR = {"validate_order": "place_order", "validate_caucion": "place_caucion",
            "validate_fci_subscription": "subscribe_fci", "validate_fci_redemption": "redeem_fci"}
USA_PLATA = {"compra", "caucion", "fci_suscripcion"}   # operaciones que sacan pesos de la cuenta
MERCADOS = {"BCBA"}            # la cartera opera en pesos en BYMA (los CEDEARs también)
TIPOS_ORDEN = {"market": "A mercado", "limit": "Con precio límite"}
PLAZOS = {"t0": "Contado inmediato (T0)", "t1": "24 horas (T1)"}
TICKER = re.compile(r"^[A-Z0-9]{2,10}$")


@dataclass
class Limites:
    """Controles que se aplican a cada orden y al pedido completo."""
    tope_por_operacion: float = 5_000_000.0     # ninguna orden mueve más que esto
    reserva_minima: float = 500_000.0           # pesos que nunca se usan
    max_ordenes: int = 5                        # órdenes por pedido
    desvio_precio_max: float = 0.05             # precio límite vs. último precio: más que esto es sospechoso
    plazo_max_caucion: int = 3
    monto_total_max: float | None = None        # solo en modo autónomo: tope del pedido completo
    operaciones_permitidas: list[str] | None = None  # solo en modo autónomo: qué operaciones puede hacer solo


@dataclass
class Orden:
    operacion: str                  # clave de OPERACIONES
    activo: str                     # ticker, FCI o "CAUCION"
    cantidad: float | None = None   # nominales o cuotapartes
    monto: float | None = None      # pesos
    tipo_orden: str = "market"
    precio_limite: float | None = None
    plazo: str = "t0"               # t0 / t1 (compra y venta); días (caución) va en `dias`
    dias: int = 1
    mercado: str = "BCBA"
    motivo: str = ""                # en una orden manual: las palabras del usuario
    origen: str = "manual"          # manual / recomendacion
    seccion: str = ""               # página en la que se basa (recomendaciones)
    precio_ref: float | None = None  # último precio conocido (snapshot), para estimar y controlar

    def __post_init__(self) -> None:
        self.normalizar()

    def normalizar(self) -> "Orden":
        """Montos con 2 decimales y cantidades enteras, antes de armar cualquier pedido."""
        self.monto, self.precio_limite = centavos(self.monto), centavos(self.precio_limite)
        self.cantidad = entero(self.cantidad)
        return self

    @property
    def id(self) -> str:
        base = json.dumps(self.llamada_validacion()["argumentos"], sort_keys=True) + self.operacion
        return "op-" + hashlib.sha256(base.encode()).hexdigest()[:8]

    @property
    def herramienta(self) -> str:
        return VALIDAR[self.operacion]

    @property
    def monto_estimado(self) -> float:
        """Pesos que mueve la orden: el monto, o cantidad × precio (límite o último)."""
        if self.monto:
            return float(self.monto)
        precio = self.precio_limite or self.precio_ref
        return float(self.cantidad or 0) * float(precio or 0)

    def llamada_validacion(self) -> dict:
        """Herramienta del MCP y argumentos exactos con los que Claude valida la orden."""
        self.normalizar()
        motivo = self.motivo if self.origen == "manual" and self.motivo else "unspecified"
        if self.operacion in ("compra", "venta"):
            args = {"asset": self.activo, "market": self.mercado, "side": "buy" if self.operacion == "compra" else "sell",
                    "type": self.tipo_orden, "settlement_term": self.plazo}
            if self.cantidad:
                args["quantity"] = self.cantidad
            else:
                args["amount"] = self.monto
            if self.tipo_orden == "limit":
                args["limit_price"] = self.precio_limite
        elif self.operacion == "caucion":
            args = {"amount": self.monto, "days": self.dias, "caucion_type": "colocadora", "currency": "ARS"}
        elif self.operacion == "fci_suscripcion":
            args = {"asset": self.activo, "amount": self.monto}
        else:
            args = {"asset": self.activo}
            if self.cantidad:
                args["quantity"] = self.cantidad
            else:
                args["is_total"] = True
        args["rationale"] = limpiar(motivo, 140) or "unspecified"
        return {"herramienta": self.herramienta, "argumentos": args, "ejecutar_con": EJECUTAR[self.herramienta]}


@dataclass
class Permitidos:
    """Lista de instrumentos que se pueden operar desde la app."""
    tickers: dict[str, dict] = field(default_factory=dict)   # ticker -> {tipo, cantidad, precio, descripcion}
    fcis: set[str] = field(default_factory=set)               # solo money market operables
    bloqueados: dict[str, str] = field(default_factory=dict)  # ticker -> motivo (por ejemplo, precio dudoso)


def centavos(x: float | None) -> float | None:
    """Monto con 2 decimales, redondeado hacia abajo (IOL rechaza más decimales y así no se pasa del saldo)."""
    if x is None:
        return None
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_DOWN))


def entero(x: float | None) -> float | int | None:
    """Cantidad entera si lo es (15.0 -> 15); si no, se deja para que validar_orden la rechace."""
    return int(x) if x is not None and float(x).is_integer() else x


def limpiar(texto: str, largo: int = 200) -> str:
    """Una línea, sin caracteres de control y con largo máximo."""
    t = " ".join("".join(c if c.isprintable() else " " for c in (texto or "")).split())
    return t[:largo]


def validar_orden(o: Orden, perm: Permitidos, lim: Limites) -> list[str]:
    """Errores que frenan la orden. Lista vacía = la orden puede ir al agente para que la valide IOL."""
    err: list[str] = []
    if o.operacion not in OPERACIONES:
        return [f"Operación desconocida: {o.operacion!r}."]
    if o.operacion in ("compra", "venta"):
        if not TICKER.match(o.activo or ""):
            err.append("El ticker solo puede tener letras mayúsculas y números (2 a 10).")
        elif o.activo not in perm.tickers:
            err.append(f"{o.activo} no está en la lista de instrumentos permitidos (la cartera).")
        if o.mercado not in MERCADOS:
            err.append(f"Mercado no permitido: {o.mercado}.")
        if o.tipo_orden not in TIPOS_ORDEN:
            err.append("Solo se aceptan órdenes a mercado o con precio límite.")
        if o.plazo not in PLAZOS:
            err.append("El plazo tiene que ser T0 o T1.")
        if bool(o.cantidad) == bool(o.monto):
            err.append("Poné cantidad o monto (uno de los dos).")
        if o.operacion == "compra" and o.tipo_orden == "market" and o.cantidad:
            err.append("IOL pide que una compra a mercado sea por monto en pesos, no por cantidad.")
        if o.cantidad is not None and (o.cantidad <= 0 or o.cantidad != int(o.cantidad)):
            err.append("La cantidad tiene que ser un número entero mayor a 0.")
        if o.tipo_orden == "limit":
            if not o.precio_limite or o.precio_limite <= 0:
                err.append("Una orden con precio límite necesita el precio.")
            elif o.precio_ref and abs(o.precio_limite / o.precio_ref - 1) > lim.desvio_precio_max:
                err.append(f"El precio límite está a {o.precio_limite / o.precio_ref - 1:+.1%} del último precio "
                           f"(máximo ±{lim.desvio_precio_max:.0%}). Revisalo.".replace(".", ",", 1))
        if o.activo in perm.bloqueados:
            err.append(f"{o.activo} está bloqueado: {perm.bloqueados[o.activo]}")
        if o.operacion == "venta" and o.cantidad and o.activo in perm.tickers:
            tengo = perm.tickers[o.activo].get("cantidad") or 0
            if o.cantidad > tengo:
                err.append(f"Querés vender {o.cantidad:g} y la cartera tiene {tengo:g}.")
    elif o.operacion == "caucion":
        if not o.monto or o.monto <= 0:
            err.append("La caución necesita un monto en pesos.")
        if not 1 <= o.dias <= lim.plazo_max_caucion:
            err.append(f"La caución tiene que ser de 1 a {lim.plazo_max_caucion} días.")
    else:
        if o.activo not in perm.fcis:
            err.append(f"{o.activo} no es un FCI money market permitido.")
        if o.operacion == "fci_suscripcion" and (not o.monto or o.monto <= 0):
            err.append("La suscripción necesita un monto en pesos.")
        if o.operacion == "fci_rescate" and o.cantidad is not None and o.cantidad <= 0:
            err.append("La cantidad de cuotapartes tiene que ser mayor a 0 (o vacía para rescatar todo).")
    if o.monto_estimado > lim.tope_por_operacion:
        err.append(f"La orden mueve unos {pesos(o.monto_estimado)} y el tope por operación es "
                   f"{pesos(lim.tope_por_operacion)}.")
    return err


def validar_pedido(ordenes: list[Orden], perm: Permitidos, lim: Limites, saldo: float) -> list[str]:
    """Controles del pedido completo: cantidad de órdenes, reserva mínima y tope total."""
    err: list[str] = []
    if len(ordenes) > lim.max_ordenes:
        err.append(f"El pedido tiene {len(ordenes)} órdenes y el máximo es {lim.max_ordenes}.")
    ids = [o.id for o in ordenes]
    if len(set(ids)) < len(ids):
        err.append("Hay órdenes repetidas en el pedido.")
    usa = sum(o.monto_estimado for o in ordenes if o.operacion in USA_PLATA)
    if usa > saldo - lim.reserva_minima:
        err.append(f"Las órdenes usan unos {pesos(usa)} y hay {pesos(max(0.0, saldo - lim.reserva_minima))} "
                   f"disponibles (saldo {pesos(saldo)} menos la reserva de {pesos(lim.reserva_minima)}).")
    total = sum(o.monto_estimado for o in ordenes)
    if lim.monto_total_max is not None and total > lim.monto_total_max:
        err.append(f"El pedido mueve unos {pesos(total)} y el tope del modo autónomo es {pesos(lim.monto_total_max)}.")
    if lim.operaciones_permitidas is not None:
        for o in ordenes:
            if o.operacion not in lim.operaciones_permitidas:
                err.append(f"{o.id} ({o.activo}): en modo autónomo no está permitido «{OPERACIONES[o.operacion]}».")
    for o in ordenes:
        err += [f"{o.id} ({o.activo}): {e}" for e in validar_orden(o, perm, lim)]
    return err


def a_dict(o: Orden) -> dict:
    d = {k: v for k, v in asdict(o).items() if v not in (None, "")}
    d["id"] = o.id
    d["monto_estimado"] = round(o.monto_estimado, 2)
    d["validar_con"] = o.llamada_validacion()
    return d


def pesos(x: float) -> str:
    return f"${x:,.0f}".replace(",", ".")
