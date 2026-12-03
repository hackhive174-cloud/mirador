# Pestaña Decoder (Fase 4): codificar y decodificar Base64, URL, Hex y JWT, en los dos
# sentidos, como el Decoder de Burp. El resultado se puede volver a usar como entrada
# para encadenar (ej: URL -> Base64 -> JWT).

import base64
import binascii
import hashlib
import hmac
import json
import re
from datetime import datetime
from urllib.parse import quote, unquote

from nicegui import ui

from mirador.interfaz.comun import caja_texto

TIPOS = {"base64": "Base64", "url": "URL", "hex": "Hex", "jwt": "JWT"}

# Separa header, payload y firma en el formato legible del JWT
SEPARADOR_JWT = "."

FIRMAS_HMAC = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}


# ---------- Lógica (sin interfaz) ----------

def _bytes_a_texto(datos: bytes) -> str:
    """Bytes decodificados -> texto. Lo que no es UTF-8 queda como \\xNN (no se pierde de vista)."""
    return datos.decode("utf-8", errors="backslashreplace")


def _b64_a_bytes(texto: str) -> bytes:
    """Acepta Base64 normal y 'URL-safe' (con - y _), con o sin los = del final."""
    limpio = re.sub(r"\s+", "", texto).replace("-", "+").replace("_", "/")
    limpio += "=" * (-len(limpio) % 4)
    try:
        return base64.b64decode(limpio, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Not valid Base64") from None


def _b64url(datos: bytes) -> str:
    """Base64 'URL-safe' sin los = del final, como va en un JWT."""
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode("ascii")


def _jwt_a_texto(token: str) -> str:
    partes = token.strip().split(".")
    if len(partes) not in (2, 3):
        raise ValueError("A JWT has 3 parts separated by dots: header.payload.signature")
    bloques = []
    for nombre, parte in zip(("header", "payload"), partes[:2]):
        try:
            datos = json.loads(_b64_a_bytes(parte))
        except ValueError:
            raise ValueError(f"The JWT {nombre} is not Base64 JSON") from None
        bloques.append(json.dumps(datos, indent=2, ensure_ascii=False))
    firma = partes[2] if len(partes) == 3 else ""
    return f"\n{SEPARADOR_JWT}\n".join(bloques + [firma])


def _texto_a_jwt(texto: str, clave: str = "") -> str:
    """Arma un JWT desde el formato legible (header, '.', payload, '.', firma).
    La firma sale: con clave -> HMAC del alg (HS256/384/512); con alg none -> vacía;
    sin clave -> la firma que estaba escrita (ya no coincide si cambiaste algo:
    sirve para probar si el servidor la verifica)."""
    partes = re.split(r"^\s*\.\s*$", texto.strip(), flags=re.MULTILINE)
    if len(partes) not in (2, 3):
        raise ValueError("Write: header JSON, a line with a dot, payload JSON (and optionally: '.' and the signature)")
    try:
        header = json.loads(partes[0])
        payload = json.loads(partes[1])
    except ValueError as error:
        raise ValueError(f"The header or the payload is not valid JSON: {error}") from None
    if not isinstance(header, dict):
        raise ValueError("The header must be a JSON object: {...}")
    compacto = lambda datos: json.dumps(datos, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    cuerpo = f"{_b64url(compacto(header))}.{_b64url(compacto(payload))}"

    alg = str(header.get("alg", ""))
    if clave:
        if alg.upper() not in FIRMAS_HMAC:
            raise ValueError(f"With a key I can only sign HS256, HS384 and HS512 (the header says alg={alg!r})")
        firma = hmac.new(clave.encode("utf-8"), cuerpo.encode("ascii"), FIRMAS_HMAC[alg.upper()]).digest()
        return f"{cuerpo}.{_b64url(firma)}"
    if alg.lower() == "none":
        return f"{cuerpo}."
    firma_escrita = partes[2].strip() if len(partes) == 3 else ""
    if not firma_escrita:
        raise ValueError("Missing signature: enter a key (HS256/384/512), use alg none or keep the original signature")
    return f"{cuerpo}.{firma_escrita}"


def codificar(tipo: str, texto: str, clave: str = "") -> str:
    if tipo == "base64":
        return base64.b64encode(texto.encode("utf-8")).decode("ascii")
    if tipo == "url":
        return quote(texto, safe="")  # todo lo que no es letra/número, también / y espacio
    if tipo == "hex":
        return texto.encode("utf-8").hex()
    if tipo == "jwt":
        return _texto_a_jwt(texto, clave)
    raise ValueError(f"Unknown type: {tipo}")


def decodificar(tipo: str, texto: str) -> str:
    if tipo == "base64":
        return _bytes_a_texto(_b64_a_bytes(texto))
    if tipo == "url":
        return unquote(texto)  # el + queda como + (ver Dudas)
    if tipo == "hex":
        # Acepta "48 6f", "0x48 0x6f", "48:6f" y "\x48\x6f"
        limpio = re.sub(r"0x|\\x|[\s:,]", "", texto, flags=re.IGNORECASE)
        try:
            return _bytes_a_texto(bytes.fromhex(limpio))
        except ValueError:
            raise ValueError("Not valid hex (must be pairs of 0-9 and a-f)") from None
    if tipo == "jwt":
        return _jwt_a_texto(texto)
    raise ValueError(f"Unknown type: {tipo}")


def info_jwt(token: str) -> str:
    """Resumen para mostrar al decodificar un JWT: alg y fechas legibles."""
    try:
        partes = token.strip().split(".")
        header = json.loads(_b64_a_bytes(partes[0]))
        payload = json.loads(_b64_a_bytes(partes[1]))
    except (ValueError, IndexError):
        return ""
    datos = [f"alg: {header.get('alg', '?')}"]
    if isinstance(payload, dict):
        for campo, nombre in (("iat", "issued"), ("exp", "expires")):
            if isinstance(payload.get(campo), (int, float)):
                fecha = datetime.fromtimestamp(payload[campo])
                extra = " (EXPIRED)" if campo == "exp" and fecha < datetime.now() else ""
                datos.append(f"{nombre}: {fecha:%Y-%m-%d %H:%M}{extra}")
    return "  ·  ".join(datos)


# ---------- Interfaz ----------

class Decoder:
    def __init__(self):
        ui.label(
            "Paste the text, pick the type and click Decode or Encode. "
            "With 'Use as input' you chain steps (e.g. URL and then Base64)."
        ).classes("text-sm text-gray-500")

        with ui.grid(columns=2).classes("w-full"):
            with ui.column().classes("w-full"):
                self.entrada = caja_texto("Input", filas=16)
                with ui.row().classes("w-full items-center"):
                    self.tipo = ui.select(TIPOS, value="base64", label="Type",
                                          on_change=self.al_cambiar_tipo).classes("w-32")
                    ui.button("Decode", on_click=lambda: self.convertir(False)).props("color=orange")
                    ui.button("Encode", on_click=lambda: self.convertir(True)).props("outline color=orange")
                self.clave = ui.input("Signing key (JWT HS256/384/512, optional)").classes("w-96")
                self.clave.set_visibility(False)
            with ui.column().classes("w-full"):
                self.salida = caja_texto("Output", filas=16)
                with ui.row().classes("w-full items-center"):
                    ui.button("Use as input", on_click=self.usar_como_entrada).props("flat")
                    self.info = ui.label("").classes("text-sm")

    def al_cambiar_tipo(self):
        self.clave.set_visibility(self.tipo.value == "jwt")

    def convertir(self, codificando):
        texto = self.entrada.value or ""
        try:
            if codificando:
                resultado = codificar(self.tipo.value, texto, self.clave.value or "")
            else:
                resultado = decodificar(self.tipo.value, texto)
        except ValueError as error:
            self.info.text = f"Error: {error}"
            self.info.classes(replace="text-sm text-red-700")
            return
        self.salida.value = resultado
        nombre = TIPOS[self.tipo.value]
        detalle = ""
        if self.tipo.value == "jwt":
            detalle = info_jwt(resultado if codificando else texto)
        self.info.text = f"{'Encoded' if codificando else 'Decoded'} ({nombre}). {detalle}".strip()
        self.info.classes(replace="text-sm text-green-800")

    def usar_como_entrada(self):
        self.entrada.value = self.salida.value
        self.salida.value = ""
        self.info.text = ""

    def cargar(self, texto):
        """Recibe un texto desde otra pestaña."""
        self.entrada.value = texto
