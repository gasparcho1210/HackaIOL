[← Volver al README](../README.md)

# Snapshots

Un snapshot es una "foto" de los datos en un momento. La app y la consola trabajan sobre esa foto, así se
puede repetir el análisis sin volver a llamar al MCP ni a la web. Siempre con **fecha y hora de Buenos Aires**
en el nombre y en el contenido.

| Módulo | Carpeta | Contenido | Prompt para sacarlo |
|---|---|---|---|
| Gestor de liquidez | `datos/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | saldo, tasas de caución, FCI e historia de cuotapartes | [prompts/gestor_liquidez.md](../prompts/gestor_liquidez.md) |
| Radar de noticias | `datos/noticias/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | cartera, eventos corporativos y noticias clasificadas | [prompts/radar_noticias.md](../prompts/radar_noticias.md) (en una sesión nueva) |
| Análisis de balances | `datos/balances/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | precios de IOL, dólar CCL, balances de EDGAR y analítica de bonos | [prompts/analisis_balances.md](../prompts/analisis_balances.md) |
| Resumen (precios) | `datos/precios/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | cierres diarios de 30 días de cada tenencia | [prompts/precios.md](../prompts/precios.md) |

```
datos/snapshot_2026-12-12_13h25.json
{ "fecha": "2026-12-12", "hora": "13:25", "nota": "...", "get_balance": {...},
  "get_caucion_rates": [...], "get_fci_funds": [...], "historias_fci": {...} }

datos/noticias/snapshot_2026-12-12_13h15.json
{ "fecha": "2026-12-12", "hora": "13:15", "nota": "...", "cartera": [...],
  "get_next_corporate_events": {...}, "eventos_web": [...],
  "noticias": [{ "tickers": ["NVDA"], "fecha": "2026-12-08", "titulo": "...", "resumen": "...",
                 "url": "https://...", "fuente": "...", "impacto": "negativo", "intensidad": 3 }] }

datos/balances/snapshot_2026-12-12_14h12.json
{ "fecha": "2026-12-12", "hora": "14:12", "nota": "...", "tipo_cambio": { "ccl": 1823.7, ... },
  "cartera": [{ "ticker": "AAPL", "cantidad": 40 }, ...],
  "empresas": [{ "ticker": "AAPL", "tipo": "cedear", "precio_local_ars": 29854.1, "cedears_por_accion": 20,
                 "exterior": { "mercado": "NASDAQ", "precio_usd": 339.57, "acciones_por_unidad": 1 },
                 "balance": { "fuente": "SEC EDGAR 10-K", "accn": "...", "moneda": "USD", "cierre": "2026-09-26",
                              "acciones": 14594180000, "actual": { "ingresos": ..., "resultado_neto": ...,
                              "patrimonio_neto": ..., "pasivo": ..., "activo": ... }, "anterior": {...} } }],
  "bonos": [{ "ticker": "AL30", "get_fixed_income_analytics": { "tir": 0.1626, ... } }] }
```

Cada página lista sus snapshots del más nuevo al más viejo y abre el más nuevo.

> **Saldo del simulador de IOL:** desde el 12/12/2026 13:25 la cuenta usa el simulador de IOL (solo se
> accede por MCP/API). `get_balance` devuelve **$10.000.000 y USD 10.000** disponibles en T0, y la caución
> tiene tasa (20% TNA en el simulador). El snapshot `datos/snapshot_2026-12-12_13h25.json` tiene esos datos y
> la app lo abre por defecto con el saldo real activado (ver el tope por operación en
> [modulos/liquidez.md](modulos/liquidez.md)). El snapshot de las 12:23 (saldo en $0, sábado sin tasa de caución) queda como ejemplo.

> **Cartera de ejemplo:** la cuenta de IOL de la hackatón no tiene posiciones (`get_portfolio` devuelve
> `positions: []`). El radar y el análisis de balances usan 8 activos reales (GGAL, YPFD, PAMP, AL30 y los CEDEARs MELI,
> AAPL, NVDA y KO) con precios reales de `get_asset_quote` y cantidades inventadas. Las noticias son reales y tienen link.

## Otros archivos en `datos/`

Además de los snapshots, la app y los scripts guardan estos archivos. Todos están en `.gitignore`: quedan solo en
tu máquina.

| Archivo | Quién lo escribe | Contenido |
|---|---|---|
| `datos/noticias/candidatas_<fecha>_<hora>.json` | `python -m noticias.buscar` | Noticias candidatas y hechos de la SEC, antes de que Claude elija |
| `datos/notificaciones/config.json` | Página de notificaciones | Destinatarios, canal y preferencias (el ejemplo del repo es `config.ejemplo.json`) |
| `datos/notificaciones/enviadas*.json` | Página y `enviar_alertas.py` | Qué alerta se mandó y cuándo, con un hash del destinatario (anti-spam) |
| `datos/notificaciones/automatico.json` y `envio_automatico.log` | `enviar_alertas.py` | Resumen de la última corrida y log (destinos tapados) |
| `datos/operaciones/registro.jsonl` | Página de operaciones | Cada pedido al agente y su resultado |

## Cómo sacar un snapshot nuevo

1. Abrí una sesión de Claude con el MCP de IOL. Para el radar y balances, que sea una **sesión nueva y en solo
   lectura** (ver [seguridad.md](seguridad.md)).
2. Pegá el prompt del módulo (tabla de arriba).
3. Claude guarda el JSON en la carpeta del módulo con la fecha y hora de Buenos Aires en el nombre.
4. Abrí la app: la página del módulo ya muestra el snapshot nuevo.

---

[← Volver al README](../README.md)
