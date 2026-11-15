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
        raise ValueError("No es Base64 válido") from None


def _b64url(datos: bytes) -> str:
    """Base64 'URL-safe' sin los = del final, como va en un JWT."""
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode("ascii")


def _jwt_a_texto(token: str) -> str:
    partes = token.strip().split(".")
    if len(partes) not in (2, 3):
        raise ValueError("Un JWT tiene 3 partes separadas por puntos: header.payload.firma")
    bloques = []
    for nombre, parte in zip(("header", "payload"), partes[:2]):
        try:
            datos = json.loads(_b64_a_bytes(parte))
        except ValueError:
            raise ValueError(f"El {nombre} del JWT no es JSON en Base64") from None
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
        raise ValueError("Escribí: header JSON, una línea con un punto, payload JSON (y opcional: '.' y la firma)")
    try:
        header = json.loads(partes[0])
        payload = json.loads(partes[1])
    except ValueError as error:
        raise ValueError(f"El header o el payload no es JSON válido: {error}") from None
    if not isinstance(header, dict):
        raise ValueError("El header tiene que ser un objeto JSON: {...}")
    compacto = lambda datos: json.dumps(datos, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    cuerpo = f"{_b64url(compacto(header))}.{_b64url(compacto(payload))}"

    alg = str(header.get("alg", ""))
    if clave:
        if alg.upper() not in FIRMAS_HMAC:
            raise ValueError(f"Con clave solo sé firmar HS256, HS384 y HS512 (el header dice alg={alg!r})")
        firma = hmac.new(clave.encode("utf-8"), cuerpo.encode("ascii"), FIRMAS_HMAC[alg.upper()]).digest()
        return f"{cuerpo}.{_b64url(firma)}"
    if alg.lower() == "none":
        return f"{cuerpo}."
    firma_escrita = partes[2].strip() if len(partes) == 3 else ""
    if not firma_escrita:
        raise ValueError("Falta la firma: poné una clave (HS256/384/512), usá alg none o dejá la firma original")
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
    raise ValueError(f"Tipo desconocido: {tipo}")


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
            raise ValueError("No es hex válido (tienen que ser pares de 0-9 y a-f)") from None
    if tipo == "jwt":
        return _jwt_a_texto(texto)
    raise ValueError(f"Tipo desconocido: {tipo}")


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
        for campo, nombre in (("iat", "emitido"), ("exp", "vence")):
            if isinstance(payload.get(campo), (int, float)):
                fecha = datetime.fromtimestamp(payload[campo])
                extra = " (VENCIDO)" if campo == "exp" and fecha < datetime.now() else ""
                datos.append(f"{nombre}: {fecha:%Y-%m-%d %H:%M}{extra}")
    return "  ·  ".join(datos)


# ---------- Interfaz ----------

class Decoder:
    def __init__(self):
        ui.label(
            "Pegá el texto, elegí el tipo y apretá Decodificar o Codificar. "
            "Con 'Usar como entrada' encadenás pasos (ej: URL y después Base64)."
        ).classes("text-sm text-gray-500")

        with ui.grid(columns=2).classes("w-full"):
            with ui.column().classes("w-full"):
                self.entrada = caja_texto("Entrada", filas=16)
                with ui.row().classes("w-full items-center"):
                    self.tipo = ui.select(TIPOS, value="base64", label="Tipo",
                                          on_change=self.al_cambiar_tipo).classes("w-32")
                    ui.button("Decodificar", on_click=lambda: self.convertir(False)).props("color=orange")
                    ui.button("Codificar", on_click=lambda: self.convertir(True)).props("outline color=orange")
                self.clave = ui.input("Clave para firmar (JWT HS256/384/512, opcional)").classes("w-96")
                self.clave.set_visibility(False)
            with ui.column().classes("w-full"):
                self.salida = caja_texto("Resultado", filas=16)
                with ui.row().classes("w-full items-center"):
                    ui.button("Usar como entrada", on_click=self.usar_como_entrada).props("flat")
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
        self.info.text = f"{'Codificado' if codificando else 'Decodificado'} ({nombre}). {detalle}".strip()
        self.info.classes(replace="text-sm text-green-800")

    def usar_como_entrada(self):
        self.entrada.value = self.salida.value
        self.salida.value = ""
        self.info.text = ""

    def cargar(self, texto):
        """Recibe un texto desde otra pestaña."""
        self.entrada.value = texto
