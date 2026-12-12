"""Envío por WhatsApp (Twilio o WhatsApp Cloud API de Meta) y registro anti-spam.

Las credenciales salen de variables de entorno o de un archivo `.env` (que está en .gitignore).
Sin credenciales, el envío es en modo demo: muestra lo que se mandaría y no sale nada a internet.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from .alertas import NOMBRE_PAGINA, Alerta
from .destinatarios import enmascarar

LIMITE_CARACTERES = 1500        # Twilio corta en 1600; dejamos margen
TWILIO_SANDBOX = "+14155238886"  # número del sandbox de WhatsApp de Twilio
ICONO = {"alta": "🔴", "media": "🟠", "baja": "🟢"}


# ---------- .env ----------

def leer_env(ruta: Path) -> dict[str, str]:
    """Parser mínimo de .env: CLAVE=valor por línea, ignora comentarios y comillas."""
    if not ruta.exists():
        return {}
    out = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        clave = clave.strip().removeprefix("export ").strip()
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "'\"":
            valor = valor[1:-1]
        out[clave] = valor
    return out


@dataclass
class Credenciales:
    proveedor: str                 # "twilio", "meta" o "demo"
    datos: dict[str, str]
    motivo: str = ""               # por qué quedó en demo

    @property
    def demo(self) -> bool:
        return self.proveedor == "demo"


def credenciales(env_archivo: Path | None = None, entorno: dict[str, str] | None = None) -> Credenciales:
    """Las variables de entorno ganan sobre el .env. WHATSAPP_PROVEEDOR elige: twilio, meta o demo."""
    e = {**(leer_env(env_archivo) if env_archivo else {}), **(os.environ if entorno is None else entorno)}
    pedido = e.get("WHATSAPP_PROVEEDOR", "").strip().lower()
    twilio = all(e.get(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN"))
    meta = all(e.get(k) for k in ("META_WHATSAPP_TOKEN", "META_PHONE_NUMBER_ID"))
    if pedido == "demo":
        return Credenciales("demo", {}, "WHATSAPP_PROVEEDOR=demo.")
    if pedido in ("", "twilio") and twilio:
        return Credenciales("twilio", {
            "sid": e["TWILIO_ACCOUNT_SID"], "token": e["TWILIO_AUTH_TOKEN"],
            "desde": e.get("TWILIO_WHATSAPP_FROM") or TWILIO_SANDBOX})
    if pedido in ("", "meta") and meta:
        return Credenciales("meta", {
            "token": e["META_WHATSAPP_TOKEN"], "phone_id": e["META_PHONE_NUMBER_ID"],
            "version": e.get("META_API_VERSION") or "v23.0"})
    if pedido == "twilio":
        return Credenciales("demo", {}, "Faltan TWILIO_ACCOUNT_SID o TWILIO_AUTH_TOKEN.")
    if pedido == "meta":
        return Credenciales("demo", {}, "Faltan META_WHATSAPP_TOKEN o META_PHONE_NUMBER_ID.")
    return Credenciales("demo", {}, "No hay credenciales de Twilio ni de Meta en el entorno ni en .env.")


# ---------- Mensaje ----------

def armar_mensaje(alertas: list[Alerta], fecha: datetime, url_app: str = "") -> str:
    """Un solo mensaje por destinatario con todas sus alertas nuevas (así no llegan diez mensajes)."""
    n = len(alertas)
    lineas = [f"*MCP IOL* · {n} alerta{'s' if n != 1 else ''} para revisar ({fecha:%d/%m %H:%M})", ""]
    for i, a in enumerate(alertas):
        bloque = [f"{ICONO[a.prioridad]} *{a.titulo}*"]
        if a.detalle:
            bloque.append(a.detalle)
        bloque.append(f"👉 {a.accion}")
        pagina = NOMBRE_PAGINA.get(a.pagina, "")
        if pagina:
            bloque.append(f"📍 {pagina}")
        texto = "\n".join(bloque) + "\n"
        resto = n - i
        if sum(map(len, lineas)) + len(texto) + 120 > LIMITE_CARACTERES:
            lineas.append(f"… y {resto} alerta{'s' if resto != 1 else ''} más. Miralas en la app.")
            break
        lineas.append(texto)
    if url_app:
        lineas.append(f"Abrí la app: {url_app}")
    lineas.append("_Aviso automático. No es una recomendación de inversión._")
    return "\n".join(lineas).strip()


def mensaje_prueba(fecha: datetime) -> str:
    return (f"*MCP IOL* · Mensaje de prueba ({fecha:%d/%m %H:%M}).\n"
            "Si lo ves, las notificaciones por WhatsApp funcionan. ✅")


# ---------- Envío ----------

@dataclass
class Resultado:
    ok: bool
    demo: bool
    detalle: str


Transporte = Callable[[urllib.request.Request], tuple[int, str]]


def _http(req: urllib.request.Request) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read(20_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(20_000).decode("utf-8", "replace")


def pedido_twilio(c: Credenciales, numero: str, texto: str) -> urllib.request.Request:
    url = f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(c.datos['sid'])}/Messages.json"
    cuerpo = urllib.parse.urlencode({"From": f"whatsapp:{c.datos['desde']}", "To": f"whatsapp:{numero}",
                                     "Body": texto}).encode()
    auth = base64.b64encode(f"{c.datos['sid']}:{c.datos['token']}".encode()).decode()
    return urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"})


def pedido_meta(c: Credenciales, numero: str, texto: str) -> urllib.request.Request:
    url = (f"https://graph.facebook.com/{urllib.parse.quote(c.datos['version'])}/"
           f"{urllib.parse.quote(c.datos['phone_id'])}/messages")
    cuerpo = json.dumps({"messaging_product": "whatsapp", "recipient_type": "individual", "to": numero.lstrip("+"),
                         "type": "text", "text": {"preview_url": False, "body": texto}}).encode()
    return urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": f"Bearer {c.datos['token']}", "Content-Type": "application/json"})


def _error(codigo: int, cuerpo: str) -> str:
    """Saca el mensaje de error de la respuesta sin mostrar nada más (la respuesta puede traer datos de la cuenta)."""
    try:
        j = json.loads(cuerpo)
        msg = j.get("message") or (j.get("error") or {}).get("message") or ""
    except (json.JSONDecodeError, AttributeError):
        msg = ""
    return f"HTTP {codigo}: {msg[:200]}" if msg else f"HTTP {codigo}"


def enviar(c: Credenciales, numero: str, texto: str, transporte: Transporte | None = None) -> Resultado:
    if c.demo:
        return Resultado(True, True, f"Modo demo: no se envió nada a {enmascarar(numero)}.")
    req = pedido_twilio(c, numero, texto) if c.proveedor == "twilio" else pedido_meta(c, numero, texto)
    try:
        codigo, cuerpo = (transporte or _http)(req)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return Resultado(False, False, f"No pude conectar con {c.proveedor}: {getattr(e, 'reason', e)}")
    if 200 <= codigo < 300:
        return Resultado(True, False, f"Enviado por {c.proveedor} a {enmascarar(numero)}.")
    return Resultado(False, False, f"{c.proveedor} rechazó el envío a {enmascarar(numero)} ({_error(codigo, cuerpo)}).")


# ---------- Registro anti-spam ----------

def huella(numero: str) -> str:
    """El registro guarda un hash del número, no el número."""
    return hashlib.sha256(numero.encode()).hexdigest()[:16]


class Registro:
    """Qué alerta ya se le mandó a qué número y cuándo. Archivo local, fuera de git."""

    def __init__(self, ruta: Path):
        self.ruta = ruta
        try:
            self.datos: dict[str, dict[str, str]] = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.datos = {}

    def ya_enviada(self, numero: str, alerta: Alerta, ahora: datetime, dias: int) -> datetime | None:
        cuando = self.datos.get(huella(numero), {}).get(alerta.id)
        if not cuando:
            return None
        t = datetime.fromisoformat(cuando)
        return t if ahora - t < timedelta(days=dias) else None

    def nuevas(self, numero: str, alertas: list[Alerta], ahora: datetime, dias: int) -> list[Alerta]:
        return [a for a in alertas if not self.ya_enviada(numero, a, ahora, dias)]

    def marcar(self, numero: str, alertas: list[Alerta], ahora: datetime) -> None:
        d = self.datos.setdefault(huella(numero), {})
        for a in alertas:
            d[a.id] = ahora.isoformat(timespec="seconds")
        self._guardar()

    def olvidar(self, numero: str) -> None:
        self.datos.pop(huella(numero), None)
        self._guardar()

    def _guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(self.datos, indent=1), encoding="utf-8")

