[← Volver al README](../README.md)

# Arquitectura

## Idea general

El patrón es el mismo en todos los módulos:

1. **Claude junta los datos** con el MCP de IOL (y la web, en el radar y en balances).
2. Claude guarda un **snapshot JSON** con fecha y hora (ver [snapshots.md](snapshots.md)).
3. El **código Python procesa** ese snapshot. Este código tiene tests y **no llama a ninguna API de IOL**.
4. La **app Streamlit** muestra el resultado.

Los análisis no operan: el gestor propone y dice con qué herramienta validar; el radar solo dice qué leer primero;
balances solo calcula ratios. La única parte que puede terminar en una orden es *Operar con el agente*: le pasa el
pedido a Claude Code (`claude -p`) y cada orden se ejecuta recién cuando el usuario la confirma
([operaciones.md](modulos/operaciones.md)).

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
iniciar.bat / iniciar.sh  abren la app con doble clic (Windows) o desde la terminal (Mac/Linux)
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
scripts/                iniciar.ps1 (lo usa iniciar.bat), crear_acceso_directo.bat, y programar_alertas.ps1 y .bat
                        (registran o quitan la tarea de Windows)
operaciones/            pedidos de orden, controles, recomendaciones, prompt para el agente y registro
datos/                  snapshots (ver docs/snapshots.md)
prompts/                prompts para sacar snapshots con Claude y para operar con el agente
docs/                   documentación e imágenes
tests/                  tests de todos los módulos
.env.example            variables para el envío por WhatsApp y Telegram (copiar a .env)
```

## Variables de entorno

Ninguna es obligatoria: sin ellas, la app y los scripts corren con los snapshots del repo y el envío queda en
modo demo. La plantilla es [`.env.example`](../.env.example). Las credenciales nunca van al repo (ver [seguridad.md](seguridad.md)).

| Variable | Para qué | Dónde se lee | Doc |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot de Telegram | `.env` o entorno | [notificaciones.md](modulos/notificaciones.md#telegram) |
| `TELEGRAM_MODO` | `demo` = no enviar aunque haya token | `.env` o entorno | idem |
| `WHATSAPP_PROVEEDOR` | `twilio`, `meta` o `demo` (vacío = el que tenga credenciales) | `.env` o entorno | [notificaciones.md](modulos/notificaciones.md#whatsapp) |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM` | Envío por Twilio | `.env` o entorno | idem |
| `META_WHATSAPP_TOKEN`, `META_PHONE_NUMBER_ID`, `META_API_VERSION` | Envío por la WhatsApp Cloud API de Meta | `.env` o entorno | idem |
| `APP_URL` | Link al final de cada mensaje | `.env` o entorno | idem |
| `FINNHUB_API_KEY`, `MARKETAUX_API_KEY` | Noticias con licencia (opcional) | **Solo entorno** | [noticias.md](modulos/noticias.md) |
| `SEC_USER_AGENT` | Nombre y mail que pide la SEC para leer EDGAR | **Solo entorno** | idem |

Si una variable está en el entorno y en `.env`, gana la del entorno.

## Scripts

| Comando | Qué hace | Doc |
|---|---|---|
| `iniciar.bat` / `./iniciar.sh` | Prepara el entorno y abre la app (6 páginas) en el navegador | [README](../README.md#abrir-la-app-en-3-pasos) |
| `streamlit run app.py` | Abre la app a mano | [README](../README.md) |
| `python -m liquidez.cli <snapshot>` | Propuesta del gestor por consola | [liquidez.md](modulos/liquidez.md#uso-por-consola) |
| `python -m noticias.buscar <snapshot>` | Busca noticias candidatas (RSS + lista blanca + SEC) | [noticias.md](modulos/noticias.md) |
| `python -m noticias.cli <snapshot>` | Puntajes y alertas del radar por consola | [noticias.md](modulos/noticias.md#uso) |
| `python -m balances.cli <snapshot>` | Ratios y controles por consola | [balances.md](modulos/balances.md#uso-por-consola) |
| `python enviar_alertas.py` | Manda las alertas nuevas sin abrir la app | [notificaciones.md](modulos/notificaciones.md#envío-automático) |
| `scripts/programar_alertas.ps1` / `.bat` | Programa o quita la tarea de Windows que corre `enviar_alertas.py` | idem |

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Los tests no usan la red: los RSS y las respuestas de las APIs salen de archivos en `tests/datos/`.

| Archivo | Qué controla |
|---|---|
| `test_rendimiento.py`, `test_gestor.py`, `test_presentacion.py` | Fórmulas de TNA/TEA, regla de decisión del gestor y gráfico de ganancia (etiquetas y diferencia %) |
| `test_radar.py` | Puntajes, peso por nivel y paywall, alertas, detector de prompt injection y que el radar no conozca herramientas de operación |
| `test_fuentes.py` | Lista blanca (dominio exacto, rutas), duplicados, lectura segura de RSS y que las claves no aparezcan en errores |
| `test_balances.py` | Ratios, pase de precio con CCL, brecha de precio y avisos |
| `test_resumen.py` | Puntaje por tenencia y alertas del resumen |
| `test_notificaciones.py` | Alertas, números E.164 y chats de Telegram, filtros, anti-spam, modo demo sin red y que no se filtren tokens |
| `test_automatico.py` | `enviar_alertas.py`: sin config no manda, un error se reintenta, códigos de salida, log sin datos personales y archivos fuera de git |
| `test_operaciones.py` | Controles del pedido, recomendaciones, modo autónomo y que ningún texto de noticias llegue al pedido |
| `test_agente_cli.py` | Llamadas a Claude Code: herramientas permitidas en cada paso (validar no ejecuta, nadie cambia el modo de acceso), DDJJ solo con el OK del usuario, links solo de IOL y mensajes de error claros |
| `test_tenencias.py`, `test_diversificacion.py` | Gráficos de tenencias y riesgo por diversificación del resumen |
| `test_paginas.py` | Humo: las 6 páginas abren sin errores, con la cartera real y con la de ejemplo (sin llamar a Claude Code) |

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

El README queda corto: solo cambia si se agrega un módulo nuevo. Cada archivo de `docs/` empieza y termina con el link **← Volver al README**; un archivo nuevo también lo lleva.

---

[← Volver al README](../README.md)
