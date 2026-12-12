"""Recomendaciones de operaciones a partir de las otras secciones.

Cada recomendación es una orden armada con reglas fijas sobre números ya calculados (puntajes, semáforos,
propuesta del gestor). Del radar solo usa datos estructurados (puntaje, cantidad de noticias, si hay alerta):
nunca el título, el resumen ni el link de una noticia. Así un texto de la web no puede llegar al agente que opera.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from notificaciones.alertas import Fuentes
from resumen.puntaje import puntaje_balance

from .ordenes import Limites, Orden, Permitidos, pesos

PAGINAS = {
    "resumen": ("paginas/resumen.py", "Resumen de cartera"),
    "radar": ("paginas/radar.py", "Radar de noticias"),
    "balances": ("paginas/balances.py", "Análisis de balances"),
    "liquidez": ("paginas/liquidez.py", "Gestor de liquidez"),
}


@dataclass
class ConfigRecomendaciones:
    reducir_si_total: float = -0.15      # vender una parte si el puntaje total es este o peor...
    negativos_minimos: int = 2           # ...y al menos estas fuentes dan negativo
    parte_a_vender: float = 0.25         # qué parte de la tenencia vender
    comprar_si_total: float = 0.40       # comprar más si el puntaje total es este o mejor...
    balance_minimo_compra: float = 0.50  # ...y el semáforo del balance es este o mejor
    parte_saldo_compra: float = 0.10     # qué parte del saldo libre usar en una compra
    liquidez_minima: float = 100_000.0


@dataclass
class Recomendacion:
    orden: Orden | None                  # None = solo seguimiento (no hay operación que hacer)
    titulo: str
    motivos: list[str]
    basada_en: list[str]                 # claves de PAGINAS
    prioridad: str = "media"             # alta / media / baja
    avisos: list[str] = field(default_factory=list)
    ticker: str = ""

    @property
    def activo(self) -> str:
        return self.orden.activo if self.orden else self.ticker

    @property
    def links(self) -> list[tuple[str, str]]:
        return [PAGINAS[k] for k in self.basada_en]


def _libre(saldo: float, lim: Limites) -> float:
    return max(0.0, saldo - lim.reserva_minima)


def recomendar(fuentes: Fuentes, perm: Permitidos, saldo: float, lim: Limites | None = None,
               cfg: ConfigRecomendaciones | None = None, cartera_de_ejemplo: bool = False) -> list[Recomendacion]:
    lim, cfg = lim or Limites(), cfg or ConfigRecomendaciones()
    out: list[Recomendacion] = []
    radar = {a.ticker: a for a in fuentes.radar.activos} if fuentes.radar else {}
    empresas = {e.ticker: e for e in fuentes.analisis.empresas} if fuentes.analisis else {}
    aviso_ejemplo = ("La cartera es de ejemplo: la cuenta del simulador no tiene esta tenencia, así que IOL va a "
                     "rechazar la venta al validarla.") if cartera_de_ejemplo else ""

    # 1. Plata quieta -> gestor de liquidez.
    p = fuentes.propuesta
    if p and p.elegida and p.monto >= cfg.liquidez_minima:
        monto = min(p.monto, lim.tope_por_operacion, _libre(saldo, lim))
        if monto >= cfg.liquidez_minima:
            if p.elegida.tipo == "caucion":
                o = Orden("caucion", "CAUCION", monto=monto, dias=p.elegida.dias)
            else:
                o = Orden("fci_suscripcion", p.elegida.instrumento, monto=monto)
            o.origen, o.seccion = "recomendacion", PAGINAS["liquidez"][0]
            out.append(Recomendacion(
                o, f"Invertir {pesos(monto)} en {p.elegida.instrumento}",
                [f"Hay {pesos(saldo)} sin invertir. {p.motivo}",
                 f"TNA {p.elegida.tna:.1%}: unos {pesos(p.ganancia_diaria * monto / p.monto)} por día.".replace(".", ",", 1)],
                ["liquidez"], "alta" if monto >= 1_000_000 else "media"))

    # 2. Tenencias flojas -> vender una parte. 3. Tenencias fuertes -> comprar un poco más.
    for t in (fuentes.resumen.tenencias if fuentes.resumen else []):
        info = perm.tickers.get(t.ticker)
        if not info or t.total is None:
            continue
        if t.ticker in perm.bloqueados:
            continue
        negativos = [k for k, v in t.componentes.items() if v is not None and v < 0]
        base = ["resumen"]
        motivos = [f"Puntaje total {t.total:+.2f} (noticias, balance y precio).".replace(".", ",", 1)]
        if "noticias" in negativos and t.ticker in radar:
            r = radar[t.ticker]
            motivos.append(f"Noticias: puntaje {r.puntaje:+.2f} con {r.n_noticias} notas"
                           f"{' y alerta del radar' if r.alerta else ''}.".replace(".", ",", 1))
            base.append("radar")
        e = empresas.get(t.ticker)
        if e and "balance" in negativos:
            flojos = [k for k, v in e.semaforo.items() if v == "flojo"]
            motivos.append(f"Balance flojo en: {', '.join(flojos)}.")
            base.append("balances")
        if t.variacion is not None and "precio" in negativos:
            motivos.append(f"Precio {t.variacion:+.0%} en 30 días.")

        floja = t.total <= cfg.reducir_si_total and len(negativos) >= cfg.negativos_minimos
        if floja and not info.get("cantidad"):
            # No está en la cartera: no hay nada que vender. Queda en seguimiento y no conviene comprar.
            out.append(Recomendacion(
                None, f"{t.ticker}: en seguimiento, no comprar por ahora",
                motivos + ["No está en tu cartera: no hay nada para vender."], base, "baja", ticker=t.ticker))
        elif floja:
            cant = max(1, int(info["cantidad"] * cfg.parte_a_vender))
            o = Orden("venta", t.ticker, cantidad=cant, precio_ref=info.get("precio"),
                      origen="recomendacion", seccion=PAGINAS[base[-1]][0])
            if o.monto_estimado > lim.tope_por_operacion:
                o.cantidad = max(1, int(lim.tope_por_operacion // (info.get("precio") or 1)))
                o.normalizar()
            out.append(Recomendacion(
                o, f"Vender {o.cantidad:g} {t.ticker} ({cfg.parte_a_vender:.0%} de la tenencia)",
                motivos + [f"Tenés {info['cantidad']:g} en la cartera."], base,
                "alta" if t.peso >= 0.10 else "media", [aviso_ejemplo] if aviso_ejemplo else []))
        elif (t.total >= cfg.comprar_si_total and not negativos and e is not None
              and (puntaje_balance(e.semaforo) or 0) >= cfg.balance_minimo_compra and info.get("precio")):
            monto = min(_libre(saldo, lim) * cfg.parte_saldo_compra, lim.tope_por_operacion)
            cant = int(monto // info["precio"])
            if cant < 1:
                continue
            # IOL pide que una compra a mercado sea por monto: se redondea a un número entero de acciones.
            o = Orden("compra", t.ticker, monto=float(cant * info["precio"]), precio_ref=info["precio"],
                      origen="recomendacion", seccion=PAGINAS["balances"][0])
            out.append(Recomendacion(
                o, f"Comprar unos {pesos(o.monto_estimado)} de {t.ticker} (≈ {cant} al último precio)",
                motivos + [f"Balance con semáforo {puntaje_balance(e.semaforo):+.2f}; ninguna fuente da negativo."
                           .replace(".", ",", 1)],
                ["resumen", "balances"], "baja"))
    return sorted(out, key=lambda r: (r.orden is None, {"alta": 0, "media": 1, "baja": 2}[r.prioridad], r.activo))


def no_operar(perm: Permitidos) -> list[tuple[str, str]]:
    """Activos bloqueados y el motivo, para mostrarlos junto a las recomendaciones."""
    return sorted(perm.bloqueados.items())
