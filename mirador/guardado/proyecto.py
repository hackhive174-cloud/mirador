# "New project": copia de seguridad de la base y borrado de lo elegido para empezar de cero.
# Python puro (solo sqlite3): la pantalla está en interfaz/panel_proyecto.py.
#
# Regla del proyecto: antes de cualquier borrado masivo, backup. Por eso reiniciar()
# no se llama sin que respaldar() haya salido bien (lo hace nuevo_proyecto()).
#
# Qué NO se borra nunca: los ajustes (dark mode, interruptor del scanner, Intercept on/off...).

from datetime import datetime
from pathlib import Path

from mirador.config import RUTA_DB
from mirador.guardado import db

CARPETA_BACKUPS = RUTA_DB.parent / "backups"   # datos/ no va a git

HISTORIAL = "historial"   # HTTP history + WebSockets + hits de Discover/Repeater/Intruder
ISSUES = "issues"
SCOPE = "scope"           # reglas de scope + cuadro "Outside mirador's reach"
REGLAS = "reglas"         # Match and replace
PARTES = (HISTORIAL, ISSUES, SCOPE, REGLAS)


def respaldar(con, carpeta=None) -> Path:
    """Copia la base entera (con lo que esté en el WAL) a datos/backups/mirador-FECHA.db.
    Usa la API de backup de SQLite: sirve aunque el motor esté escribiendo."""
    carpeta = Path(carpeta or CARPETA_BACKUPS)
    carpeta.mkdir(parents=True, exist_ok=True)
    sello = datetime.now().strftime("%Y%m%d-%H%M%S")
    destino = carpeta / f"mirador-{sello}.db"
    n = 1
    while destino.exists():  # dos en el mismo segundo
        destino = carpeta / f"mirador-{sello}-{n}.db"
        n += 1
    copia = db.sqlite3.connect(destino)
    try:
        con.backup(copia)
    finally:
        copia.close()
    return destino


def normalizar_partes(partes):
    """Borrar el historial obliga a borrar los issues: cada issue apunta a una petición
    del historial y sin ella quedaría huérfano."""
    partes = {p for p in partes if p in PARTES}
    if HISTORIAL in partes:
        partes.add(ISSUES)
    return partes


def contar(con) -> dict:
    """Cuánto hay de cada parte (para mostrarlo antes de borrar)."""
    uno = lambda sql: con.execute(sql).fetchone()[0]
    return {
        HISTORIAL: uno("SELECT count(*) FROM peticiones"),
        ISSUES: uno("SELECT count(*) FROM hallazgos"),
        SCOPE: uno("SELECT count(*) FROM scope_reglas") + uno("SELECT count(*) FROM scope_fuera"),
        REGLAS: uno("SELECT count(*) FROM reglas"),
    }


def reiniciar(con, partes) -> dict:
    """Borra las partes elegidas. Devuelve cuántas filas se borraron de cada una.
    secure_delete: lo borrado se pisa con ceros (hay cookies y tokens)."""
    partes = normalizar_partes(partes)
    antes = contar(con)
    con.execute("PRAGMA secure_delete = ON")
    if ISSUES in partes:
        con.execute("DELETE FROM hallazgos")
    if SCOPE in partes:
        con.execute("DELETE FROM scope_reglas")
        con.execute("DELETE FROM scope_fuera")
    if REGLAS in partes:
        con.execute("DELETE FROM reglas")
    if HISTORIAL in partes:
        # Los resultados de Discover y su lote apuntan a peticiones del historial
        con.execute("DELETE FROM discover_filas")
        con.execute("DELETE FROM discover_lote")
        con.execute("DELETE FROM ajustes WHERE clave IN (?, ?)",
                    (db.CLAVE_LOTE_CONFIG, db.CLAVE_DISCOVER_PROGRESO))
    con.commit()
    if HISTORIAL in partes:
        db.borrar_todo(con)   # peticiones + VACUUM + vaciar el WAL (lo mismo que Clear all)
    else:
        db._vaciar_wal(con)
    return {p: antes[p] for p in sorted(partes)}


def nuevo_proyecto(con, partes, carpeta=None):
    """Backup primero y, solo si salió bien, el borrado. Devuelve (ruta_backup, borrados)."""
    ruta = respaldar(con, carpeta)
    return ruta, reiniciar(con, partes)
