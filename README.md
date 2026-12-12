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

## Uso rápido: app web

```bash
pip install -r requirements.txt
streamlit run app.py
```

Se abre en el navegador (http://localhost:8501). Desde la barra lateral elegís el snapshot, el saldo,
la reserva mínima y las reglas. La app muestra la propuesta, la tabla comparativa, gráficos de TNA y
de cuotaparte, y cuánto ganás en N días.

![Front del gestor](docs/img/front.png)

## Uso por consola y tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m liquidez.cli datos/snapshot_2026-12-12_12h23.json --monto 1000000 --reserva 0
```

## Documentación

- [docs/diseno.md](docs/diseno.md): fórmulas y regla de decisión.
- [docs/seguridad.md](docs/seguridad.md): modo de acceso, límites y prompt injection.
- [prompts/gestor_liquidez.md](prompts/gestor_liquidez.md): prompt para correr el gestor con Claude.
