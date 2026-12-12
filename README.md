# MCP IOL: asistente de inversiones

Proyecto que usa Claude con el **MCP de InvertirOnline (IOL)** para ayudar a manejar una cartera.
Claude junta los datos, el código Python los procesa y una app web los muestra. **Los análisis no operan:** proponen
y avisan. La única sección que puede terminar en una orden real es *Operar con el agente*, y ejecuta solo lo que
confirmás, orden por orden.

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

## Abrir la app en 3 pasos

| | Windows | Mac / Linux |
|---|---|---|
| 1. Instalar Python | [Python 3.12 **x64**](https://www.python.org/downloads/windows/) ("Windows installer (64-bit)"). En una compu ARM (Snapdragon) también va el **x64**, no el ARM64. | Python 3.10 o más nuevo (`python3 --version`). |
| 2. Bajar el proyecto | `git clone` o *Code → Download ZIP* y descomprimir. | Igual. |
| 3. Abrir la app | Doble clic en **`iniciar.bat`**. | `./iniciar.sh` en una terminal. |

El script hace todo solo y te dice qué encontró:

```mermaid
flowchart LR
    A[Busca Python x64<br/>3.10 o más nuevo] --> B[Crea o reusa .venv]
    B --> C{¿Cambió<br/>requirements.txt?}
    C -- sí --> D[pip install]
    C -- no --> E
    D --> E[Revisa .env<br/>y Claude Code]
    E --> F[Abre Streamlit en<br/>localhost:8501]
    F --> G[Abre el navegador]
```

- **La primera vez tarda unos minutos** (instala los paquetes). Después arranca en segundos.
- **Para cerrar la app**, cerrá la ventana negra (o `Ctrl+C`).
- **Acceso directo en el escritorio (Windows):** doble clic en `scripts\crear_acceso_directo.bat`.
- **Sin `.env`**, el script crea uno vacío: la app anda igual y las notificaciones quedan en modo demo.
- **Sin Claude Code**, la app anda con los snapshots del repo; *Operar con el agente* da el prompt para copiar.
- La app escucha **solo en tu compu** (`localhost`): como puede mandar órdenes, no se abre a la red.
- Si Windows muestra *"Windows protegió su PC"* (pasa con archivos bajados en ZIP): *Más información → Ejecutar de todas formas*.
- Si algo se rompe: `iniciar.bat reinstalar` (o `./iniciar.sh reinstalar`) vuelve a instalar los paquetes.

> **¿Por qué Python x64 en Windows ARM?** Streamlit necesita `pyarrow`, que no publica paquetes para Windows
> ARM64. El Python x64 corre emulado sin problemas. Si `iniciar.bat` encuentra un `.venv` hecho con Python
> ARM64, lo aparta (`.venv.viejo-…`) y crea uno nuevo con el x64.

<details>
<summary>A mano, sin los scripts</summary>

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/streamlit run app.py --server.address localhost   # Windows: .venv\Scripts\python -m streamlit run app.py --server.address localhost
```

Se abre en http://localhost:8501. Los snapshots del 12/12/2026 ya están en el repo, así que la app muestra
datos sin configurar nada.
</details>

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
