# Censura para la revisión con IA (Issues > Review with AI): arma el texto de un issue
# (petición + respuesta) con los datos sensibles reemplazados por marcadores.
#
# Se conserva lo que sirve para razonar (nombres de cookies y parámetros, atributos, headers,
# ids numéricos cortos) y se reemplazan los VALORES. El mismo valor lleva siempre el mismo
# marcador (<cookie-1>): así se nota si algo que se mandó vuelve en la respuesta.
#
# OJO: es por patrones, así que puede dejar pasar algo (ej: un nombre propio suelto en el
# HTML). Por eso la UI muestra el texto antes. Ante la duda, censura de más.
#
# Lógica pura (sin NiceGUI). No manda nada a ningún lado.

import html
import json
import re
from collections import Counter
from urllib.parse import quote, unquote_plus

from mirador.interfaz import escaner, http_crudo, secretos

LIMITE_ANALISIS = 300_000   # de un body más largo no se mira (ni se muestra) el resto
LIMITE_REQ = 6_000            # caracteres de cada parte que quedan en el texto final
LIMITE_RESP = 10_000
LIMITE_HEADERS = 8_000
MAX_NIVELES = 3               # valores codificados adentro de otros valores

# ---------- Qué nombres guardan datos sensibles ----------

# Palabras sueltas del nombre: "user_email", "userEmail" y "user-email" tienen "email"
PALABRAS = {
    "token", "tokens", "secret", "secrets", "pass", "password", "passwd", "pwd", "pw", "passcode",
    "passphrase", "auth", "authorization", "jwt", "bearer", "session", "sess", "sid", "csrf",
    "xsrf", "otp", "mfa", "totp", "pin", "ssn", "cvv", "cvc", "iban", "signature", "sig", "nonce",
    "credential", "credentials", "assertion", "cookie", "cookies", "username", "email", "emails",
    "mail", "phone", "phones", "telephone", "mobile", "tel", "address", "addresses", "street",
    "zip", "zipcode", "postcode", "dob", "birthday", "passport", "surname",
}
# Pedazos del nombre todo junto: "x-api-key", "apiKey" y "APIKEY" -> "apikey"
JUNTAS = (
    "apikey", "accesskey", "privatekey", "secretkey", "password", "passwd", "accesstoken",
    "refreshtoken", "idtoken", "authtoken", "creditcard", "cardnumber", "accountnumber",
    "firstname", "lastname", "fullname", "phonenumber", "dateofbirth", "birthdate", "sessionid",
    "socialsecurity", "samlresponse", "csrf", "xsrf",
)
# Solo como parámetro de URL o formulario (OAuth). En un JSON suelen ser datos comunes.
SOLO_PARAMETROS = {"code", "state", "ticket", "user"}
# Valores que no revelan nada y ayudan a entender la petición
INOCENTES = {"", "true", "false", "null", "undefined", "none", "0", "1"}

RE_PALABRA = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")


def es_sensible(nombre, parametro=False) -> bool:
    """True si un campo con ese nombre suele guardar un secreto o un dato personal."""
    nombre = nombre or ""
    palabras = {p.lower() for p in RE_PALABRA.findall(nombre)}
    junto = re.sub(r"[^a-z0-9]", "", nombre.lower())
    return (bool(palabras & PALABRAS) or any(j in junto for j in JUNTAS)
            or (parametro and junto in SOLO_PARAMETROS))


# ---------- Patrones ----------

RE_MARCADOR = re.compile(r"<[a-z][a-z0-9-]*-\d+>")
RE_JWT = re.compile(r"\beyJ[\w-]{8,}\.[\w-]+(?:\.[\w-]*)*")
RE_EMAIL = re.compile(r"[\w.+%-]{1,64}(?:@|%40)[\w-]{1,63}(?:\.[\w-]{1,63}){1,5}")
RE_DOMINIO_EMAIL = re.compile(r"(?:@|%40)[\w-]{1,63}(?:\.[\w-]{1,63}){1,5}")   # ver _emails()
RE_USUARIO_EMAIL = re.compile(r"[\w.+%-]+\Z")
RE_UUID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")
RE_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY[A-Z ]*-----.*?(?:-----END [A-Z ]*-----|\Z)", re.S)
RE_CONEXION = re.compile(r"\b(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|redis)://[^\s\"'<>]+")
RE_URL_CLAVE = re.compile(r"(?<=://)[^/\s@:\"'<>]+:[^/\s@\"'<>]+(?=@)")
RE_TELEFONO = re.compile(r"(?<![\w.])(?:\+\d[\d ().-]{7,18}\d|\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4})(?![\w.])")
RE_SSN = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
RE_TARJETA = re.compile(r"(?<![\w.-])\d(?:[ -]?\d){12,18}(?![\w.-])")
# Sin "/" adelante: así no toca "Chrome/148.0.0.0" ni el host de "http://127.0.0.1"
RE_IP = re.compile(r"(?<![\w./])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
RE_LARGO = re.compile(r"(?<![A-Za-z0-9_+=-])[A-Za-z0-9_+=-]{20,}")
RE_BASE64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+][A-Za-z0-9+/]{39,}={0,2}")

# "clave": "valor"   clave: 'valor'   'clave': 123
RE_CLAVE_VALOR = re.compile(
    r"""(?P<antes>(?P<q>["']?)(?<![\w.$-])(?P<nombre>[A-Za-z_$][\w.$-]{0,120})(?P=q)\s*[:=]\s*)"""
    r"""(?:"(?P<doble>(?:\\.|[^"\\])*)"|'(?P<simple>(?:\\.|[^'\\])*)'|(?P<num>-?\d[\d.]*))""", re.S)
# JSON adentro de un string: \"clave\":\"valor\"
RE_CLAVE_ESCAPADA = re.compile(
    r"""(?P<antes>(?<!\\)\\{1,7}"(?P<nombre>[\w.$-]{1,60})\\{1,7}"\s*:\s*\\{1,7}")(?P<valor>.{0,4000}?)(?=\\{1,7}")""", re.S)
RE_ASIGNACION = re.compile(r"(?<![\w.\[\]%-])(?P<nombre>[\w.\[\]%-]{1,80})=(?P<valor>[^&\s\"'<>;#]+)")
RE_TAG = re.compile(r"""<(?:input|meta)\b(?:"[^"]{0,4000}"|'[^']{0,4000}'|[^<>"'])*>""", re.I)
RE_ATRIBUTO = re.compile(r"""(?<![\w-])(?P<nombre>[\w-]{1,100})\s*=\s*(?:"(?P<doble>[^"]*)"|'(?P<simple>[^']*)'|(?P<suelto>[^\s"'>]+))""")
RE_XML = re.compile(r"<(?P<nombre>[\w:.-]{1,60})>(?P<valor>[^<]{1,2000})(?=</)")
RE_NOMBRE_MULTIPART = re.compile(r'\bname="([^"\n]*)"')


def _parece_token(texto) -> bool:
    """Mezcla letras y números en un pedazo largo (no es una palabra-con-guiones)."""
    return any(len(p) >= 12 and re.search(r"\d", p) and re.search(r"[A-Za-z]", p)
               for p in re.split(r"[-_=+]", texto)) or (
        len(texto) >= 28 and len(re.findall(r"\d", texto)) >= 3
        and bool(re.search(r"[a-z]", texto)) and bool(re.search(r"[A-Z]", texto)))


def _luhn(texto) -> bool:
    """El control que cumplen los números de tarjeta."""
    suma = 0
    for i, d in enumerate(reversed(re.sub(r"\D", "", texto))):
        n = int(d) * (2 if i % 2 else 1)
        suma += n - 9 if n > 9 else n
    return suma % 10 == 0


# ---------- El censor ----------

class Censor:
    """Recuerda qué marcador le tocó a cada valor. Se usa UNO por issue, para que petición,
    respuesta y evidencia compartan marcadores."""

    def __init__(self):
        self.marcadores = {}     # valor -> marcador
        self.globales = {}       # valor a buscar en TODO el texto -> marcador
        self.conteo = Counter()  # tipo -> cuántos valores distintos

    def _tipo(self, valor, tipo):
        """Un tipo más preciso si el valor se reconoce (ayuda a la IA: no es lo mismo una
        clave pública de Google que una de AWS)."""
        for regla in secretos.REGLAS:
            if not regla["contexto"] and regla["patron"].fullmatch(valor):
                nombre = regla["nombre"].split("(")[0].strip().lower()
                return re.sub(r"[^a-z0-9]+", "-", nombre)
        if RE_JWT.fullmatch(valor):
            return "jwt"
        if RE_EMAIL.fullmatch(valor):
            return "email"
        return tipo

    def marca(self, valor, tipo="secret", en_todos_lados=True) -> str:
        """El marcador de un valor (siempre el mismo para el mismo valor)."""
        if valor.strip().lower() in INOCENTES or RE_MARCADOR.fullmatch(valor):
            return valor
        plano = html.unescape(unquote_plus(valor))
        if plano not in self.marcadores:
            tipo = self._tipo(plano, tipo)
            self.conteo[tipo] += 1
            self.marcadores[plano] = f"<{tipo}-{self.conteo[tipo]}>"
        marcador = self.marcadores[plano]
        if en_todos_lados and len(plano) >= 4:
            # Cómo puede volver a aparecer: tal cual, codificado en URL, en HTML o en JSON
            for forma in (valor, plano, quote(plano, safe=""), html.escape(plano),
                          json.dumps(plano)[1:-1], json.dumps(plano, ensure_ascii=False)[1:-1]):
                self.globales[forma] = marcador
        return marcador

    # ----- Partes con estructura -----

    def headers(self, pares) -> str:
        lineas = []
        for nombre, valor in pares:
            bajo = (nombre or "").lower()
            valor = valor or ""
            if bajo == "cookie":
                valor = "; ".join(self._cookie(c.strip()) for c in valor.split(";") if c.strip())
            elif bajo == "set-cookie":
                cookie, punto, atributos = valor.partition(";")
                valor = self._cookie(cookie.strip()) + punto + atributos
            elif es_sensible(bajo) and not bajo.startswith("access-control-"):
                esquema, espacio, resto = valor.partition(" ")
                if bajo.endswith("authorization") and resto:
                    valor = esquema + espacio + self.marca(resto)   # se ve si es Bearer o Basic
                else:
                    valor = self.marca(valor)
            else:
                valor = self.texto(valor)
            lineas.append(f"{nombre}: {valor}")
        return "\n".join(lineas)

    def _cookie(self, texto):
        nombre, igual, valor = texto.partition("=")
        if not igual:
            return self.marca(texto, "cookie", False)
        # Un valor corto y común ("light", "accept") no se busca en el resto del texto:
        # reemplazaría palabras que no tienen nada que ver
        propio = len(valor) >= 8 and bool(re.search(r"\d", valor))
        return f"{nombre}={self.marca(valor, 'cookie', propio or es_sensible(nombre))}"

    def url(self, url, nivel=0) -> str:
        base, pregunta, resto = url.partition("?")
        query, numeral, fragmento = resto.partition("#")
        return (self.texto(base, nivel) + pregunta + self.formulario(query, nivel)
                + numeral + self.texto(fragmento, nivel))

    def formulario(self, texto, nivel=0) -> str:
        """Pares nombre=valor separados por & (query string o body urlencoded)."""
        partes = []
        for par in texto.split("&"):
            nombre, igual, valor = par.partition("=")
            if igual and es_sensible(unquote_plus(nombre), parametro=True):
                valor = self.marca(valor)
            elif igual:
                valor = self._codificado(valor, nivel)
            else:
                nombre = self._codificado(nombre, nivel)
            partes.append(nombre + igual + valor)
        return "&".join(partes)

    def _codificado(self, valor, nivel):
        """Un valor puede traer otra URL o un JSON adentro. Si ahí hay algo que censurar,
        se muestra decodificado y censurado; si no, queda como estaba."""
        plano = unquote_plus(valor)
        if nivel < MAX_NIVELES:
            censurado = (self.url(plano, nivel + 1) if plano.startswith(("http://", "https://", "/"))
                         else self.texto(plano, nivel + 1))
        else:
            censurado = self.marca(plano) if len(plano) >= 20 else plano
        return valor if censurado == plano else censurado

    def body(self, cuerpo, tipo_contenido="") -> str:
        """Un body guardado (bytes o texto) -> texto censurado, sin recortar."""
        if not cuerpo:
            return ""
        if isinstance(cuerpo, str):
            cuerpo = cuerpo.encode("utf-8", "replace")
        if http_crudo.body_binario(cuerpo):
            return f"[binary content: {len(cuerpo)} bytes, not included]"
        texto = cuerpo.decode("utf-8").replace("\r\n", "\n")
        aviso = ""
        if len(texto) > LIMITE_ANALISIS:
            # El corte puede partir un secreto al medio: se tira también el final
            texto = texto[:LIMITE_ANALISIS - 5000]
            aviso = "\n[... rest of the body not included]"
        tipo = (tipo_contenido or "").lower()
        if "urlencoded" in tipo:
            return self.formulario(texto) + aviso
        if "multipart" in tipo:
            texto = "\n--".join(self._parte_multipart(p) for p in texto.split("\n--"))
        self._recorrer_json(texto)
        return self.texto(texto) + aviso

    def _parte_multipart(self, parte):
        """Headers de la parte, línea vacía y el valor del campo."""
        cabeza, vacia, valor = parte.partition("\n\n")
        nombre = RE_NOMBRE_MULTIPART.search(cabeza)
        if vacia and nombre and es_sensible(nombre[1], parametro=True):
            valor = self.marca(valor)
        return cabeza + vacia + valor

    def _recorrer_json(self, texto):
        """Si es JSON, anota lo que cuelga de una clave sensible aunque sea una lista o un
        objeto ("emails": [...], "address": {...}). El reemplazo lo hace globalizar()."""
        if texto.lstrip()[:1] not in ("{", "["):
            return
        try:
            pendientes = [(json.loads(texto), False)]
        except (ValueError, RecursionError):
            return
        while pendientes:
            nodo, sensible = pendientes.pop()
            if isinstance(nodo, dict):
                pendientes += [(v, sensible or es_sensible(k)) for k, v in nodo.items()]
            elif isinstance(nodo, list):
                pendientes += [(v, sensible) for v in nodo]
            elif sensible and nodo is not None and not isinstance(nodo, bool):
                self.marca(str(nodo))

    # ----- Texto libre -----

    def _si_sensible(self, m):
        if not es_sensible(m["nombre"]):
            return m.group(0)
        return m["antes"] + self.marca(m["valor"])

    def _clave_valor(self, m):
        if not es_sensible(m["nombre"]):
            return m.group(0)
        if m["doble"] is not None:
            return f'{m["antes"]}"{self.marca(m["doble"])}"'
        if m["simple"] is not None:
            return f"{m['antes']}'{self.marca(m['simple'])}'"
        return m["antes"] + self.marca(m["num"])

    def _tag(self, m):
        """<input name="csrf" value="..."> y <meta name="csrf-token" content="...">"""
        atributos = {a["nombre"].lower(): a["doble"] or a["simple"] or a["suelto"] or ""
                     for a in RE_ATRIBUTO.finditer(m.group(0))}
        nombres = (atributos.get("name"), atributos.get("id"), atributos.get("property"))
        if not (any(es_sensible(n) for n in nombres) or atributos.get("type", "").lower() == "password"):
            return m.group(0)

        def valor(a):
            if a["nombre"].lower() not in ("value", "content"):
                return a.group(0)
            return f'{a["nombre"]}="{self.marca(a["doble"] or a["simple"] or a["suelto"] or "")}"'
        return RE_ATRIBUTO.sub(valor, m.group(0))

    def _emails(self, texto):
        """Busca primero el @dominio y mira para atrás: con RE_EMAIL directo, un body largo
        sin ninguna @ tardaba segundos."""
        salida, desde = [], 0
        for m in RE_DOMINIO_EMAIL.finditer(texto):
            usuario = RE_USUARIO_EMAIL.search(texto[max(desde, m.start() - 64):m.start()])
            if usuario:
                inicio = m.start() - len(usuario.group(0))
                salida += [texto[desde:inicio], self.marca(texto[inicio:m.end()], "email")]
                desde = m.end()
        return "".join(salida) + texto[desde:]

    def texto(self, texto, nivel=0) -> str:
        """Censura texto sin estructura conocida (HTML, JS, JSON, un header...)."""
        if not texto:
            return ""
        # 1) Por nombre del campo (antes que los patrones: así se tapa el valor entero)
        texto = RE_PEM.sub(lambda m: self.marca(m.group(0), "private-key"), texto)
        texto = RE_TAG.sub(self._tag, texto)
        texto = RE_CLAVE_ESCAPADA.sub(self._si_sensible, texto)
        texto = RE_CLAVE_VALOR.sub(self._clave_valor, texto)
        texto = RE_XML.sub(lambda m: f"<{m['nombre']}>{self.marca(m['valor'])}"
                           if es_sensible(m["nombre"]) else m.group(0), texto)
        texto = RE_ASIGNACION.sub(lambda m: f"{m['nombre']}={self.marca(m['valor'])}"
                                  if es_sensible(m["nombre"]) else m.group(0), texto)
        # 2) Por la forma del valor
        texto = RE_CONEXION.sub(lambda m: self.marca(m.group(0), "connection-string"), texto)
        texto = RE_URL_CLAVE.sub(lambda m: self.marca(m.group(0), "credentials"), texto)
        for regla in secretos.REGLAS:
            if not regla["contexto"]:   # Firebase: su clave la tapa la regla de Google
                texto = regla["patron"].sub(lambda m: self.marca(m.group(0)), texto)
        texto = RE_JWT.sub(lambda m: self.marca(m.group(0), "jwt"), texto)
        texto = self._emails(texto)
        texto = RE_UUID.sub(lambda m: self.marca(m.group(0), "uuid"), texto)
        texto = RE_SSN.sub(lambda m: self.marca(m.group(0), "ssn"), texto)
        texto = RE_TELEFONO.sub(lambda m: self.marca(m.group(0), "phone"), texto)
        texto = RE_TARJETA.sub(lambda m: self.marca(m.group(0), "card")
                               if _luhn(m.group(0)) else m.group(0), texto)
        texto = RE_IP.sub(lambda m: self.marca(m.group(0), "ip"), texto)
        texto = RE_BASE64.sub(lambda m: self.marca(m.group(0), "token")
                              if _parece_token(m.group(0)) else m.group(0), texto)
        return RE_LARGO.sub(lambda m: self.marca(m.group(0), "token")
                            if _parece_token(m.group(0)) else m.group(0), texto)

    def globalizar(self, texto) -> str:
        """Última pasada: los valores ya conocidos, aparezcan donde aparezcan (ej: una cookie
        repetida en el HTML). Va al final, cuando ya se recorrió todo."""
        if not self.globales or not texto:
            return texto
        formas = sorted(self.globales, key=len, reverse=True)
        # Los cortos solo como palabra entera, para no romper palabras más largas
        patron = re.compile("|".join(
            re.escape(f) if len(f) >= 8 else rf"(?<![A-Za-z0-9]){re.escape(f)}(?![A-Za-z0-9])"
            for f in formas))
        salida, desde = [], 0
        for m in RE_MARCADOR.finditer(texto):   # sin tocar los marcadores ya puestos
            salida.append(patron.sub(lambda x: self.globales[x.group(0)], texto[desde:m.start()]))
            salida.append(m.group(0))
            desde = m.end()
        salida.append(patron.sub(lambda x: self.globales[x.group(0)], texto[desde:]))
        return "".join(salida)


# ---------- Recorte ----------

def recortar(texto, limite, pistas=()) -> str:
    """Deja 'limite' caracteres: el principio y la zona donde aparece la primera pista."""
    if len(texto) <= limite:
        return texto
    lugar = next((texto.find(p) for p in pistas if len(p) >= 4 and p in texto), -1)
    if lugar < limite * 3 // 4:   # sin pista, o ya entra en el principio
        return texto[:limite] + f"\n[... {len(texto) - limite} characters omitted]"
    cabeza, ventana = limite // 4, limite * 3 // 4
    desde = max(cabeza, lugar - ventana // 2)
    hasta = min(len(texto), desde + ventana)
    final = f"\n[... {len(texto) - hasta} characters omitted]" if hasta < len(texto) else ""
    return (f"{texto[:cabeza]}\n[... {desde - cabeza} characters omitted]\n"
            f"{texto[desde:hasta]}{final}")


def _pistas(evidencia, fila) -> list:
    """Qué buscar en la respuesta para recortar cerca: la evidencia, sus partes y los valores
    de los parámetros que nombra (en "reflected input" la evidencia trae solo los nombres)."""
    partes = [p.strip() for p in re.split(r"[;,\n]| — ", evidencia)]
    headers = escaner._headers(fila)
    valores = [v for n, v in escaner._params_query(fila["url"]) + escaner._params_body(fila, headers)
               if n and n in evidencia]
    return [evidencia, *valores, *partes]


# ---------- El texto de un issue ----------

def _censurar_issue(hallazgo, fila):
    """El trabajo de texto_issue, pero devuelve también el Censor (para sacar el mapa de
    marcadores). Lo usan texto_issue y mapa_marcadores."""
    c = Censor()
    req_h, resp_h = escaner._headers(fila), escaner._parse_headers(fila["resp_headers"])
    # Primero se recorre TODO (se juntan los valores) y recién después se globaliza y recorta
    url = c.url(fila["url"])
    req_headers = c.headers(req_h)
    req_body = c.body(fila["req_body"], escaner._header(req_h, "content-type"))
    resp_headers = c.headers(resp_h)
    resp_body = c.body(fila["resp_body"], escaner._header(resp_h, "content-type"))
    pistas = [c.globalizar(c.texto(p)) for p in _pistas(hallazgo["evidencia"] or "", fila)]
    evidencia = pistas[0]
    url, req_headers, req_body, resp_headers, resp_body = (
        c.globalizar(t) for t in (url, req_headers, req_body, resp_headers, resp_body))

    status = "(no response)" if fila["status"] is None else f"HTTP {fila['status']}"
    texto = "\n".join([
        "===== ISSUE =====",
        f"Class: {hallazgo['clase']}",
        f"Name: {hallazgo['nombre']}",
        f"Scanner severity: {hallazgo['severidad']}",
        f"Evidence: {evidencia}",
        "",
        "===== REQUEST =====",
        f"{fila['metodo']} {recortar(url, LIMITE_REQ)}",
        recortar(req_headers, LIMITE_HEADERS),
        "",
        recortar(req_body, LIMITE_REQ),
        "",
        "===== RESPONSE =====",
        status,
        recortar(resp_headers, LIMITE_HEADERS),
        "",
        recortar(resp_body, LIMITE_RESP, pistas),
    ])
    return c, {"texto": texto, "conteo": dict(c.conteo)}


def texto_issue(hallazgo, fila) -> dict:
    """El texto censurado de un issue: {"texto", "conteo": {tipo: cuántos}}."""
    return _censurar_issue(hallazgo, fila)[1]


def mapa_marcadores(hallazgo, fila) -> dict:
    """{marcador: valor_real} del mismo censurado. Sirve para que una receta de prueba que
    reusa un valor (ej: <token-1>) termine con el valor verdadero en la petición real."""
    censor = _censurar_issue(hallazgo, fila)[0]
    return {marcador: valor for valor, marcador in censor.marcadores.items()}


def texto_crudo(texto) -> dict:
    """Censura un request suelto (lo que haya en la caja del Repeater). Devuelve
    {"texto", "conteo", "mapa"}. Sin estructura de issue: se trata todo como texto libre,
    salvo la primera línea (método + URL) y los headers, que se tratan como tales."""
    c = Censor()
    primera, _, resto = (texto or "").replace("\r\n", "\n").partition("\n")
    cabeza, sep, body = resto.partition("\n\n")
    pares = []
    for linea in cabeza.split("\n"):
        if ":" in linea and not linea.startswith(":"):
            n, _, v = linea.partition(":")
            pares.append((n.strip(), v.strip()))
    metodo, espacio, url = primera.partition(" ")
    url = c.globalizar(c.url(url))
    headers = c.globalizar(c.headers(pares))
    cuerpo = c.globalizar(c.body(body.encode("utf-8", "replace")))
    salida = metodo + espacio + url + "\n" + headers + (sep + cuerpo if sep else "")
    mapa = {marcador: valor for valor, marcador in c.marcadores.items()}
    return {"texto": salida, "conteo": dict(c.conteo), "mapa": mapa}


def resumen(conteo) -> str:
    """{"cookie": 3, "email": 1} -> "4 values redacted: 3 cookie, 1 email"."""
    if not conteo:
        return "Nothing was redacted: check the text carefully"
    partes = ", ".join(f"{n} {t}" for t, n in sorted(conteo.items(), key=lambda x: (-x[1], x[0])))
    return f"{sum(conteo.values())} values redacted: {partes}"
