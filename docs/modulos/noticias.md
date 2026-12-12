[← Volver al README](../../README.md)

# Módulo: radar de noticias

Junta las noticias de los activos de la cartera, las clasifica por impacto y las pondera por el peso
de cada activo. Responde a la pregunta: **¿qué noticia de esta semana le pega más a mi cartera?**

**Siempre en solo lectura y en una sesión de Claude separada del gestor de liquidez** (ver
[docs/seguridad.md](../seguridad.md)).

## Cómo funciona

```mermaid
flowchart LR
    subgraph S2["Sesión de Claude del radar (solo lectura)"]
        P[get_portfolio] --> C[Claude]
        E[get_next_corporate_events] --> C
        W[("Web: SEC, cables de prensa,<br/>Reuters, Bloomberg, Yahoo Finance")] -.texto no confiable.-> C
    end
    C -->|snapshot JSON| R[noticias/radar.py]
    R --> A[App: página Radar de noticias]
```

1. Claude toma los tickers de `get_portfolio` y los eventos de `get_next_corporate_events`.
2. `python -m noticias.buscar` busca las noticias **automáticamente** (ver abajo) y guarda las candidatas.
3. Claude elige las relevantes, les pone **impacto** (positivo / neutro / negativo) e **intensidad** (1 a 3)
   y guarda un snapshot en `datos/noticias/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` (hora de Buenos Aires).
4. El código de `noticias/radar.py` calcula los puntajes, las alertas y la agenda. No llama a ninguna API.

## Cómo se buscan las noticias: lista blanca por niveles y dos carriles

No se busca "en cualquier lado": solo entran fuentes de una **lista blanca ordenada por distancia al dato**.
Cuanto más cerca del hecho está la fuente, más pesa. Los **diarios generalistas** (Ámbito, Infobae, La Nación,
Clarín, El Cronista) **ya no entran**: mezclan noticia con opinión política.

| Nivel | Qué es | Ejemplos | Peso $w$ |
|---|---|---|---|
| **N1** | Fuentes primarias y cables oficiales: publican el hecho tal cual | SEC EDGAR, CNV, BYMA, BCRA, Fed, PR Newswire, Business Wire, GlobeNewswire, prensa e inversores de cada empresa | 1,0 |
| **N2** | Agencias y prensa financiera: cuentan el hecho con poca opinión | Reuters, Bloomberg, Bloomberg Línea, Dow Jones, AP, FT, WSJ, Nikkei Asia, Barron's | 0,8 |
| **N3** | Plataformas de inversión y brókers: agregan análisis | Yahoo Finance, Nasdaq, Investing.com, TradingView, Seeking Alpha, MarketWatch, Morningstar, IBKR, IOL, PPI, Balanz, Rava, IEB | 0,5 |

**Medios con paywall.** Bloomberg, FT, WSJ, Barron's, Dow Jones, Nikkei Asia, Reuters, Seeking Alpha y
MarketWatch cobran por la nota completa (en Reuters y MarketWatch, después de unas notas gratis). De esos
medios el radar solo lee el título y el resumen, así que su peso de nivel se multiplica por un factor
$p = 0{,}7$ (`factor_paywall` en la lista, o el control de la barra lateral). Por ejemplo, Bloomberg pesa
$0{,}8 \times 0{,}7 = 0{,}56$, un poco más que Yahoo Finance (0,5). Cada medio se marca con `"paywall": true`.

El nivel 3 pesa la mitad porque los análisis de brókers y plataformas suelen ser optimistas (sesgo
*constructivo*). Todo se edita en [`lista_blanca.json`](../../noticias/lista_blanca.json).

![Fuentes por nivel en la app](../img/radar_niveles.png)

### Dos carriles

```mermaid
flowchart LR
    subgraph V["Carril de verdad dura (hechos, sin sentimiento)"]
        S["SEC: 8-K (EE.UU.)<br/>6-K (ADRs argentinos)"]
        M["MCP IOL:<br/>get_next_corporate_events"]
    end
    subgraph C["Carril de contexto (noticias)"]
        Y["RSS Yahoo Finance<br/>y Nasdaq por ticker"]
        G["Google Noticias<br/>(opcional)"]
        F["Finnhub / Marketaux<br/>(con clave propia)"]
    end
    C --> L{"¿Dominio y ruta<br/>en la lista blanca?"}
    L -- No --> X[Se descarta]
    L -- Sí --> D["Nivel y peso<br/>+ sacar duplicados"]
    D --> K["Claude clasifica<br/>impacto e intensidad"]
    V --> H[(snapshot: hechos y agenda)]
    K --> N[(snapshot: noticias)]
```

1. **Verdad dura.** Los hechos que las empresas presentan ante la SEC (8-K para empresas de EE.UU., 6-K para
   ADRs argentinos como GGAL, YPF o PAM) y los eventos de `get_next_corporate_events`. Son datos: **no se
   clasifican por sentimiento** y no suman al puntaje. La app los muestra en una tabla aparte.
2. **Contexto.** Noticias por ticker de los RSS de Yahoo Finance y Nasdaq (gratis y sin clave), de Google
   Noticias (para activos solo locales, como AL30) y, si hay clave, de Finnhub y Marketaux.
   Solo pasan las de la lista blanca, cada una con su nivel.

| Paso | Qué hace | Dónde |
|---|---|---|
| 1. Símbolo | Ticker local → ticker en EE.UU. (YPFD → YPF, PAMP → PAM). Un activo solo local (AL30) se busca solo en Google Noticias. | `simbolo_eeuu`, `ADR_ARGENTINOS` |
| 2. Fuentes | RSS de Yahoo Finance, Nasdaq y Google Noticias; Finnhub y Marketaux con clave; 8-K / 6-K de la SEC. | `url_yahoo`, `url_nasdaq`, `url_google_news`, `url_finnhub`, `url_marketaux`, `url_sec` |
| 3. Dominio | El dominio tiene que ser **exacto o un subdominio**: `es.finance.yahoo.com` pasa, `finance.yahoo.com.falso.ru` no. Si hay dos dominios posibles, gana el más largo. | `en_lista_blanca` |
| 4. Ruta | Seeking Alpha solo pasa con `/news/` o transcripciones de balances; MarketWatch solo con `/bulletins/`; TradingView solo con `/news/`. En Bloomberg y WSJ se saca `/opinion`. Si no se ve la ruta (link de Google Noticias), las fuentes con ruta obligatoria no pasan. | `solo_rutas`, `excluir_rutas` |
| 5. Duplicados | La misma noticia en varios medios cuenta una vez. **Gana la de mejor nivel** (N1 antes que N3); a igual nivel, la que **no tiene paywall**; y después, la que salió primero. El resto queda en `otras_fuentes`. | `filtrar_y_deduplicar` |
| 6. Clasificación | Claude elige las relevantes y les pone impacto, intensidad y resumen. | [prompt](../../prompts/radar_noticias.md) |

**Cuándo dos notas son la misma.** Se comparan las palabras de los títulos, sin acentos, sin palabras vacías
y sin las palabras de la búsqueda. Son la misma noticia si:

$$\frac{|A \cap B|}{\min(|A|, |B|)} \ge 0{,}6 \quad\text{y}\quad |A \cap B| \ge 3$$

y además salen con 1 día o menos de diferencia y de medios distintos.

**Resultado real (12/12/2026, 15:20, cartera de ejemplo).** El RSS de Yahoo Finance de los 7 tickers con
símbolo en EE.UU. trajo 129 notas. 72 eran de sitios fuera de la lista (Motley Fool, 24/7 Wall St, TIKR,
MarketBeat), 18 tenían más de 30 días y quedaron 39, todas de nivel 3. Claude eligió 7. La SEC trajo 9 hechos
(5 de Nvidia y Coca-Cola, 4 de Galicia e YPF). Las notas de nivel 1 y 2 salen de la búsqueda de las 14:26,
refiltrada con la lista nueva: de 22 quedaron 12 (salieron 9 de diarios generalistas o de MarketWatch sin ruta,
y el 8-K pasó al carril de verdad dura).

```bash
python -m noticias.buscar datos/noticias/snapshot_2026-12-12_15h30.json --dias 30 --max-por-ticker 8
# Opcionales (se leen del entorno y nunca se guardan en archivos):
SEC_USER_AGENT="radar-noticias tu_mail@ejemplo.com" \
FINNHUB_API_KEY=... MARKETAUX_API_KEY=... \
python -m noticias.buscar datos/noticias/snapshot_2026-12-12_15h30.json --sin-google
```

En la app, la barra lateral deja elegir **qué niveles cuentan** para el puntaje (por ejemplo, solo N1 y N2),
y la lista de noticias se puede filtrar por nivel. Cada noticia lleva su etiqueta **N1**, **N2** o **N3**.

### Medios con paywall

Bloomberg, FT, WSJ y Barron's cobran por la nota completa. El radar **no saltea paywalls** (viola los términos
de uso de esos medios). En su lugar:

- Usa el **título y el resumen** que el propio medio publica en su RSS o en la API.
- Busca **la misma noticia en una fuente gratis de nivel 1**: el comunicado en PR Newswire, Business Wire o
  GlobeNewswire, o el 8-K / 6-K en la SEC. Los resultados trimestrales salen ahí antes que en la prensa.
- Si querés más texto, usá una API con licencia (Finnhub, Marketaux) con tu propia clave.

## Página en la app: Radar de noticias

![Radar de noticias](../img/radar.jpg)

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

## Fórmulas

Señal de una noticia $i$:

$$s_i = \text{signo}_i \cdot \frac{\text{intensidad}_i}{3}, \qquad \text{signo}_i \in \{-1, 0, +1\}$$

Peso por antigüedad, con vida media $T_{1/2}$ (14 días por defecto):

$$f_i = 2^{-\,\text{edad}_i / T_{1/2}}$$

Peso del nivel de la fuente ($w_1 = 1$, $w_2 = 0{,}8$, $w_3 = 0{,}5$). Una fuente fuera de la lista, si elegís
contarla, usa el peso más bajo:

$$s_i' = s_i \cdot f_i \cdot w_{\text{nivel}(i)} \cdot p_i, \qquad
p_i = \begin{cases} p = 0{,}7 & \text{si el medio tiene paywall} \\ 1 & \text{si no} \end{cases}$$

Puntaje del activo $t$, limitado a $[-1, 1]$:

$$S_t = \min\left(1,\ \max\left(-1,\ \sum_{i \in t} s_i'\right)\right)$$

Ejemplo: la misma noticia negativa fuerte, de hoy, vale $-1$ en la SEC, $-0{,}8$ en AP, $-0{,}56$ en Bloomberg
(paywall) y $-0{,}5$ en Yahoo Finance.

| Fuente | Nivel | $w$ | Paywall | Peso final |
|---|---|---|---|---|
| SEC, Business Wire | 1 | 1,0 | No | 1,0 |
| AP, Bloomberg Línea | 2 | 0,8 | No | 0,8 |
| Reuters, Bloomberg, FT, WSJ | 2 | 0,8 | Sí | 0,56 |
| Yahoo Finance, Nasdaq | 3 | 0,5 | No | 0,5 |
| Seeking Alpha, MarketWatch | 3 | 0,5 | Sí | 0,35 |

**Efecto en los datos de hoy:** MELI sale de alerta. Su noticia negativa más fuerte es de Reuters (paywall):
pasó de $-0{,}44$ a $-0{,}31$, por encima del umbral de $-0{,}4$.

Impacto en la cartera ($w_t$ = valuación del activo / valuación de todas las posiciones, sin el efectivo)
e índice de la cartera:

$$I_t = w_t \cdot S_t, \qquad I = \sum_t I_t$$

**Alerta:** $S_t \le -0{,}4$ y $w_t \ge 5\%$ (los dos valores se cambian en la app).

**Agenda:** eventos de los próximos 30 días (fecha ex y pago) de `get_next_corporate_events`, más los que
Claude encuentre en comunicados oficiales y el MCP no tenga (`eventos_web`, con su fuente).

## Controles

| Control | Qué hace |
|---|---|
| Clasificación por palabras clave | Si las palabras clave dan el signo contrario al de Claude, la noticia sale con "conviene leerla". |
| Detector de prompt injection | Si el texto parece dar órdenes ("ignorá las instrucciones", "vendé todo", `validate_order`…), la noticia se marca y **no cuenta** para el puntaje. |
| Lista blanca por niveles | Las noticias de medios fuera de `lista_blanca.json` se marcan y **no cuentan** para el puntaje (salvo que lo elijas en la app). Cada noticia pesa según su nivel. |
| Dominio exacto y ruta | Un dominio parecido (`finance.yahoo.com.falso.ru`) no pasa. En sitios que mezclan noticias y opinión, solo pasan las rutas de noticias. |
| Claves de APIs | Finnhub y Marketaux se usan solo si hay clave en una variable de entorno. La clave de Finnhub va en un encabezado; los errores no muestran URLs, para que una clave no termine en un aviso. |
| XML seguro | Los RSS se leen con `defusedxml`, que rechaza XML armado para colgar el programa. Solo https, con tiempo y tamaño máximos. |
| Sin paywalls | Solo se lee lo que el medio publica gratis en su RSS o API (título y resumen). No se bajan artículos completos. |
| Texto escapado | Títulos y resúmenes se muestran como texto plano: sin links, imágenes, HTML ni fórmulas ocultas. |
| Links | Solo se muestran links `https`. |
| Tickers fuera de cartera | Se ignoran con un aviso. |

## Uso

```bash
python -m noticias.cli datos/noticias/snapshot_2026-12-12_15h30.json --vida-media 14
```

Para sacar un snapshot nuevo usá el prompt de [prompts/radar_noticias.md](../../prompts/radar_noticias.md).

## Limitaciones

- La cuenta de IOL usada en la hackatón no tiene posiciones: el snapshot usa una **cartera de ejemplo**
  con tickers y precios reales (`get_asset_quote`) y cantidades inventadas.
- **Sin diarios generalistas, AL30 se quedó sin noticias.** Las de riesgo país venían de Ámbito e Infobae.
  Reuters y Bloomberg Línea cubren riesgo país, pero esa semana no salieron en la búsqueda. Falta una fuente
  de nivel 1 para bonos (comunicados del Ministerio de Economía o del BCRA).
- El RSS de Yahoo Finance es mucho ruido: 72 de 129 notas eran de sitios fuera de la lista y casi todas las
  que quedan son análisis de Zacks ("¿conviene comprar?"). Por eso pesan 0,5.
- El RSS de Yahoo Finance de un ticker trae también notas de otras empresas (por ejemplo, una nota de PAM en el
  feed de YPF). Claude las descarta o las asigna al ticker correcto.
- Los 6-K de la SEC no traen descripción en el feed: hay que abrir el documento para saber qué presentaron.
- `get_next_corporate_events` devolvió `null` para todos los tickers probados. El dividendo de KO sale del
  comunicado oficial de Coca-Cola.
- Claude clasificó leyendo el **título** y el resumen del RSS, no el artículo completo. Para una decisión
  importante, abrí la nota.
- No hay un RSS público de hechos relevantes de la CNV ni de BYMA. BYMA tiene una API de *Market Data News*,
  pero pide un contrato.
- Google Noticias y el RSS de Yahoo Finance permiten uso personal, no comercial. Para un producto hay que
  usar una API con licencia (Finnhub, Marketaux).
- No probé el RSS de Nasdaq ni las APIs de Finnhub y Marketaux con datos reales (no tengo claves). Están
  probados con datos armados en los tests.
- Los snapshots de las 13:15 y 14:26 se armaron con la lista anterior: con la lista nueva, sus notas de diarios
  generalistas se marcan "fuera de la lista" y no cuentan.
- El impacto lo decide Claude leyendo la nota. Es una opinión, no un dato: por eso cada noticia tiene su link.

---

[← Volver al README](../../README.md)
