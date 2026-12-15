# Descubrir rutas probando una lista de palabras (estilo feroxbuster) (Fase 7).
#
# Cómo funciona:
#   1. Se parte de una URL base, ej: https://sitio.com/
#   2. Por cada palabra de la lista se pide https://sitio.com/<palabra>
#   3. Las que responden con un código "interesante" (200, 301, 403...) son hallazgos.
#   4. Recursión: si un hallazgo es un directorio (ej: /admin redirige a /admin/),
#      se vuelve a probar toda la lista adentro de él, hasta la profundidad elegida.
#   5. 200 falsos: antes de cada directorio se piden 2 rutas inventadas. Si un hallazgo
#      responde igual que ellas, el sitio contesta así a todo: se descarta (y se cuenta).
#   6. Cada hallazgo se revisa (revisar.py) por si POSIBLEMENTE filtra algo.
#
# Acá está solo la lógica (sin pantalla), para poder testearla. La pestaña está en
# interfaz/discovery.py.

import asyncio
import base64
import json
import re
import secrets
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import httpx

from mirador.config import RUTA_DB
from mirador.interfaz import http_crudo, revisar

# La wordlist que viene con mirador (SecLists, Discovery/Web-Content/common.txt)
LISTA_INCLUIDA = Path(__file__).parent.parent / "listas" / "common.txt"
# Lista chica propia de archivos ocultos / olvidados (.env, .git/HEAD, backups, dumps...)
LISTA_OCULTOS = Path(__file__).parent.parent / "listas" / "ocultos.txt"
# Lista chica propia de rutas de API (swagger/openapi, graphql, health...) para el lote
LISTA_API = Path(__file__).parent.parent / "listas" / "api.txt"

CODIGOS_DEFECTO = "200,204,301,302,307,308,401,403,405"
REDIRECCIONES = {301, 302, 303, 307, 308}
# Rutas inventadas que se piden por directorio para reconocer los 200 falsos
VECES_CALIBRAR = 2
# Caracteres que se dejan tal cual en la palabra. Algunas palabras traen su propia
# query a propósito (ej: "render?url=https://..."), por eso van ? = & :
SEGUROS = "/._-~@+?=&:%"


def leer_lista(texto):
    """Pasa el texto de una wordlist a una lista de palabras: sin líneas vacías,
    sin comentarios (#), sin la / del principio y sin repetidas (respeta el orden)."""
    palabras, vistas = [], set()
    for linea in (texto or "").splitlines():
        palabra = linea.strip()
        if not palabra or palabra.startswith("#"):
            continue
        palabra = palabra.lstrip("/")
        if palabra and palabra not in vistas:
            vistas.add(palabra)
            palabras.append(palabra)
    return palabras


def cargar_lista_incluida(ruta=LISTA_INCLUIDA):
    """Lee una de las listas que vienen con mirador (common.txt por defecto, u ocultos.txt)."""
    return leer_lista(ruta.read_text(encoding="utf-8", errors="replace"))


# ---------- Otras listas de SecLists (se bajan la primera vez y quedan en datos/listas/) ----------

URL_SECLISTS = "https://raw.githubusercontent.com/danielmiessler/SecLists/master/Discovery/Web-Content/"
CARPETA_CACHE = RUTA_DB.parent / "listas"   # datos/ no va a git
TOPE_DESCARGA = 20_000_000                  # 20 MB: la más grande de la carpeta tiene ~15 MB

# Las más útiles para bug bounty: (archivo dentro de Discovery/Web-Content, descripción)
CATALOGO = [
    ("quickhits.txt", "sensitive files: .git, .env, backups, panels · 40 KB"),
    ("versioning_metafiles.txt", ".git, .svn, .hg and other version control metadata · 2 KB"),
    ("Common-DB-Backups.txt", "database backups (.sql, .bak...) · 5 KB"),
    ("api/api-endpoints.txt", "common API endpoints · 5 KB"),
    ("common-api-endpoints-mazen160.txt", "more API endpoints · 1 KB"),
    ("graphql.txt", "GraphQL paths · 2 KB"),
    ("big.txt", "like common.txt but bigger (~20k) · 166 KB"),
    ("raft-small-directories.txt", "directories (~20k) · 163 KB"),
    ("raft-medium-directories.txt", "directories (~30k) · 250 KB"),
    ("raft-large-directories.txt", "directories (~62k) · 542 KB"),
    ("raft-small-files.txt", "files (~11k) · 148 KB"),
    ("raft-medium-files.txt", "files (~17k) · 224 KB"),
    ("raft-small-words.txt", "words (~43k) · 349 KB"),
    ("DirBuster-2007_directory-list-2.3-small.txt", "DirBuster classic (~87k) · 725 KB"),
    ("DirBuster-2007_directory-list-2.3-medium.txt", "DirBuster classic (~220k, slow) · 2 MB"),
]


def nombre_seclists_valido(nombre):
    """Un archivo .txt dentro de Discovery/Web-Content, ej: 'raft-large-words.txt' o
    'api/objects.txt'. Sin '..' ni rutas absolutas (se usa para armar una ruta local)."""
    nombre = (nombre or "").strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._\-/]+\.txt", nombre) or ".." in nombre or "//" in nombre:
        return ""
    return nombre


def ruta_cache(nombre, carpeta=None):
    return (carpeta or CARPETA_CACHE) / nombre.replace("/", "__")


async def obtener_lista_seclists(nombre, cliente=None, carpeta=None):
    """Devuelve las palabras de una lista de SecLists. Si ya se bajó, la lee de
    datos/listas/; si no, la baja de GitHub y la guarda. Lanza ValueError si falla."""
    valido = nombre_seclists_valido(nombre)
    if not valido:
        raise ValueError(f"Invalid list name: {nombre!r} (e.g. raft-medium-words.txt)")
    ruta = ruta_cache(valido, carpeta)
    if not ruta.exists():
        propio = cliente is None
        cliente = cliente or httpx.AsyncClient(timeout=60.0, follow_redirects=True)
        try:
            r = await cliente.get(URL_SECLISTS + valido)
        except httpx.HTTPError as error:
            raise ValueError(f"Could not download {valido}: {type(error).__name__}: {error}")
        finally:
            if propio:
                await cliente.aclose()
        if r.status_code == 404:
            raise ValueError(f"{valido} does not exist in SecLists (Discovery/Web-Content)")
        if r.status_code != 200:
            raise ValueError(f"Could not download {valido}: GitHub answered {r.status_code}")
        if len(r.content) > TOPE_DESCARGA:
            raise ValueError(f"{valido} is bigger than 20 MB, not downloading it")
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(r.content)
    return leer_lista(ruta.read_text(encoding="utf-8", errors="replace"))


def normalizar_base(url):
    """Deja la URL base lista para pegarle palabras: con http(s)://, sin query ni #,
    y terminada en /. Lanza ValueError si no se entiende."""
    url = (url or "").strip()
    if not url:
        raise ValueError("Enter a base URL, e.g. https://site.com/")
    if "://" not in url:
        url = "https://" + url
    partes = urlsplit(url)
    if partes.scheme not in ("http", "https") or not partes.netloc:
        raise ValueError("The base URL must start with http:// or https://")
    ruta = partes.path or "/"
    if not ruta.endswith("/"):
        ruta += "/"
    return urlunsplit((partes.scheme, partes.netloc, ruta, "", ""))


def armar_url(base, palabra):
    """base tiene que terminar en / (ver normalizar_base)."""
    return base + quote(palabra, safe=SEGUROS)


def parsear_codigos(texto):
    """'200,204,301-308' -> {200, 204, 301, ..., 308}. Lanza ValueError si está mal."""
    codigos = set()
    for trozo in (texto or "").replace(" ", "").split(","):
        if not trozo:
            continue
        try:
            if "-" in trozo:
                desde, hasta = (int(x) for x in trozo.split("-", 1))
                codigos.update(range(desde, hasta + 1))
            else:
                codigos.add(int(trozo))
        except ValueError:
            raise ValueError(f"Invalid code: {trozo!r} (use numbers, commas and ranges like 301-308)")
    if not codigos:
        raise ValueError("Enter at least one status code, e.g. 200,301,403")
    return codigos


def leer_headers(texto):
    """'Nombre: valor' por línea -> [(nombre, valor)]. Ignora líneas sin ':'."""
    headers = []
    for linea in (texto or "").splitlines():
        nombre, dos_puntos, valor = linea.partition(":")
        if dos_puntos and nombre.strip():
            headers.append((nombre.strip(), valor.strip()))
    return headers


def es_directorio(url, status, location=""):
    """True si el hallazgo parece un directorio (así lo decide feroxbuster):
    - la URL ya termina en / y respondió (ej: la palabra era "admin/"), o
    - es una redirección a la misma URL con / al final (ej: /admin -> /admin/)."""
    if url.endswith("/"):
        return True
    if status in REDIRECCIONES and location:
        return urljoin(url, location).split("?")[0] == url + "/"
    return False


def vista_previa(resp_headers_json, body):
    """Decide cómo mostrar una respuesta guardada. Devuelve {"tipo", "texto", "content_type"}:
    - "json":   texto = el JSON formateado (con sangría)
    - "html":   texto = el HTML (se dibuja aislado y también se ve el código)
    - "imagen": texto = data URI (data:image/...;base64,...)
    - "texto":  cualquier otra cosa, como texto (o un aviso si es binario)
    - "vacio":  sin body"""
    headers = {n.lower(): v for n, v in json.loads(resp_headers_json or "[]")}
    content_type = headers.get("content-type", "")
    tipo_ct = content_type.split(";")[0].strip().lower()
    body = body or b""
    if not body:
        return {"tipo": "vacio", "texto": "", "content_type": content_type}

    if tipo_ct.startswith("image/"):
        datos = base64.b64encode(body).decode("ascii")
        return {"tipo": "imagen", "texto": f"data:{tipo_ct};base64,{datos}", "content_type": content_type}

    texto = http_crudo.body_a_texto(body)
    inicio = texto.lstrip()[:200].lower()

    if "json" in tipo_ct or inicio.startswith(("{", "[")):
        try:
            datos = json.loads(body)
            return {"tipo": "json", "texto": json.dumps(datos, indent=2, ensure_ascii=False),
                    "content_type": content_type}
        except ValueError:
            pass  # decía JSON pero no lo es: se muestra como texto

    if "html" in tipo_ct or inicio.startswith(("<!doctype html", "<html")):
        return {"tipo": "html", "texto": texto, "content_type": content_type}

    return {"tipo": "texto", "texto": texto, "content_type": content_type}


class Cola:
    """Lleva la cuenta de qué bases (directorios) ya se exploraron y hasta qué
    profundidad se puede bajar. La base inicial es profundidad 0."""

    def __init__(self, max_profundidad=2):
        self.max_profundidad = max_profundidad
        self.visitadas = set()

    def agregar(self, base, profundidad):
        """True si hay que explorar esta base (es nueva y no pasa la profundidad)."""
        if profundidad > self.max_profundidad or base in self.visitadas:
            return False
        self.visitadas.add(base)
        return True


async def explorar(cliente, base, palabras, *, metodo="GET", headers=(), codigos=None,
                   max_profundidad=2, concurrencia=10, rps=0,
                   al_hallazgo=None, al_progreso=None, detener=lambda: False,
                   permitir=lambda url: True):
    """Prueba todas las palabras sobre la base (y sobre los directorios que encuentre).

    cliente: un httpx.AsyncClient abierto (follow_redirects=False).
    al_hallazgo(hallazgo, respuesta): se llama por cada ruta que existe (puede ser async).
    al_progreso(hechas, total, errores): se llama después de cada petición.
    detener(): si devuelve True, se corta (lo que falta se descarta).
    permitir(url): si devuelve False, ese directorio no se explora (ej: fuera de scope).
    Cada hallazgo trae "revision": lo que parece filtración (ver revisar.analizar).
    Devuelve {"hechas", "total", "errores", "hallazgos", "comodines"}
    (comodines: los que respondieron igual que una ruta inventada, y se descartaron)."""
    codigos = codigos or parsear_codigos(CODIGOS_DEFECTO)
    cola = Cola(max_profundidad)
    pendientes = asyncio.Queue()
    estado = {"hechas": 0, "total": 0, "errores": 0, "hallazgos": 0, "comodines": 0}
    calibraciones = {}  # base -> tarea que devuelve las huellas de las 2 rutas inventadas
    reloj = asyncio.get_running_loop().time
    turno = {"proximo": 0.0}
    candado = asyncio.Lock()
    pausa = (1.0 / rps) if rps and rps > 0 else 0

    def encolar_base(nueva, profundidad):
        if not cola.agregar(nueva, profundidad):
            return
        # La calibración arranca ya, en paralelo con las palabras; cada trabajador
        # la espera recién cuando tiene un hallazgo de esta base
        calibraciones[nueva] = asyncio.get_running_loop().create_task(calibrar(nueva))
        for palabra in palabras:
            pendientes.put_nowait((nueva, palabra, profundidad))
        estado["total"] += len(palabras) + VECES_CALIBRAR

    async def calibrar(base):
        """Pide rutas inventadas en esta base y devuelve sus huellas.
        Si fallan, devuelve [] y no se descarta nada (mejor ver de más que perder algo)."""
        huellas = []
        for _ in range(VECES_CALIBRAR):
            if detener():
                break
            inventada = secrets.token_hex(6)
            try:
                await esperar_turno()
                r = await http_crudo.sondear(cliente, metodo, armar_url(base, inventada), headers)
            except Exception:
                r = {"error": "calibración"}
            estado["hechas"] += 1
            if "error" in r:
                estado["errores"] += 1
            else:
                huellas.append(revisar.huella(r["status"], r["content"], inventada))
        return huellas

    async def esperar_turno():
        """Máx. por segundo, compartido entre todos los trabajadores."""
        if not pausa:
            return
        async with candado:
            ahora = reloj()
            espera = turno["proximo"] - ahora
            turno["proximo"] = max(ahora, turno["proximo"]) + pausa
        if espera > 0:
            await asyncio.sleep(espera)

    async def trabajador():
        while True:
            actual, palabra, profundidad = await pendientes.get()
            try:
                if detener():
                    continue
                url = armar_url(actual, palabra)
                await esperar_turno()
                r = await http_crudo.sondear(cliente, metodo, url, headers)
                estado["hechas"] += 1
                if "error" in r:
                    estado["errores"] += 1
                elif r["status"] in codigos and await es_comodin(actual, r, palabra):
                    estado["comodines"] += 1
                elif r["status"] in codigos:
                    directorio = es_directorio(url, r["status"], r["location"])
                    estado["hallazgos"] += 1
                    hallazgo = {
                        "url": url, "status": r["status"], "largo": r["largo"], "milis": r["milis"],
                        "tipo": "dir" if directorio else "archivo", "profundidad": profundidad,
                        "revision": revisar.analizar(url, r["content"]),
                    }
                    if al_hallazgo:
                        resultado = al_hallazgo(hallazgo, r)
                        if asyncio.iscoroutine(resultado):
                            await resultado
                    if directorio:
                        siguiente = url if url.endswith("/") else url + "/"
                        if permitir(siguiente):
                            encolar_base(siguiente, profundidad + 1)
                if al_progreso:
                    al_progreso(estado["hechas"], estado["total"], estado["errores"])
            except Exception:
                # Un error inesperado no puede matar al trabajador: la cola se quedaría esperando
                estado["errores"] += 1
            finally:
                pendientes.task_done()

    async def es_comodin(base, r, palabra):
        huellas = await calibraciones[base]
        return revisar.parece_comodin(revisar.huella(r["status"], r["content"], palabra), huellas)

    encolar_base(base, 0)
    trabajadores = [asyncio.create_task(trabajador()) for _ in range(max(1, int(concurrencia)))]
    try:
        await pendientes.join()
    finally:
        for t in trabajadores:
            t.cancel()
        await asyncio.gather(*trabajadores, return_exceptions=True)
        # Una calibración que nadie esperó (base sin hallazgos) igual termina acá
        await asyncio.gather(*calibraciones.values(), return_exceptions=True)
    return estado
