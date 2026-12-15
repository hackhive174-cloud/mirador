# Discover por lotes desde el Scope: arma la lista de objetivos a partir de las reglas
# de incluir y decide, para cada host, si parece una API o un sitio web (para elegir
# la wordlist). Acá está solo la lógica (sin pantalla), para poder testearla.
# La pantalla está en interfaz/discovery.py ("Batch from Scope").
#
# Qué objetivos salen de cada regla de incluir:
#   - host exacto (app.site.com, https://app.site.com/api) -> uno: esa base.
#   - comodín (*.site.com) -> el dominio raíz + cada subdominio YA VISTO en el historial.
#     No se adivinan subdominios: solo se fuzzea lo que existe y conocés.
#   - solo ruta (/api) -> ninguno (no dice qué host).
# Todo se vuelve a pasar por scope.en_scope, así lo excluido queda afuera.

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from mirador.interfaz import scope

WEB = "web"
API = "api"
PERFILES = {WEB: "Web", API: "API"}

# Palabras en el nombre del host que delatan una API (api.site.com, site-api.com, gql.site.com)
PALABRAS_API = {"api", "apis", "graphql", "gql", "rest", "rpc", "grpc"}
# Rutas de regla que delatan una API (https://site.com/api, /v1, /graphql)
RE_RUTA_API = re.compile(r"^/(api|apis|rest|graphql|gql|v\d+)(/|$)", re.I)
MIN_VISTAS_JSON = 3     # con menos respuestas no se saca conclusión por el tipo
PROPORCION_JSON = 0.6   # 60% o más de respuestas JSON -> API


@dataclass
class Objetivo:
    base: str          # URL base que se fuzzea (termina en /)
    host: str
    perfil: str        # WEB o API
    motivo: str        # por qué ese perfil (se muestra en pantalla)
    regla: str         # la regla de incluir de la que salió
    vistas: int = 0    # cuántas respuestas de ese host hay en el historial
    bounty: object = None  # 1 paga, 0 no paga, None sin dato (de la regla)


# ---------- Lo que dice el historial ----------

def _es_json(resp_headers):
    try:
        pares = json.loads(resp_headers or "[]")
    except ValueError:
        return False
    for nombre, valor in pares:
        if str(nombre).lower() == "content-type":
            v = str(valor).lower()
            return "json" in v
    return False


def estadisticas_hosts(filas):
    """filas: (url, resp_headers) del historial. Devuelve por host:
    {"total", "json", "esquemas": {esquema: n}, "puertos": {puerto: n}}."""
    est = {}
    for url, resp_headers in filas:
        try:
            partes = urlsplit(url)
            host = (partes.hostname or "").lower().rstrip(".")
            puerto = partes.port
        except ValueError:
            continue
        if not host or partes.scheme not in scope.PUERTOS:
            continue
        e = est.setdefault(host, {"total": 0, "json": 0, "esquemas": {}, "puertos": {}})
        e["total"] += 1
        e["json"] += _es_json(resp_headers)
        e["esquemas"][partes.scheme] = e["esquemas"].get(partes.scheme, 0) + 1
        clave = puerto or scope.PUERTOS[partes.scheme]
        e["puertos"][(partes.scheme, clave)] = e["puertos"].get((partes.scheme, clave), 0) + 1
    return est


# ---------- API o web ----------

def detectar_perfil(host, ruta="", est=None):
    """Devuelve (perfil, motivo). Se mira, en orden: el nombre del host, la ruta de
    la regla y qué tipo de respuestas dio ese host en el historial."""
    etiquetas = set(re.split(r"[.-]", host.lower()))
    palabra = next((p for p in sorted(PALABRAS_API) if p in etiquetas), None)
    if palabra:
        return API, f"host name contains '{palabra}'"
    if ruta and RE_RUTA_API.match(ruta):
        return API, f"scope path {ruta} looks like an API"
    est = est or {}
    total = est.get("total", 0)
    if total >= MIN_VISTAS_JSON and est.get("json", 0) / total >= PROPORCION_JSON:
        return API, f"{round(100 * est['json'] / total)}% JSON responses in history"
    if total:
        return WEB, f"mostly non-JSON responses in history ({total} seen)"
    return WEB, "no traffic seen yet: assumed web"


# ---------- Objetivos ----------

def _netloc(host, esquema, puerto):
    if puerto and puerto != scope.PUERTOS.get(esquema):
        return f"{host}:{puerto}"
    return host


def _esquema_y_puerto(patron, est):
    """El esquema y puerto de la base: los de la regla, o los más vistos en el historial,
    o https por defecto."""
    esquema, puerto = patron["esquema"], patron["puerto"]
    if est and (not esquema or not puerto):
        candidatos = [(n, ep) for ep, n in est["puertos"].items()
                      if (not esquema or ep[0] == esquema) and (not puerto or ep[1] == puerto)]
        if candidatos:
            _, (esquema, puerto) = max(candidatos)
    return esquema or "https", puerto


def objetivos_desde_scope(preparadas, filas_historial=(), bounty_por_patron=None):
    """Arma los objetivos del lote. preparadas: lo que devuelve scope.cargar().
    filas_historial: (url, resp_headers) para ver hosts y tipos de respuesta.
    Devuelve (objetivos, salteados): salteados es [(regla, motivo)] para mostrar."""
    incluir, _ = preparadas
    bounty_por_patron = bounty_por_patron or {}
    est = estadisticas_hosts(filas_historial)
    objetivos, salteados, vistas_base = [], [], set()

    for texto, patron in incluir:
        if not patron["host"]:
            salteados.append((texto, "path-only rule: it does not say which host"))
            continue
        hosts = [patron["host"]]
        if patron["comodin"]:
            sufijo = "." + patron["host"]
            hosts += sorted(h for h in est if h.endswith(sufijo))
        agregados = 0
        for host in hosts:
            e = est.get(host)
            esquema, puerto = _esquema_y_puerto(patron, e)
            base = f"{esquema}://{_netloc(host, esquema, puerto)}{patron['ruta']}/"
            if base in vistas_base:
                continue
            dentro, motivo = scope.explicar(base, preparadas)
            if not dentro:
                salteados.append((f"{texto} → {host}", motivo))
                continue
            vistas_base.add(base)
            perfil, por_que = detectar_perfil(host, patron["ruta"], e)
            objetivos.append(Objetivo(base, host, perfil, por_que, texto,
                                      (e or {}).get("total", 0), bounty_por_patron.get(texto)))
            agregados += 1
        if patron["comodin"] and len(hosts) == 1 and agregados:
            salteados.append((texto, "wildcard: no subdomains seen in history yet, "
                                     "only the root domain is used"))
    return objetivos, salteados


def unir_listas(*listas):
    """Junta varias wordlists sin repetir palabras, manteniendo el orden."""
    vistas, salida = set(), []
    for lista in listas:
        for palabra in lista or ():
            if palabra not in vistas:
                vistas.add(palabra)
                salida.append(palabra)
    return salida


# ---------- Estado de cada objetivo mientras corre el lote ----------
# Un dict por objetivo: {"estado", "hechas", "total", "hits", "errores"}.
# estado: pending -> running -> done | failed | stopped; los que no llegaron a
# arrancar porque se apretó Stop quedan "not run".

PENDIENTE, CORRIENDO, HECHO, FALLIDO, DETENIDO, SIN_CORRER = (
    "pending", "running", "done", "failed", "stopped", "not run")
COLORES_ESTADO = {PENDIENTE: "grey-6", CORRIENDO: "blue-7", HECHO: "green-7",
                  FALLIDO: "red-7", DETENIDO: "orange-8", SIN_CORRER: "grey-5"}
TERMINADOS = {HECHO, FALLIDO, DETENIDO, SIN_CORRER}


def nuevo_estado():
    return {"estado": PENDIENTE, "hechas": 0, "total": 0, "hits": 0, "errores": 0}


def avance(e):
    """Cuánto lleva un objetivo, de 0 a 1. El total puede crecer con la recursión,
    así que la barra a veces retrocede un poco: es real, no un error."""
    if e["estado"] in (HECHO, FALLIDO):
        return 1.0
    if not e["total"]:
        return 0.0
    return min(1.0, e["hechas"] / e["total"])


def etiqueta_estado(e):
    """Texto corto para la celda Status."""
    hits = f"{e['hits']} hit" + ("" if e["hits"] == 1 else "s")
    errores = f" · {e['errores']} err" if e["errores"] else ""
    if e["estado"] == CORRIENDO:
        return f"running {round(100 * avance(e))}% · {hits}"
    if e["estado"] == HECHO:
        return f"done · {hits}{errores}"
    if e["estado"] == DETENIDO:
        return f"stopped · {hits}"
    return e["estado"]


def fraccion_lote(estados):
    """Avance general del lote, de 0 a 1: los terminados cuentan entero, el que
    está corriendo cuenta por lo que lleva."""
    if not estados:
        return 0.0
    return sum(1.0 if e["estado"] in TERMINADOS else avance(e) for e in estados) / len(estados)


# ---------- Retomar un lote cortado (reinicio de la app o Stop) ----------
# El lote se guarda en la base (discover_lote) a medida que avanza. Al volver:
#   - done / failed: no se repiten (sus hits ya están guardados);
#   - pending / not run: se corren;
#   - running (la app se cerró en el medio) / stopped: se corren DESDE EL PRINCIPIO de
#     ese objetivo. Lo que ya habían encontrado queda guardado y no se pierde.
REANUDABLES = {PENDIENTE, CORRIENDO, DETENIDO, SIN_CORRER}


def a_reanudar(filas):
    """Las bases (en orden) que faltan terminar de un lote guardado."""
    return [f["base"] for f in filas if f["estado"] in REANUDABLES]


def estado_guardado(fila):
    """El estado (como en BUSQUEDA.estados) de una fila guardada. Lo que quedó "running"
    es porque la app se cerró en el medio: se muestra como "stopped"."""
    e = {c: fila[c] for c in ("estado", "hechas", "total", "hits", "errores")}
    if e["estado"] == CORRIENDO:
        e["estado"] = DETENIDO
    return e


def resumen_guardado(filas):
    """Texto para el aviso de lote sin terminar."""
    terminados = sum(1 for f in filas if f["estado"] not in REANUDABLES)
    hits = sum(f["hits"] for f in filas)
    return f"{terminados}/{len(filas)} targets finished, {hits} hits saved"
