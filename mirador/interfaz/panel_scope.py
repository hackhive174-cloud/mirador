# Pestaña Scope: reglas de incluir y excluir (Fase 3), estilo Target > Scope de Burp.
# Acá solo se guardan en la base. Las usan el Historial y el Sitemap ("Solo scope").

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import integracion, scope, scope_csv
from mirador.interfaz.comun import caja_texto

TIPOS = {"incluir": "Include", "excluir": "Exclude"}

COLUMNAS = [
    {"name": "activa", "label": "Enabled", "field": "activa", "align": "left"},
    {"name": "tipo", "label": "Type", "field": "tipo", "align": "left"},
    {"name": "patron", "label": "Pattern", "field": "patron", "align": "left", "classes": "font-mono"},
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
    "example.com = that host only  ·  *.example.com = with subdomains  ·  "
    "api.example.com/v2 = only those paths  ·  /static = that path on any host. "
    "Exclude always wins."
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
            self.tipo = ui.select(TIPOS, value="incluir", label="Type").classes("w-32")
            self.patron = ui.input("Pattern (e.g. *.example.com or /static)").classes("w-96")
            self.patron.on("keydown.enter", self.agregar)
            ui.button("Add", on_click=self.agregar).props("color=orange")
            self._boton_importar_csv()

        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="id", pagination=0,
        ).classes("w-full").props("dense flat bordered no-data-label='No scope rules yet'")
        self.tabla.add_slot("body-cell-activa", CELDA_ACTIVA)
        self.tabla.add_slot("body-cell-borrar", CELDA_BORRAR)
        self.tabla.on("alternar", lambda e: self.alternar(e.args))
        self.tabla.on("borrar", lambda e: self.borrar(e.args))

        # Resultado del último "Import CSV": qué quedó fuera del alcance de mirador (no va al proxy)
        self.caja_csv = ui.column().classes("w-full")

        # Importar scope de un programa de HackerOne (Fase 6)
        ui.separator()
        with ui.expansion("Import HackerOne scope", icon="download").classes("w-full"):
            con = db.conectar()
            try:
                base = integracion.ruta_asistente(con)
            finally:
                con.close()
            programas = integracion.programas(base) if base.is_dir() else []
            with ui.row().classes("w-full items-center"):
                if programas:
                    self.programa = ui.select(programas, label="Assistant program", with_input=True).classes("w-64")
                    ui.button("Import from assistant", on_click=lambda: self.importar_programa(base)).props("flat")
                else:
                    ui.label(f"No assistant programs found in {base}").classes("text-sm text-gray-600")
                    self.programa = None
            ui.label("Or paste a list (one entry per line; '!' or '-' at the start = exclude):").classes("text-sm text-gray-500")
            self.lista = caja_texto("Pasted scope", filas=5)
            ui.button("Import list", on_click=self.importar_lista).props("flat")

        # Probador: escribís una URL y te dice si está en scope y por qué
        ui.separator()
        with ui.row().classes("w-full items-center"):
            self.prueba = ui.input("Test a URL (e.g. https://api.example.com/static/x.js)").classes("w-[36rem]")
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
                "aviso": "" if scope.parsear_patron(r["patron"]) else "not understood: ignored",
            }
            for r in reglas
        ]
        self.tabla.update()
        self.probar()

    def agregar(self):
        texto = (self.patron.value or "").strip()
        if not scope.parsear_patron(texto):
            ui.notify("I don't understand that pattern. Examples: example.com, *.example.com, /static", type="warning")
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
            ui.notify(f"Imported {n_inc} include rules and {n_exc} exclude rules", type="positive")
        else:
            ui.notify("Nothing new to import (or it was not understood)", type="warning")
        self.mostrar()

    def importar_programa(self, base):
        if not self.programa or not self.programa.value:
            ui.notify("Pick a program", type="warning")
            return
        try:
            incluir, excluir = integracion.leer_scope_programa(base, self.programa.value)
        except (OSError, ValueError) as error:
            ui.notify(f"Could not read the scope: {error}", type="negative")
            return
        self._importar(incluir, excluir)

    def importar_lista(self):
        incluir, excluir = integracion.patrones_desde_lista(self.lista.value or "")
        if not incluir and not excluir:
            ui.notify("No valid patterns found in the list", type="warning")
            return
        self._importar(incluir, excluir)
        self.lista.value = ""

    # ----- Importar el CSV de scope de HackerOne -----

    def _boton_importar_csv(self):
        """Botón "Import CSV" con file picker en JS puro (igual que Intruder > Load from file)."""
        ui.html('''
        <input type="file" id="fi-scope-csv" style="display:none" accept=".csv,text/csv"
          onchange="var f=this.files[0];if(!f)return;var r=new FileReader();
            r.onload=function(e){emitEvent('file_scope_csv',{n:f.name,c:e.target.result})};
            r.readAsText(f);this.value=''">
        <button onclick="document.getElementById('fi-scope-csv').click()"
          title="HackerOne program > Scope > Download CSV"
          class="q-btn q-btn--outline q-btn--rectangle q-btn--actionable q-focusable q-hoverable"
          style="padding:4px 10px;font-size:13px;border:1px solid currentColor;border-radius:4px">
          <span class="q-btn__content row items-center no-wrap">
            <i class="material-icons" style="font-size:1.1em;margin-right:4px">upload_file</i>Import CSV
          </span>
        </button>''', sanitize=False)
        ui.on("file_scope_csv", lambda e: self.importar_csv(e.args))

    def importar_csv(self, args):
        contenido = args.get("c", "") if isinstance(args, dict) else ""
        nombre = args.get("n", "file") if isinstance(args, dict) else "file"
        resultado = scope_csv.parsear_csv(contenido)
        self.caja_csv.clear()
        if resultado.error:
            # Error claro en pantalla, sin tocar las reglas que ya hay
            with self.caja_csv:
                ui.label(f"Could not import '{nombre}': {resultado.error}").classes("text-sm text-red-700")
            ui.notify(f"Could not import '{nombre}'", type="negative")
            return

        con = db.conectar()
        try:
            n_inc, n_exc = scope.importar_patrones(con, resultado.incluir, resultado.excluir)
        finally:
            con.close()
        self.mostrar()

        sin_bounty = [a.identificador for a in resultado.web if a.enviable and not a.recompensa]
        with self.caja_csv:
            ui.label(
                f"Imported from '{nombre}': {n_inc} new include and {n_exc} new exclude rules "
                f"({len(resultado.web)} web assets in the file; duplicates skipped)."
            ).classes("text-sm text-green-800")
            if sin_bounty:
                ui.label(f"In scope but NOT eligible for bounty: {', '.join(sin_bounty)}").classes(
                    "text-sm text-amber-800")
            if resultado.fuera:
                ui.label("Outside mirador's reach (not added to Scope, not used by the proxy)").classes(
                    "text-sm font-bold")
                ui.table(
                    columns=[
                        {"name": "identificador", "label": "Identifier", "field": "identificador",
                         "align": "left", "classes": "font-mono"},
                        {"name": "tipo", "label": "Asset type", "field": "tipo", "align": "left"},
                        {"name": "enviable", "label": "Eligible for submission", "field": "enviable", "align": "left"},
                        {"name": "recompensa", "label": "Eligible for bounty", "field": "recompensa", "align": "left"},
                        {"name": "motivo", "label": "Why", "field": "motivo", "align": "left"},
                    ],
                    rows=[
                        {"identificador": a.identificador, "tipo": a.tipo,
                         "enviable": "yes" if a.enviable else "no",
                         "recompensa": "yes" if a.recompensa else "no", "motivo": a.motivo}
                        for a in resultado.fuera
                    ],
                    pagination=0,
                ).classes("w-full").props("dense flat bordered")
        ui.notify(f"Imported {n_inc} include and {n_exc} exclude rules from '{nombre}'",
                  type="positive" if (n_inc or n_exc) else "info")

    def probar(self):
        url = (self.prueba.value or "").strip()
        if not url:
            self.resultado.text = ""
            return
        dentro, motivo = scope.explicar(url, scope.cargar())
        self.resultado.text = f"{'IN scope' if dentro else 'OUT of scope'}: {motivo}"
        self.resultado.classes(replace="text-green-700" if dentro else "text-red-700")
