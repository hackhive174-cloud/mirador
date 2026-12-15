# Pestaña Discovery: buscar rutas que existen con una wordlist (estilo feroxbuster) (Fase 7).
# La lógica (armar URLs, recursión, envío en paralelo) está en interfaz/descubrir.py.
#
# Solo se guardan en la base los hallazgos (origen "discovery"): así aparecen en el
# Historial y en el Sitemap sin llenarlos con miles de 404.
# Click en un hallazgo -> abajo de la tabla se ve su respuesta (HTML dibujado, JSON formateado...).

import asyncio
import html

import httpx
from nicegui import background_tasks, ui

from mirador.guardado import db
from mirador.interfaz import descubrir, discover_lote, http_crudo, revisar, scope
from mirador.interfaz.comun import caja_texto, confirmar_fuera_scope, ver_peticion_respuesta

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

# Tabla de objetivos del Batch from Scope
COLUMNAS_LOTE = [
    {"name": "base", "label": "Base URL", "field": "base", "sortable": True, "align": "left"},
    {"name": "perfil", "label": "Profile", "field": "perfil", "sortable": True},
    {"name": "motivo", "label": "Why", "field": "motivo", "align": "left",
     "classes": "ellipsis", "style": "max-width: 280px"},
    {"name": "regla", "label": "Scope rule", "field": "regla", "sortable": True, "align": "left"},
    {"name": "vistas", "label": "Seen", "field": "vistas", "sortable": True},
    {"name": "bounty", "label": "Bounty", "field": "bounty", "sortable": True},
    # Estado en el lote: chip de color + barrita mientras corre
    {"name": "estado", "label": "Status", "field": "etiqueta", "align": "left",
     "style": "min-width: 170px"},
]

CELDA_ESTADO = """
<q-td :props="props">
    <q-chip v-if="props.row.etiqueta" dense square text-color="white" :color="props.row.color_estado"
            :label="props.row.etiqueta" />
    <q-linear-progress v-if="props.row.estado === 'running'" :value="props.row.avance"
            color="blue-7" size="4px" rounded class="q-mt-xs" />
</q-td>
"""
TEXTOS_BOUNTY = {1: "Pays", 0: "No bounty", None: "no data"}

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
APIS = "api"
# Las listas que vienen en el repo: clave del selector -> archivo
LISTAS_REPO = {INCLUIDA: descubrir.LISTA_INCLUIDA, OCULTOS: descubrir.LISTA_OCULTOS,
               APIS: descubrir.LISTA_API}
OTRA = "otra"
PROPIA = "propia"
SECLISTS = "seclists:"  # + nombre del archivo, ej: "seclists:quickhits.txt"


def opciones_lista():
    """Opciones del selector de wordlist: la incluida, las del catálogo, otra y propia."""
    opciones = {INCLUIDA: "common.txt · bundled, the feroxbuster one (~4.7k)",
                OCULTOS: "hidden-files.txt · bundled, small: .env, .git, backups, dumps (~90)",
                APIS: "api.txt · bundled, small: versions, swagger/openapi, graphql, health (~90)"}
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
        self.fraccion = 0.0  # avance general de 0 a 1 (la barra de progreso)
        self.estados = {}    # Batch from Scope: base -> estado del objetivo (discover_lote)
        self.restaurada = False  # ya se trajo de la base lo guardado (restaurar_busqueda)
        self.version = 0     # sube con cada cambio: así una página sabe si tiene que redibujar

    def cambio(self):
        self.version += 1


BUSQUEDA = Busqueda()


async def correr_busqueda(base, palabras, metodo, headers, codigos, max_profundidad,
                          concurrencia, rps, permitir):
    """Corre la búsqueda y va llenando BUSQUEDA. No toca la pantalla: así no depende
    de la página donde apretaste Start (corre como tarea del servidor)."""
    b = BUSQUEDA
    al_hallazgo = _guardar_hallazgo(b, metodo, headers)

    def al_progreso(hechas, total, errores):
        extra = f" · {errores} errors" if errores else ""
        b.progreso = f"{hechas}/{total}{extra}"
        b.fraccion = min(1.0, hechas / total) if total else 0.0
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
        b.progreso = _resumen_final(b, estado)
        _guardar_progreso(b.progreso)
        b.cambio()


def _resumen_final(b, estado, extra=""):
    """El texto de progreso al terminar (o al cortar con Stop)."""
    fin = "stopped" if b.detener else "finished"
    if not estado:
        return fin + extra
    errores = f", {estado['errores']} errors" if estado["errores"] else ""
    detalles = [f"{sum(1 for f in b.filas if f['rango'] and not f['solo_publico'])} possible disclosures"]
    if estado["comodines"]:
        detalles.append(f"{estado['comodines']} filtered as catch-all")
    return (f"{fin}: {estado['hallazgos']} hits ({', '.join(detalles)}) in "
            f"{estado['hechas']} requests{errores}{extra}")


def _guardar_hallazgo(b, metodo, headers):
    """Devuelve el al_hallazgo de explorar: guarda la ruta encontrada en la base y la
    suma a la tabla compartida (también guardada, para que sobreviva a reiniciar).
    Lo usan la búsqueda simple y la por lotes (que pasa "objetivo": de qué base salió)."""

    def al_hallazgo(hallazgo, r, objetivo=None):
        id_peticion = http_crudo.guardar_resultado(metodo, hallazgo["url"], headers, r["status"],
                                                   r["headers"], r["content"], "discovery")
        # Lo público por diseño (reCAPTCHA, pk_...) no se taggea: es ruido
        peor_real = revisar.peor(hallazgo["revision"], incluir_publicos=False)
        n = max((f["n"] for f in b.filas), default=0) + 1
        fila = fila_tabla(n, id_peticion, hallazgo)
        if objetivo:
            fila["objetivo"] = objetivo
        con = db.conectar()
        try:
            if peor_real:
                # Tag para encontrarlas también en el HTTP history (buscar "disclosure")
                db.guardar_nota_tags(con, id_peticion, "", f"disclosure:{peor_real}")
            db.agregar_fila_discover(con, n, fila)
        finally:
            con.close()
        b.filas.append(fila)
        b.cambio()

    return al_hallazgo


def _guardar_progreso(texto):
    con = db.conectar()
    try:
        db.guardar_ajuste(con, db.CLAVE_DISCOVER_PROGRESO, texto)
    finally:
        con.close()


def _guardar_estado_objetivo(base, e):
    con = db.conectar()
    try:
        db.actualizar_estado_lote(con, base, e)
    finally:
        con.close()


GUARDAR_CADA = 2.0  # segundos: cada cuánto se guarda el avance del objetivo en curso


async def correr_lote(trabajos, metodo, headers, codigos, max_profundidad, concurrencia, rps,
                      permitir, estados_previos=None):
    """Batch from Scope: corre explorar() sobre cada (base, palabras), uno tras otro,
    con los mismos ajustes. Llena la misma BUSQUEDA (misma tabla, mismo Stop).
    Si un host falla entero (no resuelve, se cae), se anota y se sigue con el próximo.
    El estado de cada objetivo se guarda en la base (discover_lote) mientras avanza:
    si la app se cierra, el lote se retoma desde "Resume" (ver discover_lote.a_reanudar).
    estados_previos: al retomar, el estado de TODOS los objetivos del lote (los ya
    terminados se muestran tal cual; trabajos trae solo los que faltan)."""
    b = BUSQUEDA
    guardar = _guardar_hallazgo(b, metodo, headers)
    totales = {"hechas": 0, "total": 0, "errores": 0, "hallazgos": 0, "comodines": 0}
    fallidos, hechos = [], 0
    if estados_previos:
        b.estados = {base: dict(e) for base, e in estados_previos.items()}
    else:
        b.estados = {base: discover_lote.nuevo_estado() for base, _ in trabajos}
    orden = list(b.estados)
    for base, _ in trabajos:  # los que se corren (o se vuelven a correr) arrancan de cero
        b.estados[base] = discover_lote.nuevo_estado()
    b.fraccion = discover_lote.fraccion_lote(b.estados.values())
    b.cambio()
    reloj = asyncio.get_running_loop().time
    try:
        async with httpx.AsyncClient(verify=False, follow_redirects=False, timeout=15.0) as cliente:
            for base, palabras in trabajos:
                if b.detener:
                    break
                i = orden.index(base) + 1
                e = b.estados[base]
                # Si se vuelve a correr (retomar), sus hits viejos salen de la tabla: los
                # va a encontrar de nuevo. Siguen en el HTTP history.
                viejas = [f for f in b.filas if f.get("objetivo") == base]
                if viejas:
                    b.filas = [f for f in b.filas if f.get("objetivo") != base]
                    con = db.conectar()
                    try:
                        db.borrar_filas_discover(con)
                        for f in b.filas:
                            db.agregar_fila_discover(con, f["n"], f)
                    finally:
                        con.close()
                e["estado"] = discover_lote.CORRIENDO
                _guardar_estado_objetivo(base, e)
                b.cambio()
                ultimo = {"t": reloj()}

                def al_hallazgo(hallazgo, r, e=e, base=base):
                    e["hits"] += 1
                    guardar(hallazgo, r, objetivo=base)

                def al_progreso(hechas, total, errores, i=i, base=base, e=e, ultimo=ultimo):
                    extra = f" · {errores} errors" if errores else ""
                    b.progreso = f"target {i}/{len(orden)} · {base} · {hechas}/{total}{extra}"
                    e["hechas"], e["total"], e["errores"] = hechas, total, errores
                    b.fraccion = discover_lote.fraccion_lote(b.estados.values())
                    if reloj() - ultimo["t"] >= GUARDAR_CADA:
                        ultimo["t"] = reloj()
                        _guardar_estado_objetivo(base, e)
                    b.cambio()

                try:
                    estado = await descubrir.explorar(
                        cliente, base, palabras, metodo=metodo, headers=headers, codigos=codigos,
                        max_profundidad=max_profundidad, concurrencia=concurrencia, rps=rps,
                        al_hallazgo=al_hallazgo, al_progreso=al_progreso,
                        detener=lambda: b.detener, permitir=permitir,
                    )
                except Exception:  # un host roto no corta el lote entero
                    fallidos.append(base)
                    e["estado"] = discover_lote.FALLIDO
                    _guardar_estado_objetivo(base, e)
                    continue
                e["estado"] = discover_lote.DETENIDO if b.detener else discover_lote.HECHO
                _guardar_estado_objetivo(base, e)
                hechos += 1
                for clave in totales:
                    totales[clave] += estado.get(clave, 0)
    finally:
        b.corriendo = False
        for base, e in b.estados.items():  # lo que quedó a medias o sin arrancar por el Stop
            if e["estado"] == discover_lote.CORRIENDO:
                e["estado"] = discover_lote.DETENIDO
                _guardar_estado_objetivo(base, e)
            elif e["estado"] == discover_lote.PENDIENTE:
                e["estado"] = discover_lote.SIN_CORRER
                _guardar_estado_objetivo(base, e)
        b.fraccion = discover_lote.fraccion_lote(b.estados.values())
        extra = f" · {hechos}/{len(trabajos)} targets"
        if fallidos:
            extra += f" · failed: {', '.join(fallidos)}"
        b.progreso = _resumen_final(b, totales, extra)
        _guardar_progreso(b.progreso)
        b.cambio()


def restaurar_busqueda():
    """Al arrancar la interfaz: trae de la base la tabla de resultados, el último
    progreso y el estado del último lote (si no hay nada corriendo). Una vez por proceso."""
    b = BUSQUEDA
    if b.restaurada or b.corriendo:
        return
    b.restaurada = True
    con = db.conectar()
    try:
        b.filas = db.filas_discover(con)
        b.progreso = db.leer_ajuste(con, db.CLAVE_DISCOVER_PROGRESO, "")
        _, filas_lote = db.leer_lote(con)
    finally:
        con.close()
    b.estados = {f["base"]: discover_lote.estado_guardado(f) for f in filas_lote}
    b.fraccion = discover_lote.fraccion_lote(b.estados.values())
    b.cambio()


class Discovery:
    def __init__(self, ver_en_historial):
        """ver_en_historial(id): abre un hallazgo en el detalle del Historial."""
        self.ver_en_historial = ver_en_historial
        self.version_vista = -1  # qué versión de BUSQUEDA muestra esta página
        self._repo = {}        # listas del repo (common, hidden, api): se leen la 1ª vez que se usan
        self.lote = []         # objetivos del Batch from Scope (discover_lote.Objetivo)
        self._corria = False   # para notar cuando una búsqueda termina (ver sincronizar)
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
                # Barra de avance general (búsqueda simple o lote entero)
                self.barra = ui.linear_progress(value=0, show_value=False, size="8px").props(
                    "color=orange rounded").classes("w-full")
                self.barra.set_visibility(False)

        self._armar_lote()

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

        # Lo guardado de antes (tabla de resultados y último lote) vuelve al abrir
        restaurar_busqueda()
        self.cargar_lote_guardado()
        # Esta página muestra la búsqueda compartida (aunque la hayas arrancado en otra)
        self.sincronizar()
        ui.timer(0.5, self.sincronizar)

    def sincronizar(self):
        b = BUSQUEDA
        if b.version == self.version_vista:
            return
        self.version_vista = b.version
        self.progreso.text = b.progreso
        self.barra.value = b.fraccion
        self.barra.set_visibility(b.corriendo or b.fraccion > 0)
        self.barra_lote.value = b.fraccion
        self.barra_lote.set_visibility(bool(b.estados) and (b.corriendo or b.fraccion > 0))
        self.pintar_estados()
        if not b.corriendo and self._corria:
            self.actualizar_aviso_lote()   # terminó (o se cortó): ¿quedó algo para retomar?
        self._corria = b.corriendo
        self.boton_iniciar.set_enabled(not b.corriendo)
        self.boton_lote.set_enabled(not b.corriendo)
        self.boton_detener_lote.set_enabled(b.corriendo)
        self.boton_detener.set_enabled(b.corriendo)
        self.dibujar_tabla()

    # ---------- Wordlist ----------

    def lista_repo(self, clave):
        """Una de las listas que vienen en el repo (se lee del disco una sola vez)."""
        if clave not in self._repo:
            self._repo[clave] = descubrir.cargar_lista_incluida(LISTAS_REPO[clave])
        return self._repo[clave]

    def nombre_seclists(self, fuente=None):
        """El archivo de SecLists elegido (del catálogo o escrito en "Otra"), o "" si no aplica.
        fuente: la clave del selector (por defecto, el de arriba)."""
        fuente = (self.fuente.value if fuente is None else fuente) or ""
        if fuente.startswith(SECLISTS):
            return fuente[len(SECLISTS):]
        if fuente == OTRA:
            return descubrir.nombre_seclists_valido(self.otra.value)
        return ""

    def palabras(self, fuente=None):
        """Las palabras de la lista elegida, o None si es de SecLists y todavía no se bajó."""
        fuente = self.fuente.value if fuente is None else fuente
        if fuente in LISTAS_REPO:
            return self.lista_repo(fuente)
        if fuente == PROPIA:
            return descubrir.leer_lista(self.caja_lista.value)
        return self._bajadas.get(self.nombre_seclists(fuente))

    async def preparar_palabras(self, fuente=None):
        """Como palabras(), pero si es de SecLists y falta, la baja (o la lee de datos/listas/).
        Devuelve None (y avisa) si no se pudo."""
        palabras = self.palabras(fuente)
        if palabras is not None:
            return palabras
        nombre = self.nombre_seclists(fuente)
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

    # ---------- Batch from Scope ----------

    def _armar_lote(self):
        """Sección plegable: arma objetivos desde las reglas de Scope y los corre en tanda,
        con wordlist según el perfil (web o API). Usa los ajustes del formulario de arriba."""
        listas = {k: v for k, v in opciones_lista().items() if k not in (OTRA, PROPIA)}
        with ui.expansion("Batch from Scope", icon="playlist_play").classes("w-full").props(
                "dense header-class=text-orange-700") as self.plegable_lote:
            # Aviso de lote sin terminar (la app se cerró, o se apretó Stop): Resume / Discard
            with ui.card().classes("w-full bg-amber-50").props("flat bordered") as self.aviso_lote:
                with ui.row().classes("w-full items-center gap-3"):
                    ui.icon("history").classes("text-amber-800")
                    self.texto_aviso = ui.label("").classes("text-sm")
                    ui.space()
                    ui.button("Resume", icon="play_arrow", on_click=self.reanudar_lote).props(
                        "color=orange size=sm")
                    ui.button("Discard", on_click=self.descartar_lote).props("flat size=sm")
                ui.label("Resume skips the finished targets and runs the rest with the saved settings "
                         "and wordlists. A target that was cut in the middle starts again from its "
                         "beginning (its hits so far stay in the HTTP history).").classes(
                    "text-xs text-gray-600")
            self.aviso_lote.set_visibility(False)
            ui.label(
                "Builds targets from your Scope include rules: exact hosts as they are; wildcards "
                "(*.site.com) as the root domain plus the subdomains already seen in your history "
                "(nothing is guessed). Each target gets a Web or API profile, and the profile picks "
                "the wordlist. Method, headers, status codes, recursion, threads and rate limit "
                "come from the form above. Targets run one after another."
            ).classes("text-xs text-gray-500")
            with ui.row().classes("w-full items-center gap-3"):
                ui.button("Load targets from Scope", icon="download",
                          on_click=self.cargar_lote).props("outline size=sm")
                self.lista_web = ui.select(listas, value=INCLUIDA, label="Web wordlist",
                                           on_change=self.contar_lote).classes("w-72")
                self.lista_api = ui.select(listas, value=APIS, label="API wordlist",
                                           on_change=self.contar_lote).classes("w-72")
                self.sumar_ocultos = ui.checkbox("+ hidden-files.txt on every target", value=True,
                                                 on_change=self.contar_lote)
                self.solo_bounty = ui.checkbox("Only rules that pay bounty", value=False,
                                               on_change=self.dibujar_lote)
            self.tabla_lote = ui.table(
                columns=COLUMNAS_LOTE, rows=[], row_key="base", selection="multiple",
                pagination={"rowsPerPage": 15, "sortBy": "base"}, on_select=self.contar_lote,
            ).classes("w-full").props("dense flat bordered")
            self.tabla_lote.add_slot("body-cell-estado", CELDA_ESTADO)
            self.salteados = ui.label("").classes("text-xs text-gray-500 whitespace-pre-line")
            with ui.row().classes("items-center gap-2"):
                ui.button("Set Web", on_click=lambda: self.cambiar_perfil(discover_lote.WEB)).props(
                    "outline size=sm")
                ui.button("Set API", on_click=lambda: self.cambiar_perfil(discover_lote.API)).props(
                    "outline size=sm")
                self.boton_lote = ui.button("Start batch", icon="play_arrow",
                                            on_click=self.iniciar_lote).props("color=orange size=sm")
                # El mismo Stop de arriba (corta todo el lote), repetido acá para tenerlo a mano
                self.boton_detener_lote = ui.button("Stop", on_click=self.pedir_detener).props(
                    "flat size=sm")
                self.cuenta_lote = ui.label("Load the targets first").classes("text-sm text-gray-600")
            # Avance del lote entero (la misma de arriba, repetida acá a la vista)
            self.barra_lote = ui.linear_progress(value=0, show_value=False, size="8px").props(
                "color=orange rounded").classes("w-full")
            self.barra_lote.set_visibility(False)

    def cargar_lote(self):
        """Lee las reglas de Scope y el historial y arma la tabla de objetivos."""
        con = db.conectar()
        try:
            preparadas = scope.cargar(con)
            bounty = {r["patron"]: r["bounty"] for r in db.reglas_scope(con) if r["tipo"] == "incluir"}
            filas = [(f["url"], f["resp_headers"]) for f in db.urls_vistas(con)]
        finally:
            con.close()
        if not preparadas[0]:
            ui.notify("There are no active include rules in Scope", type="warning")
            return
        self.lote, salteados = discover_lote.objetivos_desde_scope(preparadas, filas, bounty)
        self.salteados.text = ("Skipped:\n" + "\n".join(f"· {r}: {m}" for r, m in salteados)
                               if salteados else "")
        self.dibujar_lote()
        # Por defecto quedan todos elegidos (los que se ven)
        self.tabla_lote.selected = list(self.tabla_lote.rows)
        self.contar_lote()
        ui.notify(f"{len(self.lote)} targets from Scope")

    def dibujar_lote(self, *_):
        visibles = [o for o in self.lote if not self.solo_bounty.value or o.bounty == 1]
        self.tabla_lote.rows = [{
            "base": o.base, "perfil": discover_lote.PERFILES[o.perfil], "motivo": o.motivo,
            "regla": o.regla, "vistas": o.vistas, "bounty": TEXTOS_BOUNTY.get(o.bounty, "no data"),
        } for o in visibles]
        bases = {f["base"] for f in self.tabla_lote.rows}
        self.tabla_lote.selected = [f for f in self.tabla_lote.selected if f["base"] in bases]
        self.pintar_estados()
        self.contar_lote()

    def pintar_estados(self):
        """Pone en cada fila del lote su estado (del lote en curso o el último)."""
        estados = BUSQUEDA.estados
        for fila in self.tabla_lote.rows:
            e = estados.get(fila["base"])
            if e:
                fila["estado"] = e["estado"]
                fila["etiqueta"] = discover_lote.etiqueta_estado(e)
                fila["color_estado"] = discover_lote.COLORES_ESTADO[e["estado"]]
                fila["avance"] = discover_lote.avance(e)
            else:
                fila["estado"] = fila["etiqueta"] = fila["color_estado"] = ""
                fila["avance"] = 0
        self.tabla_lote.update()

    def cambiar_perfil(self, perfil):
        """Set Web / Set API: cambia a mano el perfil de los objetivos elegidos."""
        elegidas = {f["base"] for f in self.tabla_lote.selected}
        if not elegidas:
            ui.notify("Select targets first", type="warning")
            return
        for o in self.lote:
            if o.base in elegidas:
                o.perfil, o.motivo = perfil, "set by hand"
        self.dibujar_lote()
        self.tabla_lote.selected = [f for f in self.tabla_lote.rows if f["base"] in elegidas]
        self.contar_lote()

    def objetivos_elegidos(self):
        elegidas = {f["base"] for f in self.tabla_lote.selected}
        return [o for o in self.lote if o.base in elegidas]

    def palabras_de_perfil(self, perfil):
        """La wordlist de un perfil ya armada, o None si es de SecLists y falta bajarla."""
        fuente = self.lista_api.value if perfil == discover_lote.API else self.lista_web.value
        principal = self.palabras(fuente)
        if principal is None:
            return None
        extra = self.lista_repo(OCULTOS) if self.sumar_ocultos.value else []
        return discover_lote.unir_listas(extra, principal)

    def contar_lote(self, *_):
        elegidos = self.objetivos_elegidos()
        if not self.lote:
            return
        total = 0
        for o in elegidos:
            palabras = self.palabras_de_perfil(o.perfil)
            if palabras is None:
                self.cuenta_lote.text = f"{len(elegidos)} targets selected (wordlist not downloaded yet)"
                return
            total += len(palabras)
        self.cuenta_lote.text = f"{len(elegidos)} targets selected · ~{total} requests (before recursion)"

    async def iniciar_lote(self):
        if BUSQUEDA.corriendo:
            ui.notify("A discovery is already running", type="warning")
            return
        elegidos = self.objetivos_elegidos()
        if not elegidos:
            ui.notify("Select at least one target", type="warning")
            return
        try:
            codigos = descubrir.parsear_codigos(self.codigos.value)
        except ValueError as error:
            ui.notify(str(error), type="warning")
            return
        # Las listas de SecLists se bajan acá si hace falta (una vez por perfil usado)
        trabajos = []
        for o in elegidos:
            fuente = self.lista_api.value if o.perfil == discover_lote.API else self.lista_web.value
            if await self.preparar_palabras(fuente) is None:
                return
            palabras = self.palabras_de_perfil(o.perfil)
            if palabras:
                trabajos.append((o.base, palabras))
        self.contar()
        if not trabajos:
            ui.notify("The wordlists are empty", type="warning")
            return

        # Todos salen de reglas de incluir; igual, los directorios que aparezcan solo
        # se exploran si siguen en scope (lo excluido queda afuera)
        preparadas = scope.cargar()
        permitir = lambda url: scope.en_scope(url, preparadas)
        if BUSQUEDA.corriendo:
            return
        # El lote queda guardado en la base: si la app se cierra, se retoma con Resume
        a_correr = {base for base, _ in trabajos}
        con = db.conectar()
        try:
            db.borrar_filas_discover(con)
            db.guardar_lote(con, [{
                "base": o.base, "host": o.host, "perfil": o.perfil, "motivo": o.motivo,
                "regla": o.regla, "vistas": o.vistas, "bounty": o.bounty,
            } for o in elegidos if o.base in a_correr], self.config_lote())
        finally:
            con.close()
        b = BUSQUEDA
        b.corriendo, b.detener = True, False
        b.filas = []
        b.fraccion, b.estados = 0.0, {}
        b.progreso = f"starting batch of {len(trabajos)} targets..."
        b.cambio()
        self.limpiar_vista()
        self.sincronizar()
        background_tasks.create(correr_lote(
            trabajos, self.metodo.value, descubrir.leer_headers(self.caja_headers.value), codigos,
            max_profundidad=int(self.profundidad.value or 0),
            concurrencia=int(self.concurrencia.value or 1), rps=self.rps.value or 0,
            permitir=permitir,
        ), name="discovery-lote")

    # ---------- Lote guardado: Resume / Discard ----------

    def config_lote(self):
        """Los ajustes con los que se corre el lote (se guardan para poder retomarlo igual)."""
        return {
            "metodo": self.metodo.value, "headers": self.caja_headers.value or "",
            "codigos": self.codigos.value, "profundidad": int(self.profundidad.value or 0),
            "concurrencia": int(self.concurrencia.value or 1), "rps": self.rps.value or 0,
            "lista_web": self.lista_web.value, "lista_api": self.lista_api.value,
            "sumar_ocultos": bool(self.sumar_ocultos.value),
        }

    def cargar_lote_guardado(self):
        """Muestra en la tabla del lote los objetivos del último lote guardado (si la tabla
        está vacía) y prende el aviso si quedó algo sin terminar."""
        con = db.conectar()
        try:
            _, filas = db.leer_lote(con)
        finally:
            con.close()
        if filas and not self.lote:
            self.lote = [discover_lote.Objetivo(f["base"], f["host"], f["perfil"], f["motivo"],
                                                f["regla"], f["vistas"], f["bounty"]) for f in filas]
            self.dibujar_lote()
        self.actualizar_aviso_lote(filas)

    def actualizar_aviso_lote(self, filas=None):
        if filas is None:
            con = db.conectar()
            try:
                _, filas = db.leer_lote(con)
            finally:
                con.close()
        pendiente = bool(filas) and bool(discover_lote.a_reanudar(filas)) and not BUSQUEDA.corriendo
        self.aviso_lote.set_visibility(pendiente)
        if pendiente:
            self.texto_aviso.text = f"Unfinished batch: {discover_lote.resumen_guardado(filas)}."
            self.plegable_lote.value = True

    async def reanudar_lote(self):
        if BUSQUEDA.corriendo:
            ui.notify("A discovery is already running", type="warning")
            return
        con = db.conectar()
        try:
            config, filas = db.leer_lote(con)
        finally:
            con.close()
        bases = discover_lote.a_reanudar(filas)
        if not bases:
            ui.notify("Nothing left to resume", type="warning")
            self.actualizar_aviso_lote(filas)
            return
        config = config or {}
        # El formulario vuelve a mostrar los ajustes guardados (los que se usan)
        self.metodo.value = config.get("metodo", "GET")
        self.caja_headers.value = config.get("headers", "")
        self.codigos.value = config.get("codigos", descubrir.CODIGOS_DEFECTO)
        self.profundidad.value = config.get("profundidad", 2)
        self.concurrencia.value = config.get("concurrencia", 10)
        self.rps.value = config.get("rps", 0)
        self.lista_web.value = config.get("lista_web", INCLUIDA)
        self.lista_api.value = config.get("lista_api", APIS)
        self.sumar_ocultos.value = config.get("sumar_ocultos", True)
        self.lote = [discover_lote.Objetivo(f["base"], f["host"], f["perfil"], f["motivo"],
                                            f["regla"], f["vistas"], f["bounty"]) for f in filas]
        self.dibujar_lote()
        try:
            codigos = descubrir.parsear_codigos(self.codigos.value)
        except ValueError as error:
            ui.notify(str(error), type="warning")
            return
        perfil_de = {f["base"]: f["perfil"] for f in filas}
        trabajos = []
        for base in bases:
            perfil = perfil_de[base]
            fuente = self.lista_api.value if perfil == discover_lote.API else self.lista_web.value
            if await self.preparar_palabras(fuente) is None:
                return
            palabras = self.palabras_de_perfil(perfil)
            if palabras:
                trabajos.append((base, palabras))
        self.contar()
        if not trabajos or BUSQUEDA.corriendo:
            return
        preparadas = scope.cargar()
        permitir = lambda url: scope.en_scope(url, preparadas)
        b = BUSQUEDA
        b.corriendo, b.detener = True, False
        b.progreso = f"resuming batch: {len(trabajos)} of {len(filas)} targets left..."
        b.cambio()
        self.aviso_lote.set_visibility(False)
        self.sincronizar()
        background_tasks.create(correr_lote(
            trabajos, self.metodo.value, descubrir.leer_headers(self.caja_headers.value), codigos,
            max_profundidad=int(self.profundidad.value or 0),
            concurrencia=int(self.concurrencia.value or 1), rps=self.rps.value or 0,
            permitir=permitir,
            estados_previos={f["base"]: discover_lote.estado_guardado(f) for f in filas},
        ), name="discovery-lote")

    def descartar_lote(self):
        """Olvida el lote guardado (los hits siguen en la tabla y en el HTTP history)."""
        con = db.conectar()
        try:
            db.borrar_lote(con)
        finally:
            con.close()
        BUSQUEDA.estados = {}
        BUSQUEDA.cambio()
        self.aviso_lote.set_visibility(False)
        ui.notify("Saved batch discarded")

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
            # Todo crudo (headers incluidos) acá mismo, sin tener que ir al HTTP history
            ver_peticion_respuesta(fila)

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
        con = db.conectar()
        try:
            db.borrar_filas_discover(con)
        finally:
            con.close()
        b.filas = []
        b.fraccion, b.estados = 0.0, {}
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
