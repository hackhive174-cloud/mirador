# Pestaña Scope: reglas de incluir y excluir (Fase 3), estilo Target > Scope de Burp.
# Acá solo se guardan en la base. Las usan el Historial y el Sitemap ("Solo scope").

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import integracion, scope
from mirador.interfaz.comun import caja_texto

TIPOS = {"incluir": "Incluir", "excluir": "Excluir"}

COLUMNAS = [
    {"name": "activa", "label": "Activa", "field": "activa", "align": "left"},
    {"name": "tipo", "label": "Tipo", "field": "tipo", "align": "left"},
    {"name": "patron", "label": "Patrón", "field": "patron", "align": "left", "classes": "font-mono"},
    {"name": "aviso", "label": "", "field": "aviso", "align": "left", "classes": "text-red"},
    {"name": "borrar", "label": "", "field": "borrar"},
]

# Mismas celdas que la pestaña Reglas: interruptor y tacho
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

AYUDA = (
    "ejemplo.com = solo ese host  ·  *.ejemplo.com = con subdominios  ·  "
    "api.ejemplo.com/v2 = solo esas rutas  ·  /static = esa ruta en cualquier host. "
    "Excluir siempre gana."
)


class PanelScope:
    def __init__(self):
        ui.label(AYUDA).classes("text-sm text-gray-500")
        con = db.conectar()
        try:
            aviso = scope.aviso_migracion(con)
        finally:
            con.close()
        if aviso:
            ui.label(aviso).classes("text-sm text-blue-800")

        with ui.row().classes("w-full items-center"):
            self.tipo = ui.select(TIPOS, value="incluir", label="Tipo").classes("w-32")
            self.patron = ui.input("Patrón (ej: *.ejemplo.com o /static)").classes("w-96")
            self.patron.on("keydown.enter", self.agregar)
            ui.button("Agregar", on_click=self.agregar).props("color=orange")

        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="id", pagination=0,
        ).classes("w-full").props("dense flat bordered no-data-label='Todavía no hay reglas de scope'")
        self.tabla.add_slot("body-cell-activa", CELDA_ACTIVA)
        self.tabla.add_slot("body-cell-borrar", CELDA_BORRAR)
        self.tabla.on("alternar", lambda e: self.alternar(e.args))
        self.tabla.on("borrar", lambda e: self.borrar(e.args))

        # Importar scope de un programa de HackerOne (Fase 6)
        ui.separator()
        with ui.expansion("Importar scope de HackerOne", icon="download").classes("w-full"):
            con = db.conectar()
            try:
                base = integracion.ruta_asistente(con)
            finally:
                con.close()
            programas = integracion.programas(base) if base.is_dir() else []
            with ui.row().classes("w-full items-center"):
                if programas:
                    self.programa = ui.select(programas, label="Programa del asistente", with_input=True).classes("w-64")
                    ui.button("Importar del asistente", on_click=lambda: self.importar_programa(base)).props("flat")
                else:
                    ui.label(f"No encontré programas del asistente en {base}").classes("text-sm text-gray-600")
                    self.programa = None
            ui.label("O pegá una lista (una entrada por línea; '!' o '-' al principio = excluir):").classes("text-sm text-gray-500")
            self.lista = caja_texto("Scope pegado", filas=5)
            ui.button("Importar lista", on_click=self.importar_lista).props("flat")

        # Probador: escribís una URL y te dice si está en scope y por qué
        ui.separator()
        with ui.row().classes("w-full items-center"):
            self.prueba = ui.input("Probar una URL (ej: https://api.ejemplo.com/static/x.js)").classes("w-[36rem]")
            self.prueba.props("debounce=300")
            self.prueba.on_value_change(self.probar)
            self.resultado = ui.label("")

        self.mostrar()

    def mostrar(self):
        con = db.conectar()
        try:
            reglas = db.reglas_scope(con)
        finally:
            con.close()
        self.tabla.rows = [
            {
                "id": r["id"],
                "activa": bool(r["activa"]),
                "tipo": TIPOS.get(r["tipo"], r["tipo"]),
                "patron": r["patron"],
                # Por si alguien la guardó a mano mal escrita: no se usa
                "aviso": "" if scope.parsear_patron(r["patron"]) else "no se entiende: se ignora",
            }
            for r in reglas
        ]
        self.tabla.update()
        self.probar()

    def agregar(self):
        texto = (self.patron.value or "").strip()
        if not scope.parsear_patron(texto):
            ui.notify("No entiendo ese patrón. Ejemplos: ejemplo.com, *.ejemplo.com, /static", type="warning")
            return
        con = db.conectar()
        try:
            db.agregar_regla_scope(con, self.tipo.value, texto)
        finally:
            con.close()
        self.patron.value = ""
        self.mostrar()

    def alternar(self, id_regla):
        con = db.conectar()
        try:
            db.alternar_regla_scope(con, id_regla)
        finally:
            con.close()
        self.mostrar()

    def borrar(self, id_regla):
        con = db.conectar()
        try:
            db.borrar_regla_scope(con, id_regla)
        finally:
            con.close()
        self.mostrar()

    def _importar(self, incluir, excluir):
        con = db.conectar()
        try:
            n_inc, n_exc = scope.importar_patrones(con, incluir, excluir)
        finally:
            con.close()
        if n_inc or n_exc:
            ui.notify(f"Importadas {n_inc} reglas de incluir y {n_exc} de excluir", type="positive")
        else:
            ui.notify("No había nada nuevo para importar (o no se entendió)", type="warning")
        self.mostrar()

    def importar_programa(self, base):
        if not self.programa or not self.programa.value:
            ui.notify("Elegí un programa", type="warning")
            return
        try:
            incluir, excluir = integracion.leer_scope_programa(base, self.programa.value)
        except (OSError, ValueError) as error:
            ui.notify(f"No pude leer el scope: {error}", type="negative")
            return
        self._importar(incluir, excluir)

    def importar_lista(self):
        incluir, excluir = integracion.patrones_desde_lista(self.lista.value or "")
        if not incluir and not excluir:
            ui.notify("No encontré patrones válidos en la lista", type="warning")
            return
        self._importar(incluir, excluir)
        self.lista.value = ""

    def probar(self):
        url = (self.prueba.value or "").strip()
        if not url:
            self.resultado.text = ""
            return
        dentro, motivo = scope.explicar(url, scope.cargar())
        self.resultado.text = f"{'EN scope' if dentro else 'FUERA de scope'}: {motivo}"
        self.resultado.classes(replace="text-green-700" if dentro else "text-red-700")
