# Módulo: operaciones (Operar con el agente)

> **Estado:** ✅ v0.1. MCP en solo lectura: Claude valida, no ejecuta.

Página **🤖 Operar con el agente** (`paginas/operaciones.py`), código en `operaciones/`.

Sirve para **pedirle operaciones a Claude** sobre la cuenta de IOL, con controles de seguridad. Tiene tres partes:

1. **Pedir una operación:** el usuario elige qué hacer y sobre qué activo (comprar, vender, caución, suscribir o
   rescatar un FCI money market).
2. **Recomendaciones:** operaciones que salen de las otras secciones con reglas fijas. Cada una tiene el link a la
   sección en la que se basa.
3. **Que el agente opere solo (modo autónomo):** apagado por defecto, con advertencia de los peligros y límites más
   chicos.

![Operar con el agente](../img/operaciones.jpg)

## Cómo llega la orden al agente

El MCP de IOL lo usa **Claude**, no el código Python. Por eso la app **no ejecuta**: arma un **pedido en JSON**
y un **prompt con reglas**. El usuario lo pega en una sesión de Claude con el MCP conectado.

```mermaid
flowchart LR
    M[Orden manual] --> P
    R[Recomendaciones] --> P
    P["Pedido JSON<br/>+ controles de la app"] -->|prompt| C[Claude + MCP IOL]
    C -->|validate_*| IOL[(IOL)]
    C --> Q{¿Confirmás<br/>esta orden?}
    Q -->|sí| E["place_order / place_caucion /<br/>subscribe_fci / redeem_fci"]
    Q -->|no| G[Registro]
    E --> G
    C -->|JSON con resultados| G
```

Por qué así y no con la API REST de IOL desde Python:

- **Sin credenciales en la app.** La app no guarda usuario ni contraseña de IOL. El acceso lo maneja el MCP.
- **El modo de acceso lo decide el usuario en el MCP.** Con el MCP en solo lectura, Claude valida y no ejecuta.
- **Cada orden trae la llamada exacta.** El campo `validar_con` tiene la herramienta y los argumentos. Claude no
  tiene que interpretar texto libre: solo copia esos argumentos.

Ejemplo de una orden del pedido:

```json
{
  "operacion": "compra", "activo": "PAMP", "monto": 947302.59, "tipo_orden": "market", "plazo": "t0",
  "origen": "recomendacion", "seccion": "paginas/balances.py", "precio_ref": 4447.43,
  "id": "op-…", "monto_estimado": 947302.59,
  "validar_con": {
    "herramienta": "validate_order",
    "argumentos": {"asset": "PAMP", "market": "BCBA", "side": "buy", "type": "market",
                   "settlement_term": "t0", "amount": 947302.59, "rationale": "unspecified"},
    "ejecutar_con": "place_order"
  }
}
```

| Operación | Valida con | Ejecuta con |
|---|---|---|
| Comprar / vender | `validate_order` | `place_order` |
| Caución colocadora (1 a 3 días) | `validate_caucion` | `place_caucion` |
| Suscribir FCI money market | `validate_fci_subscription` | `subscribe_fci` |
| Rescatar FCI | `validate_fci_redemption` | `redeem_fci` |

El `rationale` que pide el MCP es **la razón del usuario, con sus palabras**. En una orden manual es el campo
"¿Por qué?"; en una recomendación va `unspecified`, porque la razón no es del usuario.

### Lo que se probó con el simulador (12/12/2026, MCP en solo lectura)

| Prueba | Resultado |
|---|---|
| `validate_order` compra de PAMP a mercado **por cantidad** | Rechazada: "Una compra a precio de mercado tiene que ser por monto". Por eso la app pide monto en ese caso. |
| `validate_order` compra de PAMP a mercado por $947.000 | Validada (devuelve `validation_id`). |
| `validate_order` venta de 15 MELI | Rechazada: "No hay MELI en el portafolio" (la cartera es de ejemplo). |
| `validate_caucion` $1.000.000 a 1 día | Validada. |
| `validate_fci_subscription` ADRDOLA $5.000.000 | Pide aceptar el reglamento del fondo (`requires_ddjj`). |

Ninguna orden se ejecutó: el MCP está en solo lectura.

## Controles de la app

Antes de generar el pedido, la app controla cada orden y el pedido completo (`operaciones/ordenes.py`):

| Control | Valor por defecto |
|---|---|
| Lista de instrumentos permitidos | Tenencias de la cartera, FCI money market operables y caución colocadora |
| Ticker | Solo mayúsculas y números, de 2 a 10 |
| Mercado | BCBA |
| Tipo de orden | A mercado o con precio límite |
| Tope por operación | $5.000.000 |
| Reserva mínima (pesos que nunca se usan) | $500.000 |
| Órdenes por pedido | 5 |
| Precio límite vs. último precio | ±5% como máximo |
| Venta | No más que lo que hay en la cartera |
| Activo con precio dudoso (Análisis de balances) | Bloqueado |
| Caución | 1 a 3 días |

La plata que usa el pedido tiene que entrar en el saldo menos la reserva:

$$\sum_{i \in \text{compras, cauciones, FCI}} M_i \;\le\; S_{T0} - R \qquad M_i \le T$$

donde $M_i$ es el monto estimado de la orden ($M_i = q_i \cdot P_i$ si va por cantidad), $S_{T0}$ el saldo en
pesos de hoy, $R$ la reserva mínima y $T$ el tope por operación.

## Recomendaciones

Reglas fijas sobre los números que ya calcularon las otras secciones (`operaciones/recomendaciones.py`):

| Regla | Cuándo | Orden | Basada en |
|---|---|---|---|
| Plata quieta | El gestor de liquidez tiene propuesta | Caución o suscripción al money market por el monto propuesto (con tope y reserva) | Gestor de liquidez |
| Vender una parte | $S_t \le -0{,}15$ y al menos 2 fuentes negativas | Vender 25% de la tenencia | Resumen + la fuente que da negativo (radar, balances) |
| Comprar un poco más | $S_t \ge 0{,}40$, balance $\ge 0{,}5$ y ninguna fuente negativa | Comprar con 10% del saldo libre | Resumen + balances |
| No operar | Precio local y del exterior no coinciden | Bloqueo | Análisis de balances |

$S_t$ es el puntaje total de la tenencia en el Resumen de cartera (de −1 a +1). El 25% y el 10% se cambian en la
barra lateral. Con los datos del 12/12 salen: invertir $5.000.000 en ADRDOLA, vender 30 NVDA, comprar unos $947.000 de
PAMP, y no operar YPFD. (MELI ya no entra: con el peso menor de los medios con paywall, su puntaje de noticias
mejoró y salió de la alerta.)

**Del radar solo se usan números** (puntaje, cantidad de notas, si hay alerta). Nunca el título, el resumen ni el
link de una noticia. Un test lo controla (`test_ningun_texto_de_noticias_llega_al_pedido`).

## Modo autónomo

Viene **apagado**. Para prenderlo hay que marcar que se leyeron los riesgos y después activar el interruptor.
Con el modo prendido, el prompt le permite a Claude ejecutar sin preguntar orden por orden, pero solo dentro de
límites más chicos:

| Límite | Por defecto |
|---|---|
| Tope del pedido completo | $1.000.000 |
| Órdenes | 2 |
| Operaciones que puede hacer solo | Caución y suscripción a money market |
| Recomendaciones que entran | Prioridad alta |

Igual tiene que validar cada orden primero. Si una validación falla, no ejecuta esa orden; si fallan dos, para
todo. Nunca acepta una DDJJ (por ejemplo, el reglamento de un FCI) por su cuenta. Si el MCP está en solo lectura,
solo valida.

## Resultado y registro

Claude termina con un bloque JSON (`{"pedido", "resultados": [{"id", "estado", "mensaje"}]}`). El usuario lo
pega en la página y queda en `datos/operaciones/registro.jsonl` (fuera de git), junto con cada pedido generado.
La app no guarda `validation_id`, links de confirmación ni datos de la cuenta.

## Cómo usarlo

1. Abrí la página, armá el pedido y apretá **Generar el pedido para el agente**.
2. Abrí una **sesión nueva de Claude** con el MCP de IOL (no la del radar de noticias) y pegá el prompt.
   Plantilla y explicación en [prompts/operar_con_agente.md](../../prompts/operar_con_agente.md).
3. Respondé "sí" o "no" a cada orden. Para ejecutar de verdad, el MCP tiene que estar en modo operación: eso lo
   cambia el usuario.
4. Pegá el JSON del resultado en la página.

## Limitaciones

- **Las reglas del prompt las cumple Claude, no un sistema que lo obligue.** La defensa dura es el modo de acceso
  del MCP (solo lectura) y la confirmación del usuario cuando IOL la pide.
- **Copiar y pegar.** El pedido viaja de la app a Claude a mano. Es a propósito (sin credenciales en la app), pero
  es un paso más.
- **Snapshots.** El precio de referencia puede ser viejo; por eso Claude vuelve a pedir la cotización antes de validar.
- **Cartera de ejemplo.** La cuenta del simulador no tiene posiciones: las ventas recomendadas las rechaza IOL.
- **Reglas simples.** Las recomendaciones no son asesoramiento financiero: no conocen tus objetivos ni impuestos.
- **Solo pesos y BYMA.** No hay órdenes en dólares ni en NYSE/NASDAQ, ni caución tomadora.

## Seguridad

Ver [docs/seguridad.md](../seguridad.md#operar-con-el-agente). Tests en `tests/test_operaciones.py`.
