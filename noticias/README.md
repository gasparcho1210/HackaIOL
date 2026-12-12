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
2. Claude busca noticias en la web, les pone **impacto** (positivo / neutro / negativo) e **intensidad** (1 a 3)
   y guarda un snapshot en `datos/noticias/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json` (hora de Buenos Aires).
3. El código de `noticias/radar.py` calcula los puntajes, las alertas y la agenda. No llama a ninguna API.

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
| Texto escapado | Títulos y resúmenes se muestran como texto plano: sin links, imágenes, HTML ni fórmulas ocultas. |
| Links | Solo se muestran links `https`. |
| Tickers fuera de cartera | Se ignoran con un aviso. |

## Uso

```bash
python -m noticias.cli datos/noticias/snapshot_2026-12-12_13h15.json --vida-media 14
```

Para sacar un snapshot nuevo usá el prompt de [prompts/radar_noticias.md](../prompts/radar_noticias.md).

## Limitaciones

- La cuenta de IOL usada en la hackatón no tiene posiciones: el snapshot usa una **cartera de ejemplo**
  con tickers y precios reales (`get_asset_quote`) y cantidades inventadas.
- `get_next_corporate_events` devolvió `null` para todos los tickers probados. El dividendo de KO sale del
  comunicado oficial de Coca-Cola.
- El impacto lo decide Claude leyendo la nota. Es una opinión, no un dato: por eso cada noticia tiene su link.
- Una noticia macro (por ejemplo, riesgo país) solo cuenta para los tickers que Claude le asigna.
