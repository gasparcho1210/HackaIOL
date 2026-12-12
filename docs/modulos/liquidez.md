[← Volver al README](../../README.md)

# Módulo: gestor de liquidez

## Objetivo
Que la plata en pesos que queda quieta en la cuenta rinda todos los días, sin perder liquidez
y sin riesgo de capital.

## Instrumentos permitidos
- **Caución colocadora** de 1 a 3 días (mínimo $100.000 en IOL).
- **FCI money market** (`plazo_fijo_pesos` en IOL). Rescate inmediato.

Los FCI de renta fija quedan afuera. En la prueba del 12/12/2026, Premier Renta Plus rindió
21,8% TNA en 30 días pero **perdió** en los últimos 7 días (−3,3% TNA).

## Página en la app: Gestor de liquidez

![Front del gestor](../img/front.jpg)

- **Barra lateral:** elegís el snapshot (por fecha y hora) o subís uno, el saldo a simular o el real
  de IOL, la reserva mínima, el tope por operación, el umbral y el arancel de la caución, y si querés
  simular una tasa de caución (útil el fin de semana, cuando IOL no publica tasas).
- **Propuesta:** monto, instrumento elegido, TNA/TEA, ganancia por día y en 30 días, el motivo y con
  qué herramienta del MCP validarla antes de operar vos en IOL.
- **Comparación de instrumentos:** cada FCI y caución con TNA 30d y 7d y su estado: apto, inestable,
  sin datos, no permitido (no es money market), no operable en IOL, o caución a la que el monto no
  llega por el mínimo.
- **Gráficos:** TNA 30d vs 7d por instrumento y evolución de la cuotaparte en base 100.
- **¿Cuánto ganás si la dejás quieta vs. si la invertís?:** los ejes quedan fijos de 0 a 90 días;
  el slider mueve una línea punteada sobre el día elegido. En ese día el gráfico muestra la ganancia de
  **todas** las opciones (las que ganan lo mismo, como las cauciones con la misma tasa, van en una sola
  etiqueta) y, entre paréntesis, la **diferencia porcentual contra la propuesta**. Debajo hay una tabla con
  TNA, ganancia, diferencia en pesos y diferencia en %. Solo grafica opciones a las que el monto llega.

  $$\Delta\% = \frac{G_{opción} - G_{propuesta}}{G_{propuesta}} = \frac{TNA_{opción} - TNA_{propuesta}}{TNA_{propuesta}}$$

  Con interés simple ese porcentaje no cambia con los días: solo depende de las TNA.
- Si el JSON subido está mal armado, la app muestra un mensaje claro en vez de un error técnico.

> **Tope por operación:** con el tope de $5.000.000 que viene por defecto y el saldo de $10.000.000 del
> simulador, el gestor propone invertir $5.000.000. Subí el tope en la barra lateral para usar todo el saldo libre.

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

## Uso por consola

```bash
python -m liquidez.cli datos/snapshot_2026-12-12_13h25.json --reserva 1000000          # saldo real del simulador
python -m liquidez.cli datos/snapshot_2026-12-12_12h23.json --monto 1000000 --reserva 0 # saldo simulado
```

Para sacar un snapshot nuevo y correr el gestor con Claude usá [prompts/gestor_liquidez.md](../../prompts/gestor_liquidez.md).

---

[← Volver al README](../../README.md)
