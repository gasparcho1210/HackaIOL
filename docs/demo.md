# Guion de la demo (3 minutos)

Guion para mostrar el proyecto a los evaluadores. Antes de empezar, abrí la app (`streamlit run app.py`)
con los snapshots del 12/12/2026, que ya están en el repo.

| Tiempo | Qué mostrar | Qué decir |
|---|---|---|
| 0:00 – 0:20 | README y [diagrama de arquitectura](arquitectura.md) | "Claude junta los datos con el MCP de IOL, guarda una foto (snapshot) y el código Python la procesa. El código nunca opera." |
| 0:20 – 0:50 | **Resumen de cartera** | "Un puntaje de −1 a +1 por tenencia, con noticias, balance y precio. Hoy hay 3 alertas: NVDA cayó 18%, MELI tiene una noticia mala y el precio de YPFD no cuadra." |
| 0:50 – 1:20 | **Gestor de liquidez** | "Hay $10.000.000 quietos. El gestor compara caución y FCI money market y propone uno. Dice con qué herramienta validar antes de operar." Mover el slider de días. |
| 1:20 – 1:50 | **Radar de noticias** | "Solo entran fuentes de una lista blanca por niveles. La SEC pesa más que un blog. El radar corre en una sesión separada para cortar un prompt injection." |
| 1:50 – 2:20 | **Análisis de balances** | "Ratios de cada empresa con el último balance de la SEC. El control de precio detectó que YPFD está mal en el simulador (−90%)." |
| 2:20 – 2:45 | **Notificaciones** | "Solo se avisa lo que pide una acción. Sin credenciales queda en modo demo y no sale nada a internet." Mostrar la vista previa. |
| 2:45 – 3:00 | [Seguridad](seguridad.md) | "MCP en solo lectura, sesiones separadas, validar antes de operar y números de WhatsApp fuera del repo." |

## Si sobra tiempo

- Correr los tests: `python -m pytest -q`.
- Mostrar un prompt de [prompts/](../prompts/) y cómo genera un snapshot nuevo ([snapshots.md](snapshots.md)).

## Si algo falla

- **La app no abre en Windows ARM:** usar el Python x64 (ver el README).
- **No hay tasa de caución:** es fin de semana. Activar "simular tasa" en la barra lateral del gestor.
