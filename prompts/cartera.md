# Prompt para sacar el snapshot de la cartera real

Pegalo en una sesión de Claude con el MCP de IOL (alcanza con solo lectura):

```
Llamá a get_portfolio del MCP de IOL (country argentina, currency ARS). No hagas ninguna otra operación.
Guardá el resultado en datos/cartera/snapshot_<AAAA-MM-DD>_<HH>h<MM>.json, con fecha y hora de Buenos Aires,
con este formato:
{ "fecha": "AAAA-MM-DD", "hora": "HH:MM", "nota": "Cartera real de IOL (get_portfolio).",
  "get_portfolio": { ...la respuesta tal cual, sin número de cuenta ni datos personales... } }
```

La app usa el snapshot más nuevo de `datos/cartera/` cuando en la barra lateral está elegida la cartera **real**
(la que viene por defecto). Ver [docs/modulos/operaciones.md](../docs/modulos/operaciones.md#cartera-real-o-de-ejemplo).
