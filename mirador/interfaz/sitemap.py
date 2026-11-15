# Pestaña Sitemap (Fase 3): árbol dominio -> rutas con todo lo capturado, como
# Target > Site map de Burp. Respeta "Solo scope" (el mismo interruptor del Historial).
# Al elegir un nodo se ven las peticiones de esa rama; clickeando una, se abre en el Historial.

from urllib.parse import urlsplit

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import scope

COLUMNAS = [
    {"name": "id", "label": "#", "field": "id", "sortable": True, "align": "left"},
    {"name": "metodo", "label": "Método", "field": "metodo", "sortable": True, "align": "left"},
    {"name": "url", "label": "URL", "field": "url", "align": "left",
     "classes": "ellipsis", "style": "max-width: 600px"},
    {"name": "status", "label": "Status", "field": "status", "sortable": True},
]


# ---------- Lógica (sin interfaz) ----------

def partir_url(url):
    """'https://a.com:8443/x/y?z=1' -> ('https://a.com:8443', ['x', 'y']).
    El puerto solo aparece si no es el de siempre (80 / 443)."""
    try:
        partes = urlsplit(url)
        puerto = partes.port
    except ValueError:
        return None, []
    host = (partes.hostname or "?").lower()
    if puerto and puerto != scope.PUERTOS.get(partes.scheme):
        host += f":{puerto}"
    tramos = [t for t in partes.path.split("/") if t]
    return f"{partes.scheme}://{host}", tramos


def armar_arbol(filas):
    """Arma los nodos para ui.tree. Cada nodo es un sitio o una ruta.
    La clave (id) de un nodo es su prefijo: 'https://a.com/x/y'.
    La etiqueta lleva cuántas peticiones hay en esa rama."""
    raiz = {}  # sitio -> {"cuenta": n, "hijos": {tramo: {...}}}
    for f in filas:
        sitio, tramos = partir_url(f["url"])
        if sitio is None:
            continue
        nodo = raiz.setdefault(sitio, {"cuenta": 0, "hijos": {}})
        nodo["cuenta"] += 1
        for tramo in tramos:
            nodo = nodo["hijos"].setdefault(tramo, {"cuenta": 0, "hijos": {}})
            nodo["cuenta"] += 1

    def convertir(clave, nombre, nodo):
        hijos = [convertir(f"{clave}/{t}", t, h) for t, h in sorted(nodo["hijos"].items())]
        resultado = {"id": clave, "label": f"{nombre}  ({nodo['cuenta']})"}
        if hijos:
            resultado["children"] = hijos
        return resultado

    return [convertir(sitio, sitio, nodo) for sitio, nodo in sorted(raiz.items())]


def en_rama(url, clave):
    """True si la URL cae dentro del nodo 'clave' (el sitio o una ruta de él)."""
    sitio, tramos = partir_url(url)
    if sitio is None:
        return False
    completo = "/".join([sitio] + tramos)
    return completo == clave or completo.startswith(clave + "/")


# ---------- Interfaz ----------

class Sitemap:
    def __init__(self, interruptor_scope, ver_en_historial):
        """interruptor_scope: el "Solo scope" del Historial (se comparte el valor).
        ver_en_historial(id): abre una petición en el detalle del Historial."""
        self.ver_en_historial = ver_en_historial
        self.filas = []
        self.firma = None
        self.elegido = None

        with ui.row().classes("w-full items-center"):
            # Mismo valor que el del Historial: prenderlo acá lo prende allá, y al revés
            ui.switch("Solo scope").bind_value(interruptor_scope, "value")
            interruptor_scope.on_value_change(self.refrescar)
            ui.button("Expandir todo", on_click=lambda: self.arbol.expand()).props("flat")
            ui.button("Contraer todo", on_click=lambda: self.arbol.collapse()).props("flat")
            self.contador = ui.label("")
        self.interruptor = interruptor_scope

        with ui.row().classes("w-full no-wrap items-start"):
            with ui.card().classes("w-1/3").props("flat bordered"):
                self.arbol = ui.tree([], on_select=self.elegir).props("dense no-transition")
                self.arbol._props["no-nodes-label"] = "Todavía no hay nada capturado (o nada en scope)"
            with ui.column().classes("w-2/3"):
                self.titulo = ui.label("Elegí un sitio o una ruta del árbol").classes("text-lg")
                self.tabla = ui.table(
                    columns=COLUMNAS, rows=[], row_key="id",
                    pagination={"rowsPerPage": 20, "sortBy": "id", "descending": True},
                ).classes("w-full cursor-pointer").props("dense flat bordered")
                self.tabla.on("rowClick", lambda e: self.ver_en_historial(e.args[1]["id"]))

        self.refrescar()
        ui.timer(2.0, self.refrescar)

    def refrescar(self):
        con = db.conectar()
        try:
            filas = db.urls_capturadas(con)
            preparadas = scope.cargar(con)
        finally:
            con.close()
        if self.interruptor.value:
            filas = [f for f in filas if scope.en_scope(f["url"], preparadas)]

        # Si no entró nada nuevo ni cambió el filtro, no se redibuja (así no se cierra lo abierto)
        reglas = tuple(texto for texto, _ in preparadas[0] + preparadas[1])
        firma = (len(filas), filas[-1]["id"] if filas else 0, self.interruptor.value, reglas,
                 tuple(f["status"] for f in filas[-50:]))
        if firma == self.firma:
            return
        self.firma = firma
        self.filas = filas

        sitios = len({partir_url(f["url"])[0] for f in filas})
        lugar = " en scope" if self.interruptor.value else ""
        self.contador.text = f"{len(filas)} peticiones{lugar} en {sitios} sitios"
        if self.interruptor.value and not preparadas[0]:
            self.contador.text = "Scope vacío: agregá una regla de incluir en la pestaña Scope"

        # Se conservan los nodos abiertos y el elegido (los que todavía existan)
        abiertos = list(self.arbol._props.get("expanded") or [])
        self.arbol._props["nodes"] = armar_arbol(filas)
        claves = {n["id"] for n in self.arbol.nodes()}
        self.arbol._props["expanded"] = [c for c in abiertos if c in claves]
        self.arbol.update()
        if self.elegido not in claves:
            self.elegido = None
        self.mostrar_rama()

    def elegir(self, evento):
        self.elegido = evento.value
        self.mostrar_rama()

    def mostrar_rama(self):
        if not self.elegido:
            self.titulo.text = "Elegí un sitio o una ruta del árbol"
            self.tabla.rows = []
        else:
            filas = [f for f in self.filas if en_rama(f["url"], self.elegido)]
            self.titulo.text = f"{self.elegido}  ·  {len(filas)} peticiones (clickeá una para verla)"
            self.tabla.rows = [
                {"id": f["id"], "metodo": f["metodo"], "url": f["url"],
                 "status": f["status"] if f["status"] is not None else "..."}
                for f in filas
            ]
        self.tabla.update()
