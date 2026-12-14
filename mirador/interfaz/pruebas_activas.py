# Pruebas ACTIVAS (fase 2 del "bot"): toman un hallazgo pasivo (la petición que lo
# disparó) y arman UNA variante de prueba + una forma de confirmar si la vulnerabilidad
# es real mirando la respuesta. Es el paso "Confirma" de los apuntes, automatizado.
#
# IMPORTANTE: acá NO se manda nada. Esto es solo lógica (arma el texto y la función de
# confirmación), para poder testearla. El disparo en vivo lo hace el driver de la pestaña
# Issues (paso 2) con http_crudo.enviar(prueba.texto, "scanner"). El motor no se toca.
#
# Solo se prueban automáticamente las técnicas que NO cambian datos. CSRF, privilege-param
# y mass-assignment quedan afuera a propósito (mandar esas variantes modificaría el estado
# del servidor: cambiar un email, subir un rol, tocar un saldo). Para esas, la UI solo
# arma la variante y la abre en el Repeater para que el usuario la dispare a mano.

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mirador.interfaz import escaner

# Host centinela para open redirect: dominio reservado (.example, RFC 2606) que nunca es
# del objetivo ni resuelve a nada. Si la respuesta redirige acá, el open redirect es real.
CANARIO = "mirador-oob.example"
URL_CANARIO = f"https://{CANARIO}/"


# ---------- Contenedor de una prueba ----------

class Prueba:
    """Una prueba activa lista para disparar. NO envía: el driver hace
    http_crudo.enviar(prueba.texto, "scanner") y le pasa la respuesta a confirmar().

    confirmar(status, resp_headers, cuerpo="") -> (confirmado: bool, evidencia: str)
    donde resp_headers es una lista de pares (nombre, valor)."""

    def __init__(self, clase, metodo, url, headers, body, nota, confirmar):
        self.clase = clase
        self.metodo = metodo
        self.url = url
        self.headers = headers          # lista de pares (nombre, valor)
        self.body = body                # str (o "")
        self.nota = nota                # qué cambia la variante, para mostrar en la UI
        self.confirmar = confirmar      # función de confirmación (ver arriba)

    @property
    def texto(self) -> str:
        """La petición cruda lista para http_crudo.enviar (URL completa en la 1ra línea)."""
        lineas = "\n".join(f"{n}: {v}" for n, v in self.headers)
        return f"{self.metodo} {self.url}\n{lineas}\n\n{self.body or ''}"


# ---------- Helpers ----------

def _primer_redir(pares):
    """El nombre del primer parámetro de redirección (next, redirect, url...), o None."""
    for nombre, _ in pares:
        if (nombre or "").lower() in escaner.NOMBRES_REDIR:
            return nombre
    return None


def _sustituir(pares, nombre, valor):
    """Los pares con el PRIMER 'nombre' reemplazado por 'valor' (el resto igual)."""
    salida, hecho = [], False
    for n, v in pares:
        if not hecho and n == nombre:
            salida.append((n, valor))
            hecho = True
        else:
            salida.append((n, v))
    return salida


def _host_destino(location) -> str:
    """El host al que apunta un header Location, cubriendo también '//host' sin esquema."""
    loc = (location or "").strip()
    host = urlsplit(loc).hostname
    if not host and loc.startswith("//"):
        host = urlsplit("http:" + loc).hostname
    return (host or "").lower()


def _body_texto(pet) -> str:
    """El body de la request como texto (decodifica bytes si hace falta)."""
    body = escaner._campo(pet, "req_body")
    if not body:
        return ""
    if isinstance(body, (bytes, bytearray)):
        return body.decode("utf-8", "replace")
    return body


# ---------- Open redirect ----------

def _confirmar_redir(status, resp_headers, cuerpo=""):
    """Confirmado si la respuesta es un 3xx cuyo Location apunta al host centinela."""
    if 300 <= status < 400:
        for nombre, valor in resp_headers:
            if (nombre or "").lower() == "location" and _host_destino(valor).endswith(CANARIO):
                return True, f"Location: {valor}"
    return False, f"HTTP {status}: does not redirect to the sentinel host"


def _preparar_open_redirect(metodo, url, headers, body):
    """Variante: pone el parámetro de redirección apuntando al host centinela. Prueba en
    la query primero, y si no, en el body urlencoded. None si no hay param de redirección."""
    partes = urlsplit(url)
    # 1) parámetro de redirección en la query
    query = parse_qsl(partes.query, keep_blank_values=True)
    nombre = _primer_redir(query)
    if nombre is not None:
        nueva = urlencode(_sustituir(query, nombre, URL_CANARIO))
        url2 = urlunsplit((partes.scheme, partes.netloc, partes.path, nueva, partes.fragment))
        return Prueba("open-redirect-candidate", metodo, url2, headers, body,
                      f"{nombre} = {URL_CANARIO}", _confirmar_redir)
    # 2) parámetro de redirección en el body (formulario urlencoded)
    if body and "urlencoded" in escaner._header(headers, "content-type").lower():
        pares = parse_qsl(body, keep_blank_values=True)
        nombre = _primer_redir(pares)
        if nombre is not None:
            body2 = urlencode(_sustituir(pares, nombre, URL_CANARIO))
            return Prueba("open-redirect-candidate", metodo, url, headers, body2,
                          f"{nombre} = {URL_CANARIO}", _confirmar_redir)
    return None


# ---------- Re-chequeo de señales pasivas (headers, banners, form sin token) ----------
# No inyecta nada: vuelve a pedir la MISMA URL por GET (con la misma sesión) y corre el
# mismo detector del escáner sobre la respuesta nueva. Confirmado = la señal sigue ahí
# (no era algo de una sola respuesta, ej. una página de error o un caché viejo).

# Headers del body original que no tienen sentido en un GET sin body
HEADERS_SIN_BODY = {"content-type", "content-length"}
NOTA_RECHEQUEO = "a GET to the same URL (re-check, nothing injected)"


def _rechequeo(clase, detector):
    """Arma la función 'preparar' de un re-chequeo para una clase del escáner pasivo.
    Solo si la petición original fue GET: así repetirla no cambia nada en el servidor."""
    def preparar(metodo, url, headers, body):
        if metodo != "GET":
            return None
        hs = [(n, v) for n, v in headers if (n or "").lower() not in HEADERS_SIN_BODY]

        def confirmar(status, resp_headers, cuerpo=""):
            pet = {"metodo": "GET", "url": url, "req_headers": [list(h) for h in hs],
                   "req_body": None, "status": status,
                   "resp_headers": [list(h) for h in resp_headers], "resp_body": cuerpo}
            for h in detector(pet):
                if h["clase"] == clase:
                    return True, h["evidencia"]
            return False, f"HTTP {status}: no longer present"

        return Prueba(clase, "GET", url, hs, "", NOTA_RECHEQUEO, confirmar)
    return preparar


# ---------- Evaluar el resultado del envío ----------

# Resultados posibles (se guardan en hallazgos.prueba) y cómo se muestran en la UI
RESULTADOS = {"confirmado": "Confirmed", "no-confirmado": "Not confirmed", "error": "Error"}


def evaluar(prueba, respuesta: dict):
    """Recibe lo que devolvió http_crudo.enviar(prueba.texto, ...) y dice qué pasó.
    Devuelve (resultado, detalle): resultado es una clave de RESULTADOS."""
    if not respuesta or respuesta.get("error"):
        return "error", f"Request failed: {(respuesta or {}).get('error', 'no response')}"
    confirmado, evidencia = prueba.confirmar(
        respuesta.get("status") or 0, respuesta.get("headers") or [], respuesta.get("body") or "")
    numero = f" (test request #{respuesta['id']})" if respuesta.get("id") else ""
    return ("confirmado" if confirmado else "no-confirmado"), f"{prueba.nota} -> {evidencia}{numero}"


# ---------- Registro + API pública ----------

# Clase de hallazgo -> función que arma su prueba activa. Solo técnicas no destructivas.
PRUEBAS = {
    "open-redirect-candidate": _preparar_open_redirect,
    # Re-chequeos de las señales pasivas (fase "chequeos pasivos")
    "clickjacking": _rechequeo("clickjacking", escaner._headers_seguridad),
    "missing-hsts": _rechequeo("missing-hsts", escaner._headers_seguridad),
    "missing-csp": _rechequeo("missing-csp", escaner._headers_seguridad),
    "tech-banner": _rechequeo("tech-banner", escaner._banners),
    "csrf-form": _rechequeo("csrf-form", escaner._form_sin_token),
}


def tiene_prueba(clase) -> bool:
    """True si esa clase de hallazgo se puede probar automáticamente (sin cambiar datos)."""
    return clase in PRUEBAS


def preparar(clase, metodo, url, headers=None, body=""):
    """Arma la prueba activa para un hallazgo de 'clase' a partir de los componentes de la
    petición, o None si esa clase no tiene prueba automática o no hay nada que probar."""
    funcion = PRUEBAS.get(clase)
    if funcion is None:
        return None
    return funcion((metodo or "GET").upper(), url or "", list(headers or []), body or "")


def preparar_de_peticion(clase, pet):
    """Como preparar(), pero leyendo los componentes de una petición guardada (fila o dict)."""
    return preparar(clase,
                    escaner._campo(pet, "metodo", "GET"),
                    escaner._campo(pet, "url", ""),
                    escaner._headers(pet),
                    _body_texto(pet))
