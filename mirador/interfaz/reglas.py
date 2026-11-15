# Pestaña Reglas: agregar, activar y desactivar reglas de Match & Replace.
# Acá solo se guardan en la base; quien las aplica es el motor (motor/reglas.py).

import re

from nicegui import ui

from mirador.guardado import db

LUGARES = {"header": "Header", "body": "Body", "url": "URL"}

COLUMNAS = [
    {"name": "activa", "label": "Activa", "field": "activa", "align": "left"},
    {"name": "lugar", "label": "Dónde", "field": "lugar", "align": "left"},
    {"name": "buscar", "label": "Busca", "field": "buscar", "align": "left",
     "classes": "ellipsis font-mono", "style": "max-width: 420px"},
    {"name": "reemplazar", "label": "Reemplaza por", "field": "reemplazar", "align": "left",
     "classes": "ellipsis font-mono", "style": "max-width: 420px"},
    {"name": "regex", "label": "Regex", "field": "regex", "align": "left"},
    {"name": "borrar", "label": "", "field": "borrar"},
]

CELDA_ACTIVA = """
<q-td :props="props">
    <q-toggle dense color="green" :model-value="props.row.activa"
              @update:model-value="$parent.$emit('alternar', props.row.id)" />
</q-td>
"""

CELDA_BORRAR = """
<q-td :props="props" class="cursor-pointer" @click="$parent.$emit('borrar', props.row.id)">
    <q-icon name="delete_outline" color="grey-7" size="xs" />
</q-td>
"""


class Reglas:
    def __init__(self):
        ui.label(
            "Cambian las peticiones que pasan por el proxy, en todos los sitios. "
            "Repeater y Fuzzer no pasan por acá."
        ).classes("text-sm text-gray-500")

        with ui.row().classes("w-full items-center"):
            self.lugar = ui.select(LUGARES, value="header", label="Dónde").classes("w-32")
            self.buscar = ui.input("Busca (ej: User-Agent: .*)").classes("w-96")
            self.reemplazar = ui.input("Reemplaza por (ej: User-Agent: mirador)").classes("w-96")
            self.regex = ui.checkbox("Regex")
            ui.button("Agregar", on_click=self.agregar).props("color=orange")

        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="id", pagination=0,
        ).classes("w-full").props("dense flat bordered no-data-label='Todavía no hay reglas'")
        self.tabla.add_slot("body-cell-activa", CELDA_ACTIVA)
        self.tabla.add_slot("body-cell-borrar", CELDA_BORRAR)
        self.tabla.on("alternar", lambda e: self.alternar(e.args))
        self.tabla.on("borrar", lambda e: self.borrar(e.args))

        self.mostrar()

    def mostrar(self):
        con = db.conectar()
        try:
            reglas = db.todas_las_reglas(con)
        finally:
            con.close()
        self.tabla.rows = [
            {
                "id": r["id"],
                "activa": bool(r["activa"]),
                "lugar": LUGARES[r["lugar"]],
                "buscar": r["buscar"],
                "reemplazar": r["reemplazar"] or "(nada: lo borra)",
                "regex": "sí" if r["regex"] else "no",
            }
            for r in reglas
        ]
        self.tabla.update()

    def agregar(self):
        buscar = self.buscar.value or ""
        if not buscar:
            ui.notify("Escribí qué tiene que buscar la regla.", type="warning")
            return
        if self.regex.value:
            try:
                re.compile(buscar)
            except re.error as error:
                ui.notify(f"La regex está mal escrita: {error}", type="warning")
                return

        con = db.conectar()
        try:
            db.agregar_regla(con, self.lugar.value, buscar, self.reemplazar.value or "", self.regex.value)
        finally:
            con.close()
        self.buscar.value = ""
        self.reemplazar.value = ""
        self.regex.value = False
        self.mostrar()

    def alternar(self, id_regla):
        con = db.conectar()
        try:
            db.alternar_regla(con, id_regla)
        finally:
            con.close()
        self.mostrar()

    def borrar(self, id_regla):
        con = db.conectar()
        try:
            db.borrar_regla(con, id_regla)
        finally:
            con.close()
        self.mostrar()
