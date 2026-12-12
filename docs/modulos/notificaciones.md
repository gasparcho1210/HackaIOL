# Módulo: notificaciones por WhatsApp

Manda por WhatsApp **solo lo que pide que hagas algo**. **No opera:** avisa y dice en qué sección ver el detalle.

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
    E -- Sí --> W[Twilio o Meta]
```

## Página en la app

- **Números:** alta y baja de números en formato **E.164** (`+`, código de país y número). En Argentina, WhatsApp
  usa el 9 y sin el 15: `+54 9 11 1234 5678`. La app rechaza un número mal escrito y avisa por qué.
- **Preferencias por número:** prioridad (alta, media, baja), tipo de inversión (acciones, CEDEARs, bonos,
  FCI / caución), empresas puntuales (vacío = todas) y tipo de evento.
- **Vista previa** del mensaje tal como llega (todas las alertas en **un solo mensaje** por número).
- **Anti-spam:** cada alerta tiene un id fijo; la misma alerta no se le manda dos veces al mismo número dentro de
  la ventana (7 días por defecto).
- **Envío** por **Twilio** o por la **WhatsApp Cloud API de Meta**. Sin credenciales queda en **modo demo**:
  muestra lo que mandaría y no sale nada a internet. Hay un botón de **mensaje de prueba**.

## Alertas que se generan

Salen de los datos de las otras secciones. Los umbrales se cambian en la barra lateral.

| Evento | Cuándo | Prioridad |
|---|---|---|
| Alertas del resumen | La tenencia está en alerta en el [Resumen](resumen.md) | Alta si pesa ≥ 10%, tiene 2 motivos o puntaje ≤ −0,5 |
| Noticias negativas | Noticia negativa de intensidad ≥ 2, de los últimos 7 días, que cuenta para el puntaje | Alta si es intensidad 3 o el activo está en alerta |
| Liquidez ociosa | Hay ≥ $100.000 sin invertir y el gestor tiene propuesta | Alta desde $1.000.000 |
| Eventos corporativos | Dividendo, pago o asamblea en los próximos 7 días | Media si faltan 3 días o menos |
| Balances | Semáforo promedio ≤ −0,34, o el balance no cuadra | Media si pesa ≥ 10% |

Con los datos del 12/12 salen 7: liquidez ($10.000.000 quietos), noticia negativa de MELI, MELI, NVDA e YPFD en
alerta, balance flojo de YPFD y el dividendo de KO del 15/12.

## Configurar el envío

1. Copiá `.env.example` a `.env` (está en `.gitignore`) y completá Twilio **o** Meta. También sirven variables de entorno.
2. **Sandbox de Twilio:** cada número que quiera recibir tiene que **unirse primero**, mandando `join <código>`
   al +1 415 523 8886 desde su WhatsApp (el código está en la consola de Twilio). Un número que no se unió no
   recibe nada. La unión vence después de un tiempo: si deja de llegar, hay que mandar el `join` otra vez.
3. **Meta:** con el número de prueba, agregá cada destinatario a la lista de números permitidos.
4. WhatsApp solo deja mandar **texto libre dentro de las 24 horas** desde el último mensaje del usuario. Fuera de
   esa ventana hacen falta **plantillas aprobadas**, que esta versión todavía no usa.

La configuración se guarda en `datos/notificaciones/config.json` (fuera de git). En el repo solo está
`config.ejemplo.json`, con números ficticios.

Privacidad de los números: ver [seguridad.md](../seguridad.md#privacidad-de-los-números).
