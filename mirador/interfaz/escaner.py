# Escáner pasivo: mira una petición YA guardada (request + response) y marca
# señales de posibles vulnerabilidades. NO hace peticiones: solo lee lo que ya
# pasó por el proxy / Repeater / Fuzzer. Todo es "posible": sirve para saber
# dónde mirar primero; se confirma a mano (como en revisar.py / Discovery).
#
# Acá está solo la lógica (sin pantalla), para poder testearla. La pestaña Issues
# y el bucle que recorre el historial van en panel_issues.py.
#
# Un hallazgo es: {"clase", "severidad", "nombre", "evidencia", "firma"}.
#   clase     -> familia de la señal (disclosure, idor-candidate, ...)
#   severidad -> high / medium / info (mismo orden que revisar.py)
#   nombre    -> qué se encontró (texto corto, en inglés estilo Burp)
#   evidencia -> el fragmento/param que lo disparó (una línea)
#   firma     -> clave de dedup: dos peticiones con la misma firma y nombre son
#                "el mismo" hallazgo (ej: el mismo endpoint, aunque cambie el id)

import json
import re
from urllib.parse import parse_qsl, urlsplit

from mirador.guardado import db
from mirador.interfaz import revisar

# ---------- Helpers para leer la petición ----------

def _campo(pet, nombre, por_defecto=None):
    """Lee un campo de la petición, venga como fila de SQLite o como dict."""
    try:
        valor = pet[nombre]
    except (KeyError, IndexError):
        return por_defecto
    return por_defecto if valor is None else valor


def host_de(url) -> str:
    """El host de una URL en minúsculas (para la firma de dedup), o "" si no se puede."""
    return (urlsplit(url).hostname or "").lower()


def _parse_headers(crudo) -> list:
    """Convierte el JSON guardado de headers en una lista de pares [nombre, valor]."""
    if isinstance(crudo, (bytes, bytearray)):
        crudo = crudo.decode("utf-8", "replace")
    if isinstance(crudo, str):
        try:
            crudo = json.loads(crudo or "[]")
        except ValueError:
            return []
    return crudo or []


def _headers(pet) -> list:
    """Los headers de la request como lista de pares [nombre, valor]."""
    return _parse_headers(_campo(pet, "req_headers", "[]"))


def _header(headers, nombre) -> str:
    """El valor de un header (sin importar mayúsculas), o "" si no está."""
    nombre = nombre.lower()
    for par in headers:
        if len(par) == 2 and (par[0] or "").lower() == nombre:
            return par[1] or ""
    return ""


def _resp_header(pet, nombre) -> str:
    """El valor de un header de la RESPUESTA (sin importar mayúsculas), o "" si no está."""
    return _header(_parse_headers(_campo(pet, "resp_headers", "[]")), nombre)


def _cookies(headers) -> list:
    """Pares (nombre, valor) de la cookie de la request."""
    pares = []
    for parte in _header(headers, "cookie").split(";"):
        if "=" in parte:
            nombre, valor = parte.split("=", 1)
            pares.append((nombre.strip(), valor.strip()))
    return pares


def _params_query(url) -> list:
    """Pares (nombre, valor) de la query string."""
    return parse_qsl(urlsplit(url).query, keep_blank_values=True)


def _params_body(pet, headers) -> list:
    """Pares (nombre, valor) del body, solo si es un formulario urlencoded."""
    if "urlencoded" not in _header(headers, "content-type").lower():
        return []
    body = _campo(pet, "req_body")
    if not body:
        return []
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8", "replace")
    return parse_qsl(body, keep_blank_values=True)


# ---------- Reconocer "ids" (referencias a objetos) ----------

RE_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
RE_NUM = re.compile(r"^\d+$")
RE_NUM_EXT = re.compile(r"^\d+\.[A-Za-z0-9]{1,6}$")  # ej: 2.txt, 10.pdf

# Nombres de parámetro que apuntan a un objeto (lo que se intercambia en un IDOR)
NOMBRES_ID = {
    "id", "ids", "uid", "user", "user_id", "userid", "account", "account_id", "acct",
    "acct_id", "order", "order_id", "orderid", "invoice", "invoice_id", "doc", "docid",
    "doc_id", "document", "document_id", "file", "fileid", "file_id", "filename", "pid",
    "profile", "profile_id", "customer", "customer_id", "client", "client_id", "number",
    "num", "no", "record", "record_id", "row", "item", "item_id", "itemid", "object",
    "obj", "uuid", "guid", "ref", "key", "message_id", "msg_id",
}


def _es_id_valor(valor) -> bool:
    """El valor parece una referencia a un objeto: número, UUID o 'número.ext'."""
    return bool(RE_NUM.match(valor) or RE_UUID.match(valor) or RE_NUM_EXT.match(valor))


def plantilla_ruta(url) -> str:
    """La ruta con los segmentos tipo id reemplazados por {id}, para que /users/1001 y
    /users/1002 queden como la misma firma (/users/{id})."""
    ruta = urlsplit(url).path or "/"
    segs = ["{id}" if _es_id_valor(s) else s for s in ruta.split("/")]
    return "/".join(segs) or "/"


# ---------- CSRF ----------

# Métodos que cambian estado (los que importan para CSRF)
METODOS_CAMBIO = {"POST", "PUT", "PATCH", "DELETE"}

# Nombres típicos del token anti-CSRF, en el body o la query
NOMBRES_TOKEN_CSRF = {
    "csrf", "csrf_token", "csrftoken", "_csrf", "_csrf_token", "xsrf", "xsrf_token",
    "_token", "authenticity_token", "__requestverificationtoken", "requestverificationtoken",
    "csrfmiddlewaretoken", "anticsrf", "anti_csrf", "__csrf", "csrf-token",
}

# Headers que llevan el token anti-CSRF (si está, hay defensa)
HEADERS_TOKEN_CSRF = {
    "x-csrf-token", "x-xsrf-token", "x-csrf", "csrf-token", "x-anti-csrf",
    "x-requestverificationtoken", "x-csrftoken",
}

# Content-types que un formulario puede mandar cross-site sin disparar preflight CORS.
# JSON y otros "no simples" requieren preflight -> no son CSRFeables por un form normal.
CT_FORM = ("application/x-www-form-urlencoded", "multipart/form-data", "text/plain")


def _tiene_token_csrf(params, headers, pet) -> bool:
    """True si la petición trae algo que parece un token anti-CSRF (en params, en un
    header, o suelto en el body multipart que no podemos parsear campo a campo)."""
    for nombre, _ in params:
        if nombre.lower() in NOMBRES_TOKEN_CSRF:
            return True
    for par in headers:
        if len(par) == 2 and (par[0] or "").lower() in HEADERS_TOKEN_CSRF:
            return True
    body = _campo(pet, "req_body")
    if body:
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8", "replace")
        bajo = body.lower()
        if any(n in bajo for n in NOMBRES_TOKEN_CSRF):
            return True
    return False


# ---------- Detectores ----------

def _disclosure(pet) -> list:
    """Filtraciones en el body de la respuesta. Reusa el clasificador de revisar.py
    (secretos, .git/.env, stack traces, tokens, debug pages, firmas binarias)."""
    url = _campo(pet, "url", "")
    host = host_de(url)
    resp_body = _campo(pet, "resp_body")
    return [
        {
            "clase": "disclosure",
            "severidad": r["severidad"],
            "nombre": r["nombre"],
            "evidencia": r["evidencia"],
            "firma": host,  # el mismo secreto en un host = un solo aviso
        }
        for r in revisar.analizar(url, resp_body)
    ]


def _idor(pet) -> list:
    """Candidato a IDOR: la petición apunta a un objeto por un id que el usuario controla
    (un segmento numérico de la ruta, o un parámetro de referencia con valor tipo id).
    Es solo una pista: para confirmarlo hay que cambiar el id con otra sesión (ver notas)."""
    url = _campo(pet, "url", "")
    headers = _headers(pet)
    hits = []
    # Segmentos de la ruta que parecen un id (ej: /users/1001, /download-transcript/2.txt)
    for seg in (urlsplit(url).path or "").split("/"):
        if _es_id_valor(seg):
            hits.append(f"/{seg}")
    # Parámetros (query y body de formulario) con nombre de referencia y valor tipo id
    for nombre, valor in _params_query(url) + _params_body(pet, headers):
        if nombre.lower() in NOMBRES_ID and _es_id_valor(valor):
            hits.append(f"{nombre}={valor}")
    if not hits:
        return []
    return [{
        "clase": "idor-candidate",
        "severidad": "info",
        "nombre": "IDOR candidate (object id in request)",
        "evidencia": "; ".join(hits[:3]),
        "firma": f"{host_de(url)} {plantilla_ruta(url)}",  # uno por endpoint, no por id
    }]


def _csrf(pet) -> list:
    """Candidato a CSRF: una petición que cambia estado, autenticada por cookie y en
    forma de formulario, sin token anti-CSRF. Es lo que un sitio externo podría disparar
    desde el navegador de la víctima. Solo una pista: confirmar a mano (ver notas).

    Para bajar falsos positivos se descartan los casos que NO son CSRFeables por un
    formulario: sin cookie (no se mandan credenciales solas), con header custom
    X-Requested-With (no se puede poner cross-site sin CORS), o con content-type no simple
    como JSON (requiere preflight CORS)."""
    metodo = (_campo(pet, "metodo", "") or "").upper()
    if metodo not in METODOS_CAMBIO:
        return []
    headers = _headers(pet)
    if not _header(headers, "cookie"):
        return []
    if _header(headers, "x-requested-with"):
        return []
    ct = _header(headers, "content-type").lower()
    if ct and not any(ct.startswith(f) for f in CT_FORM):
        return []
    url = _campo(pet, "url", "")
    params = _params_query(url) + _params_body(pet, headers)
    if _tiene_token_csrf(params, headers, pet):
        return []
    return [{
        "clase": "csrf-candidate",
        "severidad": "medium",
        "nombre": "CSRF candidate (state change without token)",
        "evidencia": f"{metodo} {urlsplit(url).path or '/'} — cookie-authenticated form, no CSRF token",
        "firma": f"{host_de(url)} {plantilla_ruta(url)} csrf",  # uno por endpoint
    }]


def _reflejado(pet) -> list:
    """Candidato a XSS reflejado: el valor de un parámetro de la request aparece tal cual
    en una respuesta HTML. No confirma XSS (habría que ver si se escapa), pero dice qué
    parámetro probar. Solo en respuestas HTML; se ignoran valores cortos o puramente
    numéricos para bajar el ruido."""
    resp_body = _campo(pet, "resp_body")
    if not resp_body or "html" not in _resp_header(pet, "content-type").lower():
        return []
    if isinstance(resp_body, (bytes, bytearray)):
        cuerpo = resp_body.decode("utf-8", "replace")
    else:
        cuerpo = resp_body
    url = _campo(pet, "url", "")
    headers = _headers(pet)
    hits = []
    for nombre, valor in _params_query(url) + _params_body(pet, headers):
        if len(valor) >= 4 and re.search(r"[A-Za-z]", valor) and valor in cuerpo:
            if nombre not in hits:
                hits.append(nombre)
    if not hits:
        return []
    return [{
        "clase": "reflected-input",
        "severidad": "medium",
        "nombre": "Reflected input (XSS candidate)",
        "evidencia": "params reflected in HTML: " + ", ".join(hits[:5]),
        "firma": f"{host_de(url)} {plantilla_ruta(url)} reflect",  # uno por endpoint
    }]


# Nombres de cookie/parámetro que deciden permisos (si el usuario los controla, es una
# señal de broken access control: probar a subirlos, como Admin=false -> true)
NOMBRES_PRIV = {
    "admin", "is_admin", "isadmin", "role", "roleid", "role_id", "roles", "user_type",
    "usertype", "access_level", "accesslevel", "is_staff", "isstaff", "superuser",
    "is_superuser", "privilege", "privileged", "level", "group", "groupid", "group_id",
    "usergroup", "permissions", "perm", "acl",
}


def _privilege(pet) -> list:
    """Parámetro de privilegio controlado por el usuario (broken access control): una
    cookie o parámetro con nombre tipo admin/role/is_admin/user_type/access_level. Pista
    para probar a cambiarlo (ver 'User role controlled by request parameter' en las notas)."""
    url = _campo(pet, "url", "")
    headers = _headers(pet)
    hits = []
    for donde, pares in (("cookie", _cookies(headers)),
                         ("param", _params_query(url) + _params_body(pet, headers))):
        for nombre, valor in pares:
            if nombre.lower() in NOMBRES_PRIV:
                hits.append(f"{donde} {nombre}={valor}")
    if not hits:
        return []
    return [{
        "clase": "privilege-param",
        "severidad": "info",
        "nombre": "Privilege/role parameter (user-controlled)",
        "evidencia": "; ".join(hits[:3]),
        "firma": f"{host_de(url)} {plantilla_ruta(url)} priv",
    }]


# Los detectores que miran la respuesta y/o la request. Se suman de a uno.
DETECTORES = [
    _disclosure,
    _idor,
    _csrf,
    _reflejado,
    _privilege,
]


def analizar_peticion(pet) -> list:
    """Analiza una petición completa y devuelve sus hallazgos, del más grave al
    menos grave. pet puede ser una fila de SQLite o un dict con, al menos:
    metodo, url, req_headers, req_body, status, resp_headers, resp_body."""
    hallazgos = []
    vistos = set()
    for detector in DETECTORES:
        for h in detector(pet):
            clave = (h["clase"], h["nombre"])
            if clave not in vistos:  # un hallazgo por (clase, nombre) por petición
                vistos.add(clave)
                hallazgos.append(h)
    hallazgos.sort(key=lambda h: -revisar.ORDEN.get(h["severidad"], 0))
    return hallazgos


# ---------- Una pasada del bot (lógica, sin pantalla) ----------

def escanear_pendientes(con, lote=50) -> int:
    """Toma hasta 'lote' peticiones que todavía no se revisaron, las analiza, guarda
    los hallazgos nuevos y las marca como escaneadas. Devuelve cuántos hallazgos nuevos
    guardó. Es el "trabajo grueso" del bot, sin pantalla: una pasada del escáner.

    Anti-ruido: cada hallazgo trae una 'firma' y se guarda una sola vez por firma
    (así un secreto repetido, o el mismo endpoint con otro id, no genera avisos iguales)."""
    pendientes = db.peticiones_sin_escanear(con, lote)
    if not pendientes:
        return 0
    nuevos = 0
    for pet in pendientes:
        for h in analizar_peticion(pet):
            if db.hay_hallazgo_firma(con, h["nombre"], h.get("firma", "")):
                continue
            if db.guardar_hallazgo(con, pet["id"], h["clase"], h["severidad"],
                                   h["nombre"], h["evidencia"], h.get("firma", "")):
                nuevos += 1
    db.marcar_escaneada(con, [p["id"] for p in pendientes])
    return nuevos
