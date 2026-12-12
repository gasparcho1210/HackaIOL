# Prompt para operar con el agente

> Si la compu tiene Claude Code con el MCP de IOL, no hace falta este prompt: usá **Enviar al agente** en la
> página (ver [docs/modulos/operaciones.md](../docs/modulos/operaciones.md)). Este prompt es el plan B.

La página **Operar con el agente** arma este prompt completo, con el pedido en JSON adentro. Copialo desde la
página (o bajalo como `.md`) y pegalo en una **sesión nueva de Claude** que tenga el MCP de IOL.

- **No** uses la sesión del radar de noticias ni la de balances: esas leen texto de la web.
- El prompt arranca pidiendo `get_access_mode`. Con el MCP en **solo lectura**, Claude valida y no ejecuta.
- En modo **con confirmación** (el de siempre), Claude pregunta "¿Ejecuto op-…?" por cada orden. Un "sí" vale
  solo para esa orden.
- Al final, Claude devuelve un bloque JSON con el estado de cada orden. Pegalo en la página para el registro.

Las reglas que van en el prompt están en `operaciones/agente.py` (`REGLAS_COMUNES`, `MODO_CONFIRMACION` y
`MODO_AUTONOMO`). Detalle en [docs/modulos/operaciones.md](../docs/modulos/operaciones.md).
