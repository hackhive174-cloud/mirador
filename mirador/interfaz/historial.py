# Tabla en vivo con las peticiones guardadas (Paso 3).
# Cada 1 segundo lee la base y, si algo cambió, actualiza la tabla.

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import integracion, scope

# Cuántas peticiones (las más nuevas) se muestran en la tabla
MAXIMO_FILAS = 500

# Marca que usa la columna "marcada". Va un texto y no 0/1 porque el buscador de
# Quasar mira todas las columnas: con un "0", buscar 0 traería todas las filas.
ESTRELLA = "★"

# Cómo se ve en la columna Status una petición sin respuesta, según "intercepto"
ESTADOS_INTERCEPT = {"frenada": "held", "soltar": "forwarding", "descartar": "dropping", "descartada": "dropped"}

# La estrella se dibuja acá. "@click.stop" evita que el click abra el detalle de la fila.
CELDA_ESTRELLA = """
<q-td :props="props" @click.stop="$parent.$emit('marcar', props.row.id)">
    <q-icon :name="props.row.marcada ? 'star' : 'star_border'"
            :color="props.row.marcada ? 'amber-8' : 'grey-5'" size="sm" />
</q-td>
"""

# El tacho de cada fila. También con "@click.stop", para no abrir el detalle.
CELDA_BORRAR = """
<q-td :props="props" @click.stop="$parent.$emit('borrar', props.row.id)">
    <q-icon name="delete_outline" color="grey-7" size="xs" />
</q-td>
"""

COLUMNAS = [
    {"name": "marcada", "label": ESTRELLA, "field": "marcada", "sortable": True, "align": "left"},
    {"name": "id", "label": "#", "field": "id", "sortable": True, "align": "left"},
    {"name": "hora", "label": "Time", "field": "hora", "align": "left"},
    {"name": "origen", "label": "Source", "field": "origen", "sortable": True, "align": "left"},
    {"name": "metodo", "label": "Method", "field": "metodo", "sortable": True, "align": "left"},
    {"name": "url", "label": "URL", "field": "url", "align": "left",
     "classes": "ellipsis", "style": "max-width: 700px"},
    {"name": "status", "label": "Status", "field": "status", "sortable": True},
    {"name": "largo", "label": "Length", "field": "largo", "sortable": True},
    {"name": "tags", "label": "Tags", "field": "tags", "align": "left",
     "classes": "ellipsis", "style": "max-width: 160px"},
    {"name": "borrar", "label": "", "field": "borrar"},
]


def texto_origen(f) -> str:
    """Origen para la tabla: "proxy", "proxy (rule)", "proxy (edited)" o "proxy (rule, edited)".
    El valor guardado "fuzzer" se muestra como "intruder" (la pestaña se llama Intruder)."""
    origen = "intruder" if f["origen"] == "fuzzer" else f["origen"]
    cambios = [nombre for nombre, hubo in (("rule", f["modificada"]), ("edited", f["editada"])) if hubo]
    return f"{origen} ({', '.join(cambios)})" if cambios else origen


class Historial:
    def __init__(self, al_elegir, al_borrar):
        """al_elegir(id) se llama cuando el usuario clickea una fila.
        al_borrar() se llama cuando se borró la fila que se estaba viendo."""
        self.al_elegir = al_elegir
        self.al_borrar = al_borrar
        self.firma = None  # "foto" de la última lectura, para no redibujar si nada cambió

        # Quasar le pone la clase "selected" a la fila activa; acá la pintamos de azul claro
        ui.add_css(".tabla-historial tbody tr.selected td { background-color: #bbdefb; }")

        with ui.row().classes("w-full items-center"):
            filtro = ui.input("Filter (URL, method, status...)").classes("w-96").props("dense clearable")
            self.solo_marcadas = ui.switch(f"Starred only {ESTRELLA}", on_change=self.refrescar)
            self.solo_scope = ui.switch("In scope only", on_change=self.refrescar)
            # Las reglas de scope se editan en la pestaña Scope; acá solo se resumen
            self.etiqueta_scope = ui.label("").classes("text-sm text-gray-600")
            self.contador = ui.label("")
            ui.space()
            ui.button("Export review", on_click=self.abrir_exportar).props("flat")
            ui.button("Clear all", on_click=self.limpiar_todo).props("flat color=red")

        self._armar_dialogo_exportar()

        # Ventana de confirmación, compartida por "Limpiar todo" y el tacho de cada fila
        with ui.dialog() as self.dialogo, ui.card():
            self.dialogo_texto = ui.label("")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=lambda: self.dialogo.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: self.dialogo.submit(True)).props("color=red")

        self.tabla = ui.table(
            columns=COLUMNAS,
            rows=[],
            row_key="id",
            pagination={"rowsPerPage": 20, "sortBy": "id", "descending": True},
        ).classes("w-full cursor-pointer tabla-historial").props("dense flat bordered")

        # El buscador filtra la tabla directamente (lo hace Quasar en el navegador)
        filtro.bind_value_to(self.tabla, "filter")

        # Quasar manda (evento, fila, índice): la fila es el segundo
        self.tabla.on("rowClick", lambda e: self.elegir(e.args[1]["id"]))

        self.tabla.add_slot("body-cell-marcada", CELDA_ESTRELLA)
        self.tabla.on("marcar", lambda e: self.alternar_marca(e.args))
        self.tabla.add_slot("body-cell-borrar", CELDA_BORRAR)
        self.tabla.on("borrar", lambda e: self.borrar_fila(e.args))

        self.refrescar()
        ui.timer(1.0, self.refrescar)

    def elegir(self, id_):
        # Guardamos solo el id de la base: Quasar compara por row_key ("id"),
        # así el resaltado sigue a la fila aunque cambie su posición en la tabla.
        # Es una lista de un solo elemento: al clickear otra, se reemplaza.
        self.tabla.selected = [{"id": id_}]
        self.tabla.update()
        self.al_elegir(id_)

    def alternar_marca(self, id_):
        con = db.conectar()
        try:
            db.alternar_marca(con, id_)
        finally:
            con.close()
        self.refrescar()  # así la estrella cambia al instante, sin esperar al timer

    async def confirmar(self, texto):
        """Muestra la ventana y espera: True solo si el usuario apretó Borrar."""
        self.dialogo_texto.text = texto
        return await self.dialogo is True

    def avisar_borrado(self, limpio, texto):
        if limpio:
            ui.notify(texto, type="positive")
        else:
            ui.notify(f"{texto}, but leftovers may remain in the database temp file.", type="warning")

    async def borrar_fila(self, id_):
        if not await self.confirmar(f"Delete request #{id_}? This cannot be undone."):
            return
        con = db.conectar()
        try:
            limpio = db.borrar_peticion(con, id_)
        finally:
            con.close()
        # Si era la fila que se estaba viendo, se saca el resaltado y el detalle
        if any(fila["id"] == id_ for fila in self.tabla.selected):
            self.tabla.selected = []
            self.al_borrar()
        self.refrescar()
        self.avisar_borrado(limpio, f"Request #{id_} deleted")

    async def limpiar_todo(self):
        con = db.conectar()
        try:
            total, marcadas = db.contar(con)
        finally:
            con.close()
        if total == 0:
            ui.notify("The history is already empty")
            return

        texto = f"{total} requests will be deleted"
        if marcadas:
            texto += f" ({marcadas} starred)"
        texto += ". Including the ones hidden by filters. This cannot be undone."
        if not await self.confirmar(texto):
            return

        con = db.conectar()
        try:
            limpio = db.borrar_todo(con)
        finally:
            con.close()
        self.tabla.selected = []
        self.al_borrar()
        self.refrescar()
        self.avisar_borrado(limpio, "History cleared")

    # ----- Exportar la revisión (Fase 6) -----

    def _armar_dialogo_exportar(self):
        with ui.dialog() as self.dialogo_exportar, ui.card().classes("w-96"):
            ui.label("Export the review").classes("text-lg")
            self.exportar_que = ui.radio(
                {"todas": "All", "marcadas": "Starred only ★"}, value="todas"
            ).props("inline")
            with ui.row().classes("w-full justify-end"):
                ui.button("JSON", on_click=lambda: self.exportar("json")).props("color=orange")
                ui.button("Readable .txt", on_click=lambda: self.exportar("txt")).props("outline color=orange")
                ui.button("Close", on_click=self.dialogo_exportar.close).props("flat")

    def abrir_exportar(self):
        self.dialogo_exportar.open()

    def exportar(self, formato):
        solo_marcadas = self.exportar_que.value == "marcadas"
        con = db.conectar()
        try:
            filas = db.para_exportar(con, solo_marcadas)
        finally:
            con.close()
        if not filas:
            ui.notify("No requests to export", type="warning")
            return
        if formato == "json":
            datos = integracion.revision_json(filas, solo_marcadas)
            nombre, tipo = integracion.nombre_archivo("revision-mirador", "json"), "application/json"
        else:
            datos = integracion.revision_texto(filas, solo_marcadas)
            nombre, tipo = integracion.nombre_archivo("revision-mirador", "txt"), "text/plain"
        ui.download(datos, nombre, tipo)
        ui.notify(f"Exported {len(filas)} requests to {nombre}", type="positive")

    def texto_contador(self, cantidad, preparadas):
        if self.solo_scope.value and not preparadas[0]:
            return "Empty scope: add an include rule in the Scope tab"
        nombre = "starred" if self.solo_marcadas.value else "requests"
        lugar = " in scope" if self.solo_scope.value else ""
        return f"{cantidad} {nombre}{lugar} (max. {MAXIMO_FILAS}) · WebSocket frames → WebSockets history"

    def refrescar(self):
        solo_marcadas = self.solo_marcadas.value
        con = db.conectar()
        try:
            preparadas = scope.cargar(con)
            en_scope = None
            if self.solo_scope.value:
                en_scope = lambda url: scope.en_scope(url, preparadas)
            filas = db.resumen(con, MAXIMO_FILAS, solo_marcadas, en_scope)
        finally:
            con.close()

        # Va antes del "return" de abajo: el scope vacío no cambia las filas, pero sí el aviso
        self.etiqueta_scope.text = f"Scope: {scope.resumen(preparadas)}"
        self.contador.text = self.texto_contador(len(filas), preparadas)

        # Si no hay filas nuevas, respuestas nuevas ni marcas nuevas, no tocamos nada
        # HTTP history solo muestra HTTP: los frames WebSocket van en su propia sub-pestaña
        filas = [f for f in filas if f["origen"] != "websocket"]

        firma = tuple((f["id"], f["status"], f["marcada"], f["intercepto"], f["editada"], f["tags"]) for f in filas)
        if firma == self.firma:
            return
        self.firma = firma

        self.tabla.rows = [
            {
                "marcada": ESTRELLA if f["marcada"] else "",
                "id": f["id"],
                "hora": f["fecha"][11:],  # solo HH:MM:SS
                # Se avisa si una regla o vos en Intercept la cambiaron: buscar "rule"
                # o "edited" en el filtro las encuentra
                "origen": texto_origen(f),
                "metodo": f["metodo"],
                "url": f["url"],
                # Sin respuesta: un frame de WebSocket no tiene (se muestra "—"); si no,
                # se avisa si está frenada o descartada por Interceptar
                "status": f["status"] if f["status"] is not None
                else ("—" if f["origen"] == "websocket" else ESTADOS_INTERCEPT.get(f["intercepto"], "...")),
                "largo": f["largo"] or 0,
                "tags": f["tags"],
            }
            for f in filas
        ]
        self.tabla.update()
