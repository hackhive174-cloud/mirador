# Pestaña "Git Exposed" dentro de Discovery.
# Permite dumpear un repositorio git expuesto via HTTP y navegar su historial,
# archivos y diffs — sin consola git externa (usa dulwich, Python puro).

from nicegui import background_tasks, ui

from mirador.interfaz import git_dump
from mirador.interfaz.comun import confirmar_fuera_scope, caja_texto

COLUMNAS_COMMITS = [
    {"name": "hash_corto", "label": "Hash",    "field": "hash_corto", "align": "left"},
    {"name": "autor",      "label": "Author",  "field": "autor",      "align": "left"},
    {"name": "fecha",      "label": "Date",    "field": "fecha",      "align": "left"},
    {"name": "mensaje",    "label": "Message", "field": "mensaje",    "align": "left", "style": "max-width:400px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"},
]

COLUMNAS_SCAN = [
    {"name": "patron",    "label": "Pattern",  "field": "patron",    "align": "left"},
    {"name": "fragmento", "label": "Match",    "field": "fragmento", "align": "left"},
    {"name": "sha",       "label": "Blob SHA", "field": "sha",       "align": "left"},
]


class GitExpuesto:
    def __init__(self):
        self._dump = git_dump.DUMP
        self._version_vista = -1
        self._commit_elegido = None   # dict del commit seleccionado

        # ----- Barra superior -----
        with ui.row().classes("w-full items-center gap-2"):
            self.url_input = ui.input(
                placeholder="https://target.com  (or the full /.git URL)"
            ).props("dense outlined clearable").classes("grow")
            self.boton_dump = ui.button("Dump", on_click=self._iniciar).props("color=orange")
            self.boton_stop = ui.button("Stop", on_click=self._detener).props("outline")
            self.boton_stop.disable()
            self.estado_label = ui.label("").classes("text-sm text-gray-600 ml-2")

        # ----- Tabs principales -----
        with ui.tabs().props("dense align=left no-caps").classes("text-sm mt-2") as self.tabs:
            self.tab_commits = ui.tab("Commits")
            self.tab_files   = ui.tab("Files")
            self.tab_diff    = ui.tab("Diff")
            self.tab_scan    = ui.tab("Scan")

        with ui.tab_panels(self.tabs, value=self.tab_commits).classes("w-full"):
            # --- Commits ---
            with ui.tab_panel(self.tab_commits).classes("p-0"):
                self.tabla_commits = ui.table(
                    columns=COLUMNAS_COMMITS, rows=[], row_key="hash",
                ).classes("w-full").props("dense flat")
                self.tabla_commits.on("rowClick", lambda e: self._elegir_commit(e.args[1]))

            # --- Files ---
            with ui.tab_panel(self.tab_files).classes("p-0"):
                self.files_titulo = ui.label("Select a commit to browse its files.").classes(
                    "text-sm text-gray-500 mb-2")
                self.lista_archivos = ui.table(
                    columns=[
                        {"name": "nombre", "label": "File",  "field": "nombre", "align": "left"},
                        {"name": "tipo",   "label": "Type",  "field": "tipo",   "align": "left"},
                        {"name": "sha",    "label": "SHA",   "field": "sha",    "align": "left"},
                    ],
                    rows=[], row_key="sha",
                ).classes("w-full").props("dense flat")
                self.lista_archivos.on("rowClick", lambda e: self._ver_blob(e.args[1]))
                self.blob_caja = caja_texto("", filas=20, editable=False)
                self.blob_caja.set_visibility(False)

            # --- Diff ---
            with ui.tab_panel(self.tab_diff).classes("p-0"):
                self.diff_titulo = ui.label("Select a commit to see its diff.").classes(
                    "text-sm text-gray-500 mb-1")
                self.diff_vista = ui.code("", language="diff").classes("w-full text-xs")

            # --- Scan ---
            with ui.tab_panel(self.tab_scan).classes("p-0"):
                with ui.row().classes("items-center gap-2 mb-2"):
                    ui.button("Scan for secrets", on_click=self._escanear).props("outline color=red")
                    self.scan_info = ui.label("").classes("text-sm text-gray-600")
                self.tabla_scan = ui.table(
                    columns=COLUMNAS_SCAN, rows=[], row_key="sha",
                ).classes("w-full").props("dense flat")

        ui.timer(0.5, self._sincronizar)

    # ----- Control -----

    def cargar(self, url):
        """Recibe una URL desde Discovery o HTTP history."""
        base = url.split("/.git")[0].rstrip("/")
        self.url_input.value = base

    async def _iniciar(self):
        url = (self.url_input.value or "").strip()
        if not url:
            ui.notify("Enter a URL", type="warning")
            return
        base = url.split("/.git")[0].rstrip("/")
        if not await confirmar_fuera_scope(f"GET {base}"):
            return
        self.boton_dump.disable()
        self.boton_stop.enable()
        self.tabla_commits.rows = []
        self.diff_vista.content = ""
        self.tabla_scan.rows = []
        background_tasks.create(git_dump.volcar_git(base, self._dump), name="git-dump")

    def _detener(self):
        self._dump.detener = True
        self.boton_stop.disable()

    # ----- Sincronización UI -----

    def _sincronizar(self):
        if self._dump.version == self._version_vista:
            return
        self._version_vista = self._dump.version
        estado = self._dump.estado
        commits = self._dump.commits

        if estado == "descargando":
            self.estado_label.text = f"Downloading... {len(commits)} commits found"
        elif estado == "listo":
            n = len(commits)
            self.estado_label.text = f"{n} commit{'s' if n != 1 else ''} found."
            self.boton_dump.enable()
            self.boton_stop.disable()
        elif estado == "error":
            self.estado_label.text = f"Error: {self._dump.error}"
            self.boton_dump.enable()
            self.boton_stop.disable()
        elif estado == "inactivo":
            self.estado_label.text = ""

        self.tabla_commits.rows = list(commits)
        self.tabla_commits.update()

    # ----- Commits → Files + Diff -----

    def _elegir_commit(self, fila):
        self._commit_elegido = fila
        self.tabs.set_value(self.tab_files)
        self.files_titulo.text = f"Files in commit {fila['hash_corto']} — {fila['mensaje']}"
        self.lista_archivos.rows = []
        self.blob_caja.set_visibility(False)
        background_tasks.create(self._cargar_archivos(fila), name="git-files")
        background_tasks.create(self._cargar_diff(fila), name="git-diff")

    async def _cargar_archivos(self, fila):
        archivos = await git_dump.cargar_arbol_recursivo(
            self._dump.base, fila["arbol"], dump=self._dump)
        filas = [{"nombre": ruta, "tipo": "blob", "sha": sha}
                 for ruta, sha in sorted(archivos.items())]
        self.lista_archivos.rows = filas
        self.lista_archivos.update()

    async def _cargar_diff(self, fila):
        self.diff_titulo.text = f"Diff for {fila['hash_corto']} — {fila['mensaje']}"
        diff = await git_dump.diff_commits(self._dump.base, fila["hash"], dump=self._dump)
        self.diff_vista.content = diff or "(no changes)"

    # ----- Ver blob -----

    async def _ver_blob(self, fila):
        self.blob_caja.set_visibility(True)
        self.blob_caja.value = "Loading..."
        contenido = await git_dump.cargar_blob(self._dump.base, fila["sha"], self._dump)
        self.blob_caja.value = contenido if contenido is not None else "(could not fetch blob)"

    # ----- Scan -----

    def _escanear(self):
        hallazgos = git_dump.escanear_secretos(self._dump)
        self.tabla_scan.rows = hallazgos
        self.tabla_scan.update()
        n = len(hallazgos)
        self.scan_info.text = (f"{n} potential secret{'s' if n != 1 else ''} found!"
                               if n else "No secrets found in cached blobs.")
        if n:
            ui.notify(f"{n} potential secrets found!", type="warning")
