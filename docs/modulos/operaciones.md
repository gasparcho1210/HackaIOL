[← Volver al README](../../README.md)

# Módulo: operaciones (Operar con el agente)

> **Estado:** ✅ v0.2: el botón **Enviar al agente** llama a Claude Code solo, sin copiar y pegar. Con el MCP en
> solo lectura, Claude valida y no ejecuta; en modo operación, ejecuta cada orden que confirmás.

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

El MCP de IOL lo usa **Claude**, no el código Python. La app arma un **pedido en JSON** con los controles ya
aplicados y se lo pasa a **Claude Code** en la misma compu, sin ventana (`claude -p`). Hay dos pasos:

1. **Enviar al agente.** El agente valida **todo** el pedido con `validate_*` y no ejecuta nada. La app muestra
   el resultado de cada orden: validada, rechazada (con el motivo de IOL) o pendiente de confirmación (con el link
   de IOL, si lo da).
2. **Confirmar y ejecutar.** Cada orden validada tiene su botón. Al tocarlo, la app hace **otra llamada solo para
   esa orden**: el agente la vuelve a validar y la ejecuta con el `validation_id` nuevo. Si el MCP está en solo
   lectura, el botón queda apagado.

Cada resultado se guarda solo en el registro. **Una orden ejecutada sale del pedido** y queda solo en el registro
y en la respuesta del agente; las rechazadas o pendientes quedan para reintentar o quitar. Para no repetir una
orden, la app no vuelve a mandar ni deja agregar una orden idéntica (mismo `op-…`) que el registro muestre como
ejecutada en las últimas 24 horas; en Recomendaciones aparece como **✓ Ejecutada hoy**. Si la compu no tiene Claude Code, o el agente no responde, la app
lo dice y vuelve al flujo anterior: te da el **prompt para copiar** en una sesión de Claude.

```mermaid
flowchart LR
    M[Orden manual] --> P
    R[Recomendaciones] --> P
    P["Pedido JSON<br/>+ controles de la app"] -->|"Enviar al agente<br/>(claude -p)"| V[Claude Code + MCP IOL<br/>solo validate_*]
    V -->|JSON| A[App: resultado<br/>por orden]
    A -->|Confirmar y ejecutar| X["Claude Code + MCP IOL<br/>validate_* + place_* de ESA orden"]
    X --> G[Registro]
    A --> G
    P -.sin Claude Code.-> PR[Prompt para copiar]
```

### Qué puede hacer cada llamada

| Llamada | Herramientas permitidas | Qué no puede |
|---|---|---|
| Validar el pedido | `get_access_mode`, `get_balance`, `get_asset_quote`, los cuatro `validate_*` y `get_ddjj` (solo lectura: da el link del reglamento) | Ejecutar, aceptar DDJJ, leer archivos, usar la terminal o la web |
| Ejecutar una orden | `get_access_mode`, el `validate_*` de esa orden y su `place_*` / `subscribe_fci` / `redeem_fci` | Otra operación, aceptar DDJJ, leer archivos, usar la terminal o la web |
| Ejecutar una orden con reglamento aceptado | Lo mismo, más `get_ddjj` y `accept_ddjj`, solo si el usuario marcó en la app que leyó y acepta el reglamento de **esa** orden | Aceptar otra DDJJ u otra operación, leer archivos, usar la terminal o la web |

El comando que arma `operaciones/agente_cli.py`:

```bash
claude -p --output-format json --tools "" \
  --allowedTools=mcp__iol__get_access_mode,mcp__iol__validate_caucion,mcp__iol__place_caucion \
  --permission-mode dontAsk --no-session-persistence --max-turns 30      # el prompt va por la entrada estándar
```

- `--tools ""` saca todas las herramientas propias de Claude Code (terminal, archivos, web).
- `--allowedTools` deja usar solo esas herramientas del MCP, y `--permission-mode dontAsk` rechaza cualquier otra
  sin preguntar (por ejemplo, la herramienta de otro MCP que tengas agregado).
- `--no-session-persistence`: la conversación no se guarda. Tiempo máximo: 240 s para validar, 180 s para ejecutar.
- La app solo acepta del agente resultados de órdenes que estaban en el pedido, con un estado conocido, y links de
  confirmación `https` de `invertironline.com`.

### Reglamento del FCI (DDJJ)

La primera vez que se suscribe un FCI, IOL pide **leer y aceptar su reglamento**. Al validar, el agente llama a
`get_ddjj` y la app muestra la orden como *pendiente* con el botón **📄 Leer el reglamento** (link de IOL, por
ejemplo `https://iolinversiones.com/mcp/documentacion/fci`). La aceptación es del usuario:

1. Leé el reglamento y marcá **"Leí el reglamento y lo acepto para esta orden"**.
2. Tocá **Aceptar y ejecutar**. Recién esa llamada tiene `accept_ddjj`, y solo para esa orden: acepta, valida con el
   token y ejecuta.
3. La aceptación queda en el registro (`reglamento aceptado`, con la orden y el link).

Con el MCP en solo lectura, el botón queda apagado. El modo autónomo nunca acepta un reglamento.

### Instalar Claude Code y conectarle el MCP de IOL

Una sola vez, en la compu donde corre la app:

1. Instalá Claude Code ([guía oficial](https://code.claude.com/docs/en/setup)) y entrá con tu cuenta: `claude`.
2. Agregá el MCP de IOL **para todos tus proyectos** (`--scope user`; si no, solo vale en la carpeta donde lo
   agregaste):

   ```bash
   claude mcp add --transport http --scope user iol https://mcp.invertironline.com
   ```

3. Abrí `claude`, escribí `/mcp`, elegí `iol` y entrá a IOL (login, 2FA si lo tenés y **modo de acceso**). Para
   probar, dejalo en solo lectura.
   **Dónde busca la app a Claude Code:** la variable `CLAUDE_BIN` (si apunta a un archivo que existe), el comando
   `claude` del PATH y, en Windows, el `claude.exe` más nuevo que trae la app de escritorio de Claude
   (`%LOCALAPPDATA%\Claude-Data\…\claude-code\…`). `iniciar.bat` hace la misma búsqueda y avisa qué encontró.
4. Comprobá: `claude mcp get iol` tiene que decir *Connected*. En la app, el botón **Comprobar conexión** (en
   *Cómo conectar el agente*) hace lo mismo.

Variables opcionales: `CLAUDE_BIN` (ruta a `claude` si no está en el PATH) e `IOL_MCP_SERVER` (si al MCP le
pusiste otro nombre que `iol`).

Cada llamada usa tu plan de Claude (o tu API key, si Claude Code está configurado así). La app muestra el costo
estimado que informa Claude Code.

### Plan B: el prompt para copiar

El botón **Generar el prompt para copiar** arma el pedido con las reglas, para pegarlo en cualquier sesión de
Claude con el MCP. Plantilla en [prompts/operar_con_agente.md](../../prompts/operar_con_agente.md).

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

## Cartera real o de ejemplo

En la barra lateral de **todas las páginas** hay un selector **Cartera** y un botón **🔄 Actualizar cartera**:

| Opción | Qué usa | Para qué |
|---|---|---|
| **Auto** (por defecto) | La real si tiene activos; si no, la de ejemplo | No tener que cambiar nada a mano |
| **Real** | `get_portfolio` del simulador de IOL, guardado en `datos/cartera/` | Operar: solo se puede vender lo que la cuenta tiene |
| **De ejemplo** | 8 activos reales con cantidades inventadas (snapshot del radar) | Ver los análisis con una cartera armada |

**Cómo se actualiza la cartera real.** La app llama a Claude Code con una sola herramienta permitida,
`get_portfolio` (solo lectura), y guarda el resultado como `datos/cartera/snapshot_AAAA-MM-DD_HHhMM.json`. Lo hace:

- al abrir la app, si el último snapshot tiene más de 10 minutos;
- después de ejecutar órdenes;
- cuando tocás **🔄 Actualizar cartera**.

Sin Claude Code en la compu, se usa el último snapshot guardado ([prompt para sacarlo a mano](../../prompts/cartera.md)).

**Con la cartera real activa** (etiqueta "Cartera: real" arriba de cada página):

- **Resumen, Radar y Balances** analizan solo las acciones y CEDEARs que tenés, con sus pesos reales.
- Los **FCI** (por ejemplo ADRDOLA) cuentan como **liquidez**, no como acciones.
- Un activo real sin datos en el snapshot de noticias o de balances aparece como **"sin datos todavía"**, con el
  prompt para generarlos. La app no inventa datos.
- **Notificaciones y Operaciones** usan las cantidades y el saldo reales; solo se recomienda vender lo que tenés.
- **Liquidez** usa el saldo real en pesos.

Con la cartera de ejemplo, la etiqueta lo avisa, y las ventas sobre activos que no tenés las va a rechazar IOL.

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
barra lateral. Con los datos del 12/12 y la cartera real salen: invertir $5.000.000 en ADRDOLA, comprar unos $947.000 de PAMP,
NVDA en seguimiento (no comprar) y no operar YPFD. Con la cartera de ejemplo, NVDA pasa a "vender 30".
(MELI ya no entra: con el peso menor de los medios con paywall, su puntaje de noticias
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

Igual tiene que validar cada orden primero. Con **Enviar al agente**, la app valida el pedido y después ejecuta
sola cada orden validada, una llamada por orden; si dos fallan, para. Si una validación falla, esa orden no se
ejecuta. Nunca acepta una DDJJ (por ejemplo, el reglamento de un FCI) por su cuenta. Si el MCP está en solo lectura,
solo valida.

## Resultado y registro

Con **Enviar al agente**, cada paso (validación, ejecución) se anota solo en `datos/operaciones/registro.jsonl`
(fuera de git), junto con cada pedido generado. Con el prompt a mano, Claude termina con un bloque JSON
(`{"pedido", "resultados": [{"id", "estado", "mensaje"}]}`) que se pega en la página. El registro no guarda
`validation_id`, links de confirmación ni datos de la cuenta.

## Cómo usarlo

1. Armá el pedido (órdenes manuales o recomendaciones) y tocá **🤖 Enviar al agente**.
2. Mirá el resultado de cada orden. En las validadas, tocá **Confirmar y ejecutar** si querés que se haga.
   Para ejecutar de verdad, el MCP tiene que estar en modo operación: eso lo cambia el usuario.
3. Si IOL pide confirmar en su web o aceptar un reglamento, usá el link **Confirmar en IOL**.
4. Sin Claude Code: tocá **Generar el prompt para copiar**, pegalo en una sesión nueva de Claude con el MCP y pegá
   el JSON del resultado en la página.

## Limitaciones

- **Las reglas del prompt las cumple Claude, no un sistema que lo obligue.** La defensa dura es el modo de acceso
  del MCP (solo lectura) y la confirmación del usuario cuando IOL la pide.
- **Necesita Claude Code en la misma compu.** Si la app se publica en un servidor, el botón queda apagado y se usa
  el prompt para copiar. Para eso haría falta la API de Claude con el conector MCP (no está hecho).
- **Una llamada tarda.** Validar un pedido puede llevar un minuto: Claude Code arranca y conecta el MCP cada vez.
- **Snapshots.** El precio de referencia puede ser viejo; por eso Claude vuelve a pedir la cotización antes de validar.
- **Datos de noticias y balances.** Un activo nuevo en la cartera no tiene análisis hasta que sacás un snapshot
  nuevo del radar o de balances.
- **Reglas simples.** Las recomendaciones no son asesoramiento financiero: no conocen tus objetivos ni impuestos.
- **Solo pesos y BYMA.** No hay órdenes en dólares ni en NYSE/NASDAQ, ni caución tomadora.

## Seguridad

Ver [docs/seguridad.md](../seguridad.md#operar-con-el-agente). Tests en `tests/test_operaciones.py` y `tests/test_agente_cli.py` (con
Claude Code simulado: los tests no llaman a Claude ni a IOL).

---

[← Volver al README](../../README.md)
