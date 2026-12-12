[← Volver al README](../../README.md)

# Módulo: notificaciones por WhatsApp y Telegram

Manda por **WhatsApp** o **Telegram** (cada destinatario elige su canal) **solo lo que pide que hagas algo**. **No opera:** avisa y dice en qué sección ver el detalle.

![Notificaciones](../img/notificaciones.jpg)

## Cómo funciona

```mermaid
flowchart LR
    S[(Snapshots de los<br/>otros módulos)] --> A[notificaciones/alertas.py:<br/>alertas que piden acción]
    A --> F[Filtro por número:<br/>prioridad, tipo, empresa, evento]
    F --> AS{¿Ya se mandó<br/>en la ventana?}
    AS -- Sí --> X[No se manda]
    AS -- No --> E{¿Hay credenciales?}
    E -- No --> D[Modo demo: solo muestra]
    E -- "Sí, WhatsApp" --> W[Twilio o Meta]
    E -- "Sí, Telegram" --> T[Bot de Telegram]
```

## Página en la app

- **Destinatarios y canal:** cada destinatario es un número de **WhatsApp** o un chat de **Telegram**. Se elige
  el canal al agregarlo. Para recibir por los dos, se agregan dos destinatarios.
- **WhatsApp:** números en formato **E.164** (`+`, código de país y número). En Argentina, WhatsApp
  usa el 9 y sin el 15: `+54 9 11 1234 5678`. La app rechaza un número mal escrito y avisa por qué.
- **Telegram:** el destino es un **chat_id** (un número; en grupos empieza con `-`) o un `@canal` público. El botón
  **Buscar chats que le escribieron al bot** los encuentra solo (ver abajo) o se pega a mano.
- **Preferencias por destinatario:** prioridad (alta, media, baja), tipo de inversión (acciones, CEDEARs, bonos,
  FCI / caución), empresas puntuales (vacío = todas) y tipo de evento.
- **Vista previa** del mensaje tal como llega en su canal (todas las alertas en **un solo mensaje**).
- **Anti-spam:** cada alerta tiene un id fijo; la misma alerta no se le manda dos veces al mismo destinatario
  dentro de la ventana (7 días por defecto). WhatsApp y Telegram llevan cuentas separadas.
- **Envío:** WhatsApp por **Twilio** o por la **WhatsApp Cloud API de Meta**; Telegram por la **Bot API**. Cada
  canal sin credenciales queda en **modo demo**: muestra lo que mandaría y no sale nada a internet. Hay un botón
  de **mensaje de prueba** y uno para **enviar a todos** (cada uno por su canal).

## Alertas que se generan

Salen de los datos de las otras secciones. Los umbrales se cambian en la barra lateral.

| Evento | Cuándo | Prioridad |
|---|---|---|
| Alertas del resumen | La tenencia está en alerta en el [Resumen](resumen.md) | Alta si pesa ≥ 10%, tiene 2 motivos o puntaje ≤ −0,5 |
| Noticias negativas | Noticia negativa de intensidad ≥ 2, de los últimos 7 días, que cuenta para el puntaje | Alta si es intensidad 3 o el activo está en alerta |
| Liquidez ociosa | Hay ≥ $100.000 sin invertir y el gestor tiene propuesta | Alta desde $1.000.000 |
| Eventos corporativos | Dividendo, pago o asamblea en los próximos 7 días | Media si faltan 3 días o menos |
| Balances | Semáforo promedio ≤ −0,34, o el balance no cuadra | Media si pesa ≥ 10% |

Con los datos del 12/12 salen 6: liquidez ($10.000.000 quietos), NVDA e YPFD en alerta, balance flojo de YPFD,
el dividendo de KO del 15/12 y una noticia negativa de MELI.

## Configurar el envío

Copiá `.env.example` a `.env` (está en `.gitignore`) y completá el canal que quieras. También sirven variables de
entorno. Se pueden usar los dos canales a la vez.

### Telegram

```mermaid
sequenceDiagram
    participant U as Vos (Telegram)
    participant B as Tu bot
    participant A as App
    U->>B: /start
    A->>B: getUpdates (botón «Buscar chats»)
    B-->>A: chat_id y nombre
    A->>A: guardás el chat como destinatario
    A->>B: sendMessage (alertas)
    B-->>U: mensaje
```

1. En Telegram, abrí **@BotFather**, mandá `/newbot` y elegí nombre y usuario. Te da un **token**
   (`123456789:AA...`). Ponelo en `TELEGRAM_BOT_TOKEN`.
2. Cada persona que quiera recibir **abre el bot y le manda `/start`**. Un bot no puede escribirle primero a nadie.
3. En la página, elegí *Telegram* y tocá **Buscar chats que le escribieron al bot**. La app lee `getUpdates` y
   muestra cada chat con un botón *Agregar*. Telegram guarda esos mensajes unas **24 horas**, y `getUpdates` no
   anda si el bot tiene un webhook. La app no marca los mensajes como leídos.
4. También podés pegar el `chat_id` a mano. En un grupo, agregá el bot al grupo: el `chat_id` empieza con `-`.
5. El token da control total del bot. Si se filtra, generá otro con `/revoke` en @BotFather.

El mensaje sale con `parse_mode` HTML: la app escapa todo el texto y solo convierte la negrita y la cursiva.

### WhatsApp

1. Completá Twilio **o** Meta en `.env`.
2. **Sandbox de Twilio:** cada número que quiera recibir tiene que **unirse primero**, mandando `join <código>`
   al +1 415 523 8886 desde su WhatsApp (el código está en la consola de Twilio). Un número que no se unió no
   recibe nada. La unión vence después de un tiempo: si deja de llegar, hay que mandar el `join` otra vez.
3. **Meta:** con el número de prueba, agregá cada destinatario a la lista de números permitidos.
4. WhatsApp solo deja mandar **texto libre dentro de las 24 horas** desde el último mensaje del usuario. Fuera de
   esa ventana hacen falta **plantillas aprobadas**, que esta versión todavía no usa.

La configuración se guarda en `datos/notificaciones/config.json` (fuera de git). En el repo solo está
`config.ejemplo.json`, con números y chats ficticios.

Privacidad de los números y chats: ver [seguridad.md](../seguridad.md#privacidad-de-los-números).

## Envío automático

La página manda cuando tocás un botón. Para que las alertas lleguen **sin abrir la app**, el script
`enviar_alertas.py` hace lo mismo que **Enviar a todos los destinatarios activos**, y el **Programador de tareas**
de Windows lo corre cada 30 minutos.

```mermaid
flowchart LR
    T[Programador de tareas<br/>cada 30 min] --> S[enviar_alertas.py]
    S --> C[(config.json:<br/>destinatarios)]
    S --> D[(último snapshot<br/>de cada módulo)]
    S --> AS{¿Alerta nueva<br/>para este destinatario?}
    AS -- No --> X[No manda nada]
    AS -- Sí --> E[WhatsApp / Telegram / demo]
    S --> L[(envio_automatico.log<br/>automatico.json)]
    L --> P[Página: última corrida]
```

- Usa los **destinatarios guardados** (`datos/notificaciones/config.json`). El ejemplo del repo nunca se usa
  para enviar: sin `config.json` el script termina con error y no manda nada.
- Usa el **mismo anti-spam** que la página: si ya mandaste una alerta con el botón, el script no la repite.
- Un envío que falla **no** se marca como enviado: se reintenta en la corrida siguiente.
- Usa los umbrales de fábrica (los de la barra lateral de la página no se guardan). `--dias-repetir` cambia la
  ventana anti-spam.
- Sin credenciales de un canal, ese canal queda en **modo demo**. `--demo` fuerza el demo en todos.

| Código de salida | Significa |
|---|---|
| 0 | Todo bien, aunque no haya nada nuevo |
| 1 | Falló el envío a algún destinatario (el detalle está en el log) |
| 2 | No pudo correr: no hay destinatarios guardados o la configuración está mal |

El log queda en `datos/notificaciones/envio_automatico.log` (rota a los 500 KB) y el resumen de la última corrida
en `datos/notificaciones/automatico.json`. Los dos están en `.gitignore` y muestran los destinos tapados.

### Activarlo en Windows

```powershell
# 1. Probar una corrida, sin enviar nada
.venv\Scripts\python enviar_alertas.py --demo

# 2. Programar la tarea "MCP IOL - alertas" (o doble clic en scripts\programar_alertas.bat)
powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Minutos 30

# Correr la tarea una vez ahora / quitarla
powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Probar
powershell -ExecutionPolicy Bypass -File scripts\programar_alertas.ps1 -Quitar
```

La tarea corre con tu usuario **mientras tenés la sesión de Windows abierta** (así no pide contraseña). Si la
computadora estuvo apagada, corre apenas puede. En la página, la sección **5. Envío automático** muestra si la
tarea está programada, cuándo corrió por última vez y qué mandó; si pasó más del doble del intervalo, avisa.

En Linux o macOS se puede usar `cron`: `*/30 * * * * cd /ruta/al/proyecto && .venv/bin/python enviar_alertas.py --silencioso --intervalo 30`.

### Los datos solo cambian con un snapshot nuevo

El script lee el **último snapshot** de cada módulo. Si nadie saca uno nuevo, cada corrida calcula las mismas
alertas y el anti-spam no manda nada. Para que el envío automático sirva de verdad, también hay que automatizar
los snapshots: por ejemplo, una **tarea programada de Claude** cada día hábil a las 11:00 que corra los prompts
de [`prompts/`](../../prompts/) con el MCP de IOL en solo lectura y guarde los JSON en `datos/`. El radar de
noticias tiene que correr en su propia sesión (ver [seguridad.md](../seguridad.md#prompt-injection)).

---

[← Volver al README](../../README.md)
