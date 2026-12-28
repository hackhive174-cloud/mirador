# Pestaña Issues: el "bot" pasivo. Mientras navegás por el proxy, un bucle en segundo
# plano va tomando las peticiones nuevas del historial, las pasa por escaner.py y guarda
# las POSIBLES vulnerabilidades en la tabla "hallazgos". Acá se ven y se mandan al Repeater.
#
# No manda peticiones ni toca el motor: solo LEE lo que ya se guardó. Todo es "posible":
# sirve para saber dónde mirar; se confirma a mano.
#
# El bucle y el estado son UNO solo para todo el programa (como BUSQUEDA en discovery.py):
# cada página se pone al día con un timer que compara versiones.

import asyncio
from collections import Counter

from nicegui import background_tasks, ui

from mirador.guardado import db
from mirador.interfaz import (censurar, escaner, http_crudo, ia_claude, pruebas_activas,
                               prueba_manual, revisar, revision_ia, scope, tanda_ia)
from mirador.interfaz.comun import caja_texto, confirmar_fuera_scope, ver_peticion_respuesta
from mirador.interfaz.tanda_ia import REVISANDO, TANDA

CLAVE_ENCENDIDO = "escaner_encendido"  # interruptor on/off, guardado en "ajustes"
INTERVALO = 2.0   # segundos entre pasadas del bucle
LOTE = 50         # cuántas peticiones revisa por pasada

COLORES = {"high": "red-7", "medium": "orange-8", "low": "amber-9", "info": "blue-grey-5"}
ESTADOS = ["nuevo", "revisado", "confirmado", "descartado"]

COLUMNAS = [
    # Se ordena por gravedad (rango 4/3/2/1); la celda dibuja el chip de color
    {"name": "severidad", "label": "Severity", "field": "rango", "sortable": True, "align": "left"},
    {"name": "nombre", "label": "Issue", "field": "nombre", "sortable": True, "align": "left"},
    {"name": "clase", "label": "Class", "field": "clase", "sortable": True, "align": "left"},
    {"name": "metodo", "label": "Method", "field": "metodo", "sortable": True},
    {"name": "url", "label": "URL", "field": "url", "sortable": True, "align": "left",
     "classes": "ellipsis", "style": "max-width: 420px"},
    {"name": "estado", "label": "State", "field": "estado", "sortable": True},
    # Resultado de la prueba activa: "—" si la clase no se puede probar sola
    {"name": "prueba", "label": "Test", "field": "prueba", "sortable": True},
    # Opinión de la IA (Review with AI): "—" si todavía no lo revisó
    {"name": "ia", "label": "AI", "field": "ia", "sortable": True, "align": "left"},
    {"name": "borrar", "label": "", "field": "borrar"},
]

COLORES_PRUEBA = {"confirmado": "text-red-700", "no-confirmado": "text-gray-600", "error": "text-amber-800"}

COLORES_IA = {"probable": "text-red-700", "dudoso": "text-amber-800", "no-paga": "text-gray-600",
              "falso-positivo": "text-gray-600"}

# El tacho de cada fila (como en History). "@click.stop" para no abrir el detalle.
CELDA_BORRAR = """
<q-td :props="props" @click.stop="$parent.$emit('borrar', props.row.id)">
    <q-icon name="delete_outline" color="grey-7" size="xs" />
</q-td>
"""

CELDA_SEV = """
<q-td :props="props">
    <q-chip dense square text-color="white" :color="props.row.color" :label="props.row.severidad" />
</q-td>
"""


def _pasada() -> int:
    """Una pasada del escáner (sincrónica, para correr en un hilo con asyncio.to_thread
    y no frenar la interfaz). Abre y cierra su propia conexión. Respeta el interruptor
    on/off. El trabajo en sí lo hace escaner.escanear_pendientes (lógica pura)."""
    con = db.conectar()
    try:
        if db.leer_ajuste(con, CLAVE_ENCENDIDO, "1") != "1":
            return 0
        return escaner.escanear_pendientes(con, LOTE)
    finally:
        con.close()


class Escaneo:
    """Estado compartido del escáner. Solo lleva un contador de versión: sube cuando
    hay hallazgos nuevos, así cada página sabe que tiene que redibujar."""

    def __init__(self):
        self.version = 0

    def cambio(self):
        self.version += 1


ESCANEO = Escaneo()
_iniciado = False


async def _bucle():
    """Corre para siempre: cada INTERVALO revisa lo que haya nuevo. Un fallo puntual
    (por ejemplo, la base ocupada por el motor) no corta el bucle: reintenta solo."""
    while True:
        try:
            if await asyncio.to_thread(_pasada):
                ESCANEO.cambio()
        except Exception as error:
            print("escaner: error en el bucle:", error)
        await asyncio.sleep(INTERVALO)


def arrancar_bucle():
    """Arranca el bucle una sola vez, aunque se abran varias pestañas o páginas."""
    global _iniciado
    if not _iniciado:
        _iniciado = True
        background_tasks.create(_bucle(), name="escaner")


class Issues:
    def __init__(self, a_repeater, a_fuzzer, ver_en_historial):
        """a_repeater(texto): manda al Repeater. a_fuzzer(armada): manda al Intruder una prueba
        ya armada (dict de prueba_manual.aplicar, con texto, payloads y modo).
        ver_en_historial(id): abre la petición en el detalle del Historial."""
        self.a_repeater = a_repeater
        self.a_fuzzer = a_fuzzer
        self.ver_en_historial = ver_en_historial
        self.version_vista = -1
        self.scope_visto = None        # reglas de scope con las que se dibujó la tabla
        self.elegido = None            # id del hallazgo elegido
        self.elegido_peticion = None   # id de su petición
        self.por_id = {}               # id de hallazgo -> fila completa (con id_peticion, evidencia)
        self.ia_vista = None           # qué se mostró de la IA en el detalle abierto
        self.faltan_ia = []            # issues visibles que la IA todavía no revisó

        arrancar_bucle()

        ui.label(
            "Passive scanner: while you browse through the proxy, mirador reviews the traffic "
            "and lists possible issues here. Nothing is sent to the target unless you click "
            "Test this (one non-destructive request). Possible only: verify manually."
        ).classes("text-sm text-gray-500")

        con = db.conectar()
        try:
            encendido = db.leer_ajuste(con, CLAVE_ENCENDIDO, "1") == "1"
        finally:
            con.close()

        with ui.row().classes("w-full items-center gap-4"):
            ui.switch("Scanner on", value=encendido, on_change=self.cambiar_encendido)
            self.filtro_sev = ui.select(
                {"": "All severities", "high": "High", "medium": "Medium", "low": "Low", "info": "Info"},
                value="", on_change=self.dibujar_tabla).props("dense").classes("w-44")
            # Prendido por defecto: el proxy también ve terceros (publicidad, analítica...)
            self.solo_scope = ui.switch("In scope only", value=True,
                                        on_change=self.dibujar_tabla)
            self.ocultar_descartados = ui.switch("Hide dismissed", value=True,
                                                 on_change=self.dibujar_tabla)
            ui.space()
            self.resumen = ui.label("").classes("text-sm text-gray-600")
            ui.button("Clear all", on_click=self.limpiar_todo).props("flat color=red")

        # Confirmación compartida por "Clear all" y el tacho de cada fila (como en History)
        with ui.dialog() as self.dialogo, ui.card():
            self.dialogo_texto = ui.label("")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=lambda: self.dialogo.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: self.dialogo.submit(True)).props("color=red")

        # Tanda de IA: a la derecha, justo arriba de la tabla
        with ui.row().classes("w-full items-center justify-end gap-3"):
            self.ia_girando = ui.spinner(size="sm")
            self.ia_progreso = ui.label("").classes("text-sm text-gray-600")
            self.ia_stop = ui.button("Stop", icon="stop", on_click=self.detener_tanda
                                     ).props("flat dense color=red")
            self.ia_todos = ui.button("Review all with AI", icon="psychology",
                                      on_click=self.revisar_todos).props("color=primary dense")

        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="id",
            pagination={"rowsPerPage": 25, "sortBy": "severidad", "descending": True},
        ).classes("w-full cursor-pointer").props("dense flat bordered")
        self.tabla.add_slot("body-cell-severidad", CELDA_SEV)
        self.tabla.on("rowClick", lambda e: self.mostrar(e.args[1]["id"]))
        self.tabla.add_slot("body-cell-borrar", CELDA_BORRAR)
        self.tabla.on("borrar", lambda e: self.borrar_fila(e.args))

        # Detalle del hallazgo elegido (evidencia + acciones)
        with ui.card().classes("w-full").props("flat bordered"):
            with ui.row().classes("w-full items-center"):
                self.titulo = ui.label("Click an issue to see the detail").classes("text-lg")
                ui.space()
                self.boton_repeater = ui.button("Send to Repeater",
                                                on_click=self.a_repeater_click).props("flat")
                self.boton_historial = ui.button("Show in HTTP history",
                                                 on_click=self.historial_click).props("flat")
                self.boton_repeater.disable()
                self.boton_historial.disable()
            self.detalle = ui.column().classes("w-full")

        self.sincronizar()
        ui.timer(0.5, self.sincronizar)

    # ---------- Sincronización con el estado compartido ----------

    def sincronizar(self):
        # También se redibuja si cambiaron las reglas en la pestaña Scope
        if ESCANEO.version == self.version_vista and scope.cargar() == self.scope_visto:
            return
        self.version_vista = ESCANEO.version
        self.dibujar_tabla()
        # Si la IA empezó o terminó con el issue que está abierto, se actualiza su detalle
        if self.elegido in self.por_id and self._estado_ia(self.por_id[self.elegido]) != self.ia_vista:
            self.mostrar(self.elegido)

    def dibujar_tabla(self, *_):
        con = db.conectar()
        try:
            filas = db.hallazgos(con)
            self.scope_visto = scope.cargar(con)
        finally:
            con.close()
        fuera = 0
        if self.solo_scope.value:
            filas, fuera = scope.separar_filas(filas, self.scope_visto)
        conteo = Counter(f["severidad"] for f in filas)  # antes de los otros filtros
        total = len(filas)
        self.por_id = {}
        rows = []
        for f in filas:
            if self.filtro_sev.value and f["severidad"] != self.filtro_sev.value:
                continue
            if self.ocultar_descartados.value and f["estado"] == "descartado":
                continue
            self.por_id[f["id"]] = f
            rows.append({
                "id": f["id"],
                "severidad": f["severidad"].upper(),
                "rango": revisar.ORDEN.get(f["severidad"], 0),
                "color": COLORES.get(f["severidad"], ""),
                "nombre": f["nombre"],
                "clase": f["clase"],
                "metodo": f["metodo"],
                "url": f["url"],
                "estado": f["estado"],
                "prueba": pruebas_activas.RESULTADOS.get(f["prueba"], "")
                          or ("not tested" if pruebas_activas.tiene_prueba(f["clase"]) else "—"),
                "ia": ("reviewing..." if f["id"] in REVISANDO
                       else revision_ia.VEREDICTOS.get(f["ia_veredicto"], "—")),
            })
        self.tabla.rows = rows
        self.tabla.update()
        texto = (f"{total} issues · {conteo['high']} high · {conteo['medium']} medium · "
                 f"{conteo['low']} low · {conteo['info']} info")
        if fuera:
            texto += f" · {fuera} out of scope hidden"
        elif self.solo_scope.value and not self.scope_visto[0]:
            texto += " · no include rules in Scope: showing all"
        self.resumen.text = texto
        self.faltan_ia = tanda_ia.candidatos(self.por_id.values(), self.scope_visto)
        self._dibujar_tanda()

    def _dibujar_tanda(self):
        self.ia_girando.visible = self.ia_stop.visible = TANDA.corriendo
        self.ia_progreso.text = TANDA.progreso
        self.ia_todos.text = f"Review all with AI ({len(self.faltan_ia)})"
        self.ia_todos.enabled = bool(self.faltan_ia) and not TANDA.corriendo

    @staticmethod
    def _estado_ia(f):
        return f["id"], f["ia_fecha"], f["id"] in REVISANDO

    # ---------- Detalle y acciones ----------

    def mostrar(self, id_hallazgo):
        f = self.por_id.get(id_hallazgo)
        self.detalle.clear()
        if not f:
            return
        self.elegido = id_hallazgo
        self.elegido_peticion = f["id_peticion"]
        self.ia_vista = self._estado_ia(f)
        self.boton_repeater.enable()
        self.boton_historial.enable()
        self.titulo.text = f"{f['severidad'].upper()} · {f['nombre']}"
        with self.detalle:
            # ui.label escapa el texto: la url y la evidencia vienen del sitio
            ui.label(f"{f['metodo']} {f['url']}").classes("text-sm font-mono break-all")
            if f["evidencia"]:
                ui.label("Evidence").classes("text-xs text-gray-500 mt-2")
                ui.label(f["evidencia"]).classes("text-xs font-mono text-gray-700 break-all")
            self._seccion_prueba(f)
            self._seccion_ia(f)
            # La petición y la respuesta completas acá mismo (sin ir al HTTP history)
            con = db.conectar()
            try:
                fila = db.obtener(con, f["id_peticion"])
            finally:
                con.close()
            if fila is not None:
                ver_peticion_respuesta(fila)
            else:
                ui.label("The request is no longer in the history.").classes("text-xs text-gray-500")
            with ui.row().classes("items-center gap-2 mt-2"):
                ui.label("State:").classes("text-sm")
                ui.select(ESTADOS, value=f["estado"],
                          on_change=lambda e, h=id_hallazgo: self.cambiar_estado(h, e.value)
                          ).props("dense").classes("w-40")
                ui.button("Delete", on_click=lambda h=id_hallazgo: self.borrar(h)
                          ).props("flat color=negative")

    # ---------- Prueba activa (Test this) ----------

    def _seccion_prueba(self, f):
        """Si la clase del hallazgo tiene prueba automática (no cambia datos), muestra qué
        variante se mandaría, el botón y el último resultado."""
        if not pruebas_activas.tiene_prueba(f["clase"]):
            return
        prueba = self._preparar(f)
        with ui.row().classes("items-center gap-2 mt-2"):
            boton = ui.button("Test this", icon="science").props("color=orange dense")
            if prueba is None:
                boton.disable()
                ui.label("Nothing to test in this request").classes("text-xs text-gray-500")
            else:
                ui.label(f"Sends ONE request with {prueba.nota}").classes("text-xs text-gray-500")
                boton.on_click(lambda b=boton, h=f["id"]: self.probar(h, b))
        if f["prueba"]:
            texto = pruebas_activas.RESULTADOS.get(f["prueba"], f["prueba"])
            ui.label(f"Last test: {texto}").classes(f"text-sm font-bold {COLORES_PRUEBA.get(f['prueba'], '')}")
            ui.label(f["prueba_detalle"]).classes("text-xs font-mono text-gray-700 break-all")

    def _preparar(self, f):
        """Arma la variante de prueba a partir de la petición guardada (o None)."""
        con = db.conectar()
        try:
            fila = db.obtener(con, f["id_peticion"])
        finally:
            con.close()
        return pruebas_activas.preparar_de_peticion(f["clase"], fila) if fila else None

    async def probar(self, id_hallazgo, boton):
        f = self.por_id.get(id_hallazgo)
        prueba = self._preparar(f) if f else None
        if prueba is None:
            ui.notify("Nothing to test (the request is gone or has no redirect parameter)", type="warning")
            return
        # Mismo aviso que el Repeater si el destino está fuera de scope
        if not await confirmar_fuera_scope(prueba.texto):
            return
        boton.disable()
        try:
            respuesta = await http_crudo.enviar(prueba.texto, escaner.ORIGEN_PRUEBAS)
        finally:
            boton.enable()
        resultado, detalle = pruebas_activas.evaluar(prueba, respuesta)
        con = db.conectar()
        try:
            db.guardar_prueba_hallazgo(con, id_hallazgo, resultado, detalle)
        finally:
            con.close()
        ui.notify(f"{pruebas_activas.RESULTADOS[resultado]}: {detalle}",
                  type={"confirmado": "negative", "error": "warning"}.get(resultado, "info"))
        ESCANEO.cambio()
        self.sincronizar()
        self.mostrar(id_hallazgo)  # redibuja el detalle con el resultado nuevo

    # ---------- Revisión con IA (Review with AI) ----------

    def _seccion_ia(self, f):
        """Botón, estado y última opinión de la IA. Solo opina: el State lo cambia el usuario."""
        motivo = revision_ia.motivo_no_revisable(f["url"], scope.cargar())
        with ui.row().classes("items-center gap-2 mt-2"):
            boton = ui.button("Review again with AI" if f["ia_veredicto"] else "Review with AI",
                              icon="psychology").props("color=primary dense")
            if f["id"] in REVISANDO:
                boton.disable()
                ui.spinner(size="sm")
                ui.label("The AI is reviewing this issue...").classes("text-xs text-gray-500")
            elif motivo:
                boton.disable()
                ui.label(motivo).classes("text-xs text-gray-500")
            else:
                boton.on_click(lambda b=boton, h=f["id"]: self.revisar_con_ia(h, b))
                ui.label("You see the redacted text before anything is sent"
                         ).classes("text-xs text-gray-500")
        if f["ia_veredicto"]:
            self._resultado_ia(f)

    def _resultado_ia(self, f):
        # ui.label escapa el texto: la respuesta puede citar contenido del sitio
        d = revision_ia.leer_detalle(f["ia_detalle"])
        with ui.card().classes("w-full gap-1").props("flat bordered"):
            ui.label(f"AI opinion: {revision_ia.VEREDICTOS.get(f['ia_veredicto'], f['ia_veredicto'])}"
                     ).classes(f"text-sm font-bold {COLORES_IA.get(f['ia_veredicto'], '')}")
            for titulo, campo in (("Why", "motivo"), ("Impact", "impacto"),
                                  ("Still to verify", "falta_verificar")):
                if d.get(campo):
                    ui.label(titulo).classes("text-xs text-gray-500 mt-1")
                    ui.label(d[campo]).classes("text-sm").style("white-space: pre-wrap")
            if d.get("pasos"):
                ui.label("Manual steps").classes("text-xs text-gray-500 mt-1")
                for n, paso in enumerate(d["pasos"], 1):
                    ui.label(f"{n}. {paso}").classes("text-sm").style("white-space: pre-wrap")
            self._boton_prueba(f, d.get("prueba_manual"))
            ui.label(f"{f['ia_motor']} · {f['ia_fecha'].replace('T', ' ')} · It only read this request "
                     "and response, and it can be wrong.").classes("text-xs text-gray-500 mt-1")

    async def _vista_previa_ia(self, datos) -> bool:
        """Muestra el texto censurado. True si el usuario apretó Send."""
        with ui.dialog() as dialogo, ui.card().classes("w-full max-w-5xl"):
            ui.label("Review with AI · preview").classes("text-lg")
            ui.label(f"Send will give this text to {ia_claude.NOMBRE}, with mirador's review guide. "
                     "It leaves your PC and uses your Claude subscription quota.").classes("text-sm")
            ui.label(censurar.resumen(datos["conteo"])).classes("text-sm")
            ui.label("Redaction is pattern-based and can miss something: look for names, tokens or "
                     "personal data left in the text. Check that the program allows external AI."
                     ).classes("text-xs text-amber-800")
            caja_texto("Redacted text", editable=False, filas=22).value = datos["texto"]
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=lambda: dialogo.submit(False)).props("flat")
                ui.button("Send", on_click=lambda: dialogo.submit(True)).props("color=primary")
        enviar = await dialogo is True
        dialogo.delete()
        return enviar

    async def revisar_con_ia(self, id_hallazgo, boton):
        f = self.por_id.get(id_hallazgo)
        con = db.conectar()
        try:
            fila = db.obtener(con, f["id_peticion"]) if f else None
            preparadas = scope.cargar(con)   # de nuevo: pudo cambiar desde que se dibujó
        finally:
            con.close()
        if fila is None:
            ui.notify("That request is no longer in the database", type="warning")
            return
        boton.disable()
        try:
            # En un hilo: con un body grande tarda, y no hay que frenar la interfaz
            datos = await asyncio.to_thread(revision_ia.preparar, f, fila, preparadas)
        except ValueError as error:
            ui.notify(str(error), type="warning")
            return
        finally:
            boton.enable()
        if not await self._vista_previa_ia(datos):
            return
        # Última mirada al scope, justo antes de mandar
        motivo = revision_ia.motivo_no_revisable(fila["url"], scope.cargar())
        if motivo or id_hallazgo in REVISANDO:
            ui.notify(motivo or "This issue is already being reviewed", type="warning")
            return
        REVISANDO.add(id_hallazgo)
        self._redibujar_detalle(id_hallazgo)
        aviso, tipo = "", "positive"
        try:
            r = await asyncio.to_thread(tanda_ia.revisar_y_guardar, id_hallazgo, f["clase"],
                                        datos["texto"], ia_claude.preguntar, ia_claude.NOMBRE)
            aviso = f"AI opinion: {revision_ia.VEREDICTOS[r['veredicto']]}"
        except revision_ia.ErrorIA as error:
            aviso, tipo = str(error), "negative"
        finally:
            REVISANDO.discard(id_hallazgo)
            ESCANEO.cambio()
        self.sincronizar()
        self._redibujar_detalle(id_hallazgo)
        with self.detalle:   # el botón que disparó esto ya no existe: se redibujó
            ui.notify(aviso, type=tipo)

    def _boton_prueba(self, f, receta):
        """Si la IA propuso una prueba, un botón que la deja lista en el Repeater o el Intruder."""
        if not receta or not prueba_manual.hay_prueba(receta):
            return
        herramienta = prueba_manual.validar(receta)["herramienta"]
        destino = "Repeater" if herramienta == "repeater" else "Intruder"
        with ui.row().classes("items-center gap-2 mt-1"):
            ui.button(f"Set up test in {destino}", icon="build",
                      on_click=lambda _, h=f["id"], rc=receta: self.armar_prueba(h, rc)
                      ).props("color=primary dense outline")
            ui.label("Builds the real request here. Nothing is sent until you click Send."
                     ).classes("text-xs text-gray-500")

    def armar_prueba(self, id_hallazgo, receta):
        f = self.por_id.get(id_hallazgo)
        con = db.conectar()
        try:
            fila = db.obtener(con, f["id_peticion"]) if f else None
            motivo = revision_ia.motivo_no_revisable(f["url"], scope.cargar(con)) if f else "gone"
        finally:
            con.close()
        if fila is None:
            ui.notify("That request is no longer in the database", type="warning")
            return
        if motivo:
            ui.notify(motivo, type="warning")
            return
        receta = dict(receta, _mapa=censurar.mapa_marcadores(f, fila))
        armada = prueba_manual.aplicar(receta, http_crudo.texto_peticion(fila, recortar=False))
        if armada["herramienta"] == "intruder":
            self.a_fuzzer(armada)
            extra = f" · {armada['posiciones']} position(s), {len(armada['payloads'])} payloads"
            ui.notify(f"Test set up in Intruder{extra}. Review it and click Start attack.", type="positive")
        else:
            self.a_repeater(armada["texto"])
            ui.notify("Test set up in Repeater. Review it and click Send.", type="positive")

    # ----- En tanda (Review all with AI) -----

    async def revisar_todos(self):
        """Todos los issues que muestran los filtros (de todas las páginas de la tabla), nuevos,
        en scope y sin opinión de la IA. Primero muestra los textos."""
        if TANDA.corriendo or not self.faltan_ia:
            return
        self.ia_todos.enabled = False
        self.ia_progreso.text = "Preparing the redacted texts..."
        try:
            items = await asyncio.to_thread(tanda_ia.preparar, list(self.faltan_ia))
        finally:
            self._dibujar_tanda()
        if not items:
            ui.notify("There is nothing to review", type="warning")
            return
        if await self._vista_previa_tanda(items) and not TANDA.corriendo:
            background_tasks.create(TANDA.correr(items, ia_claude.preguntar, ia_claude.NOMBRE,
                                                 ESCANEO.cambio), name="tanda_ia")

    async def _vista_previa_tanda(self, items) -> bool:
        """Cuántos son y el texto de cada uno. True si el usuario apretó Send all."""
        textos = {i["id"]: i for i in items}
        with ui.dialog() as dialogo, ui.card().classes("w-full max-w-5xl"):
            # Los botones van arriba: abajo quedaban fuera de la pantalla
            with ui.row().classes("w-full items-center"):
                ui.label(f"Review {len(items)} issues with AI").classes("text-lg")
                ui.space()
                ui.button("Cancel", on_click=lambda: dialogo.submit(False)).props("flat")
                ui.button(f"Send all ({len(items)})", on_click=lambda: dialogo.submit(True)
                          ).props("color=primary")
            ui.label(f"Sends {len(items)} redacted texts to {ia_claude.NOMBRE}, one at a time (about "
                     "10 seconds each). They leave your PC and use your Claude subscription quota. "
                     "You can stop at any time.").classes("text-sm")
            ui.label("Redaction is pattern-based and can miss something: check some texts before "
                     "sending. Check that the program allows external AI.").classes("text-xs text-amber-800")

            def ver(e):
                caja.value = textos[e.value]["texto"]
                resumen.text = censurar.resumen(textos[e.value]["conteo"])
            ui.select({i["id"]: f"#{i['id']} · {i['clase']} · {i['url'][:90]}" for i in items},
                      value=items[0]["id"], label="Text to preview", on_change=ver).classes("w-full")
            resumen = ui.label(censurar.resumen(items[0]["conteo"])).classes("text-sm")
            caja = caja_texto("Redacted text", editable=False, filas=16)
            caja.value = items[0]["texto"]
        enviar = await dialogo is True
        dialogo.delete()
        return enviar

    def detener_tanda(self):
        TANDA.detener()
        ESCANEO.cambio()

    def _redibujar_detalle(self, id_hallazgo):
        """Solo si ese issue sigue abierto: mientras la IA piensa se puede mirar otro."""
        if self.elegido == id_hallazgo:
            self.mostrar(id_hallazgo)

    def a_repeater_click(self):
        if self.elegido_peticion is None:
            return
        con = db.conectar()
        try:
            fila = db.obtener(con, self.elegido_peticion)
        finally:
            con.close()
        if fila is None:
            ui.notify("That request is no longer in the database", type="warning")
            return
        self.a_repeater(http_crudo.texto_peticion(fila, recortar=False))

    def historial_click(self):
        if self.elegido_peticion is not None:
            self.ver_en_historial(self.elegido_peticion)

    def cambiar_estado(self, id_hallazgo, estado):
        con = db.conectar()
        try:
            db.cambiar_estado_hallazgo(con, id_hallazgo, estado)
        finally:
            con.close()
        ESCANEO.cambio()  # que todas las páginas se actualicen
        self.sincronizar()

    def borrar(self, id_hallazgo):
        con = db.conectar()
        try:
            db.borrar_hallazgo(con, id_hallazgo)
        finally:
            con.close()
        self._limpiar_detalle()
        ESCANEO.cambio()
        self.sincronizar()

    def _limpiar_detalle(self):
        """Deja el panel de detalle vacío (se borró el hallazgo que se estaba viendo)."""
        self.detalle.clear()
        self.elegido = self.elegido_peticion = None
        self.boton_repeater.disable()
        self.boton_historial.disable()
        self.titulo.text = "Click an issue to see the detail"

    async def confirmar(self, texto):
        self.dialogo_texto.text = texto
        return await self.dialogo

    async def borrar_fila(self, id_hallazgo):
        """Tacho de una fila: borra ese hallazgo (con confirmación)."""
        if not await self.confirmar(f"Delete issue #{id_hallazgo}? This cannot be undone."):
            return
        con = db.conectar()
        try:
            db.borrar_hallazgo(con, id_hallazgo)
        finally:
            con.close()
        if self.elegido == id_hallazgo:
            self._limpiar_detalle()
        ESCANEO.cambio()
        self.sincronizar()
        ui.notify(f"Issue #{id_hallazgo} deleted", type="positive")

    async def limpiar_todo(self):
        """Clear all: vacía Issues. El historial no se toca."""
        con = db.conectar()
        try:
            total = db.contar_hallazgos(con)["total"]
        finally:
            con.close()
        if total == 0:
            ui.notify("There are no issues to clear")
            return
        texto = (f"{total} issues will be deleted, including the ones hidden by filters. "
                 "The HTTP history is kept, and already scanned requests are not re-scanned. "
                 "This cannot be undone.")
        if not await self.confirmar(texto):
            return
        con = db.conectar()
        try:
            borrados = db.borrar_todos_hallazgos(con)
        finally:
            con.close()
        self._limpiar_detalle()
        ESCANEO.cambio()
        self.sincronizar()
        ui.notify(f"Issues cleared ({borrados})", type="positive")

    def cambiar_encendido(self, evento):
        con = db.conectar()
        try:
            db.guardar_ajuste(con, CLAVE_ENCENDIDO, "1" if evento.value else "0")
        finally:
            con.close()
