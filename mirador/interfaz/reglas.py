# Proxy > Options > Match and replace, armado como el panel de Burp:
# botones Add / Edit / Remove / Up / Down a la izquierda y la tabla de reglas a la derecha.
# Acá solo se guardan en la base; quien las aplica es el motor (motor/reglas.py),
# de arriba hacia abajo, y lo que cambies rige en la próxima petición.

import re

from nicegui import ui

from mirador.guardado import db

# Tipo de regla (lugar en la base) -> nombre que usa Burp
TIPOS = {"header": "Request header", "body": "Request body", "url": "Request URL"}

COLUMNAS = [
    {"name": "activa", "label": "Enabled", "field": "activa", "align": "center"},
    {"name": "item", "label": "Item", "field": "item", "align": "left"},
    {"name": "buscar", "label": "Match", "field": "buscar", "align": "left"},
    {"name": "reemplazar", "label": "Replace", "field": "reemplazar", "align": "left"},
    {"name": "tipo", "label": "Type", "field": "tipo", "align": "left"},
    {"name": "comentario", "label": "Comment", "field": "comentario", "align": "left"},
]

# Fila entera: clic la elige (como en Burp), doble clic la abre para editar.
# Vue escapa lo que va entre {{ }}: las reglas se muestran como texto, nunca como HTML.
FILA = """
<q-tr :props="props" class="cursor-pointer" :class="props.row.elegida ? 'bg-orange-2' : ''"
      @click="$parent.$emit('elegir', props.row.id)"
      @dblclick="$parent.$emit('editar', props.row.id)">
    <q-td key="activa" :props="props" auto-width>
        <q-checkbox dense size="sm" :model-value="props.row.activa"
                    @update:model-value="$parent.$emit('alternar', props.row.id)" />
    </q-td>
    <q-td key="item" :props="props">{{ props.row.item }}</q-td>
    <q-td key="buscar" :props="props" class="font-mono ellipsis" style="max-width: 320px">
        {{ props.row.buscar }}</q-td>
    <q-td key="reemplazar" :props="props" class="font-mono ellipsis" style="max-width: 320px">
        {{ props.row.reemplazar }}</q-td>
    <q-td key="tipo" :props="props">{{ props.row.tipo }}</q-td>
    <q-td key="comentario" :props="props" class="ellipsis" style="max-width: 220px">
        {{ props.row.comentario }}</q-td>
</q-tr>
"""

AYUDA_MATCH = {True: "Regex condition to match", False: "Literal string to match"}


def validar(lugar, buscar, reemplazar, regex):
    """Devuelve el problema de la regla (para mostrarlo) o None si está bien."""
    if not buscar:
        if lugar != "header":
            return "Type what the rule should match."
        # Como Burp: Match vacío en un header = agregar el header de Replace
        nombre, dos_puntos, _ = reemplazar.partition(":")
        if not dos_puntos or not nombre.strip():
            return "To add a new header, write it in Replace as 'Name: value'."
        return None
    if regex:
        try:
            re.compile(buscar)
        except re.error as error:
            return f"Invalid regex: {error}"
    return None


def texto_reemplazo(regla):
    """Lo que se ve en la columna Replace (vacío dice qué hace, como ayuda)."""
    if regla["reemplazar"]:
        return regla["reemplazar"]
    return "(remove the matched header)" if regla["lugar"] == "header" else "(remove the match)"


class Reglas:
    def __init__(self):
        self.elegida = None  # id de la regla marcada en la tabla
        self.editando = None  # id de la regla abierta en el cuadro (None = nueva)

        ui.label("Match and replace").classes("text-lg font-bold text-orange-8")
        ui.label(
            "These settings are used to automatically replace parts of requests passing "
            "through the Proxy. Rules run from top to bottom. Repeater and Intruder don't go through here."
        ).classes("text-sm text-gray-600")

        with ui.row().classes("w-full no-wrap items-start gap-3"):
            # Botones a la izquierda, uno abajo del otro, como en Burp
            with ui.column().classes("gap-1 flex-none"):
                ui.button("Add", on_click=lambda: self.abrir(None)).props("outline dense").classes("w-24")
                self.boton_editar = ui.button("Edit", on_click=lambda: self.abrir(self.elegida)) \
                    .props("outline dense").classes("w-24")
                self.boton_borrar = ui.button("Remove", on_click=self.borrar) \
                    .props("outline dense").classes("w-24")
                self.boton_subir = ui.button("Up", on_click=lambda: self.mover(-1)) \
                    .props("outline dense").classes("w-24")
                self.boton_bajar = ui.button("Down", on_click=lambda: self.mover(1)) \
                    .props("outline dense").classes("w-24")

            self.tabla = ui.table(columns=COLUMNAS, rows=[], row_key="id", pagination=0) \
                .classes("grow min-w-0") \
                .props("dense flat bordered no-data-label='No rules yet: click Add'")
            self.tabla.add_slot("body", FILA)
            self.tabla.on("elegir", lambda e: self.elegir(e.args))
            self.tabla.on("editar", lambda e: self.abrir(e.args))
            self.tabla.on("alternar", lambda e: self.alternar(e.args))

        self.armar_dialogo()
        self.mostrar()

    # ----- Tabla -----

    def leer(self):
        con = db.conectar()
        try:
            return db.todas_las_reglas(con)
        finally:
            con.close()

    def mostrar(self):
        reglas = self.leer()
        if self.elegida not in {r["id"] for r in reglas}:
            self.elegida = None
        self.tabla.rows = [
            {
                "id": r["id"],
                "activa": bool(r["activa"]),
                "item": TIPOS.get(r["lugar"], r["lugar"]),
                "buscar": r["buscar"] or "(add a new header)",
                "reemplazar": texto_reemplazo(r),
                "tipo": "Regex" if r["regex"] else "Literal",
                "comentario": r["comentario"],
                "elegida": r["id"] == self.elegida,
            }
            for r in reglas
        ]
        self.tabla.update()
        # Edit / Remove / Up / Down necesitan una regla marcada
        hay = self.elegida is not None
        for boton in (self.boton_editar, self.boton_borrar, self.boton_subir, self.boton_bajar):
            boton.set_enabled(hay)

    def elegir(self, id_regla):
        self.elegida = id_regla
        self.mostrar()

    def alternar(self, id_regla):
        con = db.conectar()
        try:
            db.alternar_regla(con, id_regla)
        finally:
            con.close()
        self.mostrar()

    def borrar(self):
        if self.elegida is None:
            return
        con = db.conectar()
        try:
            db.borrar_regla(con, self.elegida)
        finally:
            con.close()
        self.elegida = None
        self.mostrar()

    def mover(self, paso):
        if self.elegida is None:
            return
        con = db.conectar()
        try:
            db.mover_regla(con, self.elegida, paso)
        finally:
            con.close()
        self.mostrar()

    # ----- Cuadro "Add / Edit match/replace rule" -----

    def armar_dialogo(self):
        with ui.dialog() as self.dialogo, ui.card().classes("w-[40rem]"):
            self.titulo = ui.label("").classes("text-base font-bold")
            ui.label("Specify the details of the match/replace rule.").classes("text-sm")
            self.tipo = ui.select(TIPOS, value="header", label="Type",
                                  on_change=lambda _: self.pintar_ayudas()).classes("w-full")
            self.buscar = ui.input("Match").classes("w-full font-mono").props("outlined dense")
            self.reemplazar = ui.input("Replace").classes("w-full font-mono").props("outlined dense")
            self.comentario = ui.input("Comment").classes("w-full").props("outlined dense")
            self.regex = ui.checkbox("Regex match", on_change=lambda _: self.pintar_ayudas())
            # Ejemplo de lo que preguntaste: cambiar siempre el valor de una cookie
            ui.label("Example (header, regex): Match  ^Cookie: session=.*$   "
                     "Replace  Cookie: session=NEW_VALUE").classes("text-xs text-gray-500 font-mono")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=self.dialogo.close).props("flat")
                ui.button("OK", on_click=self.guardar).props("color=orange")

    def pintar_ayudas(self):
        """Las pistas de los campos cambian según el tipo, como en Burp."""
        es_header = self.tipo.value == "header"
        ayuda = AYUDA_MATCH[bool(self.regex.value)]
        self.buscar.props(f'placeholder="{ayuda}{" - leave blank to add a new header" if es_header else ""}"')
        quitar = " - leave blank to remove a matched header" if es_header else " - leave blank to remove the match"
        self.reemplazar.props(f'placeholder="Literal string to replace{quitar}"')

    def abrir(self, id_regla):
        """id_regla=None: regla nueva. Si no, carga esa para editarla."""
        self.editando = id_regla
        regla = next((r for r in self.leer() if r["id"] == id_regla), None)
        if id_regla is not None and regla is None:
            self.mostrar()  # la borraron mientras tanto
            return
        self.titulo.text = "Edit match/replace rule" if regla else "Add match/replace rule"
        self.tipo.value = regla["lugar"] if regla else "header"
        self.buscar.value = regla["buscar"] if regla else ""
        self.reemplazar.value = regla["reemplazar"] if regla else ""
        self.comentario.value = regla["comentario"] if regla else ""
        # Las reglas nuevas arrancan con regex, como los ejemplos de Burp (^User-Agent.*$)
        self.regex.value = bool(regla["regex"]) if regla else True
        self.pintar_ayudas()
        self.dialogo.open()

    def guardar(self):
        lugar = self.tipo.value
        buscar = self.buscar.value or ""
        reemplazar = self.reemplazar.value or ""
        comentario = (self.comentario.value or "").strip()
        regex = bool(self.regex.value)
        problema = validar(lugar, buscar, reemplazar, regex)
        if problema:
            ui.notify(problema, type="warning")
            return
        con = db.conectar()
        try:
            if self.editando is None:
                self.elegida = db.agregar_regla(con, lugar, buscar, reemplazar, regex, comentario)
            else:
                db.editar_regla(con, self.editando, lugar, buscar, reemplazar, regex, comentario)
                self.elegida = self.editando
        finally:
            con.close()
        self.dialogo.close()
        self.mostrar()
