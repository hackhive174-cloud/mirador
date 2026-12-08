# Vista completa de una petición y su respuesta (Paso 4).

import json

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import comparer, http_crudo, integracion
from mirador.interfaz.comun import caja_texto


class Detalle:
    def __init__(self, a_repeater, a_fuzzer, a_comparer, a_discovery, al_guardar=None):
        """a_repeater(texto) y a_fuzzer(texto) mandan la petición a esas pestañas.
        a_comparer(lado, texto, id, que) la manda al Comparer (lado "A" o "B").
        a_discovery(url) usa la URL de la petición como base en Discovery.
        al_guardar() se llama al guardar nota/tags, para refrescar el Historial."""
        self.fila = None
        self.a_comparer = a_comparer
        self.al_guardar = al_guardar or (lambda: None)

        # "Discover from here" queda como botón suelto; el resto de las acciones van
        # agrupadas en un menú Action (como el de Intercept). La URL no se repite acá:
        # ya se ve en la tabla del historial.
        with ui.row().classes("w-full items-center gap-2"):
            self.boton_desc = ui.button("Discover from here", on_click=lambda: a_discovery(self.fila["url"]))
            with ui.dropdown_button("Action", auto_close=True) as self.boton_action:
                self.item_rep = ui.item("Send to Repeater", on_click=lambda: a_repeater(self.texto_completo()))
                self.item_fuz = ui.item("Send to Intruder", on_click=lambda: a_fuzzer(self.texto_completo()))
                ui.separator()
                self.item_curl = ui.item("Copy as curl", on_click=self.copiar_curl)
                ui.separator()
                # Comparer: qué parte (Request/Response) y de qué lado (A/B)
                for que, nombre in (("peticion", "Request"), ("respuesta", "Response")):
                    for lado in ("A", "B"):
                        ui.item(f"Send to Comparer ({nombre} as {lado})",
                                on_click=lambda q=que, l=lado: self.al_comparer(l, q))
                ui.separator()
                ui.item("To assistant", on_click=self.abrir_asistente)
        # Se prenden/apagan juntos al elegir o borrar una fila
        self.botones = [self.boton_desc, self.boton_action]
        # Items que NO aplican a un frame de WebSocket (ver mostrar)
        self.items_solo_http = [self.item_rep, self.item_fuz, self.item_curl]
        for boton in self.botones:
            boton.disable()

        # Notas y tags (Fase 6): se guardan en la base, por petición
        with ui.row().classes("w-full items-center"):
            self.tags = ui.input("Tags (comma separated)").classes("w-80").props("dense")
            self.nota = ui.input("Note").classes("flex-grow").props("dense")
            self.boton_guardar = ui.button("Save note/tags", on_click=self.guardar_nota).props("flat")
            self.boton_guardar.disable()

        with ui.grid(columns=2).classes("w-full"):
            self.caja_peticion = caja_texto("Request", editable=False)
            self.caja_respuesta = caja_texto("Response", editable=False)

        self._armar_dialogo_asistente()

    def mostrar(self, id_peticion):
        con = db.conectar()
        try:
            self.fila = db.obtener(con, id_peticion)
        finally:
            con.close()
        if self.fila is None:
            ui.notify(f"Request #{id_peticion} not found", type="warning")
            return

        f = self.fila
        self.caja_peticion.value = http_crudo.texto_peticion(f)
        self.caja_respuesta.value = http_crudo.texto_respuesta(f)
        self.tags.value = f["tags"]
        self.nota.value = f["nota"]
        for boton in self.botones:
            boton.enable()
        # Un frame de WebSocket no es una petición HTTP: Repeater, Fuzzer, Discovery y
        # curl no aplican. Quedan Comparer (comparar dos frames) y el asistente.
        es_ws = f["origen"] == "websocket"
        self.boton_desc.set_enabled(not es_ws)
        for item in self.items_solo_http:
            if es_ws:
                item.props("disable")
            else:
                item.props(remove="disable")
        self.boton_guardar.enable()

    def limpiar(self):
        """Vuelve al estado inicial, cuando se borró la petición que se estaba viendo."""
        self.fila = None
        self.caja_peticion.value = ""
        self.caja_respuesta.value = ""
        self.tags.value = ""
        self.nota.value = ""
        for boton in self.botones:
            boton.disable()
        self.boton_guardar.disable()

    def guardar_nota(self):
        con = db.conectar()
        try:
            db.guardar_nota_tags(con, self.fila["id"], self.nota.value or "", self.tags.value or "")
        finally:
            con.close()
        # Que la fila en memoria quede al día (por si exportás enseguida)
        self.mostrar(self.fila["id"])
        self.al_guardar()
        ui.notify("Note and tags saved", type="positive")

    # ----- Exportar al asistente de bug bounty -----

    def _armar_dialogo_asistente(self):
        with ui.dialog() as self.dialogo_asistente, ui.card().classes("w-96"):
            ui.label("Export to the bug bounty assistant").classes("text-lg")
            self.asistente_programa = ui.select([], label="Program", with_input=True).classes("w-full")
            self.asistente_nota = ui.input("Note for the evidence (optional)").classes("w-full")
            self.asistente_aviso = ui.label("").classes("text-sm text-gray-600")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=self.dialogo_asistente.close).props("flat")
                ui.button("Export", on_click=self.exportar_asistente).props("color=orange")

    def abrir_asistente(self):
        con = db.conectar()
        try:
            base = integracion.ruta_asistente(con)
        finally:
            con.close()
        self.asistente_base = base
        if not base.is_dir():
            self.asistente_programa.set_options([])
            self.asistente_aviso.text = f"Assistant not found at: {base}"
        else:
            programas = integracion.programas(base)
            self.asistente_programa.set_options(programas, value=programas[0] if programas else None)
            self.asistente_aviso.text = f"Saved to: {base / 'findings'}\\<program>\\evidencia-mirador"
        self.asistente_nota.value = self.nota.value or ""
        self.dialogo_asistente.open()

    def exportar_asistente(self):
        if not getattr(self, "asistente_base", None) or not self.asistente_base.is_dir():
            ui.notify("No assistant folder", type="warning")
            return
        programa = (self.asistente_programa.value or "").strip()
        if not programa:
            ui.notify("Pick or type a program", type="warning")
            return
        try:
            ruta = integracion.guardar_evidencia(self.asistente_base, programa, self.fila, self.asistente_nota.value or "")
        except OSError as error:
            ui.notify(f"Could not write: {error}", type="negative")
            return
        self.dialogo_asistente.close()
        ui.notify(f"Evidence saved: {ruta}", type="positive")

    def al_comparer(self, lado, que):
        self.a_comparer(lado, comparer.texto_de(self.fila, que), self.fila["id"], que)

    def texto_completo(self):
        # Para el Repeater/Fuzzer va el body entero, sin recortar
        return http_crudo.texto_peticion(self.fila, recortar=False)

    async def copiar_curl(self):
        comando = http_crudo.a_curl(self.fila)
        # Se le pregunta al navegador si pudo copiar, para no avisar "copiado" en falso
        copiado = await ui.run_javascript(
            f"try {{ await navigator.clipboard.writeText({json.dumps(comando)}); return true; }}"
            " catch (error) { return false; }"
        )
        if not copiado:
            ui.notify("The browser blocked the copy. Click on the page and try again.", type="warning")
        elif http_crudo.body_binario(self.fila["req_body"]):
            ui.notify("Copied, but WITHOUT the body: it is binary and does not fit in a command.", type="warning")
        else:
            ui.notify("curl command copied", type="positive")
