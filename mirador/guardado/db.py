# Funciones para crear la base, guardar y leer peticiones.
# Solo usa sqlite3 (viene con Python): lo pueden usar el motor y la interfaz.

import json
import sqlite3
from datetime import datetime

from mirador.config import RUTA_DB

# Una fila por petición. La respuesta se completa después, cuando llega.
# Los headers se guardan como JSON: una lista de pares [nombre, valor],
# así no se pierden los repetidos (por ejemplo, varios Set-Cookie).
ESQUEMA = """
CREATE TABLE IF NOT EXISTS peticiones (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha         TEXT NOT NULL,   -- fecha/hora de la petición (ISO)
    metodo        TEXT NOT NULL,
    url           TEXT NOT NULL,
    req_headers   TEXT NOT NULL,   -- JSON
    req_body      BLOB,
    status        INTEGER,         -- NULL mientras no llegue respuesta
    resp_headers  TEXT,            -- JSON
    resp_body     BLOB,
    origen        TEXT NOT NULL DEFAULT 'proxy',  -- proxy, repeater, fuzzer o discovery
    marcada       INTEGER NOT NULL DEFAULT 0,     -- 1 si el usuario le puso estrella
    intercepto    TEXT NOT NULL DEFAULT '',       -- ver "Interceptar" más abajo
    modificada    INTEGER NOT NULL DEFAULT 0      -- 1 si Match & Replace la cambió
)
"""

# Reglas de Match & Replace. lugar: header, body o url. regex y activa: 0 o 1.
# (orden y comentario se agregan en conectar(), para las bases viejas)
ESQUEMA_REGLAS = """
CREATE TABLE IF NOT EXISTS reglas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lugar       TEXT NOT NULL,
    buscar      TEXT NOT NULL,
    reemplazar  TEXT NOT NULL,
    regex       INTEGER NOT NULL DEFAULT 0,
    activa      INTEGER NOT NULL DEFAULT 1
)
"""

# Reglas de scope (Fase 3). tipo: incluir o excluir. patron: ver interfaz/scope.py.
ESQUEMA_SCOPE = """
CREATE TABLE IF NOT EXISTS scope_reglas (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo    TEXT NOT NULL,
    patron  TEXT NOT NULL,
    activa  INTEGER NOT NULL DEFAULT 1
)
"""

# Assets del CSV de HackerOne que NO son web (CIDR, IP, código fuente, apps...): no van
# al Scope ni al proxy, pero se guardan para seguir viéndolos en la pestaña Scope.
# enviable / recompensa: eligible_for_submission / eligible_for_bounty (1 o 0).
# UNIQUE(identificador, tipo): importar de nuevo actualiza la fila en vez de duplicarla.
ESQUEMA_SCOPE_FUERA = """
CREATE TABLE IF NOT EXISTS scope_fuera (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    identificador  TEXT NOT NULL,
    tipo           TEXT NOT NULL,
    enviable       INTEGER NOT NULL DEFAULT 0,
    recompensa     INTEGER NOT NULL DEFAULT 0,
    motivo         TEXT NOT NULL DEFAULT '',
    fecha          TEXT NOT NULL,
    UNIQUE(identificador, tipo)
)
"""

# Clave del interruptor "Interceptar" en la tabla "ajustes"
CLAVE_INTERCEPTAR = "interceptar"


# Opciones del usuario que tienen que sobrevivir a un reinicio (ej: el scope)
ESQUEMA_AJUSTES = """
CREATE TABLE IF NOT EXISTS ajustes (
    clave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
)
"""

# Hallazgos del escáner pasivo (pestaña Issues). Cada fila es "posible": señala
# dónde mirar, no confirma nada. Cuelga de una petición del historial (id_peticion).
# clase: disclosure, idor-candidate, csrf-candidate, reflected-input, etc.
# severidad: high, medium, low o info (mismo orden que revisar.py).
# estado: lo pone el usuario a medida que revisa (nuevo -> confirmado/descartado).
# firma: clave de dedup (host + plantilla de ruta...). Dos peticiones distintas con la
#   misma firma y nombre = el mismo hallazgo (así /users/1001 y /users/1002 no generan dos).
# UNIQUE(id_peticion, nombre): si una petición se escanea dos veces, el mismo
# hallazgo no se duplica (se inserta con INSERT OR IGNORE).
# Discover: el último lote (Batch from Scope) y las filas de la tabla de resultados, para
# que sobrevivan a reiniciar la interfaz y el lote se pueda retomar donde quedó.
ESQUEMA_DISCOVER_LOTE = """
CREATE TABLE IF NOT EXISTS discover_lote (
    orden    INTEGER PRIMARY KEY,
    base     TEXT NOT NULL,
    host     TEXT NOT NULL DEFAULT '',
    perfil   TEXT NOT NULL DEFAULT 'web',
    motivo   TEXT NOT NULL DEFAULT '',
    regla    TEXT NOT NULL DEFAULT '',
    vistas   INTEGER NOT NULL DEFAULT 0,
    bounty   INTEGER,
    estado   TEXT NOT NULL DEFAULT 'pending',
    hechas   INTEGER NOT NULL DEFAULT 0,
    total    INTEGER NOT NULL DEFAULT 0,
    hits     INTEGER NOT NULL DEFAULT 0,
    errores  INTEGER NOT NULL DEFAULT 0
)
"""
ESQUEMA_DISCOVER_FILAS = """
CREATE TABLE IF NOT EXISTS discover_filas (
    n      INTEGER PRIMARY KEY,
    datos  TEXT NOT NULL   -- JSON: la fila de la tabla de resultados (ver discovery.fila_tabla)
)
"""
CLAVE_LOTE_CONFIG = "discover_lote_config"   # en ajustes: ajustes del lote (JSON)
CLAVE_DISCOVER_PROGRESO = "discover_progreso"  # en ajustes: el último texto de progreso

ESQUEMA_HALLAZGOS = """
CREATE TABLE IF NOT EXISTS hallazgos (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    id_peticion  INTEGER NOT NULL,
    clase        TEXT NOT NULL,
    severidad    TEXT NOT NULL,
    nombre       TEXT NOT NULL,
    evidencia    TEXT NOT NULL DEFAULT '',
    firma        TEXT NOT NULL DEFAULT '',
    estado       TEXT NOT NULL DEFAULT 'nuevo',
    fecha        TEXT NOT NULL,
    UNIQUE(id_peticion, nombre)
)
"""


def _agregar_columna(con, nombre, definicion, tabla="peticiones") -> None:
    """Las bases creadas con una versión anterior no tienen las columnas nuevas:
    se agregan solas, y las filas viejas toman el valor por defecto."""
    columnas = [c["name"] for c in con.execute(f"PRAGMA table_info({tabla})")]
    if nombre in columnas:
        return
    try:
        con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {definicion}")
    except sqlite3.OperationalError as error:
        # El motor y la interfaz arrancan juntos: quizás el otro ya la agregó
        if "duplicate column" not in str(error):
            raise


def conectar(ruta=RUTA_DB) -> sqlite3.Connection:
    """Abre la base (la crea si no existe) y se asegura de que esté la tabla."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row  # las filas se leen como diccionarios
    # WAL: permite que la interfaz lea mientras el motor escribe
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(ESQUEMA)
    con.execute(ESQUEMA_AJUSTES)
    con.execute(ESQUEMA_REGLAS)
    con.execute(ESQUEMA_SCOPE)
    con.execute(ESQUEMA_SCOPE_FUERA)
    con.execute(ESQUEMA_HALLAZGOS)
    con.execute(ESQUEMA_DISCOVER_LOTE)
    con.execute(ESQUEMA_DISCOVER_FILAS)
    _agregar_columna(con, "origen", "TEXT NOT NULL DEFAULT 'proxy'")
    _agregar_columna(con, "marcada", "INTEGER NOT NULL DEFAULT 0")
    _agregar_columna(con, "intercepto", "TEXT NOT NULL DEFAULT ''")
    _agregar_columna(con, "modificada", "INTEGER NOT NULL DEFAULT 0")
    # 1 si la editaste en Intercept antes de soltarla
    _agregar_columna(con, "editada", "INTEGER NOT NULL DEFAULT 0")
    # Notas y tags por petición (Fase 6). tags: texto libre separado por comas.
    _agregar_columna(con, "nota", "TEXT NOT NULL DEFAULT ''")
    _agregar_columna(con, "tags", "TEXT NOT NULL DEFAULT ''")
    # 1 si el escáner pasivo (Issues) ya revisó esta petición. Así no la re-analiza.
    _agregar_columna(con, "escaneada", "INTEGER NOT NULL DEFAULT 0")
    # firma de dedup de los hallazgos (bases que ya tenían la tabla sin esta columna)
    _agregar_columna(con, "firma", "TEXT NOT NULL DEFAULT ''", tabla="hallazgos")
    # Resultado de la prueba activa (Issues > Test this): '', confirmado, no-confirmado o error,
    # y el detalle (evidencia + # de la petición de prueba en el historial)
    _agregar_columna(con, "prueba", "TEXT NOT NULL DEFAULT ''", tabla="hallazgos")
    _agregar_columna(con, "prueba_detalle", "TEXT NOT NULL DEFAULT ''", tabla="hallazgos")
    # Opinión de la IA (Issues > Review with AI). Va aparte del estado: la IA nunca lo cambia
    for columna in ("ia_veredicto", "ia_detalle", "ia_motor", "ia_fecha"):
        _agregar_columna(con, columna, "TEXT NOT NULL DEFAULT ''", tabla="hallazgos")
    # Match & Replace como Burp: orden (botones Up/Down) y comentario por regla.
    # Las reglas viejas tienen orden 0: se ordenan por id, como antes.
    # eligible_for_bounty de la regla (import CSV de HackerOne): 1 paga, 0 no paga,
    # NULL sin dato (reglas manuales y las de bases viejas)
    _agregar_columna(con, "bounty", "INTEGER", tabla="scope_reglas")
    _agregar_columna(con, "orden", "INTEGER NOT NULL DEFAULT 0", tabla="reglas")
    _agregar_columna(con, "comentario", "TEXT NOT NULL DEFAULT ''", tabla="reglas")
    con.commit()
    return con


def guardar_peticion(con, metodo, url, headers, body, origen="proxy", intercepto="", modificada=False) -> int:
    """Guarda una petición nueva y devuelve su id.
    origen dice de dónde salió: proxy, repeater, fuzzer o discovery.
    intercepto vale "frenada" si el motor la está reteniendo.
    modificada es True si Match & Replace la cambió."""
    cursor = con.execute(
        "INSERT INTO peticiones (fecha, metodo, url, req_headers, req_body, origen, intercepto, modificada)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            datetime.now().isoformat(timespec="seconds"),
            metodo,
            url,
            json.dumps(headers),
            body,
            origen,
            intercepto,
            int(modificada),
        ),
    )
    con.commit()
    return cursor.lastrowid


def guardar_respuesta(con, id_peticion, status, headers, body) -> None:
    """Completa la fila de una petición con los datos de su respuesta."""
    con.execute(
        "UPDATE peticiones SET status = ?, resp_headers = ?, resp_body = ?"
        " WHERE id = ?",
        (status, json.dumps(headers), body, id_peticion),
    )
    con.commit()


def ultimas_peticiones(con, cantidad=50) -> list:
    """Devuelve las últimas peticiones, de la más nueva a la más vieja."""
    return con.execute(
        "SELECT * FROM peticiones ORDER BY id DESC LIMIT ?", (cantidad,)
    ).fetchall()


def resumen(con, cantidad=500, solo_marcadas=False, en_scope=None) -> list:
    """Como ultimas_peticiones, pero sin los bodies (para la tabla en vivo).
    Solo trae el largo de la respuesta, que es mucho más liviano.
    Con solo_marcadas se filtra acá y no en la tabla: así aparecen también
    las marcadas que ya quedaron fuera de las últimas 'cantidad' peticiones.
    en_scope es una función opcional que recibe la url y dice si va o no;
    también se aplica antes del LIMIT, para que el ruido no tape lo que importa."""
    condiciones = []
    if solo_marcadas:
        condiciones.append("marcada = 1")
    if en_scope:
        # Le presta la función de Python a SQLite para usarla dentro de la consulta
        con.create_function("en_scope", 1, en_scope)
        condiciones.append("en_scope(url)")
    donde = "WHERE " + " AND ".join(condiciones) if condiciones else ""
    # Para un frame de WebSocket el contenido está en req_body (no hay respuesta):
    # el largo sale de ahí. Para el resto, del body de la respuesta, como siempre.
    return con.execute(
        "SELECT id, fecha, metodo, url, status,"
        " CASE WHEN origen = 'websocket' THEN length(req_body) ELSE length(resp_body) END AS largo,"
        f" origen, marcada, intercepto, modificada, editada, tags FROM peticiones {donde} ORDER BY id DESC LIMIT ?",
        (cantidad,),
    ).fetchall()


def contar(con) -> tuple:
    """Devuelve (total de peticiones, cuántas están marcadas)."""
    fila = con.execute("SELECT count(*), coalesce(sum(marcada), 0) FROM peticiones").fetchone()
    return fila[0], fila[1]


def _vaciar_wal(con) -> bool:
    """Pasa todo al archivo principal y deja vacío el .db-wal, que todavía tiene
    copias de lo borrado. Devuelve False si otro proceso no lo dejó terminar."""
    ocupado = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    return ocupado == 0


def borrar_peticion(con, id_peticion) -> bool:
    """Borra una petición de la base. Devuelve True si no quedó ningún resto.
    secure_delete: pisa con ceros lo borrado (hay cookies y tokens);
    sin eso, SQLite solo lo marca como libre y sigue dentro del archivo."""
    con.execute("PRAGMA secure_delete = ON")
    con.execute("DELETE FROM peticiones WHERE id = ?", (id_peticion,))
    con.commit()
    return _vaciar_wal(con)


def borrar_todo(con) -> bool:
    """Borra todas las peticiones. Devuelve True si no quedó ningún resto.
    Los ajustes (como el scope) se conservan, y los ids nuevos siguen desde el
    último: gracias a AUTOINCREMENT nunca se reutilizan."""
    con.execute("PRAGMA secure_delete = ON")
    con.execute("DELETE FROM peticiones")
    con.commit()
    try:
        con.execute("VACUUM")  # achica el archivo: sin esto, ocupa lo mismo que antes
    except sqlite3.OperationalError:
        pass  # si el motor justo estaba escribiendo, solo queda sin achicar
    return _vaciar_wal(con)


# ---------- Match & Replace ----------
# Se aplican en el orden de la tabla (como Burp): los botones Up/Down lo cambian.
ORDEN_REGLAS = "ORDER BY orden, id"


def todas_las_reglas(con) -> list:
    return con.execute(f"SELECT * FROM reglas {ORDEN_REGLAS}").fetchall()


def reglas_activas(con) -> list:
    """Las reglas prendidas. El motor las lee en cada petición, por eso
    activar o desactivar una rige enseguida, sin reiniciar nada."""
    return con.execute(f"SELECT * FROM reglas WHERE activa = 1 {ORDEN_REGLAS}").fetchall()


def agregar_regla(con, lugar, buscar, reemplazar, regex, comentario="") -> int:
    """Agrega una regla al final de la lista y devuelve su id."""
    orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM reglas").fetchone()[0]
    cursor = con.execute(
        "INSERT INTO reglas (lugar, buscar, reemplazar, regex, comentario, orden) VALUES (?, ?, ?, ?, ?, ?)",
        (lugar, buscar, reemplazar, int(regex), comentario, orden),
    )
    con.commit()
    return cursor.lastrowid


def editar_regla(con, id_regla, lugar, buscar, reemplazar, regex, comentario="") -> None:
    con.execute(
        "UPDATE reglas SET lugar = ?, buscar = ?, reemplazar = ?, regex = ?, comentario = ? WHERE id = ?",
        (lugar, buscar, reemplazar, int(regex), comentario, id_regla),
    )
    con.commit()


def mover_regla(con, id_regla, paso) -> None:
    """Sube (paso=-1) o baja (paso=1) una regla un lugar en la lista."""
    ids = [r["id"] for r in con.execute(f"SELECT id FROM reglas {ORDEN_REGLAS}")]
    if id_regla not in ids:
        return
    i = ids.index(id_regla)
    j = i + paso
    if not 0 <= j < len(ids):
        return  # ya está primera (o última)
    ids[i], ids[j] = ids[j], ids[i]
    # Se renumeran todas: así las viejas (orden 0) también quedan en su lugar
    con.executemany("UPDATE reglas SET orden = ? WHERE id = ?",
                    [(n, id_) for n, id_ in enumerate(ids, start=1)])
    con.commit()


def alternar_regla(con, id_regla) -> None:
    con.execute("UPDATE reglas SET activa = 1 - activa WHERE id = ?", (id_regla,))
    con.commit()


def borrar_regla(con, id_regla) -> None:
    con.execute("DELETE FROM reglas WHERE id = ?", (id_regla,))
    con.commit()



# ---------- Scope: incluir / excluir (Fase 3) ----------

def reglas_scope(con, solo_activas=False) -> list:
    donde = "WHERE activa = 1" if solo_activas else ""
    return con.execute(f"SELECT * FROM scope_reglas {donde} ORDER BY tipo, id").fetchall()


def agregar_regla_scope(con, tipo, patron, bounty=None) -> None:
    """bounty: True/False si se sabe (import CSV), None = sin dato (alta manual)."""
    valor = None if bounty is None else int(bool(bounty))
    con.execute("INSERT INTO scope_reglas (tipo, patron, bounty) VALUES (?, ?, ?)", (tipo, patron, valor))
    con.commit()


def marcar_bounty_scope(con, tipo, patron, bounty) -> None:
    """Pone el dato de bounty a una regla que ya existe (ej: la cargaste a mano y después
    importaste el CSV que la trae)."""
    con.execute("UPDATE scope_reglas SET bounty = ? WHERE tipo = ? AND patron = ?",
                (int(bool(bounty)), tipo, patron))
    con.commit()


def guardar_fuera_scope(con, assets) -> None:
    """Guarda (o actualiza) los assets fuera del alcance de mirador. Cada asset es un dict
    con identificador, tipo, enviable, recompensa y motivo."""
    ahora = datetime.now().isoformat(timespec="seconds")
    con.executemany(
        "INSERT INTO scope_fuera (identificador, tipo, enviable, recompensa, motivo, fecha)"
        " VALUES (:identificador, :tipo, :enviable, :recompensa, :motivo, :fecha)"
        " ON CONFLICT(identificador, tipo) DO UPDATE SET enviable = excluded.enviable,"
        " recompensa = excluded.recompensa, motivo = excluded.motivo, fecha = excluded.fecha",
        [{**a, "enviable": int(bool(a["enviable"])), "recompensa": int(bool(a["recompensa"])),
          "fecha": ahora} for a in assets],
    )
    con.commit()


def fuera_scope(con) -> list:
    return con.execute("SELECT * FROM scope_fuera ORDER BY tipo, identificador").fetchall()


def borrar_fuera_scope(con) -> None:
    con.execute("DELETE FROM scope_fuera")
    con.commit()


def alternar_regla_scope(con, id_regla) -> None:
    con.execute("UPDATE scope_reglas SET activa = 1 - activa WHERE id = ?", (id_regla,))
    con.commit()


def borrar_regla_scope(con, id_regla) -> None:
    con.execute("DELETE FROM scope_reglas WHERE id = ?", (id_regla,))
    con.commit()


def urls_capturadas(con) -> list:
    """Todas las peticiones, sin bodies (para armar el Sitemap)."""
    return con.execute("SELECT id, metodo, url, status FROM peticiones ORDER BY id").fetchall()


# ---------- Notas y tags (Fase 6) ----------

def guardar_nota_tags(con, id_peticion, nota, tags) -> None:
    con.execute("UPDATE peticiones SET nota = ?, tags = ? WHERE id = ?", (nota, tags, id_peticion))
    con.commit()


def para_exportar(con, solo_marcadas=False) -> list:
    """Las peticiones completas (con bodies) para exportar la revisión, de la más vieja
    a la más nueva. Con solo_marcadas, solo las que tienen estrella."""
    donde = "WHERE marcada = 1" if solo_marcadas else ""
    return con.execute(f"SELECT * FROM peticiones {donde} ORDER BY id").fetchall()


# ---------- Interceptar ----------
# El motor y la interfaz son dos programas separados: se avisan por la base.
# La columna "intercepto" pasa por estos valores:
#   ""            -> petición normal
#   "frenada"     -> el motor la retiene y espera una decisión
#   "soltar"      -> la interfaz pidió soltarla (el motor la deja seguir y vuelve a "")
#   "descartar"   -> la interfaz pidió descartarla
#   "descartada"  -> no salió a la web


def interceptando(con) -> bool:
    """True si el interruptor "Interceptar" está prendido."""
    return leer_ajuste(con, CLAVE_INTERCEPTAR, "0") == "1"


def cambiar_interceptar(con, prendido) -> None:
    guardar_ajuste(con, CLAVE_INTERCEPTAR, "1" if prendido else "0")


def frenadas(con) -> list:
    """Las peticiones que esperan una decisión, de la más vieja a la más nueva."""
    return con.execute(
        "SELECT id, fecha, metodo, url FROM peticiones WHERE intercepto = 'frenada' ORDER BY id"
    ).fetchall()


def decidir(con, id_peticion, decision) -> None:
    """Anota "soltar" o "descartar". Solo vale si la petición sigue frenada."""
    con.execute(
        "UPDATE peticiones SET intercepto = ? WHERE id = ? AND intercepto = 'frenada'",
        (decision, id_peticion),
    )
    con.commit()


def soltar_editada(con, id_peticion, metodo, url, headers, body) -> bool:
    """Guarda la petición editada en Intercept y anota "soltar", todo junto.
    Solo vale si la petición sigue frenada. Devuelve False si ya no lo estaba
    (por ejemplo, apagaste el interruptor y el motor ya la soltó como venía)."""
    cursor = con.execute(
        "UPDATE peticiones SET metodo = ?, url = ?, req_headers = ?, req_body = ?,"
        " editada = 1, intercepto = 'soltar' WHERE id = ? AND intercepto = 'frenada'",
        (metodo, url, json.dumps(headers), body, id_peticion),
    )
    con.commit()
    return cursor.rowcount == 1


def actualizar_peticion(con, id_peticion, metodo, url, headers, body) -> None:
    """Reescribe la petición guardada con lo que de verdad salió (lo usa el motor
    después de aplicar una edición de Intercept)."""
    con.execute(
        "UPDATE peticiones SET metodo = ?, url = ?, req_headers = ?, req_body = ? WHERE id = ?",
        (metodo, url, json.dumps(headers), body, id_peticion),
    )
    con.commit()


def estado_intercepto(con, id_peticion):
    """Devuelve el valor de "intercepto", o None si la petición ya no existe."""
    fila = con.execute("SELECT intercepto FROM peticiones WHERE id = ?", (id_peticion,)).fetchone()
    return fila["intercepto"] if fila else None


def poner_intercepto(con, id_peticion, valor) -> None:
    con.execute("UPDATE peticiones SET intercepto = ? WHERE id = ?", (valor, id_peticion))
    con.commit()


def reiniciar_intercepto(con) -> None:
    """Al arrancar el motor: el interruptor vuelve a apagado, para que un olvido no
    deje el navegador colgado. Las que quedaron frenadas ya no existen en el motor."""
    cambiar_interceptar(con, False)
    con.execute(
        "UPDATE peticiones SET intercepto = 'descartada'"
        " WHERE intercepto IN ('frenada', 'soltar', 'descartar')"
    )
    con.commit()


# ---------- Discover: lote y resultados persistentes ----------

CAMPOS_LOTE = ("base", "host", "perfil", "motivo", "regla", "vistas", "bounty")
CAMPOS_ESTADO = ("estado", "hechas", "total", "hits", "errores")


def guardar_lote(con, objetivos, config) -> None:
    """Reemplaza el lote guardado. objetivos: dicts con CAMPOS_LOTE (en orden de corrida).
    config: dict JSON con los ajustes del lote (método, headers, listas...)."""
    con.execute("DELETE FROM discover_lote")
    for i, o in enumerate(objetivos):
        con.execute(
            f"INSERT INTO discover_lote (orden, {', '.join(CAMPOS_LOTE)}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (i, *(o.get(c) for c in CAMPOS_LOTE)),
        )
    con.execute("INSERT OR REPLACE INTO ajustes (clave, valor) VALUES (?, ?)",
                (CLAVE_LOTE_CONFIG, json.dumps(config)))
    con.commit()


def actualizar_estado_lote(con, base, estado) -> None:
    """Guarda el estado de un objetivo del lote (dict con CAMPOS_ESTADO)."""
    con.execute(
        "UPDATE discover_lote SET estado = ?, hechas = ?, total = ?, hits = ?, errores = ? WHERE base = ?",
        (*(estado[c] for c in CAMPOS_ESTADO), base),
    )
    con.commit()


def leer_lote(con):
    """Devuelve (config, filas) del lote guardado; (None, []) si no hay ninguno."""
    filas = [dict(f) for f in con.execute("SELECT * FROM discover_lote ORDER BY orden")]
    if not filas:
        return None, []
    try:
        config = json.loads(leer_ajuste(con, CLAVE_LOTE_CONFIG, "{}"))
    except ValueError:
        config = {}
    return config, filas


def borrar_lote(con) -> None:
    con.execute("DELETE FROM discover_lote")
    con.execute("DELETE FROM ajustes WHERE clave = ?", (CLAVE_LOTE_CONFIG,))
    con.commit()


def agregar_fila_discover(con, n, datos) -> None:
    con.execute("INSERT OR REPLACE INTO discover_filas (n, datos) VALUES (?, ?)", (n, json.dumps(datos)))
    con.commit()


def filas_discover(con) -> list:
    return [json.loads(f["datos"]) for f in con.execute("SELECT datos FROM discover_filas ORDER BY n")]


def borrar_filas_discover(con) -> None:
    con.execute("DELETE FROM discover_filas")
    con.commit()


def leer_ajuste(con, clave, por_defecto="") -> str:
    """Devuelve una opción guardada, o por_defecto si todavía no existe."""
    fila = con.execute("SELECT valor FROM ajustes WHERE clave = ?", (clave,)).fetchone()
    return fila["valor"] if fila else por_defecto


def guardar_ajuste(con, clave, valor) -> None:
    """Guarda una opción (la crea o la reemplaza)."""
    con.execute("INSERT OR REPLACE INTO ajustes (clave, valor) VALUES (?, ?)", (clave, valor))
    con.commit()


def alternar_marca(con, id_peticion) -> None:
    """Le pone la estrella a una petición, o se la saca si ya la tenía."""
    con.execute("UPDATE peticiones SET marcada = 1 - marcada WHERE id = ?", (id_peticion,))
    con.commit()


def respuestas_para_huellas(con, limite=3000, tope_body=200_000) -> list:
    """Las últimas respuestas HTTP (sin frames WebSocket) con url, headers y el principio
    del body: lo que necesita el fingerprint de tecnología. El body se corta en la base
    (substr) para no traer megas a memoria."""
    return con.execute(
        "SELECT id, url, resp_headers, substr(resp_body, 1, ?) AS resp_body FROM peticiones"
        " WHERE status IS NOT NULL AND origen != 'websocket' ORDER BY id DESC LIMIT ?",
        (tope_body, limite),
    ).fetchall()


def urls_vistas(con, limite=20000) -> list:
    """Las últimas peticiones con respuesta: solo url y headers de respuesta (sin bodies).
    Lo usa el Discover por lotes para saber qué hosts se vieron y si responden JSON."""
    return con.execute(
        "SELECT url, resp_headers FROM peticiones"
        " WHERE status IS NOT NULL AND origen != 'websocket' ORDER BY id DESC LIMIT ?",
        (limite,),
    ).fetchall()


def obtener(con, id_peticion):
    """Devuelve una petición completa (con bodies), o None si no existe."""
    return con.execute(
        "SELECT * FROM peticiones WHERE id = ?", (id_peticion,)
    ).fetchone()


# ---------- Hallazgos del escáner pasivo (pestaña Issues) ----------

def peticiones_sin_escanear(con, limite=200) -> list:
    """Peticiones que ya tienen respuesta y que el escáner todavía no revisó.
    Trae la fila completa (con bodies) porque el escáner necesita el body para
    analizar. Deja afuera los frames de WebSocket (status NULL)."""
    return con.execute(
        "SELECT * FROM peticiones WHERE escaneada = 0 AND status IS NOT NULL"
        " ORDER BY id LIMIT ?",
        (limite,),
    ).fetchall()


def marcar_escaneada(con, ids) -> None:
    """Marca una o varias peticiones como ya revisadas por el escáner."""
    con.executemany(
        "UPDATE peticiones SET escaneada = 1 WHERE id = ?",
        [(i,) for i in ids],
    )
    con.commit()


def guardar_hallazgo(con, id_peticion, clase, severidad, nombre, evidencia="", firma="") -> int:
    """Guarda un hallazgo colgado de una petición. Si ya existe el mismo
    (misma petición y mismo nombre), no lo duplica. Devuelve el id nuevo, o 0
    si ya estaba. firma: clave de dedup entre peticiones (ver hay_hallazgo_firma)."""
    cursor = con.execute(
        "INSERT OR IGNORE INTO hallazgos (id_peticion, clase, severidad, nombre, evidencia, firma, fecha)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            id_peticion,
            clase,
            severidad,
            nombre,
            evidencia,
            firma,
            datetime.now().isoformat(timespec="seconds"),
        ),
    )
    con.commit()
    return cursor.lastrowid if cursor.rowcount else 0


def hay_hallazgo_firma(con, nombre, firma) -> bool:
    """True si ya hay un hallazgo con ese nombre y esa firma. Lo usa el escáner para
    no repetir la misma señal (anti-ruido): la firma agrupa lo que es "lo mismo"
    (ej: el mismo endpoint, aunque cambie el id). Con firma vacía nunca dedup."""
    if not firma:
        return False
    fila = con.execute(
        "SELECT 1 FROM hallazgos WHERE nombre = ? AND firma = ? LIMIT 1",
        (nombre, firma),
    ).fetchone()
    return fila is not None


def hallazgos(con, estado=None, severidad=None) -> list:
    """Lista los hallazgos con datos de su petición (metodo, url, origen), del
    más nuevo al más viejo. Se puede filtrar por estado y/o severidad."""
    condiciones, valores = [], []
    if estado:
        condiciones.append("h.estado = ?")
        valores.append(estado)
    if severidad:
        condiciones.append("h.severidad = ?")
        valores.append(severidad)
    donde = "WHERE " + " AND ".join(condiciones) if condiciones else ""
    return con.execute(
        "SELECT h.id, h.id_peticion, h.clase, h.severidad, h.nombre, h.evidencia,"
        " h.firma, h.estado, h.fecha, h.prueba, h.prueba_detalle,"
        " h.ia_veredicto, h.ia_detalle, h.ia_motor, h.ia_fecha, p.metodo, p.url, p.origen"
        " FROM hallazgos h JOIN peticiones p ON p.id = h.id_peticion"
        f" {donde} ORDER BY h.id DESC",
        valores,
    ).fetchall()


def cambiar_estado_hallazgo(con, id_hallazgo, estado) -> None:
    con.execute("UPDATE hallazgos SET estado = ? WHERE id = ?", (estado, id_hallazgo))
    con.commit()


def guardar_prueba_hallazgo(con, id_hallazgo, resultado, detalle) -> None:
    """Guarda el resultado de la prueba activa de un hallazgo. Si quedó confirmado,
    el estado pasa a 'confirmado' (si no, el estado lo sigue decidiendo el usuario)."""
    con.execute("UPDATE hallazgos SET prueba = ?, prueba_detalle = ? WHERE id = ?",
                (resultado, detalle, id_hallazgo))
    if resultado == "confirmado":
        con.execute("UPDATE hallazgos SET estado = 'confirmado' WHERE id = ?", (id_hallazgo,))
    con.commit()


def guardar_revision_ia(con, id_hallazgo, veredicto, detalle, motor) -> None:
    """Guarda lo que opinó la IA (detalle: JSON en texto). No toca el estado del hallazgo."""
    con.execute("UPDATE hallazgos SET ia_veredicto = ?, ia_detalle = ?, ia_motor = ?, ia_fecha = ?"
                " WHERE id = ?",
                (veredicto, detalle, motor, datetime.now().isoformat(timespec="seconds"), id_hallazgo))
    con.commit()


def borrar_hallazgo(con, id_hallazgo) -> None:
    con.execute("DELETE FROM hallazgos WHERE id = ?", (id_hallazgo,))
    con.commit()


def borrar_todos_hallazgos(con) -> int:
    """Vacía la lista de Issues. Devuelve cuántos se borraron.
    No toca el historial: las peticiones ya revisadas siguen marcadas como escaneadas,
    así que lo borrado no reaparece solo; solo el tráfico nuevo genera hallazgos nuevos.
    secure_delete porque la evidencia puede traer tokens."""
    con.execute("PRAGMA secure_delete = ON")
    borrados = con.execute("DELETE FROM hallazgos").rowcount
    con.commit()
    return borrados


def contar_hallazgos(con) -> dict:
    """Devuelve cuántos hallazgos hay por severidad y el total:
    {"total": n, "high": n, "medium": n, "low": n, "info": n}."""
    filas = con.execute(
        "SELECT severidad, count(*) FROM hallazgos GROUP BY severidad"
    ).fetchall()
    por_sev = {s: c for s, c in filas}
    return {
        "total": sum(por_sev.values()),
        "high": por_sev.get("high", 0),
        "medium": por_sev.get("medium", 0),
        "low": por_sev.get("low", 0),
        "info": por_sev.get("info", 0),
    }
