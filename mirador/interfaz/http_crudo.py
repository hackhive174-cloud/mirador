# Herramientas para pasar peticiones/respuestas a texto "crudo" (como en Burp),
# leer ese texto de vuelta y reenviarlo. Lo usan el detalle, el Repeater y el Fuzzer.
#
# Formato del texto de una petición:
#
#   POST https://ejemplo.com/login?x=1      <- método y URL COMPLETA
#   Content-Type: application/json          <- headers, uno por línea
#   Cookie: sesion=abc
#                                           <- línea vacía
#   {"usuario": "test"}                     <- body

import json
import shlex
import time
from urllib.parse import urlsplit

import httpx

from mirador.guardado import db

# Más que esto no se muestra en pantalla (el navegador se pone lento)
LIMITE_PANTALLA = 200_000

# Headers que NO reenviamos tal cual:
# - content-length / transfer-encoding: httpx los recalcula (si editás el body,
#   el largo viejo estaría mal)
# - accept-encoding: httpx pone uno que sabe descomprimir (sin brotli instalado,
#   una respuesta "br" quedaría ilegible)
# - proxy-connection / connection: son del salto al proxy, no del servidor
HEADERS_IGNORADOS = {
    "content-length", "transfer-encoding", "accept-encoding",
    "proxy-connection", "connection",
}


def unir_cookies(headers):
    """HTTP/2 permite varios headers 'cookie' (el navegador parte las cookies así),
    pero HTTP/1.1 —el que usa httpx al reenviar— no, y muchos servidores devuelven
    400 'Duplicate header names are not allowed'. Los juntamos en un solo 'Cookie:'
    separados por '; ', como hace el navegador al pasar de HTTP/2 a HTTP/1.1."""
    cookies = [v for n, v in headers if n.lower() == "cookie" and v]
    if len(cookies) <= 1:
        return headers
    unido, puesto, resultado = "; ".join(cookies), False, []
    for nombre, valor in headers:
        if nombre.lower() != "cookie":
            resultado.append((nombre, valor))
        elif not puesto:  # la primera 'cookie' lleva todas juntas; las demás se descartan
            resultado.append((nombre, unido))
            puesto = True
    return resultado


def body_a_texto(body, recortar=True) -> str:
    """Convierte un body (bytes) a texto para mostrarlo/editarlo."""
    if not body:
        return ""
    if b"\x00" in body[:2000]:
        return f"[binary content: {len(body)} bytes, not shown]"
    texto = body.decode("utf-8", errors="replace")
    if recortar and len(texto) > LIMITE_PANTALLA:
        texto = texto[:LIMITE_PANTALLA] + f"\n\n[... truncated: {len(body)} bytes in total]"
    return texto


def headers_a_texto(headers_json) -> str:
    """Los headers se guardan como JSON [[nombre, valor], ...] -> líneas 'Nombre: valor'."""
    if not headers_json:
        return ""
    return "\n".join(f"{nombre}: {valor}" for nombre, valor in json.loads(headers_json))


def texto_peticion(fila, recortar=True) -> str:
    """Arma el texto crudo de una petición guardada en la base."""
    cabeza = f"{fila['metodo']} {fila['url']}\n{headers_a_texto(fila['req_headers'])}"
    return f"{cabeza}\n\n{body_a_texto(fila['req_body'], recortar)}"


def destino(url) -> str:
    """El "Request to" de Burp: esquema, host y puerto, siempre con el puerto.
    https://sitio.com/a?b=1 -> https://sitio.com:443"""
    partes = urlsplit(url)
    puerto = partes.port or (443 if partes.scheme == "https" else 80)
    return f"{partes.scheme}://{partes.hostname}:{puerto}"


def base_de(url) -> str:
    """Esquema y host tal como están en la URL (sin agregar el puerto):
    a esto se le pega la ruta de la primera línea al leer el formato Burp."""
    partes = urlsplit(url)
    return f"{partes.scheme}://{partes.netloc}"


def texto_peticion_burp(fila, recortar=True) -> str:
    """Como texto_peticion, pero con la primera línea como en Burp:
    "GET /ruta?x=1 HTTP/1.1" (el destino se muestra aparte, con destino()).
    Sin header Host, la petición vino por HTTP/2 (mitmproxy usa :authority)."""
    partes = urlsplit(fila["url"])
    ruta = partes.path or "/"
    if partes.query:
        ruta += "?" + partes.query
    headers = headers_a_texto(fila["req_headers"])
    con_host = any(n.lower() == "host" for n, _ in json.loads(fila["req_headers"] or "[]"))
    version = "HTTP/1.1" if con_host else "HTTP/2"
    cabeza = f"{fila['metodo']} {ruta} {version}\n{headers}"
    return f"{cabeza}\n\n{body_a_texto(fila['req_body'], recortar)}"


def burp_a_completo(texto_burp, base, texto_original, body_original) -> str:
    """Pasa la caja de Intercept (formato Burp) al formato de URL completa que usan
    el Repeater, el Fuzzer y el Comparer. Si el body no se tocó, va el original
    entero (no el recortado ni el aviso de binario que se ve en pantalla)."""
    metodo, url, headers, body = parsear(texto_burp, base)
    if body == parsear(texto_original, base)[3]:
        body = body_a_texto(body_original, recortar=False)
    lineas = "\n".join(f"{n}: {v}" for n, v in headers)
    return f"{metodo} {url}\n{lineas}\n\n{body}"


def _campo(fila, nombre, por_defecto=""):
    """Lee una columna que puede no estar (sqlite.Row o dict de un test)."""
    try:
        valor = fila[nombre]
    except (KeyError, IndexError):
        return por_defecto
    return por_defecto if valor is None else valor


def texto_respuesta(fila) -> str:
    """Arma el texto crudo de la respuesta guardada (o avisa si no llegó)."""
    # Un frame de WebSocket es un mensaje de una sola vía: no hay respuesta.
    if _campo(fila, "origen") == "websocket":
        sentido = "client → server" if fila["metodo"] == "WS→" else "server → client"
        return f"(WebSocket frame, {sentido}. The message is shown on the Request side.)"
    if fila["status"] is None:
        return "(no response yet, or the connection failed)"
    cabeza = f"HTTP {fila['status']}\n{headers_a_texto(fila['resp_headers'])}"
    return f"{cabeza}\n\n{body_a_texto(fila['resp_body'])}"


def body_binario(body) -> bool:
    """True si el body no se puede pasar como texto en la línea de comandos."""
    if not body:
        return False
    if b"\x00" in body:
        return True
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def a_curl(fila) -> str:
    """Arma el comando curl (para bash) de una petición guardada en la base.
    Un body binario no entra en el comando: se deja afuera (ver body_binario)."""
    # -i: muestra los headers de la respuesta  -k: como verify=False al reenviar
    # -g: no interpreta [] ni {} de la URL  --path-as-is: no "limpia" los ../
    partes = ["curl -i -k -g --path-as-is"]
    # curl se queda esperando el body si se le pide HEAD con -X
    partes.append("-I" if fila["metodo"] == "HEAD" else f"-X {shlex.quote(fila['metodo'])}")
    partes.append(shlex.quote(fila["url"]))

    con_content_type = False
    for nombre, valor in json.loads(fila["req_headers"]):
        # Los mismos que no reenvía el Repeater, más los pseudo-headers de HTTP/2
        if nombre.lower() in HEADERS_IGNORADOS or nombre.startswith(":"):
            continue
        con_content_type = con_content_type or nombre.lower() == "content-type"
        # Para curl, "Nombre:" significa "sacá ese header"; vacío se escribe "Nombre;"
        partes.append("-H " + shlex.quote(f"{nombre}: {valor}" if valor else f"{nombre};"))

    comando = " ".join(partes)

    body = fila["req_body"]
    if not body or body_binario(body):
        return comando
    if not con_content_type:
        # Sin esto, curl agregaría su propio Content-Type de formulario
        comando += " -H 'Content-Type:'"
    # El body entra por la entrada estándar (@-) y no como argumento: en Windows,
    # curl recibiría mal los acentos y Git Bash cambiaría textos como /etc/passwd.
    # Va todo en una línea: Chrome cambia \n por \r\n al copiar y rompería el comando.
    return f"printf %s {_comillas_bash(body.decode('utf-8'))} | {comando} --data-binary @-"


def _comillas_bash(texto) -> str:
    """Escribe un texto como $'...' de bash, con los saltos de línea escapados."""
    for original, escapado in (("\\", "\\\\"), ("'", "\\x27"), ("\n", "\\n"), ("\r", "\\r")):
        texto = texto.replace(original, escapado)
    return f"$'{texto}'"


def parsear(texto: str, base=None):
    """Lee el texto crudo y devuelve (metodo, url, headers, body).
    Con base (ej: "https://sitio.com"), la primera línea también puede venir como
    en Burp: "GET /ruta HTTP/1.1", y la URL queda base + ruta.
    Lanza ValueError con un mensaje claro si el formato está mal."""
    texto = texto.replace("\r\n", "\n")
    cabeza, _, body = texto.partition("\n\n")
    lineas = cabeza.split("\n")

    primera = lineas[0].split()
    if len(primera) < 2:
        if base:
            raise ValueError("The first line must be: METHOD /path HTTP/1.1  (e.g. GET / HTTP/1.1)")
        raise ValueError("The first line must be: METHOD URL  (e.g. GET https://site.com/)")
    metodo, url = primera[0].upper(), primera[1]
    if base and url.startswith("/"):
        url = base + url
    if not url.startswith(("http://", "https://")):
        if base:
            raise ValueError("The path must start with / (or be a full URL starting with http:// or https://)")
        raise ValueError("The URL must be complete, starting with http:// or https://")
    # Si alguien dejó " HTTP/1.1" al final de la línea, se ignora (primera[2])

    headers = []
    for linea in lineas[1:]:
        if not linea.strip():
            continue
        # Los pseudo-headers de HTTP/2 (":authority", etc.) no se mandan
        if linea.startswith(":") or ":" not in linea:
            continue
        nombre, _, valor = linea.partition(":")
        headers.append((nombre.strip(), valor.strip()))

    return metodo, url, headers, body


def armar_edicion(texto_editado: str, texto_original: str, body_original, base=None):
    """Compara la caja de Intercept con la petición como llegó.
    Con base, los textos vienen en formato Burp (ver parsear).
    Devuelve None si no cambió nada, o (metodo, url, headers, body_en_bytes).
    Lanza ValueError si el texto editado está mal escrito."""
    nueva = parsear(texto_editado, base)
    original = parsear(texto_original, base)
    if nueva == original:
        return None
    metodo, url, headers, body = nueva
    if body == original[3]:
        # Body sin tocar: van los bytes originales. Así un body binario o
        # recortado en pantalla sale entero, y no como el texto que se ve.
        contenido = body_original
    else:
        contenido = body.encode("utf-8")
    return metodo, url, headers, contenido


async def sondear(cliente, metodo, url, headers) -> dict:
    """Envía una petición con un cliente httpx ya abierto y NO la guarda en la base.
    La usa Discovery: prueba miles de rutas y solo guarda las que existen
    (con guardar_resultado). Devuelve status, largo, milis, headers y content,
    o un diccionario con 'error' si la conexión falló."""
    headers = unir_cookies([(n, v) for n, v in headers if n.lower() not in HEADERS_IGNORADOS])
    inicio = time.perf_counter()
    try:
        r = await cliente.request(metodo, url, headers=headers)
    except httpx.HTTPError as error:
        return {"error": f"{type(error).__name__}: {error}"}
    return {
        "status": r.status_code,
        "largo": len(r.content),
        "milis": int((time.perf_counter() - inicio) * 1000),
        "headers": r.headers.multi_items(),
        "content": r.content,
        "location": r.headers.get("location", ""),
    }


def guardar_resultado(metodo, url, headers, status, resp_headers, content, origen) -> int:
    """Guarda en la base una petición ya hecha junto con su respuesta. Devuelve el id."""
    con = db.conectar()
    try:
        id_peticion = db.guardar_peticion(con, metodo, url, list(headers), None, origen)
        db.guardar_respuesta(con, id_peticion, status, resp_headers, content)
    finally:
        con.close()
    return id_peticion


async def enviar(texto: str, origen: str, timeout=30.0) -> dict:
    """Envía la petición escrita en 'texto' directo al servidor (NO pasa por
    el proxy) y la guarda en la base con su origen ("repeater" o "fuzzer").
    Devuelve un diccionario con el resultado, o con 'error' si algo falló."""
    try:
        metodo, url, headers, body = parsear(texto)
    except ValueError as error:
        return {"error": str(error)}

    headers = unir_cookies([(n, v) for n, v in headers if n.lower() not in HEADERS_IGNORADOS])
    contenido = body.encode("utf-8") or None

    # Se guarda antes de enviar: si la conexión falla, queda sin status (como en el proxy)
    con = db.conectar()
    try:
        id_peticion = db.guardar_peticion(con, metodo, url, headers, contenido, origen)
    finally:
        con.close()

    inicio = time.perf_counter()
    try:
        # verify=False: en bug bounty muchas veces hay certificados raros
        # follow_redirects=False: como Burp, queremos ver el 302 tal cual
        async with httpx.AsyncClient(verify=False, follow_redirects=False, timeout=timeout) as cliente:
            r = await cliente.request(metodo, url, headers=headers, content=contenido)
    except httpx.HTTPError as error:
        return {"error": f"{type(error).__name__}: {error}"}

    milis = int((time.perf_counter() - inicio) * 1000)
    con = db.conectar()
    try:
        db.guardar_respuesta(con, id_peticion, r.status_code, r.headers.multi_items(), r.content)
    finally:
        con.close()

    lineas = "\n".join(f"{n}: {v}" for n, v in r.headers.multi_items())
    return {
        "status": r.status_code,
        "largo": len(r.content),
        "milis": milis,
        "texto": f"HTTP {r.status_code} {r.reason_phrase}\n{lineas}\n\n{body_a_texto(r.content)}",
        # El body suelto (sin recortar) lo usa el Repeater para la pestaña Render
        "body": body_a_texto(r.content, recortar=False),
        # Los bytes crudos: el Render del Repeater los usa para dibujar imágenes
        "content": r.content,
        "content_type": r.headers.get("content-type", ""),
        # Para las pruebas activas (Issues > Test this): headers en pares y el # del historial
        "headers": r.headers.multi_items(),
        "id": id_peticion,
    }
