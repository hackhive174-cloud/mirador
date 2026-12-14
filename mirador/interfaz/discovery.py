# Pestaña Discovery: buscar rutas que existen con una wordlist (estilo feroxbuster) (Fase 7).
# La lógica (armar URLs, recursión, envío en paralelo) está en interfaz/descubrir.py.
#
# Solo se guardan en la base los hallazgos (origen "discovery"): así aparecen en el
# Historial y en el Sitemap sin llenarlos con miles de 404.
# Click en un hallazgo -> abajo de la tabla se ve su respuesta (HTML dibujado, JSON formateado...).

import html

import httpx
from nicegui import background_tasks, ui

from mirador.guardado import db
from mirador.interfaz import descubrir, http_crudo, revisar, scope
from mirador.interfaz.comun import caja_texto, confirmar_fuera_scope

COLUMNAS = [
    {"name": "n", "label": "#", "field": "n", "sortable": True, "align": "left"},
    {"name": "url", "label": "URL", "field": "url", "sortable": True, "align": "left",
     "classes": "ellipsis", "style": "max-width: 520px"},
    {"name": "status", "label": "Status", "field": "status", "sortable": True},
    {"name": "largo", "label": "Length", "field": "largo", "sortable": True},
    {"name": "milis", "label": "ms", "field": "milis", "sortable": True},
    {"name": "tipo", "label": "Type", "field": "tipo", "sortable": True},
    {"name": "profundidad", "label": "Depth", "field": "profundidad", "sortable": True},
    # Se ordena por gravedad (rango 4/3/2/1/0); la celda dibuja el chip de color
    {"name": "findings", "label": "Possible disclosure", "field": "rango", "sortable": True, "align": "left"},
]

COLORES = {"high": "red-7", "medium": "orange-8", "low": "amber-9", "info": "blue-grey-5"}
COLOR_PUBLICO = "grey-5"  # claves públicas por diseño (reCAPTCHA, Stripe pk_...): no es bug

CELDA_FINDINGS = """
<q-td :props="props">
    <q-chip v-if="props.row.rango" dense square text-color="white" :color="props.row.color"
            :label="props.row.findings" />
</q-td>
"""


def fila_tabla(n, id_peticion, hallazgo):
    """Arma la fila de la tabla de un hallazgo, con el resumen de su revisión.
    El resumen muestra el subtipo real (ej: "HIGH · AWS Access Key ID"). "solo_publico"
    marca las filas cuyo único hallazgo es ruido público por diseño (se ocultan por defecto).
    Son candidatos clasificados, no bugs confirmados."""
    revision = hallazgo.get("revision") or []
    peor = revisar.peor(revision)
    solo_publico = bool(revision) and all(r.get("publico") for r in revision)
    resumen = ""
    if revision:
        # revision viene ordenada: lo más grave (y no público) primero
        resumen = f"{peor.upper()} · {revision[0]['nombre']}"
        if len(revision) > 1:
            resumen += f" +{len(revision) - 1}"
    datos = {k: v for k, v in hallazgo.items() if k != "revision"}
    datos["tipo"] = {"archivo": "file"}.get(datos.get("tipo"), datos.get("tipo"))
    color = COLOR_PUBLICO if solo_publico else COLORES.get(peor, "")
    return {"n": n, "id": id_peticion, **datos, "rango": revisar.ORDEN.get(peor, 0),
            "findings": resumen, "color": color, "solo_publico": solo_publico}


def filtrar_filas(filas, solo_revision, incluir_publicos):
    """Las filas que se ven en la tabla. Con "Only possible disclosures": solo las que
    tienen algo, sin el ruido público salvo que se pida; de la más grave a la menos grave."""
    if not solo_revision:
        return list(filas)
    elegidas = [f for f in filas if f["rango"] and (incluir_publicos or not f.get("solo_publico"))]
    return sorted(elegidas, key=lambda f: (-f["rango"], f["n"]))

INCLUIDA = "incluida"
OCULTOS = "ocultos"
OTRA = "otra"
PROPIA = "propia"
SECLISTS = "seclists:"  # + nombre del archivo, ej: "seclists:quickhits.txt"


def opciones_lista():
    """Opciones del selector de wordlist: la incluida, las del catálogo, otra y propia."""
    opciones = {INCLUIDA: "common.txt · bundled, the feroxbuster one (~4.7k)",
                OCULTOS: "hidden-files.txt · bundled, small: .env, .git, backups, dumps (~90)"}
    for nombre, descripcion in descubrir.CATALOGO:
        opciones[SECLISTS + nombre] = f"{nombre} · {descripcion}"
    opciones[OTRA] = "Other from SecLists (type the name)..."
    opciones[PROPIA] = "Custom (paste or upload a file)"
    return opciones


class Busqueda:
    """La búsqueda en curso (o la última). Es UNA sola para todo el programa y no
    pertenece a ninguna página: si recargás el navegador o abrís otra pestaña, la
    búsqueda sigue y la ves igual. Cada página se pone al día con un timer (sincronizar)."""

    def __init__(self):
        self.corriendo = False
        self.detener = False
        self.filas = []      # filas de la tabla (ver fila_tabla)
        self.progreso = ""
        self.version = 0     # sube con cada cambio: así una página sabe si tiene que redibujar

    def cambio(self):
        self.version += 1


BUSQUEDA = Busqueda()


async def correr_busqueda(base, palabras, metodo, headers, codigos, max_profundidad,
                          concurrencia, rps, permitir):
    """Corre la búsqueda y va llenando BUSQUEDA. No toca la pantalla: así no depende
    de la página donde apretaste Start (corre como tarea del servidor)."""
    b = BUSQUEDA

    def al_hallazgo(hallazgo, r):
        id_peticion = http_crudo.guardar_resultado(metodo, hallazgo["url"], headers, r["status"],
                                                   r["headers"], r["content"], "discovery")
        # Lo público por diseño (reCAPTCHA, pk_...) no se taggea: es ruido
        peor_real = revisar.peor(hallazgo["revision"], incluir_publicos=False)
        if peor_real:
            # Tag para encontrarlas también en el HTTP history (buscar "disclosure")
            con = db.conectar()
            try:
                db.guardar_nota_tags(con, id_peticion, "", f"disclosure:{peor_real}")
            finally:
                con.close()
        b.filas.append(fila_tabla(len(b.filas) + 1, id_peticion, hallazgo))
        b.cambio()

    def al_progreso(hechas, total, errores):
        extra = f" · {errores} errors" if errores else ""
        b.progreso = f"{hechas}/{total}{extra}"
        b.cambio()

    estado = None
    try:
        # verify=False y sin seguir redirecciones, como el Repeater: el 301 dice si es un directorio
        async with httpx.AsyncClient(verify=False, follow_redirects=False, timeout=15.0) as cliente:
            estado = await descubrir.explorar(
                cliente, base, palabras, metodo=metodo, headers=headers, codigos=codigos,
                max_profundidad=max_profundidad, concurrencia=concurrencia, rps=rps,
                al_hallazgo=al_hallazgo, al_progreso=al_progreso,
                detener=lambda: b.detener, permitir=permitir,
            )
    finally:
        b.corriendo = False
        fin = "stopped" if b.detener else "finished"
        if estado:
            errores = f", {estado['errores']} errors" if estado["errores"] else ""
            detalles = [f"{sum(1 for f in b.filas if f['rango'] and not f['solo_publico'])} possible disclosures"]
            if estado["comodines"]:
                detalles.append(f"{estado['comodines']} filtered as catch-all")
            b.progreso = (f"{fin}: {estado['hallazgos']} hits ({', '.join(detalles)}) in "
                          f"{estado['hechas']} requests{errores}")
        else:
            b.progreso = fin
        b.cambio()


class Discovery:
    def __init__(self, ver_en_historial):
        """ver_en_historial(id): abre un hallazgo en el detalle del Historial."""
        self.ver_en_historial = ver_en_historial
        self.version_vista = -1  # qué versión de BUSQUEDA muestra esta página
        self._incluida = None  # se lee del disco la primera vez que se usa
        self._ocultos = None   # idem, la lista chica de archivos ocultos
        self._bajadas = {}     # nombre de SecLists -> palabras (ya bajadas o leídas de datos/listas/)

        ui.label(
            "1) Enter the base URL  2) Pick the wordlist  3) Start. Only paths that exist are saved "
            "(they also go to the HTTP history and the Sitemap). Click a row to see its response below."
        ).classes("text-sm text-gray-500")

        with ui.grid(columns=2).classes("w-full"):
            with ui.column().classes("w-full"):
                with ui.row().classes("w-full items-center no-wrap"):
                    self.metodo = ui.select(["GET", "HEAD"], value="GET", label="Method").classes("w-28")
                    self.base = ui.input("Base URL", placeholder="https://site.com/").classes("grow")
                self.caja_headers = caja_texto("Extra headers (optional, e.g. Cookie: session=...)", filas=4)
                with ui.row().classes("w-full items-center"):
                    self.codigos = ui.input("Status codes that count as a hit",
                                            value=descubrir.CODIGOS_DEFECTO).classes("w-80")
                with ui.row().classes("items-center"):
                    self.profundidad = ui.number("Recursion (levels, 0 = off)", value=2, min=0, max=5,
                                                 step=1).classes("w-48")
                    self.concurrencia = ui.number("Threads", value=10, min=1, max=50, step=1).classes("w-28")
                    self.rps = ui.number("Max per second (0 = no limit)", value=0, min=0,
                                         step=1).classes("w-56")
            with ui.column().classes("w-full"):
                self.fuente = ui.select(opciones_lista(), value=INCLUIDA, label="Wordlist",
                                        on_change=self.al_cambiar_fuente).classes("w-full")
                with ui.row().classes("w-full items-center no-wrap") as self.fila_otra:
                    self.otra = ui.input("File in SecLists/Discovery/Web-Content",
                                         placeholder="e.g. raft-large-words.txt or api/objects.txt").classes("grow")
                    ui.button("Download", on_click=self.al_cambiar_fuente).props("flat")
                    ui.link("see all", "https://github.com/danielmiessler/SecLists/tree/master/Discovery/Web-Content",
                            new_tab=True).classes("text-sm")
                self.caja_lista = caja_texto("Words (one per line)", filas=9)
                self.subir = ui.upload(label="Upload wordlist (.txt)", auto_upload=True,
                                       on_upload=self.al_subir).props("accept=.txt flat bordered").classes("w-full")
                self.cuenta = ui.label("").classes("text-sm text-gray-600")
                with ui.row().classes("items-center"):
                    self.boton_iniciar = ui.button("Start", on_click=self.iniciar).props("color=orange")
                    self.boton_detener = ui.button("Stop", on_click=self.pedir_detener).props("flat")
                    self.boton_detener.disable()
                    self.progreso = ui.label("")

        with ui.row().classes("w-full items-center"):
            self.solo_revision = ui.switch("Only possible disclosures", on_change=self.dibujar_tabla)
            # Apagado por defecto: las claves públicas por diseño no son bug
            self.incluir_publicos = ui.checkbox("Include public/noise keys", value=False,
                                                on_change=self.dibujar_tabla)
            self.incluir_publicos.bind_visibility_from(self.solo_revision, "value")
            ui.label("Content signatures (.git, .env, keys, SQL dumps, debug pages...). "
                     "Classified candidates, not confirmed bugs: verify manually, even HIGH."
                     ).classes("text-xs text-gray-500")
        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="n",
            pagination={"rowsPerPage": 25, "sortBy": "n"},
        ).classes("w-full cursor-pointer").props("dense flat bordered")
        self.tabla.add_slot("body-cell-findings", CELDA_FINDINGS)
        self.tabla.on("rowClick", lambda e: self.mostrar(e.args[1]["id"]))

        # Vista previa de la respuesta del hallazgo elegido (HTML dibujado, JSON formateado...)
        self.elegido = None
        with ui.card().classes("w-full").props("flat bordered"):
            with ui.row().classes("w-full items-center"):
                self.vista_titulo = ui.label("Click a hit to see its response").classes("text-lg")
                ui.space()
                self.boton_historial = ui.button("Show in HTTP history",
                                                 on_click=lambda: self.ver_en_historial(self.elegido)).props("flat")
                self.boton_historial.disable()
            self.vista = ui.column().classes("w-full")

        self.caja_lista.on_value_change(self.contar)
        self.caja_lista.set_visibility(False)
        self.subir.set_visibility(False)
        self.fila_otra.set_visibility(False)
        self.contar()

        # Esta página muestra la búsqueda compartida (aunque la hayas arrancado en otra)
        self.sincronizar()
        ui.timer(0.5, self.sincronizar)

    def sincronizar(self):
        b = BUSQUEDA
        if b.version == self.version_vista:
            return
        self.version_vista = b.version
        self.progreso.text = b.progreso
        self.boton_iniciar.set_enabled(not b.corriendo)
        self.boton_detener.set_enabled(b.corriendo)
        self.dibujar_tabla()

    # ---------- Wordlist ----------

    def lista_incluida(self):
        if self._incluida is None:
            self._incluida = descubrir.cargar_lista_incluida()
        return self._incluida

    def nombre_seclists(self):
        """El archivo de SecLists elegido (del catálogo o escrito en "Otra"), o "" si no aplica."""
        fuente = self.fuente.value or ""
        if fuente.startswith(SECLISTS):
            return fuente[len(SECLISTS):]
        if fuente == OTRA:
            return descubrir.nombre_seclists_valido(self.otra.value)
        return ""

    def palabras(self):
        """Las palabras de la lista elegida, o None si es de SecLists y todavía no se bajó."""
        if self.fuente.value == INCLUIDA:
            return self.lista_incluida()
        if self.fuente.value == OCULTOS:
            if self._ocultos is None:
                self._ocultos = descubrir.cargar_lista_incluida(descubrir.LISTA_OCULTOS)
            return self._ocultos
        if self.fuente.value == PROPIA:
            return descubrir.leer_lista(self.caja_lista.value)
        return self._bajadas.get(self.nombre_seclists())

    async def preparar_palabras(self):
        """Como palabras(), pero si es de SecLists y falta, la baja (o la lee de datos/listas/).
        Devuelve None (y avisa) si no se pudo."""
        palabras = self.palabras()
        if palabras is not None:
            return palabras
        nombre = self.nombre_seclists()
        if not nombre:
            ui.notify("Type the name of a SecLists .txt file, e.g. raft-large-words.txt",
                      type="warning")
            return None
        self.cuenta.text = f"downloading {nombre} from SecLists..."
        try:
            self._bajadas[nombre] = await descubrir.obtener_lista_seclists(nombre)
        except ValueError as error:
            self.cuenta.text = ""
            ui.notify(str(error), type="negative")
            return None
        return self._bajadas[nombre]

    async def al_cambiar_fuente(self, *_):
        propia = self.fuente.value == PROPIA
        self.caja_lista.set_visibility(propia)
        self.subir.set_visibility(propia)
        self.fila_otra.set_visibility(self.fuente.value == OTRA)
        # Las de SecLists se bajan apenas se eligen (la 1ª vez), así ya se ve cuántas palabras tienen
        if self.nombre_seclists():
            await self.preparar_palabras()
        self.contar()

    def contar(self, *_):
        palabras = self.palabras()
        if palabras is None:
            if self.fuente.value != OTRA:
                self.cuenta.text = ""
            return
        nombre = self.nombre_seclists()
        donde = f" (saved in datos/listas/{descubrir.ruta_cache(nombre).name})" if nombre else ""
        self.cuenta.text = f"{len(palabras)} words{donde}"

    async def al_subir(self, evento):
        self.caja_lista.value = await evento.file.text(encoding="utf-8")
        self.subir.reset()
        ui.notify(f"Loaded {evento.file.name}: {len(self.palabras())} words")

    def cargar(self, url):
        """Recibe una URL desde el detalle del Historial y la usa como base."""
        self.base.value = url.split("?")[0]

    # ---------- Vista previa ----------

    def mostrar(self, id_peticion):
        """Muestra abajo de la tabla la respuesta guardada de un hallazgo."""
        con = db.conectar()
        try:
            fila = db.obtener(con, id_peticion)
        finally:
            con.close()
        self.vista.clear()
        if fila is None:
            self.elegido = None
            self.boton_historial.disable()
            self.vista_titulo.text = "That hit is no longer in the database (was the history cleared?)"
            return
        self.elegido = id_peticion
        self.boton_historial.enable()
        previa = descubrir.vista_previa(fila["resp_headers"], fila["resp_body"])
        tipo_ct = previa["content_type"] or "no Content-Type"
        self.vista_titulo.text = f"{fila['status']}  {fila['url']}  ({tipo_ct})"

        with self.vista:
            self.mostrar_revision(revisar.analizar(fila["url"], fila["resp_body"]))
            tipo, texto = previa["tipo"], previa["texto"]
            if tipo == "html":
                with ui.tabs().props("dense align=left") as pestanas:
                    tab_vista = ui.tab("Render")
                    tab_codigo = ui.tab("Source")
                with ui.tab_panels(pestanas, value=tab_vista).classes("w-full"):
                    with ui.tab_panel(tab_vista).classes("p-0"):
                        # sandbox sin permisos: no corre JavaScript ni accede a mirador.
                        # El HTML va escapado dentro de srcdoc, por eso no hace falta sanitizar.
                        ui.html(
                            f'<iframe sandbox srcdoc="{html.escape(texto, quote=True)}" '
                            'style="width:100%;height:520px;border:1px solid #ddd;background:white"></iframe>',
                            sanitize=False,
                        ).classes("w-full")
                        ui.label("Sandboxed render: no JavaScript, and no images/CSS from relative paths."
                                 ).classes("text-xs text-gray-500")
                    with ui.tab_panel(tab_codigo).classes("p-0"):
                        ui.code(texto, language="html").classes("w-full max-h-[520px] overflow-auto")
            elif tipo == "json":
                ui.code(texto, language="json").classes("w-full max-h-[520px] overflow-auto")
            elif tipo == "imagen":
                ui.image(texto).props("fit=scale-down").classes("max-w-full max-h-[520px]")
            elif tipo == "vacio":
                ui.label("The response has no body (check the headers).").classes("text-gray-500")
            else:
                caja = caja_texto(editable=False, filas=20)
                caja.value = texto
            with ui.expansion("Response headers").classes("w-full"):
                caja = caja_texto(editable=False, filas=8)
                caja.value = http_crudo.headers_a_texto(fila["resp_headers"])

    def mostrar_revision(self, revision):
        """Lo que la revisión encontró en esta respuesta, arriba de la vista previa."""
        if not revision:
            return
        with ui.card().classes("w-full bg-red-50").props("flat bordered"):
            ui.label("Possible information disclosure: verify manually").classes("font-bold text-red-800")
            for r in revision:
                publico = r.get("publico")
                with ui.row().classes("w-full items-start no-wrap gap-2"):
                    ui.chip(r["severidad"].upper(),
                            color=COLOR_PUBLICO if publico else COLORES[r["severidad"]],
                            text_color="white").props("dense square")
                    with ui.column().classes("gap-0 min-w-0"):
                        nombre = r["nombre"] + (" (public by design)" if publico else "")
                        ui.label(nombre).classes("text-sm font-medium" + (" text-gray-500" if publico else ""))
                        if r.get("nota"):
                            ui.label(r["nota"]).classes("text-xs text-gray-600 italic")
                        # ui.label escapa el texto: la evidencia viene del sitio
                        ui.label(r["evidencia"]).classes("text-xs font-mono text-gray-700 break-all")

    def dibujar_tabla(self, *_):
        solo = self.solo_revision.value
        self.tabla.rows = filtrar_filas(BUSQUEDA.filas, solo, self.incluir_publicos.value)
        # Con el filtro: ordenada por severidad (HIGH arriba); sin él, por orden de llegada
        orden = {"sortBy": "findings", "descending": True} if solo else {"sortBy": "n", "descending": False}
        self.tabla.pagination = {**(self.tabla.pagination or {}), **orden}
        self.tabla.update()

    def limpiar_vista(self):
        self.vista.clear()
        self.elegido = None
        self.boton_historial.disable()
        self.vista_titulo.text = "Click a hit to see its response"

    # ---------- Ejecución ----------

    def pedir_detener(self):
        BUSQUEDA.detener = True

    async def iniciar(self):
        if BUSQUEDA.corriendo:
            ui.notify("A discovery is already running", type="warning")
            return
        try:
            base = descubrir.normalizar_base(self.base.value)
            codigos = descubrir.parsear_codigos(self.codigos.value)
        except ValueError as error:
            ui.notify(str(error), type="warning")
            return
        palabras = await self.preparar_palabras()
        if palabras is None:
            return
        if not palabras:
            ui.notify("The wordlist is empty", type="warning")
            return
        self.base.value = base
        metodo = self.metodo.value
        # Aviso de seguridad: si la base está fuera de scope, se confirma
        if not await confirmar_fuera_scope(f"{metodo} {base}"):
            return

        # Los directorios que encuentre solo se exploran si están en scope
        # (si no hay reglas de incluir, no se filtra: igual que el aviso)
        preparadas = scope.cargar()
        permitir = (lambda url: scope.en_scope(url, preparadas)) if preparadas[0] else (lambda url: True)
        headers = descubrir.leer_headers(self.caja_headers.value)

        if BUSQUEDA.corriendo:  # la arrancaron desde otra página mientras confirmabas
            return
        b = BUSQUEDA
        b.corriendo, b.detener = True, False
        b.filas = []
        b.progreso = "starting..."
        b.cambio()
        self.limpiar_vista()
        self.sincronizar()
        background_tasks.create(correr_busqueda(
            base, palabras, metodo, headers, codigos,
            max_profundidad=int(self.profundidad.value or 0),
            concurrencia=int(self.concurrencia.value or 1), rps=self.rps.value or 0,
            permitir=permitir,
        ), name="discovery")
