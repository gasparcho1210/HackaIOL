[← Volver al README](../../README.md)

# Módulo: resumen de cartera

Es la página de inicio de la app. Une los otros módulos en un **puntaje por tenencia**, de −1 a +1,
para saber qué mirar primero. **No opera ni recomienda.**

![Resumen de cartera](../img/resumen.jpg)

## De dónde salen los datos

```mermaid
flowchart LR
    N[(datos/noticias/)] -->|puntaje del radar| R[resumen/puntaje.py]
    B[(datos/balances/)] -->|semáforo de ratios| R
    P[(datos/precios/)] -->|variación en 30 días| R
    R --> APP[App: Resumen de cartera]
```

| Fuente | Qué aporta | Cómo se pasa a un puntaje $s_k$ |
|---|---|---|
| Noticias | Puntaje del [radar](noticias.md) | Se usa tal cual ($-1$ a $+1$) |
| Balance | Semáforo de ratios de [balances](balances.md) | Bueno $= +1$, medio $= 0$, flojo $= -1$, promediado |
| Precio | Variación en 30 días con `get_price_history` | $\pm 10\%$ da $\pm 1$ (con tope) |

## Fórmulas

Puntaje total de la tenencia $t$: promedio ponderado de las fuentes $D$ que tienen dato.
Los pesos por defecto son 40% noticias, 30% balance y 30% precio (se cambian en la barra lateral).
Un bono no tiene balance, así que su total usa solo noticias y precio.

$$S_t = \frac{\sum_{k \in D} w_k\, s_k}{\sum_{k \in D} w_k}$$

Puntaje de la cartera, con $peso_t$ = peso de la tenencia en la cartera:

$$S_{cartera} = \sum_t peso_t \cdot S_t$$

Puntaje de precio, con $\Delta P_{30}$ = variación del precio en 30 días:

$$s_{precio} = \min\left(1,\ \max\left(-1,\ \frac{\Delta P_{30}}{0{,}10}\right)\right)$$

## Página en la app

- **Alertas** con el motivo: puntaje total bajo en una tenencia que pesa, alerta del radar, caída fuerte de precio
  o precio local que no coincide con el del exterior. Con los datos del 12/12 (radar de las 15:30): **NVDA**
  (−18% en 30 días) e **YPFD** (precio dudoso). MELI ya no está en alerta: su noticia negativa más fuerte es de
  un medio con paywall, que ahora pesa menos (ver [noticias.md](noticias.md)).
- **Gráficos:** mapa de calor tenencia × fuente, aporte de cada tenencia al puntaje de la cartera y precios en base 100.
- Links a la página de cada módulo para seguir el análisis.

## Snapshot de precios

El resumen necesita un snapshot de precios en `datos/precios/`. Para sacarlo usá
[prompts/precios.md](../../prompts/precios.md). El formato está en [snapshots.md](../snapshots.md).

---

[← Volver al README](../../README.md)
