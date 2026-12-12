"""Destinatarios (WhatsApp o Telegram), sus preferencias y el archivo local donde se guardan.

El archivo real (`datos/notificaciones/config.json`) está en .gitignore: los números son datos personales.
En el repo solo hay un ejemplo con números ficticios (`config.ejemplo.json`).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .alertas import EVENTOS, PRIORIDADES, TIPOS_INVERSION, Alerta

E164 = re.compile(r"^\+[1-9]\d{7,14}$")
CHAT_ID = re.compile(r"^-?\d{1,20}$")                       # usuario (positivo) o grupo (negativo)
CANAL_PUBLICO = re.compile(r"^@[A-Za-z][A-Za-z0-9_]{4,31}$")  # @canal público de Telegram
CANALES = {"whatsapp": "WhatsApp", "telegram": "Telegram"}


def normalizar_numero(texto: str) -> str:
    """Saca espacios, guiones, puntos y paréntesis. '+54 9 11 1234-5678' -> '+5491112345678'."""
    return re.sub(r"[\s\-().]", "", texto or "")


def validar_numero(texto: str) -> tuple[str | None, str | None]:
    """Devuelve (número E.164, None) o (None, motivo del error).

    E.164: un '+', el código de país (no empieza con 0) y hasta 15 dígitos en total.
    Para Argentina, WhatsApp usa el formato de celular con el 9: +54 9 11 1234 5678.
    """
    n = normalizar_numero(texto)
    if not n:
        return None, "Escribí un número."
    if not n.startswith("+"):
        return None, "Tiene que empezar con + y el código de país (por ejemplo, +54 9 11 1234 5678)."
    if not E164.match(n):
        return None, "Formato inválido: después del + van entre 8 y 15 dígitos, sin 0 al principio."
    if n.startswith("+54"):
        resto = n[3:]
        if not resto.startswith("9"):
            return None, "En Argentina, WhatsApp usa el 9 después del +54 (por ejemplo, +54 9 11 1234 5678)."
        if len(resto) != 11:
            return None, "Un celular de Argentina tiene 10 dígitos después del +54 9 (código de área + número, sin 0 ni 15)."
    return n, None


def validar_chat_id(texto: str) -> tuple[str | None, str | None]:
    """Chat de Telegram: el número que da getUpdates (negativo en grupos) o un @canal público."""
    t = (texto or "").strip().replace(" ", "")
    if not t:
        return None, "Escribí el chat_id."
    if CHAT_ID.match(t) and t not in ("0", "-0"):
        return t, None
    if CANAL_PUBLICO.match(t):
        return t, None
    return None, ("Un chat_id de Telegram es un número (por ejemplo 123456789; en grupos empieza con -) o un "
                  "@canal público. Para saberlo, mandale /start al bot y tocá «Buscar chats».")


def validar_destino(canal: str, texto: str) -> tuple[str | None, str | None]:
    if canal == "telegram":
        return validar_chat_id(texto)
    if canal == "whatsapp":
        return validar_numero(texto)
    return None, f"Canal desconocido: {canal!r}."


def enmascarar_destino(canal: str, destino: str) -> str:
    if canal == "telegram":
        if destino.startswith("@"):
            return destino  # un canal público ya es público
        return f"chat ••••{destino[-4:]}" if len(destino) > 4 else "chat ••••"
    return enmascarar(destino)


def enmascarar(numero: str) -> str:
    """'+5491112345678' -> '+54 9 •••• ••5678'. Para mostrar en pantalla y en registros."""
    if len(numero) < 6:
        return "•" * len(numero)
    pais = "+54 9" if numero.startswith("+549") else numero[:3]
    return f"{pais} •••• ••{numero[-4:]}"


@dataclass
class Destinatario:
    numero: str                       # WhatsApp: número E.164. Telegram: chat_id o @canal.
    nombre: str = ""
    activo: bool = True
    prioridades: list[str] = field(default_factory=lambda: ["alta", "media"])
    tipos_inversion: list[str] = field(default_factory=lambda: list(TIPOS_INVERSION))
    tickers: list[str] = field(default_factory=list)   # vacío = todas las empresas
    eventos: list[str] = field(default_factory=lambda: list(EVENTOS))
    canal: str = "whatsapp"           # "whatsapp" o "telegram"

    @property
    def clave(self) -> str:
        """Identifica al destinatario en el registro anti-spam (WhatsApp sigue usando solo el número)."""
        return self.numero if self.canal == "whatsapp" else f"{self.canal}:{self.numero}"

    @property
    def enmascarado(self) -> str:
        return enmascarar_destino(self.canal, self.numero)

    def quiere(self, a: Alerta) -> bool:
        if a.prioridad not in self.prioridades or a.evento not in self.eventos:
            return False
        if a.tipo_inversion not in self.tipos_inversion:
            return False
        if self.tickers:
            tickers = {t.strip().upper() for t in a.ticker.split(",") if t.strip()}
            # La liquidez ociosa no es de una empresa: no se filtra por ticker.
            if a.evento != "liquidez" and not tickers & {t.upper() for t in self.tickers}:
                return False
        return True


def filtrar(alertas: list[Alerta], d: Destinatario) -> list[Alerta]:
    return [a for a in alertas if d.quiere(a)]


def _limpiar(d: dict) -> Destinatario:
    canal = str(d.get("canal", "whatsapp")).lower()
    if canal not in CANALES:
        raise ValueError(f"canal desconocido en la configuración: {canal!r} (usá whatsapp o telegram)")
    numero, error = validar_destino(canal, str(d.get("numero", "")))
    if error:
        raise ValueError(f"destino inválido en la configuración: {error}")

    def solo(valores, validos):
        return [v for v in (valores or []) if v in validos]

    base = Destinatario(numero)
    return Destinatario(
        numero=numero, nombre=str(d.get("nombre", ""))[:60], activo=bool(d.get("activo", True)),
        prioridades=solo(d.get("prioridades", base.prioridades), PRIORIDADES),
        tipos_inversion=solo(d.get("tipos_inversion", base.tipos_inversion), TIPOS_INVERSION),
        tickers=[str(t).strip().upper() for t in d.get("tickers", []) if str(t).strip()],
        eventos=solo(d.get("eventos", base.eventos), EVENTOS), canal=canal)


def cargar(ruta: Path, ejemplo: Path | None = None) -> list[Destinatario]:
    """Lee la config local. Si no existe, usa el ejemplo (si hay). Lanza ValueError si está mal armada."""
    origen = ruta if ruta.exists() else ejemplo
    if origen is None or not origen.exists():
        return []
    try:
        datos = json.loads(origen.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{origen.name} no es un JSON válido ({e.msg}, línea {e.lineno})") from e
    lista = datos.get("destinatarios", []) if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        raise ValueError(f"{origen.name}: falta la lista 'destinatarios'")
    vistos, out = set(), []
    for d in lista:
        dest = _limpiar(d)
        if dest.clave not in vistos:
            vistos.add(dest.clave)
            out.append(dest)
    return out


def guardar(ruta: Path, destinatarios: list[Destinatario]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps({"destinatarios": [asdict(d) for d in destinatarios]}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(ruta)
