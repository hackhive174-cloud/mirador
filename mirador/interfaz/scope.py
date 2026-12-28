# Scope: qué sitios forman parte de la revisión.
# Solo filtra lo que se VE (Historial, Sitemap) y avisa al enviar: el motor sigue guardando todo.
#
# Fase 3: reglas explícitas de INCLUIR y EXCLUIR (como Target > Scope de Burp).
# Una URL está en scope si coincide con alguna regla de incluir y con ninguna de excluir
# (excluir siempre gana, igual que en HackerOne y en el asistente de bug bounty).
#
# Cómo se escribe un patrón:
#   ejemplo.com              solo ese host (NO sus subdominios)
#   *.ejemplo.com            ejemplo.com y todos sus subdominios
#   api.ejemplo.com/v2       ese host, solo las rutas que empiezan con /v2
#   https://ejemplo.com:8443 con esquema y/o puerto, deben coincidir también
#   /static                  esa ruta en CUALQUIER host (útil para excluir)
# La ruta compara por tramos: /static coincide con /static y /static/app.js, pero no con /staticos.
# Un "*" final en la ruta se ignora: ejemplo.com/api/* es lo mismo que ejemplo.com/api.

import re
from urllib.parse import urlsplit

from mirador.guardado import db

# Clave con la que se guardaba el campo de texto de B1 en la tabla "ajustes"
CLAVE = "scope"
# Marca de que ese campo viejo ya se pasó a reglas de incluir
CLAVE_MIGRADO = "scope_migrado"
# Qué patrones salieron de esa migración (para contarlo en la pestaña Scope)
CLAVE_MIGRADAS = "scope_migradas"

PUERTOS = {"http": 80, "https": 443}


# ---------- Patrones ----------

def parsear_patron(texto):
    """Pasa un patrón escrito a un diccionario. Devuelve None si no se entiende."""
    t = (texto or "").strip()
    if not t:
        return None
    patron = {"esquema": None, "host": None, "comodin": False, "puerto": None, "ruta": ""}

    if t.startswith("/"):  # solo ruta, para cualquier host
        patron["ruta"] = _limpiar_ruta(t)
        return patron if patron["ruta"] else None

    if "://" in t:
        esquema, t = t.split("://", 1)
        if esquema.lower() not in PUERTOS:
            return None
        patron["esquema"] = esquema.lower()

    host_puerto, barra, ruta = t.partition("/")
    patron["ruta"] = _limpiar_ruta("/" + ruta) if barra else ""
    host, dos_puntos, puerto = host_puerto.partition(":")
    if dos_puntos:
        if not puerto.isdigit():
            return None
        patron["puerto"] = int(puerto)

    host = host.lower().strip(".")
    if host.startswith("*."):
        patron["comodin"] = True
        host = host[2:]
    # Un host válido: letras, números, guiones y puntos (sin más comodines)
    if not host or not re.fullmatch(r"[a-z0-9.-]+", host):
        return None
    patron["host"] = host
    return patron


def _limpiar_ruta(ruta):
    """'/api/*' -> '/api'   '/api/' -> '/api'   '/' -> '' (cualquier ruta)."""
    return ruta.split("?")[0].rstrip("*").rstrip("/")


def coincide_patron(url, patron):
    """True si la URL coincide con un patrón ya parseado."""
    try:
        partes = urlsplit(url)
        host = (partes.hostname or "").lower().rstrip(".")
        puerto = partes.port or PUERTOS.get(partes.scheme)
    except ValueError:
        return False

    if patron["esquema"] and partes.scheme != patron["esquema"]:
        return False
    if patron["host"]:
        if patron["comodin"]:
            if not (host == patron["host"] or host.endswith("." + patron["host"])):
                return False
        elif host != patron["host"]:
            return False
    if patron["puerto"] and puerto != patron["puerto"]:
        return False
    if patron["ruta"]:
        ruta = partes.path or "/"
        if not (ruta == patron["ruta"] or ruta.startswith(patron["ruta"] + "/")):
            return False
    return True


# ---------- Reglas ----------

def preparar(reglas):
    """Pasa las filas de la base a (incluir, excluir): listas de (texto, patrón).
    Se saltean las apagadas y las que no se entienden."""
    incluir, excluir = [], []
    for r in reglas:
        if not r["activa"]:
            continue
        patron = parsear_patron(r["patron"])
        if patron:
            (incluir if r["tipo"] == "incluir" else excluir).append((r["patron"], patron))
    return incluir, excluir


def explicar(url, preparadas):
    """Devuelve (en_scope, motivo) para mostrar en pantalla."""
    incluir, excluir = preparadas
    if not incluir:
        return False, "no active include rules"
    excluye = next((texto for texto, p in excluir if coincide_patron(url, p)), None)
    if excluye:
        return False, f"excluded by: {excluye}"
    incluye = next((texto for texto, p in incluir if coincide_patron(url, p)), None)
    if incluye:
        return True, f"included by: {incluye}"
    return False, "does not match any include rule"


def en_scope(url, preparadas):
    return explicar(url, preparadas)[0]


def separar_filas(filas, preparadas):
    """Para el filtro "In scope only" de Issues: devuelve (filas en scope, cuántas quedaron
    afuera). Cada fila tiene que tener "url". Sin reglas de incluir no se filtra nada: si no,
    la lista quedaría vacía sin que se entienda por qué."""
    filas = list(filas)
    if not preparadas[0]:
        return filas, 0
    dentro = [f for f in filas if en_scope(f["url"], preparadas)]
    return dentro, len(filas) - len(dentro)


def aviso_si_fuera(url, con=None):
    """Para Repeater/Fuzzer: devuelve un texto de aviso si la URL está FUERA de scope,
    o "" si está en scope o si todavía no hay reglas de incluir (no se molesta de más)."""
    preparadas = cargar(con)
    if not preparadas[0]:  # sin reglas de incluir, no se avisa
        return ""
    dentro, motivo = explicar(url, preparadas)
    return "" if dentro else motivo


def cargar(con=None):
    """Lee las reglas de la base y las deja listas para usar con en_scope."""
    propia = con is None
    con = con or db.conectar()
    try:
        return preparar(db.reglas_scope(con))
    finally:
        if propia:
            con.close()


def resumen(preparadas):
    incluir, excluir = preparadas
    return f"{len(incluir)} include · {len(excluir)} exclude"


def importar_patrones(con, incluir, excluir, bounty=None):
    """Agrega reglas de scope desde una importación (HackerOne / asistente), sin duplicar
    las que ya estén. Devuelve (cuántas de incluir, cuántas de excluir) se agregaron.
    bounty (opcional): {patrón de incluir: True/False} con eligible_for_bounty del CSV.
    Si la regla ya existía (ej: cargada a mano), se le completa el dato de bounty."""
    bounty = bounty or {}
    existentes = {(r["tipo"], r["patron"]) for r in db.reglas_scope(con)}
    agregadas = {"incluir": 0, "excluir": 0}
    for tipo, lista in (("incluir", incluir), ("excluir", excluir)):
        for patron in dict.fromkeys(lista):  # sin repetir dentro de la misma lista
            dato = bounty.get(patron) if tipo == "incluir" else None
            if (tipo, patron) in existentes:
                if dato is not None:
                    db.marcar_bounty_scope(con, tipo, patron, dato)
            elif parsear_patron(patron):
                db.agregar_regla_scope(con, tipo, patron, dato)
                agregadas[tipo] += 1
    return agregadas["incluir"], agregadas["excluir"]


# ---------- Campo viejo (B1) ----------

def _limpiar(entrada):
    """Deja solo el dominio de lo que escribió el usuario.
    Ej: 'https://API.Ejemplo.com:8443/x' -> 'api.ejemplo.com', '*.ejemplo.com' -> 'ejemplo.com'.
    Devuelve "" si no se entiende."""
    if "://" not in entrada:
        entrada = "//" + entrada  # sin esto, urlsplit no reconoce el dominio
    try:
        dominio = urlsplit(entrada).hostname or ""
    except ValueError:
        return ""
    return dominio.lower().removeprefix("*.").strip(".")


def leer_dominios(texto):
    """Pasa el texto del campo de B1 a una lista de dominios (separados por coma o espacio)."""
    dominios = [_limpiar(parte) for parte in re.split(r"[,\s]+", texto or "")]
    return [d for d in dominios if d]


def migrar_campo_viejo(con):
    """Una sola vez: los dominios del campo de B1 pasan a reglas de incluir '*.dominio'.
    En B1 un dominio ya incluía sus subdominios, así que '*.' mantiene lo mismo."""
    if db.leer_ajuste(con, CLAVE_MIGRADO) == "1":
        return 0
    existentes = {r["patron"] for r in db.reglas_scope(con)}
    nuevos = [f"*.{d}" for d in leer_dominios(db.leer_ajuste(con, CLAVE))]
    nuevos = [p for p in dict.fromkeys(nuevos) if p not in existentes]
    for patron in nuevos:
        db.agregar_regla_scope(con, "incluir", patron)
    db.guardar_ajuste(con, CLAVE_MIGRADO, "1")
    # Para avisarlo en la pestaña Scope (si no había nada que pasar, no se avisa)
    db.guardar_ajuste(con, CLAVE_MIGRADAS, ", ".join(nuevos))
    return len(nuevos)


def aviso_migracion(con):
    """Texto para la pestaña Scope si se pasaron dominios del campo viejo, o ""."""
    pasadas = db.leer_ajuste(con, CLAVE_MIGRADAS)
    if not pasadas:
        return ""
    return f"Your old Scope field was converted to include rules: {pasadas}"
