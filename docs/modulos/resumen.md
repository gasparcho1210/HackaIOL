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
- **Gráficos:** tenencias de la cuenta, diversificación, mapa de calor tenencia × fuente, aporte de cada tenencia al
  puntaje de la cartera y precios en base 100.
- Links a la página de cada módulo para seguir el análisis.

## Tenencias de la cuenta

Usa la cartera elegida en la barra lateral: la real (`get_portfolio`) o la de ejemplo. Código:
`cartera/tenencias.py` (datos) y `cartera/graficos.py` (gráficos).

| Gráfico | Qué muestra |
|---|---|
| Composición por tenencia | Valor de hoy de cada tenencia (FCI y pesos incluidos), con su % del total. Color = tipo de activo |
| Distribución por tipo | Acciones, CEDEARs, bonos, FCI y efectivo, en % del total |
| Ganancia o pérdida por tenencia | `gain_amount` de IOL en pesos (verde gana, rojo pierde) y el % sobre lo invertido |
| Invertido vs. valor actual | Lo invertido ($valor - ganancia$) al lado del valor de hoy |

La cartera de ejemplo no tiene precio de compra ni efectivo: esos gráficos dicen "sin dato".
Con la cartera real del 12/12 17:08: $9.985.456 en total, 75,8% en FCI y pesos, resultado −$2.447 (−0,03%).

## Diversificación y riesgo

La diversificación cambia el riesgo **para bien y para mal**. Se mide sobre los activos con riesgo de precio
(acciones, CEDEARs y bonos), con pesos $w_i$ que suman 1. Los FCI y los pesos cuentan aparte, como liquidez.
Código: `cartera/diversificacion.py`.

**Concentración** (índice de Herfindahl-Hirschman) y **número efectivo de activos**:

$$HHI = \sum_{i=1}^{n} w_i^2 \qquad N_{ef} = \frac{1}{HHI}$$

**Correlación** $\rho_{ij}$ de los retornos diarios $r_t = \ln(P_t / P_{t-1})$ del snapshot de precios, y su promedio
ponderado:

$$\bar\rho = \frac{\sum_{i \neq j} w_i w_j \rho_{ij}}{\sum_{i \neq j} w_i w_j}$$

Con volatilidades parecidas, la varianza de la cartera relativa a la de un activo es $HHI + \bar\rho\,(1 - HHI)$.
Su inversa es el **número efectivo ajustado por correlación**, y de ahí sale el puntaje (3 activos efectivos dan 0):

$$N_{ef,\rho} = \frac{1}{HHI + \bar\rho\,(1 - HHI)} \qquad s_{div} = \operatorname{recortar}\left(\frac{N_{ef,\rho} - 3}{2},\ -1,\ 1\right)$$

| Para mal (suma riesgo) | Para bien (baja riesgo) |
|---|---|
| Un activo pesa más del 40% (se cambia en la barra lateral) | Ningún activo domina ($N_{ef} \ge 3$) |
| $N_{ef} < 3$, o $N_{ef,\rho} < 3$ por la correlación | Correlación promedio baja ($\bar\rho < 0{,}3$) |
| Dos activos con $\rho \ge 0{,}8$ (se cambia en la barra lateral) | Mezcla de activos de Argentina y del exterior (CEDEAR) |
| 90% o más en un solo mercado | 20% o más de la cuenta en FCI y pesos |

Con la cartera real del 12/12: $N_{ef} = 3{,}6$ de 4 activos, $\bar\rho = 0{,}19$, $N_{ef,\rho} = 2{,}4$ y
$s_{div} = -0{,}28$. PAMP pesa 39% de los activos, cerca del límite. El par más correlacionado es MELI–NVDA (0,57).
Gráficos: barras de peso con la línea del límite y la matriz de correlación.

**Límites.** 30 días de precios es poco para una correlación estable. No mira sectores. Un activo sin precios en el
snapshot queda fuera de la correlación y la página lo avisa.

## Snapshot de precios

El resumen necesita un snapshot de precios en `datos/precios/`. Para sacarlo usá
[prompts/precios.md](../../prompts/precios.md). El formato está en [snapshots.md](../snapshots.md).

---

[← Volver al README](../../README.md)
