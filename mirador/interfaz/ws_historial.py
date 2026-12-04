# Sub-pestaña "WebSockets history" dentro de Proxy.
# Muestra solo los frames WebSocket (origen == "websocket"), como la pestaña
# homónima de Burp Suite. HTTP history ya no los muestra.

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import http_crudo
from mirador.interfaz.comun import caja_texto

MAXIMO_FILAS = 500

COLUMNAS = [
    {"name": "id",    "label": "#",         "field": "id",    "sortable": True, "align": "left"},
    {"name": "hora",  "label": "Time",       "field": "hora",  "align": "left"},
    {"name": "dir",   "label": "Direction",  "field": "dir",   "sortable": True, "align": "left"},
    {"name": "url",   "label": "URL",        "field": "url",   "align": "left",
     "classes": "ellipsis", "style": "max-width: 600px"},
    {"name": "largo", "label": "Length",     "field": "largo", "sortable": True},
]


class WsHistorial:
    def __init__(self):
        self.firma = None

        with ui.row().classes("w-full items-center"):
            filtro = ui.input("Filter (URL, direction...)").classes("w-96").props("dense clearable")
            self.contador = ui.label("").classes("text-sm text-gray-600")

        self.tabla = ui.table(
            columns=COLUMNAS,
            rows=[],
            row_key="id",
            pagination={"rowsPerPage": 20, "sortBy": "id", "descending": True},
        ).classes("w-full cursor-pointer").props("dense flat bordered")

        filtro.bind_value_to(self.tabla, "filter")
        self.tabla.on("rowClick", lambda e: self._elegir(e.args[1]))

        ui.separator()
        self.titulo_detalle = ui.label("Select a frame to see its content.").classes(
            "text-sm text-gray-500")
        self.caja_detalle = caja_texto("", filas=14, editable=False)
        self.caja_detalle.set_visibility(False)

        self.refrescar()
        ui.timer(1.0, self.refrescar)

    def _elegir(self, fila):
        con = db.conectar()
        try:
            row = db.obtener(con, fila["id"])
        finally:
            con.close()
        if row is None:
            return
        contenido = http_crudo.body_a_texto(row["req_body"], recortar=False)
        self.titulo_detalle.text = (
            f"Frame #{fila['id']} · {fila['dir']} · {fila['url']}"
        )
        self.caja_detalle.value = contenido or "(empty frame)"
        self.caja_detalle.set_visibility(True)

    def refrescar(self):
        con = db.conectar()
        try:
            todas = db.resumen(con, MAXIMO_FILAS, False, None)
        finally:
            con.close()

        filas = [f for f in todas if f["origen"] == "websocket"]

        firma = tuple(f["id"] for f in filas)
        if firma == self.firma:
            return
        self.firma = firma

        self.contador.text = f"{len(filas)} WebSocket frames (max. {MAXIMO_FILAS})"
        self.tabla.rows = [
            {
                "id":    f["id"],
                "hora":  f["fecha"][11:],
                "dir":   f["metodo"],   # "WS→" o "WS←"
                "url":   f["url"],
                "largo": f["largo"] or 0,
            }
            for f in filas
        ]
        self.tabla.update()
