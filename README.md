# MCP IOL: asistente de inversiones

Proyecto que usa Claude con el **MCP de InvertirOnline (IOL)** para ayudar a manejar una cartera.
Tiene 3 módulos:

| Módulo | Qué hace | Fuente de datos | Estado |
|---|---|---|---|
| `liquidez/` | Propone dónde poner la plata quieta: caución o FCI money market | Solo MCP IOL | ✅ v0.1 |
| `noticias/` | Radar de noticias sobre las tenencias | MCP IOL + web | 🔜 |
| `balances/` | Análisis de estados contables y ratios | MCP IOL + CNV / SEC EDGAR | 🔜 |

## Arquitectura

```mermaid
flowchart LR
    U[Usuario] -->|pregunta / confirma| C[Claude]
    C -->|herramientas MCP| IOL[(MCP IOL)]
    C -->|snapshot JSON| L[liquidez/ gestor]
    L -->|propuesta| C
    C -.solo lectura.-> W[(Web: noticias)]
    C -.solo lectura.-> B[(CNV / SEC EDGAR)]
```

Claude llama a las herramientas del MCP (`get_balance`, `get_caucion_rates`, `get_fci_funds`,
`get_price_history`), arma un snapshot JSON y el código de `liquidez/` decide. El código no opera:
solo propone y dice qué herramienta de validación usar.

## App web: Gestor de liquidez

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

### Qué muestra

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
  el slider mueve una línea punteada sobre el día elegido y muestra cuánto ganás con la propuesta
  ese día. Solo grafica opciones a las que el monto llega.
- Si el JSON subido está mal armado, la app muestra un mensaje claro en vez de un error técnico.

![Front del gestor](docs/img/front.jpg)

### Snapshots

Un snapshot es una "foto" de los datos del MCP de IOL en un momento: saldo, tasas de caución, lista de
FCI y la historia de sus cuotapartes. La app y la consola trabajan sobre esa foto, así se puede
repetir el análisis sin volver a llamar al MCP.

Se guardan en `datos/` con **fecha y hora de Buenos Aires** en el nombre y en el contenido:

```
datos/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json      ej. datos/snapshot_2026-12-12_15h40.json
{ "fecha": "2026-12-12", "hora": "15:40", "nota": "...", "get_balance": {...},
  "get_caucion_rates": [...], "get_fci_funds": [...], "historias_fci": {...} }
```

Para sacar uno nuevo, pedile a Claude el prompt de
[prompts/gestor_liquidez.md](prompts/gestor_liquidez.md). La app lista los snapshots de `datos/`
del más nuevo al más viejo.

## Uso por consola y tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m liquidez.cli datos/snapshot_2026-12-12_12h23.json --monto 1000000 --reserva 0
```

## Documentación

- [docs/diseno.md](docs/diseno.md): fórmulas y regla de decisión.
- [docs/seguridad.md](docs/seguridad.md): modo de acceso, límites y prompt injection.
- [prompts/gestor_liquidez.md](prompts/gestor_liquidez.md): prompt para sacar un snapshot y correr el gestor con Claude.
