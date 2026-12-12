# Seguridad

| Medida | Para qué sirve | Estado |
|---|---|---|
| MCP en modo **solo lectura** | Nada se ejecuta sin el usuario | ✅ activo |
| El código solo **propone** | Separar decisión de ejecución | ✅ |
| Validar antes de operar | Ver costo y resultado | ✅ (`validate_*`) |
| Reserva mínima y tope por operación | Acotar el daño de un error | ✅ (`Config`) |
| Lista de instrumentos permitidos | Evitar compras de acciones o bonos | ✅ (`TIPOS_FCI_PERMITIDOS`) |
| Agente de noticias separado y en solo lectura | Cortar el camino de un prompt injection | 🔜 |
| Registro de cada propuesta | Auditoría | 🔜 |

## Plan de habilitación
1. Solo lectura: el gestor propone y el usuario ejecuta en IOL.
2. Modo operación **con confirmación** de cada orden.
3. Ejecución automática, solo dentro de límites, si se decide.

## Prompt injection
El agente que lee noticias de la web **nunca** debe tener permisos de operación. Un texto malicioso
en una nota podría pedir una operación. Por eso los módulos `noticias/` y `liquidez/` corren en sesiones
separadas.
