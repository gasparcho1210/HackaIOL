# Arquitectura

## Idea general

El patrón es el mismo en todos los módulos:

1. **Claude junta los datos** con el MCP de IOL (y la web, en el radar y en balances).
2. Claude guarda un **snapshot JSON** con fecha y hora (ver [snapshots.md](snapshots.md)).
3. El **código Python procesa** ese snapshot. Este código tiene tests y **no llama a ninguna API de IOL**.
4. La **app Streamlit** muestra el resultado.

El código no opera: el gestor propone y dice con qué herramienta validar; el radar solo dice qué leer primero;
balances solo calcula ratios.

```mermaid
flowchart LR
    U[Usuario] -->|pregunta / confirma| C1
    subgraph S1["Sesión 1: gestor de liquidez"]
        C1[Claude] -->|herramientas MCP| IOL1[(MCP IOL)]
    end
    subgraph S2["Sesión 2: radar de noticias (solo lectura)"]
        C2[Claude] -->|get_portfolio, get_next_corporate_events| IOL2[(MCP IOL)]
        W[(Web: noticias)] -.texto no confiable.-> C2
    end
    subgraph S3["Sesión 3: análisis de balances (solo lectura)"]
        C3[Claude] -->|get_asset_quote, get_fixed_income_analytics| IOL3[(MCP IOL)]
        E[(SEC EDGAR: 10-K y 20-F)] -.datos contables.-> C3
    end
    C1 -->|snapshot JSON| L[liquidez/]
    C2 -->|snapshot JSON| N[noticias/]
    C3 -->|snapshot JSON| B[balances/]
    IOL3 -.get_price_history.-> P[datos/precios/]
    N --> R[resumen/: puntaje por tenencia]
    B --> R
    P --> R
    L --> APP[App Streamlit]
    R --> APP
    N --> APP
    B --> APP
    R --> NT[notificaciones/: WhatsApp y Telegram]
    N --> NT
    L --> NT
    B --> NT
```

## Sesiones separadas

Los módulos corren en **sesiones de Claude separadas**. El radar lee texto de la web, que puede traer un
prompt injection, así que nunca comparte sesión con el agente que valida operaciones.
El análisis de balances también lee datos de afuera (SEC EDGAR), así que sigue la misma regla: sesión propia y
MCP en solo lectura. El detalle está en [seguridad.md](seguridad.md).

## Módulos

| Módulo | Qué hace | Fuente de datos | Doc |
|---|---|---|---|
| `resumen/` | Puntaje por tenencia (noticias + balance + precio) y alertas: qué mirar primero | Snapshots de los otros módulos + `get_price_history` | [resumen.md](modulos/resumen.md) |
| `liquidez/` | Propone dónde poner la plata quieta: caución o FCI money market | Solo MCP IOL | [liquidez.md](modulos/liquidez.md) |
| `noticias/` | Radar de noticias: qué noticia le pega más a tu cartera | MCP IOL + web | [noticias.md](modulos/noticias.md) |
| `balances/` | Márgenes, ROE, deuda, P/E y P/VL de cada tenencia | MCP IOL + SEC EDGAR | [balances.md](modulos/balances.md) |
| `notificaciones/` | Avisos por WhatsApp o Telegram de lo que pide una acción, filtrados por destinatario | Resultados de los otros módulos + Twilio, Meta o bot de Telegram | [notificaciones.md](modulos/notificaciones.md) |
| `operaciones/` | Pedidos de orden con controles, recomendaciones y prompt para que Claude valide y ejecute con confirmación | Resultados de los otros módulos + MCP IOL (vía Claude) | [operaciones.md](modulos/operaciones.md) |

## Estructura del repo

```
app.py                  menú de la app (arma las páginas)
paginas/resumen.py      página de inicio: resumen de la cartera
paginas/liquidez.py     página del gestor de liquidez
paginas/radar.py        página del radar de noticias
paginas/balances.py     página del análisis de balances
paginas/notificaciones.py  página de notificaciones por WhatsApp y Telegram
paginas/operaciones.py  página para operar con el agente
liquidez/               regla de decisión, fórmulas de rendimiento y CLI del gestor
noticias/               puntajes, alertas, agenda, controles de seguridad y CLI del radar
balances/               ratios, controles de conversión y moneda, y CLI del análisis de balances
resumen/                puntaje por tenencia (noticias + balance + precio) y alertas
notificaciones/         alertas que piden una acción, destinatarios y preferencias, envío (Twilio / Meta / Telegram / demo), anti-spam y envío automático
enviar_alertas.py       manda las alertas nuevas sin abrir la app (lo corre el Programador de tareas)
scripts/                programar_alertas.ps1 y .bat: registran o quitan la tarea de Windows
operaciones/            pedidos de orden, controles, recomendaciones, prompt para el agente y registro
datos/                  snapshots (ver docs/snapshots.md)
prompts/                prompts para sacar snapshots con Claude y para operar con el agente
docs/                   documentación e imágenes
tests/                  tests de todos los módulos
.env.example            variables para el envío por WhatsApp y Telegram (copiar a .env)
```

## Cómo documentar un cambio

Cada módulo tiene su archivo en `docs/modulos/<módulo>.md`. Un PR que cambia un módulo actualiza **solo** ese
archivo (y [seguridad.md](seguridad.md) si cambia algo de seguridad). En lo posible, cada archivo de módulo sigue este orden:

1. Qué hace (una o dos líneas).
2. Cómo funciona (diagrama).
3. Página en la app.
4. Fórmulas (en LaTeX).
5. Controles.
6. Uso por consola.
7. Limitaciones.

El README queda corto: solo cambia si se agrega un módulo nuevo.
