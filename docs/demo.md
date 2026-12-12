[← Volver al README](../README.md)

# Guion de la demo (3 minutos)

Guion para mostrar el proyecto a los evaluadores. Antes de empezar, abrí la app (`streamlit run app.py`)
con los snapshots del 12/12/2026, que ya están en el repo.

| Tiempo | Qué mostrar | Qué decir |
|---|---|---|
| 0:00 – 0:15 | README y [diagrama de arquitectura](arquitectura.md) | "Claude junta los datos con el MCP de IOL, guarda una foto (snapshot) y el código Python la procesa. La app nunca opera sola." |
| 0:15 – 0:40 | **Resumen de cartera** | "Un puntaje de −1 a +1 por tenencia, con noticias, balance y precio. Hoy hay 2 alertas: NVDA cayó 18% y el precio de YPFD no cuadra." |
| 0:40 – 1:05 | **Gestor de liquidez** | "Hay $10.000.000 quietos. El gestor compara caución y FCI money market y propone uno. Dice con qué herramienta validar antes de operar." Mover el slider de días. |
| 1:05 – 1:30 | **Radar de noticias** | "Solo entran fuentes de una lista blanca por niveles. La SEC pesa más que un blog, y un medio con paywall pesa menos porque solo leemos el título. El radar corre en una sesión separada para cortar un prompt injection." |
| 1:30 – 1:55 | **Análisis de balances** | "Ratios de cada empresa con el último balance de la SEC. El control de precio detectó que YPFD está mal en el simulador (−90%)." |
| 1:55 – 2:15 | **Notificaciones** | "Solo se avisa lo que pide una acción, por WhatsApp o Telegram. Sin credenciales queda en modo demo. Un script lo manda solo cada 30 minutos." Mostrar la vista previa. |
| 2:15 – 2:45 | **Operar con el agente** | "Las recomendaciones salen de las otras secciones, con link a cada una. La app arma un pedido JSON con controles (tope, reserva, lista de permitidos) y Claude valida con el MCP y pregunta orden por orden. YPFD queda bloqueado por el precio dudoso. El modo autónomo viene apagado." Generar el pedido. |
| 2:45 – 3:00 | [Seguridad](seguridad.md) | "MCP en solo lectura, sesiones separadas, validar y confirmar antes de operar, y números y chats fuera del repo." |

## Si sobra tiempo

- Correr los tests: `python -m pytest -q`.
- Mostrar un prompt de [prompts/](../prompts/) y cómo genera un snapshot nuevo ([snapshots.md](snapshots.md)).

## Si algo falla

- **La app no abre en Windows ARM:** usar el Python x64 (ver el README).
- **No hay tasa de caución:** es fin de semana. Activar "simular tasa" en la barra lateral del gestor.

---

[← Volver al README](../README.md)
