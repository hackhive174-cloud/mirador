# Fase 6: lo que conecta mirador con el asistente de bug bounty y con HackerOne.
#   - Importar el scope de un programa (de un .scope.json o de una lista pegada).
#   - Exportar una petición como evidencia al asistente.
#   - Exportar la revisión (todas o solo ★) a JSON y a .txt legible.
# La parte que arma textos/datos es pura (se testea sola); la que toca disco está aparte.

import json
import os
import re
from datetime import datetime
from pathlib import Path

from mirador.interfaz import http_crudo, scope

# Dónde suele estar el asistente: la carpeta hermana del proyecto
# (../bug-bounty-assistant, calculada desde este archivo). Se puede cambiar con la
# variable de entorno MIRADOR_RUTA_ASISTENTE, o guardando otra ruta en los ajustes
# (clave CLAVE_ASISTENTE), que tiene prioridad sobre las dos anteriores.
_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
RUTA_ASISTENTE_DEFECTO = Path(
    os.environ.get("MIRADOR_RUTA_ASISTENTE")
    or _RAIZ_PROYECTO.parent / "bug-bounty-assistant"
)
CLAVE_ASISTENTE = "ruta_asistente"


# ---------- Importar scope ----------

def patrones_desde_scope_json(datos: dict):
    """De un .scope.json del asistente saca (incluir, excluir) como listas de patrones
    de mirador. Se saltean los que mirador no entiende (ej: comodín de TLD 'foo.com.*')."""
    def limpiar(lista):
        salida = []
        for entrada in lista or []:
            patron = str(entrada).strip()
            # mirador no soporta comodín al final del TLD (ej: 'example.com.*')
            if not patron or patron.endswith(".*"):
                continue
            if scope.parsear_patron(patron):
                salida.append(patron)
        return salida

    return limpiar(datos.get("in_scope")), limpiar(datos.get("out_of_scope"))


def patrones_desde_lista(texto: str):
    """De una lista pegada (una entrada por línea) saca (incluir, excluir).
    Una línea que empieza con '!' o '-' es de excluir; el resto, de incluir.
    Se ignoran líneas vacías, comentarios (#) y lo que mirador no entiende."""
    incluir, excluir = [], []
    for linea in (texto or "").splitlines():
        t = linea.strip()
        if not t or t.startswith("#"):
            continue
        destino = incluir
        if t[0] in "!-":
            destino, t = excluir, t[1:].strip()
        if scope.parsear_patron(t):
            destino.append(t)
    return incluir, excluir


# ---------- Evidencia de una petición ----------

def evidencia_dict(fila, programa="", nota="") -> dict:
    """Arma el diccionario de evidencia de una petición, al estilo del asistente."""
    return {
        "fuente": "mirador",
        "programa": programa,
        "id_mirador": fila["id"],
        "fecha": fila["fecha"],
        "metodo": fila["metodo"],
        "url": fila["url"],
        "status": fila["status"],
        "origen": fila["origen"],
        "nota": nota or (fila["nota"] if "nota" in fila.keys() else ""),
        "tags": _tags(fila),
        "peticion_cruda": http_crudo.texto_peticion(fila, recortar=False),
        "respuesta_cruda": http_crudo.texto_respuesta(fila),
        "exportado": datetime.now().isoformat(timespec="seconds"),
    }


def evidencia_texto(fila, programa="", nota="") -> str:
    """Versión legible (.txt) de la evidencia de una petición."""
    d = evidencia_dict(fila, programa, nota)
    cabeza = [
        f"# Evidencia mirador — petición #{d['id_mirador']}",
        f"Programa: {d['programa'] or '(sin especificar)'}",
        f"Fecha de captura: {d['fecha']}   ·   Origen: {d['origen']}",
        f"URL: {d['metodo']} {d['url']}   ·   Status: {d['status']}",
    ]
    if d["tags"]:
        cabeza.append(f"Tags: {', '.join(d['tags'])}")
    if d["nota"]:
        cabeza.append(f"Nota: {d['nota']}")
    return "\n".join(cabeza) + (
        "\n\n===== PETICIÓN =====\n" + d["peticion_cruda"]
        + "\n\n===== RESPUESTA =====\n" + d["respuesta_cruda"] + "\n"
    )


# ---------- Exportar la revisión ----------

def revision_json(filas, solo_marcadas=False) -> bytes:
    datos = {
        "fuente": "mirador",
        "exportado": datetime.now().isoformat(timespec="seconds"),
        "solo_marcadas": solo_marcadas,
        "cantidad": len(filas),
        "peticiones": [evidencia_dict(f) for f in filas],
    }
    return json.dumps(datos, indent=2, ensure_ascii=False).encode("utf-8")


def revision_texto(filas, solo_marcadas=False) -> bytes:
    titulo = "Revisión mirador" + (" (solo marcadas ★)" if solo_marcadas else "")
    partes = [f"{titulo} — {len(filas)} peticiones — {datetime.now():%Y-%m-%d %H:%M}", "=" * 70]
    for f in filas:
        estrella = "★ " if f["marcada"] else ""
        partes.append(f"\n{estrella}#{f['id']}  {f['metodo']} {f['url']}  [status {f['status']}]")
        if _tags(f):
            partes.append(f"  tags: {', '.join(_tags(f))}")
        if f["nota"]:
            partes.append(f"  nota: {f['nota']}")
    return ("\n".join(partes) + "\n").encode("utf-8")


# ---------- Helpers ----------

def leer_tags(texto) -> list:
    """'xss, idor ,  ' -> ['xss', 'idor']."""
    return [t.strip() for t in re.split(r"[,\n]+", texto or "") if t.strip()]


def _tags(fila) -> list:
    return leer_tags(fila["tags"] if "tags" in fila.keys() else "")


def nombre_archivo(prefijo, extension) -> str:
    return f"{prefijo}-{datetime.now():%Y-%m-%d_%H-%M-%S}.{extension}"


# ---------- Disco (asistente) ----------

def ruta_asistente(con=None) -> Path:
    from mirador.guardado import db
    if con is not None:
        guardada = db.leer_ajuste(con, CLAVE_ASISTENTE)
        if guardada:
            return Path(guardada)
    return RUTA_ASISTENTE_DEFECTO


def programas(base: Path) -> list:
    """Nombres de programa que tiene el asistente (archivos scope/*.scope.json)."""
    carpeta = base / "scope"
    if not carpeta.is_dir():
        return []
    return sorted(p.name[: -len(".scope.json")] for p in carpeta.glob("*.scope.json"))


def leer_scope_programa(base: Path, programa: str):
    """Lee scope/<programa>.scope.json y devuelve (incluir, excluir)."""
    archivo = base / "scope" / f"{programa}.scope.json"
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    return patrones_desde_scope_json(datos)


def guardar_evidencia(base: Path, programa: str, fila, nota="") -> Path:
    """Escribe la evidencia de una petición en findings/<programa>/evidencia-mirador/.
    Devuelve la ruta del .json. Crea las carpetas si faltan."""
    seguro = re.sub(r"[^a-zA-Z0-9_.-]", "_", programa or "sin-programa")
    carpeta = base / "findings" / seguro / "evidencia-mirador"
    carpeta.mkdir(parents=True, exist_ok=True)
    prefijo = f"peticion-{fila['id']}-{datetime.now():%Y%m%d-%H%M%S}"
    ruta_json = carpeta / f"{prefijo}.json"
    ruta_json.write_text(json.dumps(evidencia_dict(fila, programa, nota), indent=2, ensure_ascii=False), encoding="utf-8")
    (carpeta / f"{prefijo}.txt").write_text(evidencia_texto(fila, programa, nota), encoding="utf-8")
    return ruta_json
