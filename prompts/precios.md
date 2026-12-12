# Prompt: snapshot de precios para el resumen de cartera

Usar en la sesión del radar o de balances (MCP en solo lectura).

> Para cada ticker de la cartera del último snapshot de `datos/noticias/`, llamá a `get_price_history`
> (mercado BCBA) desde 30 días corridos antes de hoy hasta hoy. Guardá solo la fecha y el cierre de cada barra en
> `datos/precios/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` (hora de Buenos Aires) con este formato:
>
> ```json
> { "fecha": "2026-12-12", "hora": "14:25", "nota": "...",
>   "precios": { "GGAL": [["2026-11-11", 4977.5], ...], "...": [] } }
> ```
>
> No operes ni valides órdenes. Solo lectura.
