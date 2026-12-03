# Revisión de las respuestas de Discovery: busca señales de que una ruta encontrada
# POSIBLEMENTE filtra información (repositorio .git, .env, claves, volcados SQL,
# errores de depuración...). Solo mira el body que ya se bajó: no hace peticiones.
#
# También tiene la "huella" para los 200 falsos (soft-404): hay sitios que responden
# igual a cualquier ruta, exista o no. Discovery pide dos rutas inventadas por directorio
# y descarta los hallazgos que responden igual que ellas.
#
# Todo es "posible": sirve para saber dónde mirar primero; se confirma a mano.
# Acá está solo la lógica (sin pantalla), para poder testearla.

import hashlib
import re

# Cuánto del body se revisa (las firmas están al principio; un volcado de 50 MB no hace falta leerlo entero)
TOPE = 1_000_000

# Para ordenar: la más grave primero
ORDEN = {"high": 3, "medium": 2, "info": 1}

M = re.MULTILINE
I = re.IGNORECASE


def _re(patron, flags=0):
    return re.compile(patron, flags)


# (severidad, nombre, patrón principal, patrón que además tiene que estar o None)
# El patrón principal es el que se muestra como evidencia.
REGLAS_TEXTO = [
    # ----- high: secretos y archivos que no deberían estar publicados -----
    ("high", "Git repository exposed", _re(r"\Aref: refs/heads/\S+"), None),
    ("high", "Git config exposed", _re(r"repositoryformatversion\s*=\s*\d"), _re(r"^\[core\]", M)),
    ("high", ".env file exposed",
     _re(r"^[A-Z][A-Z0-9_]*(PASSWORD|PASSWD|SECRET|_KEY|TOKEN|APP_KEY|DB_[A-Z]+|AWS_[A-Z_]+)[A-Z0-9_]*\s*=.*$", M),
     _re(r"(^[A-Z][A-Z0-9_]*=.*\n){2,}", M)),
    ("high", "Private key", _re(r"-----BEGIN (RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY( BLOCK)?-----"), None),
    ("high", "AWS access key", _re(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"), None),
    ("high", "GitHub token", _re(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"), None),
    ("high", "Stripe live secret key", _re(r"\bsk_live_[0-9a-zA-Z]{20,}"), None),
    ("high", "Slack token", _re(r"\bxox[baprs]-[0-9A-Za-z-]{10,}"), None),
    ("high", "SQL dump", _re(r"^-- (MySQL dump|MariaDB dump|PostgreSQL database dump)", M), None),
    ("high", "SQL dump", _re(r"\bCREATE TABLE\b"), _re(r"\bINSERT INTO\b")),
    ("high", ".htpasswd exposed", _re(r"^[\w.@-]+:(\$apr1\$|\$2[aby]\$|\{SHA\})\S+", M), None),
    ("high", "Spring Boot actuator env", _re(r'"propertySources"\s*:'), _re(r'"activeProfiles"\s*:')),
    ("high", "WordPress config exposed", _re(r"define\(\s*['\"]DB_PASSWORD['\"]"), None),
    # ----- medium: información útil para atacar -----
    ("medium", "phpinfo() page", _re(r"PHP Version \d[\d.]*"), _re(r"phpinfo\(\)")),
    ("medium", "Directory listing", _re(r"<(title|h1)>\s*(Index of /|Directory listing for /)[^<]*", I), None),
    ("medium", "Python stack trace", _re(r"Traceback \(most recent call last\):"), None),
    ("medium", "Django debug page", _re(r"You're seeing this error because you have <code>DEBUG = True</code>"), None),
    ("medium", "Laravel debug page", _re(r"Illuminate\\[A-Za-z\\]+Exception|Whoops! There was an error"), None),
    ("medium", "Werkzeug debugger", _re(r"Werkzeug Debugger|The debugger caught an exception"), None),
    ("medium", "Spring error page", _re(r"Whitelabel Error Page"), None),
    ("medium", "ASP.NET error page", _re(r"Server Error in '[^']*' Application"), None),
    ("medium", "PHP error", _re(r"<b>(Fatal error|Warning|Parse error|Notice)</b>:.{0,300} on line <b>\d+</b>", re.S), None),
    ("medium", "Java stack trace", _re(r"\bat (java|javax|org\.springframework|org\.apache)\.[\w.$]+\([\w.]+\.java:\d+\)"), None),
    ("medium", "Apache server-status", _re(r"Apache Server Status for"), None),
    ("medium", "Google API key", _re(r"\bAIza[0-9A-Za-z_\-]{35}\b"), None),
    # ----- info: vale la pena mirarlo -----
    ("info", "Swagger / OpenAPI spec", _re(r'"(swagger|openapi)"\s*:\s*"\d'), None),
    ("info", "Private IP address",
     _re(r"\b(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"), None),
    ("info", "JWT", _re(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*"), None),
]

# Archivos binarios que se reconocen por sus primeros bytes: (bytes, nombre)
FIRMAS_BINARIAS = [
    (b"PK\x03\x04", "ZIP archive served (backup?)"),
    (b"\x1f\x8b", "GZIP archive served (backup?)"),
    (b"7z\xbc\xaf\x27\x1c", "7z archive served (backup?)"),
    (b"Rar!", "RAR archive served (backup?)"),
    (b"SQLite format 3\x00", "SQLite database served"),
    (b"JAVA PROFILE", "Java heap dump served"),
    (b"\x00\x00\x00\x01Bud1", ".DS_Store exposed (lists files)"),
]


def _evidencia(texto, inicio, fin, ancho=120):
    """El fragmento que hizo saltar la regla, con un poco de contexto, en una línea."""
    desde = max(0, inicio - 30)
    trozo = texto[desde:max(fin, desde + 1)][:ancho]
    trozo = " ".join(trozo.split())
    return ("…" if desde else "") + trozo + ("…" if fin - desde > ancho else "")


def analizar(url, body):
    """Devuelve lo que parece filtración: [{"severidad", "nombre", "evidencia"}, ...],
    de la más grave a la menos grave. Sin body, o sin nada raro: []."""
    if not body:
        return []
    crudo = body[:TOPE]
    resultado, vistos = [], set()

    def agregar(severidad, nombre, evidencia):
        if nombre not in vistos:  # una vez por nombre (ej: "SQL dump" tiene dos reglas)
            vistos.add(nombre)
            resultado.append({"severidad": severidad, "nombre": nombre, "evidencia": evidencia})

    for magia, nombre in FIRMAS_BINARIAS:
        if crudo.startswith(magia):
            agregar("medium", nombre,
                    f"starts with {magia[:8]!r}, {len(body)} bytes")

    # .svn: cualquier cosa que conteste dentro de /.svn/ (entries, wc.db...)
    if "/.svn/" in url:
        agregar("medium", "Subversion metadata exposed", url)

    texto = crudo.decode("utf-8", errors="replace")
    for severidad, nombre, patron, ademas in REGLAS_TEXTO:
        if nombre in vistos:
            continue
        m = patron.search(texto)
        if m and (ademas is None or ademas.search(texto)):
            agregar(severidad, nombre, _evidencia(texto, m.start(), m.end()))

    resultado.sort(key=lambda r: -ORDEN[r["severidad"]])
    return resultado


def peor(revision):
    """La severidad más grave de una revisión ("high", "medium", "info"), o "" si no hay nada."""
    return max((r["severidad"] for r in revision), key=ORDEN.get, default="")


# ---------- 200 falsos (soft-404) ----------

def huella(status, body, palabra):
    """Cómo respondió una ruta: (status, largo, hash del body sin la palabra pedida).
    Se borra la palabra porque muchas páginas de "no encontrado" la repiten
    ("No existe /abc123"), y así dos rutas distintas dan el mismo hash."""
    body = body or b""
    limpio = body.replace(palabra.encode("utf-8", errors="ignore"), b"") if palabra else body
    return status, len(body), hashlib.sha1(limpio).hexdigest()


def parece_comodin(huella_hallazgo, huellas_base):
    """True si el hallazgo responde igual que alguna ruta inventada del mismo directorio:
    mismo status y (mismo contenido, o largo casi igual: ±20 bytes o ±2%)."""
    status, largo, hash_ = huella_hallazgo
    for status_b, largo_b, hash_b in huellas_base:
        if status != status_b:
            continue
        if hash_ == hash_b or abs(largo - largo_b) <= max(20, 0.02 * max(largo, largo_b)):
            return True
    return False
