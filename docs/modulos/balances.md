[← Volver al README](../../README.md)

# Módulo: análisis de balances

Toma el último balance anual de cada acción de la cartera, le suma el precio de IOL y calcula ratios.
Es **solo lectura**: no opera ni sugiere órdenes. Los colores del semáforo son referencias generales.

## De dónde salen los datos

| Dato | Fuente | Herramienta |
|---|---|---|
| Precio en pesos de cada acción y CEDEAR | IOL | `get_asset_quote` (BCBA, T1) |
| Precio en el exterior (subyacente o ADR) | IOL | `get_asset_quote` (NYSE / NASDAQ) |
| Dólar CCL | IOL | AAPL en pesos / AAPLC en USD |
| Balances de MELI, AAPL, NVDA, KO | SEC EDGAR, 10-K (US GAAP) | API XBRL `companyconcept` |
| Balances de GGAL, YPF, PAMP | SEC EDGAR, 20-F (NIIF), porque también cotizan como ADR | API XBRL `companyconcept` |
| AL30 (bono, sin balance) | IOL | `get_fixed_income_analytics` |

El MCP de IOL no da balances. yfinance y la CNV no se pudieron usar desde la sesión de Claude (la red solo
dejaba pasar algunos sitios), así que para las empresas argentinas se usó el 20-F que presentan en EE.UU.
Para una empresa que no cotiza afuera, la fuente es la CNV (Autopista de Información Financiera).

## Página en la app: Análisis de balances

![Análisis de balances](../img/balances.jpg)

Toma el último balance anual de cada acción de la cartera (SEC EDGAR: 10-K para los CEDEARs, 20-F para GGAL, YPF y
PAMP, que también cotizan como ADR) y le suma el precio de IOL. El bono AL30 no tiene balance y va aparte.

- **Barra lateral:** elegís el snapshot o subís uno; cuánta diferencia aceptás entre el precio local y el del
  exterior antes de avisar (15%) y a partir de cuántos meses un balance es viejo (15).
- **Resumen:** dólar CCL implícito en IOL (AAPL / AAPLC), P/E de la cartera, empresas analizadas y avisos.
- **Semáforo de ratios:** márgenes, ROE, ROA, pasivo / patrimonio, P/E y P/VL de cada empresa, en verde, amarillo
  o rojo según referencias generales (no son una recomendación). Al pasar el mouse se ve la referencia.
- **ROE contra P/E:** arriba a la izquierda están las empresas que ganan mucho y no cuestan caro.
- **Márgenes:** de cada 100 que vende la empresa, cuánto le queda (bruto, operativo y neto).
- **Control del precio:** compara el precio por acción que sale de IOL en pesos (con el CCL y el ratio del CEDEAR)
  con la cotización en NYSE/NASDAQ. Una brecha grande dice que el ratio de conversión o el precio están mal.
  Con los datos de hoy **YPFD da −90%** (el precio del simulador no coincide con el ADR), así que sus ratios de
  precio no se califican y no entra en el P/E de la cartera.
- **Detalle por empresa:** ingresos, resultado, patrimonio, capitalización, precio local y exterior, fuente con
  link a EDGAR y avisos (balance viejo, balance en pesos con inflación, pasivo calculado, pérdidas).
- **Bonos:** TIR, duration, paridad y próximo pago del AL30 (`get_fixed_income_analytics`), explicados en palabras.
- **Fórmulas** en LaTeX (ver abajo).

## Uso por consola

```bash
python -m balances.cli datos/balances/snapshot_2026-12-12_14h12.json
```

Para sacar un snapshot nuevo usá el prompt de [prompts/analisis_balances.md](../../prompts/analisis_balances.md).

## Fórmulas

Rentabilidad (el ROE usa el patrimonio neto promedio entre los dos cierres):

$$\text{Margen} = \frac{\text{Resultado bruto, operativo o neto}}{\text{Ingresos}} \qquad ROE = \frac{\text{Resultado neto}}{\tfrac{1}{2}(PN_t + PN_{t-1})} \qquad ROA = \frac{\text{Resultado neto}}{\text{Activo}}$$

Endeudamiento: $\dfrac{\text{Pasivo}}{PN}$. Si el balance no trae el pasivo, se usa activo − patrimonio neto.

Precio por acción en la moneda del balance ($r$ = CEDEARs por acción; $r = 1$ en una acción local):

$$P_{acción} = \frac{P_{IOL} \cdot r}{CCL} \ \text{(balance en USD)} \qquad P_{acción} = P_{IOL} \cdot r \ \text{(balance en ARS)}$$

Valuación ($N$ = cantidad de acciones):

$$\text{Cap} = P_{acción} \cdot N \qquad P/E = \frac{\text{Cap}}{\text{Resultado neto}} \qquad P/VL = \frac{\text{Cap}}{PN}$$

P/E de la cartera: se promedia $E/P$ con el peso de cada acción, para que una empresa con pérdidas reste en vez de romper la cuenta:

$$P/E_{cartera} = \frac{1}{\sum_i \tilde w_i \, E_i / \text{Cap}_i}$$

## Controles

- **Ratio de conversión y tipo de cambio:** se compara el precio por acción que sale de IOL en pesos con la
  cotización en el exterior. $\text{Brecha} = P_{acción} / P_{ext} - 1$. Si pasa de 15% (se cambia en la barra lateral),
  hay un aviso, el P/E y el P/VL no se califican y la acción no entra en el P/E de la cartera.
  Con los datos del 12/12/2026 los CEDEARs y GGAL/PAMP dan entre −3% y −5% (normal). **YPFD da −90%**: el precio de
  YPFD en el simulador de IOL ($5.841) no coincide con el ADR (USD 32,97 × CCL ≈ $60.000).
- **Balance viejo:** aviso si el cierre tiene más de 15 meses. GGAL y PAMP todavía no tienen el 20-F de 2025 en la API de EDGAR.
- **Balance en pesos:** GGAL presenta en pesos de dic-2024. El precio de hoy tiene la inflación posterior, así que
  el P/E y el P/VL salen más altos de lo real.
- **Cuadre:** aviso si activo − pasivo − patrimonio supera el 5% del activo (dato mal copiado).
- **Bancos:** no tienen ventas (sin márgenes) y su pasivo son sobre todo depósitos, así que pasivo / PN no se califica.

## Referencias del semáforo

| Ratio | Bueno | Flojo |
|---|---|---|
| ROE | ≥ 15% | < 5% |
| Margen neto | ≥ 15% | < 5% |
| Margen operativo | ≥ 20% | < 8% |
| Pasivo / PN | ≤ 1 | > 2 |
| P/E | ≤ 15 | > 25 |
| P/VL | ≤ 1,5 | > 4 |

Entre los dos límites es "medio". Son referencias generales: una tecnológica que crece rápido suele tener P/E alto.

## Limitaciones

- Datos anuales: no usa el último trimestre (TTM).
- El ROE de Apple es muy alto (142%) porque recompra acciones y tiene poco patrimonio: no es un error.
- Las acciones de GGAL son el promedio ponderado de 2024 (EDGAR no devolvió las acciones en circulación).
- EDGAR etiqueta el patrimonio de Pampa en ARS, pero el balance cuadra en USD: se cargó en USD (ver la nota del snapshot).

---

[← Volver al README](../../README.md)
