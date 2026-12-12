# MCP IOL: asistente de inversiones

Proyecto que usa Claude con el **MCP de InvertirOnline (IOL)** para ayudar a manejar una cartera.
Tiene 3 módulos:

| Módulo | Qué hace | Fuente de datos | Estado |
|---|---|---|---|
| `liquidez/` | Propone dónde poner la plata quieta: caución o FCI money market | Solo MCP IOL | ✅ v0.1 |
| `noticias/` | Radar de noticias: qué noticia le pega más a tu cartera | MCP IOL + web | ✅ v0.1 |
| `balances/` | Análisis de estados contables y ratios | MCP IOL + CNV / SEC EDGAR | 🔜 |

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
    C1 -->|snapshot JSON| L[liquidez/]
    C2 -->|snapshot JSON| N[noticias/]
    L --> APP[App Streamlit]
    N --> APP
    C1 -.solo lectura.-> B[(CNV / SEC EDGAR)]
```

El patrón es el mismo en los dos módulos: **Claude junta los datos** con el MCP de IOL (y la web, en el radar)
y guarda un **snapshot JSON**; el **código Python procesa** ese snapshot y se testea. El código no opera:
el gestor propone y dice con qué herramienta validar; el radar solo dice qué leer primero.

Los dos módulos corren en **sesiones de Claude separadas**. El radar lee texto de la web, que puede traer un
prompt injection, así que nunca comparte sesión con el agente que valida operaciones
(ver [docs/seguridad.md](docs/seguridad.md)).

## App web

La app tiene dos páginas, en el menú de la izquierda: **Gestor de liquidez** y **Radar de noticias**.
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

**Cómo se buscan las noticias:** búsqueda abierta pero filtrada por una **lista blanca** de fuentes.
`python -m noticias.buscar` arma una consulta por tenencia (ticker + nombre), baja los RSS de Google Noticias
(y los 8-K de la SEC para CEDEARs), deja solo medios de [`noticias/lista_blanca.json`](noticias/lista_blanca.json)
(Ámbito, Infobae, El Cronista, La Nación, Reuters, Bloomberg, CNBC, CNV, BYMA, SEC y otros), junta la misma
noticia publicada en varios medios y guarda las candidatas. Después Claude elige las relevantes y las clasifica.
En la prueba del 12/12, de 724 notas quedaron 139 de la lista, 129 sin duplicados y Claude eligió 22.

- **Barra lateral:** elegís el snapshot del radar o subís uno, la vida media de una noticia (cuántos días
  tarda en pesar la mitad), cuándo hay alerta (puntaje mínimo y peso mínimo del activo) y si cuentan las
  fuentes fuera de la lista blanca (por defecto, no).
- **Cómo se buscaron estas noticias:** el embudo de la búsqueda (leídas → en la lista → sin duplicados → elegidas).
- **Resumen:** índice de la cartera (de −1 a +1) con un termómetro, activos en alerta, cantidad de noticias
  y de eventos próximos. Arriba, un aviso de seguridad y la nota del snapshot (por ejemplo, que la cartera es de ejemplo).
- **Impacto en la cartera por activo:** barra = puntaje × peso. Rojo es negativo, verde positivo.
- **Mapa de riesgo:** peso en la cartera contra puntaje de noticias. La zona roja es la zona de alerta.
- **Tabla por activo**, **línea de tiempo** de noticias (los puntos viejos se ven más transparentes porque pesan menos)
  y la **lista de noticias** con filtros, resumen, link, en qué otros medios salió y avisos ("conviene leerla",
  "posible prompt injection" o "fuente fuera de la lista blanca").
- **Agenda de eventos corporativos** de los próximos 30 días y las **fórmulas** en LaTeX.

Detalle de las fórmulas y los controles en [noticias/README.md](noticias/README.md).

### Snapshots

Un snapshot es una "foto" de los datos en un momento. La app y la consola trabajan sobre esa foto, así se
puede repetir el análisis sin volver a llamar al MCP ni a la web. Siempre con **fecha y hora de Buenos Aires**
en el nombre y en el contenido.

| Módulo | Carpeta | Contenido | Prompt para sacarlo |
|---|---|---|---|
| Gestor de liquidez | `datos/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | saldo, tasas de caución, FCI e historia de cuotapartes | [prompts/gestor_liquidez.md](prompts/gestor_liquidez.md) |
| Radar de noticias | `datos/noticias/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` | cartera, eventos corporativos y noticias clasificadas | [prompts/radar_noticias.md](prompts/radar_noticias.md) (en una sesión nueva) |

```
datos/snapshot_2026-12-12_13h25.json
{ "fecha": "2026-12-12", "hora": "13:25", "nota": "...", "get_balance": {...},
  "get_caucion_rates": [...], "get_fci_funds": [...], "historias_fci": {...} }

datos/noticias/snapshot_2026-12-12_13h15.json
{ "fecha": "2026-12-12", "hora": "13:15", "nota": "...", "cartera": [...],
  "get_next_corporate_events": {...}, "eventos_web": [...],
  "noticias": [{ "tickers": ["NVDA"], "fecha": "2026-12-08", "titulo": "...", "resumen": "...",
                 "url": "https://...", "fuente": "...", "impacto": "negativo", "intensidad": 3 }] }
```

Cada página lista sus snapshots del más nuevo al más viejo y abre el más nuevo.

> **Saldo del simulador de IOL:** desde el 12/12/2026 13:25 la cuenta usa el simulador de IOL (solo se
> accede por MCP/API). `get_balance` devuelve **$10.000.000 y USD 10.000** disponibles en T0, y la caución
> tiene tasa (20% TNA en el simulador). El snapshot `datos/snapshot_2026-12-12_13h25.json` tiene esos datos y
> la app lo abre por defecto con el saldo real activado. Ojo: con el **tope por operación** de $5.000.000 que
> viene por defecto, el gestor propone invertir $5.000.000; subí el tope en la barra lateral para usar todo el
> saldo libre. El snapshot de las 12:23 (saldo en $0, sábado sin tasa de caución) queda como ejemplo.

> **Cartera de ejemplo:** la cuenta de IOL de la hackatón no tiene posiciones (`get_portfolio` devuelve
> `positions: []`). El snapshot del radar usa 8 activos reales (GGAL, YPFD, PAMP, AL30 y los CEDEARs MELI,
> AAPL, NVDA y KO) con precios reales de `get_asset_quote` y cantidades inventadas. Las noticias son reales y tienen link.

## Uso por consola y tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m liquidez.cli datos/snapshot_2026-12-12_13h25.json --reserva 1000000          # saldo real del simulador
python -m liquidez.cli datos/snapshot_2026-12-12_12h23.json --monto 1000000 --reserva 0 # saldo simulado
python -m noticias.buscar datos/noticias/snapshot_2026-12-12_14h26.json             # busca noticias (RSS + lista blanca)
python -m noticias.cli datos/noticias/snapshot_2026-12-12_14h26.json --vida-media 14
```

## Estructura

```
app.py                  menú de la app (arma las dos páginas)
paginas/liquidez.py     página del gestor de liquidez
paginas/radar.py        página del radar de noticias
liquidez/               regla de decisión, fórmulas de rendimiento y CLI del gestor
noticias/               puntajes, alertas, agenda, controles de seguridad y CLI del radar
datos/                  snapshots del gestor;  datos/noticias/: snapshots del radar
prompts/                prompts para sacar snapshots con Claude
docs/                   diseño, seguridad e imágenes
tests/                  tests de los dos módulos
```

## Documentación

- [docs/diseno.md](docs/diseno.md): fórmulas y regla de decisión del gestor de liquidez.
- [docs/seguridad.md](docs/seguridad.md): modo de acceso, límites, sesiones separadas y prompt injection.
- [noticias/README.md](noticias/README.md): fórmulas, controles y limitaciones del radar.
- [prompts/gestor_liquidez.md](prompts/gestor_liquidez.md): prompt para sacar un snapshot y correr el gestor con Claude.
- [prompts/radar_noticias.md](prompts/radar_noticias.md): prompt para sacar un snapshot del radar (en una sesión separada).
