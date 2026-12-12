# MCP IOL: asistente de inversiones

Proyecto que usa Claude con el **MCP de InvertirOnline (IOL)** para ayudar a manejar una cartera.
Tiene 3 módulos y una página de **resumen** que los une:

| Módulo | Qué hace | Fuente de datos | Estado |
|---|---|---|---|
| `liquidez/` | Propone dónde poner la plata quieta: caución o FCI money market | Solo MCP IOL | ✅ v0.1 |
| `noticias/` | Radar de noticias: qué noticia le pega más a tu cartera | MCP IOL + web | ✅ v0.1 |
| `balances/` | Análisis de balances: márgenes, ROE, deuda, P/E y P/VL de cada tenencia | MCP IOL + SEC EDGAR | ✅ v0.1 |
| `resumen/` | Puntaje por tenencia (noticias + balance + precio) y alertas: qué mirar primero | Snapshots de los otros módulos + `get_price_history` | ✅ v0.1 |
| `operaciones/` | Operar con el agente: órdenes pedidas, recomendaciones con link a su sección y modo autónomo (apagado). Detalle en [docs/modulos/operaciones.md](docs/modulos/operaciones.md) | Resultados de los otros módulos + MCP IOL (vía Claude) | ✅ v0.1 |
| `notificaciones/` | Avisos por WhatsApp de lo que pide una acción, filtrados por número | Resultados de los otros módulos + Twilio o Meta | ✅ v0.1 |

## Arquitectura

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
```

El patrón es el mismo en los tres módulos: **Claude junta los datos** con el MCP de IOL (y la web, en el radar y en balances)
y guarda un **snapshot JSON**; el **código Python procesa** ese snapshot y se testea. El código no opera:
el gestor propone y dice con qué herramienta validar; el radar solo dice qué leer primero; balances solo calcula ratios.

Los módulos corren en **sesiones de Claude separadas**. El radar lee texto de la web, que puede traer un
prompt injection, así que nunca comparte sesión con el agente que valida operaciones
(ver [docs/seguridad.md](docs/seguridad.md)). El análisis de balances también lee datos de afuera (SEC EDGAR),
así que sigue la misma regla: sesión propia y MCP en solo lectura.

## App web

La app tiene cinco páginas, en el menú de la izquierda: **Resumen de cartera** (la de inicio), **Gestor de liquidez**, **Radar de noticias**, **Análisis de balances** y **Notificaciones**.
`app.py` solo arma el menú; cada página está en `paginas/`.

### Instalar y correr

Hace falta Python 3.10 o más nuevo (probado con 3.12).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/streamlit run app.py                   # Windows: .venv\Scripts\python -m streamlit run app.py
```

Se abre en el navegador en http://localhost:8501.

> **Windows en ARM (Snapdragon, etc.):** usá el Python **x64** de python.org, no el ARM64.
> Streamlit necesita `pyarrow`, que no publica paquetes para Windows ARM64 y no se puede compilar
> sin herramientas extra. El Python x64 corre emulado sin problemas.

### Página de inicio: Resumen de cartera

![Resumen de cartera](docs/img/resumen.jpg)

Une los tres módulos en un **puntaje por tenencia**, de −1 a +1, para saber qué mirar primero. No opera ni recomienda.

- **Tres fuentes por tenencia:** **noticias** (puntaje del radar), **balance** (semáforo de ratios: bueno = +1,
  medio = 0, flojo = −1, promediado) y **precio** (variación en 30 días con `get_price_history`; ±10% da ±1).
- **Puntaje total:** promedio ponderado de las fuentes con dato (40% / 30% / 30%, se cambia en la barra lateral).
  Un bono no tiene balance, así que su total usa solo noticias y precio.

  $$S = \frac{\sum_{k \in D} w_k\, s_k}{\sum_{k \in D} w_k} \qquad S_{cartera} = \sum_t peso_t \cdot S_t$$

- **Alertas** con el motivo: puntaje total bajo en una tenencia que pesa, alerta del radar, caída fuerte de precio
  o precio local que no coincide con el del exterior. Con los datos de hoy: **NVDA** (−18% en 30 días),
  **MELI** (alerta del radar por el impuesto digital de Brasil) e **YPFD** (precio dudoso).
- **Gráficos:** mapa de calor tenencia × fuente, aporte de cada tenencia al puntaje de la cartera y precios en base 100.
- Links a la página de cada módulo para seguir el análisis.

### Página 1: Gestor de liquidez

- **Barra lateral:** elegís el snapshot (por fecha y hora) o subís uno, el saldo a simular o el real
  de IOL, la reserva mínima, el tope por operación, el umbral y el arancel de la caución, y si querés
  simular una tasa de caución (útil el fin de semana, cuando IOL no publica tasas).
- **Propuesta:** monto, instrumento elegido, TNA/TEA, ganancia por día y en 30 días, el motivo y con
  qué herramienta del MCP validarla antes de operar vos en IOL.
- **Comparación de instrumentos:** cada FCI y caución con TNA 30d y 7d y su estado: apto, inestable,
  sin datos, no permitido (no es money market), no operable en IOL, o caución a la que el monto no
  llega por el mínimo.
- **Gráficos:** TNA 30d vs 7d por instrumento y evolución de la cuotaparte en base 100.
- **¿Cuánto ganás si la dejás quieta vs. si la invertís?:** los ejes quedan fijos de 0 a 90 días;
  el slider mueve una línea punteada sobre el día elegido. En ese día el gráfico muestra la ganancia de
  **todas** las opciones (las que ganan lo mismo, como las cauciones con la misma tasa, van en una sola
  etiqueta) y, entre paréntesis, la **diferencia porcentual contra la propuesta**. Debajo hay una tabla con
  TNA, ganancia, diferencia en pesos y diferencia en %. Solo grafica opciones a las que el monto llega.

  $$\Delta\% = \frac{G_{opción} - G_{propuesta}}{G_{propuesta}} = \frac{TNA_{opción} - TNA_{propuesta}}{TNA_{propuesta}}$$

  Con interés simple ese porcentaje no cambia con los días: solo depende de las TNA.
- Si el JSON subido está mal armado, la app muestra un mensaje claro en vez de un error técnico.

![Front del gestor](docs/img/front.jpg)

### Página 2: Radar de noticias

![Radar de noticias](docs/img/radar.jpg)

**Cómo se buscan las noticias:** con una **lista blanca por niveles**, ordenada por distancia al dato
([`noticias/lista_blanca.json`](noticias/lista_blanca.json)). Los diarios generalistas no entran.

| Nivel | Fuentes | Peso |
|---|---|---|
| N1 | SEC, CNV, BYMA, BCRA, Fed, PR Newswire, Business Wire, GlobeNewswire, prensa de cada empresa | 1,0 |
| N2 | Reuters, Bloomberg, Bloomberg Línea, Dow Jones, AP, FT, WSJ, Nikkei Asia, Barron's | 0,8 |
| N3 | Yahoo Finance, Nasdaq, Investing.com, TradingView, Seeking Alpha (solo noticias), brókers | 0,5 |

Cada noticia se multiplica por el peso de su nivel: $s_i' = s_i \cdot f_i \cdot w_{\text{nivel}(i)}$.
`python -m noticias.buscar` trabaja en **dos carriles**: *verdad dura* (8-K y 6-K de la SEC más
`get_next_corporate_events`, sin sentimiento) y *contexto* (RSS de Yahoo Finance y Nasdaq por ticker,
Google Noticias y, con clave propia, Finnhub y Marketaux). Compara el dominio exacto o un subdominio, filtra
por ruta en sitios que mezclan noticias y opinión, y si la misma noticia sale en varios medios deja la de mejor
nivel. No saltea paywalls: de Bloomberg, FT o WSJ usa el título y el resumen del RSS, y busca el mismo hecho en
la SEC o en los cables de prensa.

- **Barra lateral:** elegís el snapshot del radar o subís uno, la vida media de una noticia (cuántos días
  tarda en pesar la mitad), cuándo hay alerta (puntaje mínimo y peso mínimo del activo), **qué niveles de
  fuente cuentan** (por ejemplo, solo N1 y N2) y si cuentan las fuentes fuera de la lista blanca (por defecto, no).
- **Cómo se buscaron estas noticias:** el embudo de la búsqueda (leídas → en la lista → sin duplicados → elegidas).
- **De qué nivel son las fuentes:** cuántas noticias hay de cada nivel y la tabla de niveles con su peso.
- **Resumen:** índice de la cartera (de −1 a +1) con un termómetro, activos en alerta, cantidad de noticias
  y de eventos próximos. Arriba, un aviso de seguridad y la nota del snapshot (por ejemplo, que la cartera es de ejemplo).
- **Impacto en la cartera por activo:** barra = puntaje × peso. Rojo es negativo, verde positivo.
- **Mapa de riesgo:** peso en la cartera contra puntaje de noticias. La zona roja es la zona de alerta.
- **Tabla por activo**, **línea de tiempo** de noticias (los puntos viejos se ven más transparentes porque pesan menos)
  y la **lista de noticias** con filtros (activo, impacto y nivel), etiqueta **N1/N2/N3**, resumen, link, en qué otros medios salió y avisos ("conviene leerla",
  "posible prompt injection" o "fuente fuera de la lista blanca").
- **Carril de verdad dura:** tabla con los 8-K y 6-K de la SEC (hechos, sin impacto ni puntaje).
- **Agenda de eventos corporativos** de los próximos 30 días y las **fórmulas** en LaTeX.

Detalle de las fórmulas y los controles en [noticias/README.md](noticias/README.md).

### Página 3: Análisis de balances

![Análisis de balances](docs/img/balances.jpg)

Toma el último balance anual de cada acción de la cartera (SEC EDGAR: 10-K para los CEDEARs, 20-F para GGAL, YPF y
PAMP, que también cotizan como ADR) y le suma el precio de IOL. El bono AL30 no tiene balance y va aparte.

- **Barra lateral:** elegís el snapshot o subís uno; cuánta diferencia aceptás entre el precio local y el del
  exterior antes de avisar (15%) y a partir de cuántos meses un balance es viejo (15).
- **Resumen:** dólar CCL implícito en IOL (AAPL / AAPLC), P/E de la cartera, empresas analizadas y avisos.
- **Semáforo de ratios:** márgenes, ROE, ROA, pasivo / patrimonio, P/E y P/VL de cada empresa, en verde, amarillo
  o rojo según referencias generales (no son una recomendación). Al pasar el mouse se ve la referencia.
- **ROE contra P/E:** arriba a la izquierda están las empresas que ganan mucho y no cuestan caro.
- **Márgenes:** de cada 100 que vende la empresa, cuánto le queda (bruto, operativo y neto).
- **Control del precio:** compara el precio por acción que sale de IOL en pesos (con el CCL y el ratio del CEDEAR)
  con la cotización en NYSE/NASDAQ. Una brecha grande dice que el ratio de conversión o el precio están mal.
  Con los datos de hoy **YPFD da −90%** (el precio del simulador no coincide con el ADR), así que sus ratios de
  precio no se califican y no entra en el P/E de la cartera.
- **Detalle por empresa:** ingresos, resultado, patrimonio, capitalización, precio local y exterior, fuente con
  link a EDGAR y avisos (balance viejo, balance en pesos con inflación, pasivo calculado, pérdidas).
- **Bonos:** TIR, duration, paridad y próximo pago del AL30 (`get_fixed_income_analytics`), explicados en palabras.
- **Fórmulas** en LaTeX. La principal es el pase del precio de IOL a la moneda del balance:

  $$P_{acción} = \frac{P_{IOL} \cdot r}{CCL} \qquad \text{(}r\text{ = CEDEARs por acción; } r = 1 \text{ en una acción local)}$$

Detalle de fuentes, fórmulas, controles y limitaciones en [balances/README.md](balances/README.md).

### Página 4: Notificaciones por WhatsApp

![Notificaciones](docs/img/notificaciones.jpg)

Manda por WhatsApp **solo lo que pide que hagas algo**. No opera: avisa y dice en qué sección ver el detalle.

- **Números:** alta y baja de números en formato **E.164** (`+`, código de país y número). En Argentina, WhatsApp
  usa el 9 y sin el 15: `+54 9 11 1234 5678`. La app rechaza un número mal escrito y avisa por qué.
- **Preferencias por número:** prioridad (alta, media, baja), tipo de inversión (acciones, CEDEARs, bonos,
  FCI / caución), empresas puntuales (vacío = todas) y tipo de evento.
- **Alertas que se generan** con los datos de las otras secciones:

  | Evento | Cuándo | Prioridad |
  |---|---|---|
  | Alertas del resumen | La tenencia está en alerta en el Resumen | Alta si pesa ≥ 10%, tiene 2 motivos o puntaje ≤ −0,5 |
  | Noticias negativas | Noticia negativa de intensidad ≥ 2, de los últimos 7 días, que cuenta para el puntaje | Alta si es intensidad 3 o el activo está en alerta |
  | Liquidez ociosa | Hay ≥ $100.000 sin invertir y el gestor tiene propuesta | Alta desde $1.000.000 |
  | Eventos corporativos | Dividendo, pago o asamblea en los próximos 7 días | Media si faltan 3 días o menos |
  | Balances | Semáforo promedio ≤ −0,34, o el balance no cuadra | Media si pesa ≥ 10% |

  Con los datos del 12/12 salen 7: liquidez ($10.000.000 quietos), noticia negativa de MELI, MELI, NVDA e YPFD en
  alerta, balance flojo de YPFD y el dividendo de KO del 15/12. Los umbrales se cambian en la barra lateral.
- **Vista previa** del mensaje tal como llega (todas las alertas en **un solo mensaje** por número).
- **Anti-spam:** cada alerta tiene un id fijo; la misma alerta no se le manda dos veces al mismo número dentro de
  la ventana (7 días por defecto).
- **Envío** por **Twilio** o por la **WhatsApp Cloud API de Meta**. Sin credenciales queda en **modo demo**:
  muestra lo que mandaría y no sale nada a internet. Hay un botón de **mensaje de prueba**.

#### Configurar el envío

1. Copiá `.env.example` a `.env` (está en `.gitignore`) y completá Twilio **o** Meta. También sirven variables de entorno.
2. **Sandbox de Twilio:** cada número que quiera recibir tiene que **unirse primero**, mandando `join <código>`
   al +1 415 523 8886 desde su WhatsApp (el código está en la consola de Twilio). Un número que no se unió no
   recibe nada. La unión vence después de un tiempo: si deja de llegar, hay que mandar el `join` otra vez.
3. **Meta:** con el número de prueba, agregá cada destinatario a la lista de números permitidos.
4. WhatsApp solo deja mandar **texto libre dentro de las 24 horas** desde el último mensaje del usuario. Fuera de
   esa ventana hacen falta **plantillas aprobadas**, que esta versión todavía no usa.

La configuración se guarda en `datos/notificaciones/config.json` (fuera de git). En el repo solo está
`config.ejemplo.json`, con números ficticios. Privacidad: ver [docs/seguridad.md](docs/seguridad.md#privacidad-de-los-números).

### Snapshots

Un snapshot es una "foto" de los datos en un momento. La app y la consola trabajan sobre esa foto, así se
puede repetir el análisis sin volver a llamar al MCP ni a la web. Siempre con **fecha y hora de Buenos Aires**
en el nombre y en el contenido.

| Módulo | Carpeta | Contenido | Prompt para sacarlo |
|---|---|---|---|
| Gestor de liquidez | `datos/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | saldo, tasas de caución, FCI e historia de cuotapartes | [prompts/gestor_liquidez.md](prompts/gestor_liquidez.md) |
| Radar de noticias | `datos/noticias/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | cartera, eventos corporativos y noticias clasificadas | [prompts/radar_noticias.md](prompts/radar_noticias.md) (en una sesión nueva) |
| Análisis de balances | `datos/balances/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | precios de IOL, dólar CCL, balances de EDGAR y analítica de bonos | [prompts/analisis_balances.md](prompts/analisis_balances.md) |
| Resumen (precios) | `datos/precios/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | cierres diarios de 30 días de cada tenencia | [prompts/precios.md](prompts/precios.md) |

```
datos/snapshot_2026-12-12_13h25.json
{ "fecha": "2026-12-12", "hora": "13:25", "nota": "...", "get_balance": {...},
  "get_caucion_rates": [...], "get_fci_funds": [...], "historias_fci": {...} }

datos/noticias/snapshot_2026-12-12_13h15.json
{ "fecha": "2026-12-12", "hora": "13:15", "nota": "...", "cartera": [...],
  "get_next_corporate_events": {...}, "eventos_web": [...],
  "noticias": [{ "tickers": ["NVDA"], "fecha": "2026-12-08", "titulo": "...", "resumen": "...",
                 "url": "https://...", "fuente": "...", "impacto": "negativo", "intensidad": 3 }] }

datos/balances/snapshot_2026-12-12_14h12.json
{ "fecha": "2026-12-12", "hora": "14:12", "nota": "...", "tipo_cambio": { "ccl": 1823.7, ... },
  "cartera": [{ "ticker": "AAPL", "cantidad": 40 }, ...],
  "empresas": [{ "ticker": "AAPL", "tipo": "cedear", "precio_local_ars": 29854.1, "cedears_por_accion": 20,
                 "exterior": { "mercado": "NASDAQ", "precio_usd": 339.57, "acciones_por_unidad": 1 },
                 "balance": { "fuente": "SEC EDGAR 10-K", "accn": "...", "moneda": "USD", "cierre": "2026-09-26",
                              "acciones": 14594180000, "actual": { "ingresos": ..., "resultado_neto": ...,
                              "patrimonio_neto": ..., "pasivo": ..., "activo": ... }, "anterior": {...} } }],
  "bonos": [{ "ticker": "AL30", "get_fixed_income_analytics": { "tir": 0.1626, ... } }] }
```

Cada página lista sus snapshots del más nuevo al más viejo y abre el más nuevo.

> **Saldo del simulador de IOL:** desde el 12/12/2026 13:25 la cuenta usa el simulador de IOL (solo se
> accede por MCP/API). `get_balance` devuelve **$10.000.000 y USD 10.000** disponibles en T0, y la caución
> tiene tasa (20% TNA en el simulador). El snapshot `datos/snapshot_2026-12-12_13h25.json` tiene esos datos y
> la app lo abre por defecto con el saldo real activado. Ojo: con el **tope por operación** de $5.000.000 que
> viene por defecto, el gestor propone invertir $5.000.000; subí el tope en la barra lateral para usar todo el
> saldo libre. El snapshot de las 12:23 (saldo en $0, sábado sin tasa de caución) queda como ejemplo.

> **Cartera de ejemplo:** la cuenta de IOL de la hackatón no tiene posiciones (`get_portfolio` devuelve
> `positions: []`). El radar y el análisis de balances usan 8 activos reales (GGAL, YPFD, PAMP, AL30 y los CEDEARs MELI,
> AAPL, NVDA y KO) con precios reales de `get_asset_quote` y cantidades inventadas. Las noticias son reales y tienen link.

## Uso por consola y tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m liquidez.cli datos/snapshot_2026-12-12_13h25.json --reserva 1000000          # saldo real del simulador
python -m liquidez.cli datos/snapshot_2026-12-12_12h23.json --monto 1000000 --reserva 0 # saldo simulado
python -m noticias.buscar datos/noticias/snapshot_2026-12-12_15h30.json             # busca noticias (RSS + lista blanca)
python -m noticias.cli datos/noticias/snapshot_2026-12-12_15h30.json --vida-media 14
python -m balances.cli datos/balances/snapshot_2026-12-12_14h12.json
```

## Estructura

```
app.py                  menú de la app (arma las cinco páginas)
paginas/resumen.py      página de inicio: resumen de la cartera
paginas/liquidez.py     página del gestor de liquidez
paginas/radar.py        página del radar de noticias
paginas/balances.py     página del análisis de balances
paginas/notificaciones.py  página de notificaciones por WhatsApp
liquidez/               regla de decisión, fórmulas de rendimiento y CLI del gestor
noticias/               puntajes, alertas, agenda, controles de seguridad y CLI del radar
balances/               ratios, controles de conversión y moneda, y CLI del análisis de balances
resumen/                puntaje por tenencia (noticias + balance + precio) y alertas
notificaciones/         alertas que piden una acción, números y preferencias, envío (Twilio / Meta / demo) y anti-spam
datos/                  snapshots del gestor;  datos/noticias/: del radar;  datos/balances/: de balances;  datos/precios/: del resumen
prompts/                prompts para sacar snapshots con Claude
docs/                   diseño, seguridad e imágenes
tests/                  tests de los módulos, del resumen y de las notificaciones
.env.example            variables para el envío por WhatsApp (copiar a .env)
```

## Documentación

- [docs/diseno.md](docs/diseno.md): fórmulas y regla de decisión del gestor de liquidez.
- [docs/seguridad.md](docs/seguridad.md): modo de acceso, límites, sesiones separadas, prompt injection y privacidad de los números de WhatsApp.
- [noticias/README.md](noticias/README.md): fórmulas, controles y limitaciones del radar.
- [balances/README.md](balances/README.md): fuentes, fórmulas, controles y limitaciones del análisis de balances.
- [prompts/gestor_liquidez.md](prompts/gestor_liquidez.md): prompt para sacar un snapshot y correr el gestor con Claude.
- [prompts/radar_noticias.md](prompts/radar_noticias.md): prompt para sacar un snapshot del radar (en una sesión separada).
- [prompts/analisis_balances.md](prompts/analisis_balances.md): prompt para sacar un snapshot de balances.
