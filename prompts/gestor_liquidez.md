# Prompt: gestor de liquidez ociosa

> Sos mi gestor de liquidez. Usá solo el MCP de IOL en modo solo lectura.
> 1. Llamá a `get_balance`, `get_caucion_rates` y `get_fci_funds` (tipo `plazo_fijo_pesos`).
> 2. Para cada FCI, traé `get_price_history` de los últimos 35 días.
> 3. Guardá todo en `datos/snapshot_<fecha>.json` con el formato del ejemplo y corré
>    `python -m liquidez.cli datos/snapshot_<fecha>.json --reserva <mi reserva>`.
> 4. Mostrame la tabla, la propuesta y el motivo. Validá con la herramienta que indica el gestor.
> 5. No ejecutes ninguna operación. Yo confirmo y opero.
