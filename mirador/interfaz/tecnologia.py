# Fingerprint de tecnología: qué servidor, lenguaje, framework, CMS o CDN usa cada host,
# deducido SOLO de lo que mirador ya capturó (headers, cookies y HTML de las respuestas).
# No manda nada. Lógica pura (sin NiceGUI): la pestaña Discovery > Technologies la consume.
#
# Cada huella es: {"tecnologia", "categoria", "version", "evidencia"}.
# La versión sale solo cuando la respuesta la dice (ej: "nginx/1.18.0"); si no, queda "".

import json
import re
from urllib.parse import urlsplit

# Cuánto del body se mira (las firmas de HTML están arriba; no hace falta leer 5 MB)
TOPE_BODY = 200_000


# ---------- Reglas ----------

# Productos que aparecen en Server / X-Powered-By como "Nombre/versión"
# (minúsculas del nombre en el header -> (nombre lindo, categoría))
PRODUCTOS = {
    "nginx": ("nginx", "Web server"),
    "apache": ("Apache HTTP Server", "Web server"),
    "microsoft-iis": ("Microsoft IIS", "Web server"),
    "litespeed": ("LiteSpeed", "Web server"),
    "openresty": ("OpenResty", "Web server"),
    "caddy": ("Caddy", "Web server"),
    "envoy": ("Envoy", "Proxy"),
    "gunicorn": ("Gunicorn", "App server"),
    "uvicorn": ("Uvicorn", "App server"),
    "werkzeug": ("Werkzeug", "App server"),
    "jetty": ("Jetty", "App server"),
    "kestrel": ("Kestrel", "App server"),
    "tomcat": ("Apache Tomcat", "App server"),
    "apache-coyote": ("Apache Tomcat", "App server"),
    "cloudflare": ("Cloudflare", "CDN"),
    "amazons3": ("Amazon S3", "Hosting"),
    "awselb": ("AWS Elastic Load Balancer", "Proxy"),
    "gws": ("Google Web Server", "Web server"),
    "vercel": ("Vercel", "Hosting"),
    "netlify": ("Netlify", "Hosting"),
    "php": ("PHP", "Language"),
    "python": ("Python", "Language"),
    "asp.net": ("ASP.NET", "Framework"),
    "express": ("Express", "Framework"),
    "next.js": ("Next.js", "Framework"),
    "nuxt": ("Nuxt", "Framework"),
    "servlet": ("Java Servlet", "Language"),
    "jsf": ("JavaServer Faces", "Framework"),
    "plesk": ("Plesk", "Hosting panel"),
}

# Header que existe -> (tecnología, categoría). El valor se muestra como evidencia.
HEADERS_PRESENCIA = [
    ("cf-ray", "Cloudflare", "CDN"),
    ("x-amz-cf-id", "Amazon CloudFront", "CDN"),
    ("x-amz-request-id", "Amazon S3", "Hosting"),
    ("x-vercel-id", "Vercel", "Hosting"),
    ("x-nf-request-id", "Netlify", "Hosting"),
    ("x-varnish", "Varnish", "Cache"),
    ("x-drupal-cache", "Drupal", "CMS"),
    ("x-drupal-dynamic-cache", "Drupal", "CMS"),
    ("x-shopify-stage", "Shopify", "E-commerce"),
    ("x-wix-request-id", "Wix", "CMS"),
    ("x-github-request-id", "GitHub Pages", "Hosting"),
    ("x-akamai-transformed", "Akamai", "CDN"),
    ("x-fastly-request-id", "Fastly", "CDN"),
    ("x-azure-ref", "Azure Front Door", "CDN"),
    ("x-litespeed-cache", "LiteSpeed Cache", "Cache"),
]

# Headers cuyo valor ES la versión
HEADERS_VERSION = [
    ("x-aspnet-version", "ASP.NET", "Framework"),
    ("x-aspnetmvc-version", "ASP.NET MVC", "Framework"),
]

# Nombre de cookie (o prefijo, si termina en *) -> (tecnología, categoría)
COOKIES = [
    ("phpsessid", "PHP", "Language"),
    ("jsessionid", "Java", "Language"),
    ("asp.net_sessionid", "ASP.NET", "Framework"),
    (".aspnetcore.*", "ASP.NET Core", "Framework"),
    ("laravel_session", "Laravel", "Framework"),
    ("xsrf-token", "", ""),  # lo usan varios (Laravel, Angular): no dice nada solo
    ("ci_session", "CodeIgniter", "Framework"),
    ("connect.sid", "Express", "Framework"),
    ("csrftoken", "Django", "Framework"),
    ("_rails_session", "Ruby on Rails", "Framework"),
    ("wordpress_*", "WordPress", "CMS"),
    ("wp-settings-*", "WordPress", "CMS"),
    ("_shopify_*", "Shopify", "E-commerce"),
    ("__cf_bm", "Cloudflare", "CDN"),
    ("awsalb", "AWS Elastic Load Balancer", "Proxy"),
    ("bigipserver*", "F5 BIG-IP", "Load balancer"),
]

# Firmas en el HTML -> (tecnología, categoría). Regex sin mayúsculas/minúsculas.
CUERPO = [
    (r"/wp-content/|/wp-includes/", "WordPress", "CMS"),
    (r"__NEXT_DATA__|/_next/static/", "Next.js", "Framework"),
    (r"window\.__NUXT__|/_nuxt/", "Nuxt", "Framework"),
    (r"\bng-version=", "Angular", "JS framework"),
    (r"data-reactroot|__REACT_DEVTOOLS|react-dom(?:\.production)?(?:\.min)?\.js", "React", "JS framework"),
    (r"\bdata-v-[0-9a-f]{8}\b|vue(?:\.runtime)?(?:\.global)?(?:\.prod)?(?:\.min)?\.js", "Vue.js", "JS framework"),
    (r"jquery[.-]?(\d+\.\d+(?:\.\d+)?)?(?:\.min)?\.js", "jQuery", "JS library"),
    (r"Drupal\.settings|/sites/default/files/", "Drupal", "CMS"),
    (r"/media/jui/|Joomla!", "Joomla", "CMS"),
    (r"cdn\.shopify\.com|Shopify\.theme", "Shopify", "E-commerce"),
    (r"/static/version\d+/frontend/|Magento_", "Magento", "E-commerce"),
    (r"__VIEWSTATE", "ASP.NET Web Forms", "Framework"),
    (r"csrfmiddlewaretoken", "Django", "Framework"),
    (r"authenticity_token", "Ruby on Rails", "Framework"),
    (r"googletagmanager\.com/gtm\.js", "Google Tag Manager", "Analytics"),
    (r"google-analytics\.com/|gtag\(", "Google Analytics", "Analytics"),
    (r"bootstrap(?:\.bundle)?(?:\.min)?\.(?:css|js)", "Bootstrap", "UI framework"),
]
_CUERPO = [(re.compile(r, re.I), t, c) for r, t, c in CUERPO]

RE_GENERATOR = re.compile(
    r"""<meta[^>]+name\s*=\s*["']generator["'][^>]*content\s*=\s*["']([^"']+)["']"""
    r"""|<meta[^>]+content\s*=\s*["']([^"']+)["'][^>]*name\s*=\s*["']generator["']""", re.I)
RE_PRODUCTO = re.compile(r"([A-Za-z][A-Za-z0-9.\-_]*)(?:/([0-9][\w.\-]*))?")
RE_VERSION_SUELTA = re.compile(r"\d+(?:\.\d+)+")


# ---------- Helpers ----------

def _pares(crudo) -> list:
    """Headers guardados (JSON o lista) -> lista de pares [nombre, valor]."""
    if isinstance(crudo, (bytes, bytearray)):
        crudo = crudo.decode("utf-8", "replace")
    if isinstance(crudo, str):
        try:
            crudo = json.loads(crudo or "[]")
        except ValueError:
            return []
    return [p for p in (crudo or []) if isinstance(p, (list, tuple)) and len(p) == 2]


def _campo(pet, nombre):
    try:
        return pet[nombre]
    except (KeyError, IndexError):
        return None


def _huella(tecnologia, categoria, version, evidencia):
    return {"tecnologia": tecnologia, "categoria": categoria,
            "version": version or "", "evidencia": evidencia[:160]}


def _productos(valor, origen) -> list:
    """'Apache/2.4.41 (Ubuntu) PHP/7.4.3' -> Apache 2.4.41 y PHP 7.4.3 (los que conoce)."""
    salida = []
    for nombre, version in RE_PRODUCTO.findall(valor):
        conocido = PRODUCTOS.get(nombre.lower())
        if conocido:
            salida.append(_huella(conocido[0], conocido[1], version, f"{origen}: {valor}"))
    return salida


def _cookie_coincide(nombre, patron) -> bool:
    n = nombre.lower()
    return n.startswith(patron[:-1]) if patron.endswith("*") else n == patron


# ---------- API ----------

def huellas_de_peticion(pet) -> list:
    """Las tecnologías que delata una petición guardada (fila de SQLite o dict con
    resp_headers y resp_body). Puede repetir tecnologías: las junta huellas_por_host."""
    salida = []
    resp = _pares(_campo(pet, "resp_headers"))
    for nombre, valor in resp:
        bajo = (nombre or "").lower()
        valor = str(valor or "").strip()
        if not valor:
            continue
        if bajo in ("server", "x-powered-by"):
            salida += _productos(valor, nombre)
        for header, tecnologia, categoria in HEADERS_PRESENCIA:
            if bajo == header:
                salida.append(_huella(tecnologia, categoria, "", f"{nombre}: {valor}"))
        for header, tecnologia, categoria in HEADERS_VERSION:
            if bajo == header:
                salida.append(_huella(tecnologia, categoria, valor, f"{nombre}: {valor}"))
        if bajo == "x-generator":
            salida.append(_huella(valor.split()[0], "Generator",
                                  (RE_VERSION_SUELTA.findall(valor) or [""])[0], f"{nombre}: {valor}"))
        if bajo == "set-cookie":
            cookie = valor.split("=", 1)[0].strip()
            for patron, tecnologia, categoria in COOKIES:
                if tecnologia and _cookie_coincide(cookie, patron):
                    salida.append(_huella(tecnologia, categoria, "", f"cookie {cookie}"))

    tipo = next((str(v).lower() for n, v in resp if (n or "").lower() == "content-type"), "")
    cuerpo = _campo(pet, "resp_body")
    if cuerpo and "html" in tipo:
        if isinstance(cuerpo, (bytes, bytearray)):
            cuerpo = cuerpo[:TOPE_BODY].decode("utf-8", "replace")
        else:
            cuerpo = str(cuerpo)[:TOPE_BODY]
        for regex, tecnologia, categoria in _CUERPO:
            m = regex.search(cuerpo)
            if m:
                version = next((g for g in m.groups() if g), "") if m.groups() else ""
                salida.append(_huella(tecnologia, categoria, version, f"HTML: {m.group(0)}"))
        m = RE_GENERATOR.search(cuerpo)
        if m:
            texto = (m.group(1) or m.group(2)).strip()
            version = (RE_VERSION_SUELTA.findall(texto) or [""])[0]
            nombre = texto.split(version)[0].strip() if version else texto
            salida.append(_huella(nombre or texto, "Generator", version,
                                  f'<meta name="generator" content="{texto}">'))
    return salida


def huellas_por_host(peticiones, en_scope=None) -> dict:
    """Junta las huellas de muchas peticiones por host:
    {host: [{"tecnologia", "categoria", "version", "evidencia", "veces"}, ...]}.
    Una tecnología aparece una vez por host; si alguna respuesta dijo la versión, se queda
    con esa (y si hubo varias versiones distintas, las muestra todas). en_scope(url) opcional."""
    hosts = {}
    for pet in peticiones:
        url = _campo(pet, "url") or ""
        if en_scope and not en_scope(url):
            continue
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            continue
        if not host:
            continue
        por_tec = hosts.setdefault(host, {})
        for h in huellas_de_peticion(pet):
            actual = por_tec.get(h["tecnologia"])
            if actual is None:
                por_tec[h["tecnologia"]] = {**h, "versiones": [h["version"]] if h["version"] else [],
                                            "veces": 1}
                continue
            actual["veces"] += 1
            if h["version"] and h["version"] not in actual["versiones"]:
                actual["versiones"].append(h["version"])
                if not actual["version"]:
                    actual["evidencia"] = h["evidencia"]  # la evidencia que trae la versión
    salida = {}
    for host, por_tec in sorted(hosts.items()):
        if not por_tec:
            continue
        filas = []
        for h in por_tec.values():
            filas.append({"tecnologia": h["tecnologia"], "categoria": h["categoria"],
                          "version": ", ".join(h["versiones"]), "evidencia": h["evidencia"],
                          "veces": h["veces"]})
        salida[host] = sorted(filas, key=lambda f: (f["categoria"], f["tecnologia"]))
    return salida
