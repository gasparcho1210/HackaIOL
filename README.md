# MCP IOL: asistente de inversiones

Proyecto que usa Claude con el **MCP de InvertirOnline (IOL)** para ayudar a manejar una cartera.
Claude junta los datos, el código Python los procesa y una app web los muestra. **El código no opera:** propone,
avisa y dice con qué herramienta validar.

![Resumen de cartera](docs/img/resumen.jpg)

## Qué hace

| Sección | Qué hace | Doc |
|---|---|---|
| Resumen de cartera | Puntaje por tenencia (noticias + balance + precio) y alertas: qué mirar primero | [resumen](docs/modulos/resumen.md) |
| Gestor de liquidez | Propone dónde poner la plata quieta: caución o FCI money market | [liquidez](docs/modulos/liquidez.md) |
| Radar de noticias | Qué noticia le pega más a tu cartera, con fuentes por niveles | [noticias](docs/modulos/noticias.md) |
| Análisis de balances | Márgenes, ROE, deuda, P/E y P/VL de cada tenencia | [balances](docs/modulos/balances.md) |
| Notificaciones | Avisos por WhatsApp o Telegram de lo que pide una acción | [notificaciones](docs/modulos/notificaciones.md) |
| Operar con el agente | Pedirle órdenes a Claude con el MCP: manuales, recomendadas (con link a su sección) o en modo autónomo (apagado) | [operaciones](docs/modulos/operaciones.md) |

## Correrlo en 5 minutos

Hace falta Python 3.10 o más nuevo (probado con 3.12).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/streamlit run app.py                   # Windows: .venv\Scripts\python -m streamlit run app.py
```

Se abre en el navegador en http://localhost:8501. Los snapshots del 12/12/2026 ya están en el repo, así que
la app muestra datos sin configurar nada.

> **Windows en ARM (Snapdragon, etc.):** usá el Python **x64** de python.org, no el ARM64.
> Streamlit necesita `pyarrow`, que no publica paquetes para Windows ARM64 y no se puede compilar
> sin herramientas extra. El Python x64 corre emulado sin problemas.

Tests:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Documentación

| Doc | Qué tiene |
|---|---|
| [Arquitectura](docs/arquitectura.md) | Diagrama Claude ↔ MCP IOL ↔ APIs ↔ app, sesiones separadas, estructura del repo y cómo documentar un cambio |
| [Seguridad](docs/seguridad.md) | Solo lectura, confirmaciones, prompt injection, claves y privacidad de los números |
| [Módulos](docs/modulos/) | Un archivo por sección: fórmulas, controles, uso por consola y limitaciones |
| [Snapshots](docs/snapshots.md) | Formato de cada snapshot y cómo sacar uno nuevo |
| [Demo](docs/demo.md) | Guion de 3 minutos para la evaluación |
| [Prompts](prompts/) | Prompts para sacar snapshots con Claude |
