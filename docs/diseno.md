# Diseño del gestor de liquidez ociosa

## Objetivo
Que la plata en pesos que queda quieta en la cuenta rinda todos los días, sin perder liquidez
y sin riesgo de capital.

## Instrumentos permitidos
- **Caución colocadora** de 1 a 3 días (mínimo $100.000 en IOL).
- **FCI money market** (`plazo_fijo_pesos` en IOL). Rescate inmediato.

Los FCI de renta fija quedan afuera. En la prueba del 12/12/2026, Premier Renta Plus rindió
21,8% TNA en 30 días pero **perdió** en los últimos 7 días (−3,3% TNA).

## Fórmulas

Rendimiento de un FCI a partir del valor de cuotaparte (VCP) en $n$ días:

$$TNA = \left(\frac{VCP_{final}}{VCP_{inicial}} - 1\right)\cdot\frac{365}{n}$$

$$TEA = \left(\frac{VCP_{final}}{VCP_{inicial}}\right)^{365/n} - 1$$

Caución a $d$ días renovada todo el año:

$$TEA = \left(1 + TNA\cdot\frac{d}{365}\right)^{365/d} - 1$$

Ganancia de un monto $M$ en $d$ días:

$$G = M \cdot TNA \cdot \frac{d}{365}$$

## Regla de decisión

```mermaid
flowchart TD
    A[Saldo T0 en pesos] --> B[Monto libre = saldo - reserva, con tope]
    B --> C{Monto > 0?}
    C -- No --> X[No propone nada]
    C -- Sí --> D[Filtra FCI money market estables]
    D --> E{Hay caución con tasa y monto >= mínimo?}
    E -- No --> F[Mejor money market]
    E -- Sí --> G{TNA caución neta - TNA FCI > 1,5 pp?}
    G -- Sí --> H[Caución]
    G -- No --> F
    F --> V1[validate_fci_subscription]
    H --> V2[validate_caucion]
```

1. **Monto libre** = disponible T0 − reserva mínima, con un tope por operación.
2. **Filtro de estabilidad:** si la TNA de 7 días difiere más de 3 pp de la de 30 días, el fondo se descarta.
3. **Criterio conservador:** para cada FCI se usa la menor TNA entre 7 y 30 días.
4. **Caución vs FCI:** la caución gana solo si su TNA neta de aranceles supera al FCI por más de 1,5 pp,
   porque inmoviliza la plata durante el plazo.

## Fuentes en el MCP de IOL

| Dato | Herramienta |
|---|---|
| Saldo | `get_balance` |
| Tasas de caución | `get_caucion_rates` |
| Lista de FCI | `get_fci_funds` |
| Cuotapartes | `get_price_history` |
| Validación | `validate_caucion`, `validate_fci_subscription` |

## Limitaciones conocidas
- El fin de semana IOL no publica tasa de caución (`rate: null`).
- `get_fci_funds` no trae rendimiento: se calcula con la historia de cuotapartes.
- Los aranceles de la caución se estiman en `Config.arancel_caucion_tna`; el valor real sale de `validate_caucion`.
