# Radar de noticias de la cartera

Junta las noticias de los activos de la cartera, las clasifica por impacto y las pondera por el peso
de cada activo. Responde a la pregunta: **¿qué noticia de esta semana le pega más a mi cartera?**

**Siempre en solo lectura y en una sesión de Claude separada del gestor de liquidez** (ver
[docs/seguridad.md](../docs/seguridad.md)).

## Cómo funciona

```mermaid
flowchart LR
    subgraph S2["Sesión de Claude del radar (solo lectura)"]
        P[get_portfolio] --> C[Claude]
        E[get_next_corporate_events] --> C
        W[("Web: Ámbito, Infobae, Cronista,<br/>CNV, BYMA, medios de EE.UU.")] -.texto no confiable.-> C
    end
    C -->|snapshot JSON| R[noticias/radar.py]
    R --> A[App: página Radar de noticias]
```

1. Claude toma los tickers de `get_portfolio` y los eventos de `get_next_corporate_events`.
2. `python -m noticias.buscar` busca las noticias **automáticamente** (ver abajo) y guarda las candidatas.
3. Claude elige las relevantes, les pone **impacto** (positivo / neutro / negativo) e **intensidad** (1 a 3)
   y guarda un snapshot en `datos/noticias/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` (hora de Buenos Aires).
4. El código de `noticias/radar.py` calcula los puntajes, las alertas y la agenda. No llama a ninguna API.

## Cómo se buscan las noticias

No se busca "en cualquier lado" ni solo en una lista fija de diarios: es una **búsqueda abierta, filtrada
por una lista blanca de fuentes**. Así se encuentra casi todo, pero solo entra lo que publican medios confiables.

```mermaid
flowchart LR
    A["1. Consulta por tenencia<br/>ticker + nombre"] --> B["2. RSS<br/>Google Noticias + 8-K SEC"]
    B --> C{"3. ¿Medio en la<br/>lista blanca?"}
    C -- No --> X[Se descarta]
    C -- Sí --> D["4. Sacar duplicados<br/>y notas viejas"]
    D --> E["5. Claude elige<br/>y clasifica"]
    E --> F[(snapshot JSON)]
```

| Paso | Qué hace | Dónde |
|---|---|---|
| 1. Consulta | Una por tenencia, con ticker y nombre: `"GGAL" OR "Grupo Galicia"`. CEDEARs en la edición de EE.UU. (inglés); el resto en la argentina. | `fuentes.CONSULTAS`, `consulta_para` |
| 2. Fuentes | RSS de Google Noticias de los últimos 30 días. Para CEDEARs, también los **8-K** (hechos relevantes) de la SEC. | `url_google_news`, `url_sec_8k` |
| 3. Lista blanca | Solo quedan medios de [`lista_blanca.json`](lista_blanca.json): Ámbito, Infobae, El Cronista, La Nación, Clarín, iProfesional, Bloomberg Línea, Forbes Argentina; Reuters, Bloomberg, CNBC, WSJ, MarketWatch, Barron's, AP; y fuentes oficiales (CNV, BYMA, SEC y las páginas de prensa e inversores de cada empresa). Se compara el dominio exacto o un subdominio. | `en_lista_blanca` |
| 4. Duplicados | La misma noticia en varios medios cuenta una vez. Gana la fuente oficial y, si no hay, la que la publicó primero; el resto queda en `otras_fuentes`. | `filtrar_y_deduplicar` |
| 5. Clasificación | Claude elige las relevantes y les pone impacto, intensidad y resumen. | [prompt](../prompts/radar_noticias.md) |

**Cuándo dos notas son la misma.** Se comparan las palabras de los títulos, sin acentos, sin palabras vacías
y sin las palabras de la búsqueda (todas las notas de AL30 dicen "riesgo país"). Son la misma noticia si:

$$\frac{|A \cap B|}{\min(|A|, |B|)} \ge 0{,}6 \quad\text{y}\quad |A \cap B| \ge 3$$

y además salen con 1 día o menos de diferencia y de medios distintos.

**Resultado real (12/12/2026, cartera de ejemplo):** de 724 notas de los RSS, 585 eran de medios fuera de la lista
(Yahoo, Motley Fool, TradingView, blogs y diarios chicos). Quedaron 139, se juntaron 10 duplicadas y Claude
eligió 22. Por ejemplo, "Pampa construirá un data center para IA" salió en Infobae, iProfesional, La Nación,
Clarín y Bloomberg Línea, y quedó como una sola noticia.

```bash
python -m noticias.buscar datos/noticias/snapshot_2026-12-12_14h26.json --dias 30 --max-por-ticker 8
# Con los 8-K de la SEC (la SEC pide un nombre y un mail de contacto):
SEC_USER_AGENT="radar-noticias tu_mail@ejemplo.com" python -m noticias.buscar datos/noticias/snapshot_2026-12-12_14h26.json
```

Para sumar o sacar un medio, editá `noticias/lista_blanca.json`. En la app, el interruptor
"Contar fuentes fuera de la lista blanca" permite ver qué pasa si cuentan (por defecto no cuentan).

## Fórmulas

Señal de una noticia $i$:

$$s_i = \text{signo}_i \cdot \frac{\text{intensidad}_i}{3}, \qquad \text{signo}_i \in \{-1, 0, +1\}$$

Peso por antigüedad, con vida media $T_{1/2}$ (14 días por defecto):

$$f_i = 2^{-\,\text{edad}_i / T_{1/2}}$$

Puntaje del activo $t$, limitado a $[-1, 1]$:

$$S_t = \min\left(1,\ \max\left(-1,\ \sum_{i \in t} s_i f_i\right)\right)$$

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
| Lista blanca | Las noticias de medios fuera de `lista_blanca.json` se marcan y **no cuentan** para el puntaje (salvo que lo elijas en la app). |
| XML seguro | Los RSS se leen con `defusedxml`, que rechaza XML armado para colgar el programa. Solo https, con tiempo y tamaño máximos. |
| Texto escapado | Títulos y resúmenes se muestran como texto plano: sin links, imágenes, HTML ni fórmulas ocultas. |
| Links | Solo se muestran links `https`. |
| Tickers fuera de cartera | Se ignoran con un aviso. |

## Uso

```bash
python -m noticias.cli datos/noticias/snapshot_2026-12-12_14h26.json --vida-media 14
```

Para sacar un snapshot nuevo usá el prompt de [prompts/radar_noticias.md](../prompts/radar_noticias.md).

## Limitaciones

- La cuenta de IOL usada en la hackatón no tiene posiciones: el snapshot usa una **cartera de ejemplo**
  con tickers y precios reales (`get_asset_quote`) y cantidades inventadas.
- `get_next_corporate_events` devolvió `null` para todos los tickers probados. El dividendo de KO sale del
  comunicado oficial de Coca-Cola.
- En el snapshot de las 14:26 Claude clasificó leyendo el **título**, no el artículo completo (los links de
  Google Noticias redirigen). Para una decisión importante, abrí la nota.
- No encontré un RSS público de hechos relevantes de la CNV ni de BYMA: por ahora entran solo si Google
  Noticias los indexa.
- Google Noticias permite usar sus RSS solo para lectura personal y no comercial. Para un producto hay que
  usar una API de noticias con licencia.
- El snapshot de las 13:15 se armó antes de la lista blanca, con búsqueda abierta: 4 de sus noticias son de
  fuentes fuera de la lista y por eso no cuentan.
- El impacto lo decide Claude leyendo la nota. Es una opinión, no un dato: por eso cada noticia tiene su link.
- Una noticia macro (por ejemplo, riesgo país) solo cuenta para los tickers que Claude le asigna.
