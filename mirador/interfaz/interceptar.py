# Pestaña Intercept, con la lógica de Burp: se muestra UNA petición frenada por vez
# (la más vieja), y con Forward / Drop se pasa a la siguiente.
# Quien retiene las peticiones es el motor; acá se anota la decisión en la base,
# que es por donde se hablan los dos programas.

import html
import json

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import http_crudo, pretty
from mirador.interfaz.comun import caja_texto
from mirador.interfaz.inspector import Inspector


class Intercept:
    def __init__(self, interruptor, insignia, a_repeater, a_fuzzer, a_comparer):
        """interruptor e insignia están en la barra de arriba, para verlos desde
        cualquier pestaña: insignia es el numerito de peticiones frenadas.
        a_repeater / a_fuzzer / a_comparer son las del menú Action."""
        self.interruptor = interruptor
        self.insignia = insignia
        self.a_repeater = a_repeater
        self.a_fuzzer = a_fuzzer
        self.a_comparer = a_comparer
        self.elegida = None  # id de la petición que se está mostrando
        self.fila = None     # esa petición, como está en la base
        self.es_ws = False   # True si lo frenado es un frame de WebSocket (no una petición)
        self.base = ""       # "https://sitio.com": se le pega la ruta de la primera línea
        self.original = ""   # texto de la elegida tal como llegó (para ver si la editaste)
        self.firma = None    # para no redibujar si nada cambió

        interruptor.on_value_change(self.al_cambiar)

        # Barra como la de Burp: Forward, Drop, Intercept is on/off, Action, comentario
        with ui.row().classes("w-full items-center gap-2"):
            self.boton_forward = ui.button("Forward", on_click=lambda: self.decidir("soltar")).props("outline")
            self.boton_drop = ui.button("Drop", on_click=lambda: self.decidir("descartar")).props("outline")
            self.boton_intercept = ui.button("Intercept is off", on_click=self.alternar)
            with ui.dropdown_button("Action", auto_close=True).props("outline") as self.boton_action:
                ui.item("Send to Repeater", on_click=lambda: self.enviar(self.a_repeater))
                ui.item("Send to Fuzzer", on_click=lambda: self.enviar(self.a_fuzzer))
                ui.item("Send to Comparer (A)", on_click=lambda: self.al_comparer("A"))
                ui.item("Send to Comparer (B)", on_click=lambda: self.al_comparer("B"))
                ui.separator()
                ui.item("Copy URL", on_click=self.copiar_url)
                ui.item("Undo my edits", on_click=self.restaurar)
            # Se guarda como nota de la petición (la ves después en el HTTP history)
            self.comentario = ui.input(placeholder="Comment this item").props("dense outlined").classes("w-72")
            ui.space()
            self.contador = ui.label("").classes("text-sm text-gray-600")

        # "Request to https://sitio.com:443", como el título de Burp
        with ui.row().classes("w-full items-center gap-1"):
            self.candado = ui.icon("lock").classes("text-orange-600")
            self.titulo = ui.label("").classes("font-mono")

        # Izquierda: Pretty (solo lectura, con colores) y Raw (editable), como en Burp.
        # Derecha: el Inspector, con los valores de la petición por categoría.
        ui.add_css(pretty.ESTILO)
        with ui.row().classes("w-full no-wrap items-start"):
            with ui.column().classes("grow min-w-0 gap-0"):
                with ui.tabs().props("dense align=left no-caps").classes("text-sm") as self.pestanas:
                    self.tab_pretty = ui.tab("Pretty")
                    tab_raw = ui.tab("Raw")
                with ui.tab_panels(self.pestanas, value=self.tab_pretty).classes("w-full"):
                    with ui.tab_panel(self.tab_pretty).classes("p-0"):
                        self.vista_pretty = ui.html("", sanitize=False).classes("w-full")
                        ui.label("Read only: edit in the Raw tab.").classes("text-xs text-gray-500")
                    with ui.tab_panel(tab_raw).classes("p-0"):
                        # Editable: lo que cambies acá sale al apretar Forward (método, ruta, headers y body)
                        self.caja = caja_texto("", filas=22)
            with ui.column().classes("w-[26rem] flex-none gap-0"):
                # Barra de pestañas invisible: ocupa el mismo alto que las pestañas
                # Pretty/Raw de la izquierda, para que el borde de arriba del Inspector
                # quede alineado con el de la caja Raw (ocupa lugar, no se ve).
                with ui.tabs().props("dense align=left no-caps").classes("text-sm").style("visibility:hidden"):
                    ui.tab("Pretty")
                # Clic en un parámetro del Inspector -> lo cambiás y se reescribe Raw
                self.inspector = Inspector(al_editar=self.editado_en_inspector)
        # Pretty se redibuja al entrar a la pestaña (así ve lo último que editaste en Raw)
        self.pestanas.on_value_change(lambda _: self.pintar_pretty())

        self.mostrar_elegida()
        self.refrescar()
        ui.timer(0.5, self.refrescar)

    # ----- Interruptor -----

    def al_cambiar(self, evento):
        con = db.conectar()
        try:
            db.cambiar_interceptar(con, evento.value)
        finally:
            con.close()
        self.pintar_interruptor(evento.value)

    def alternar(self):
        # Cambiar el switch de arriba dispara al_cambiar, que lo anota en la base
        self.interruptor.value = not self.interruptor.value

    def pintar_interruptor(self, prendido):
        if getattr(self, "pintado", None) == prendido:
            return  # se llama en cada refresco: solo se repinta si cambió
        self.pintado = prendido
        if prendido:
            self.boton_intercept.text = "Intercept is on"
            self.boton_intercept.props("color=primary unelevated", remove="outline color")
        else:
            self.boton_intercept.text = "Intercept is off"
            self.boton_intercept.props("outline color=grey", remove="unelevated color")

    # ----- Petición en pantalla -----

    def mostrar_elegida(self):
        hay = self.elegida is not None
        for boton in (self.boton_forward, self.boton_drop, self.boton_action):
            boton.set_enabled(hay)
        self.comentario.set_enabled(hay)
        self.caja.set_enabled(hay)
        self.fila = None
        if hay:
            con = db.conectar()
            try:
                self.fila = db.obtener(con, self.elegida)
            finally:
                con.close()
        if self.fila is None:
            self.es_ws = False
            self.base = ""
            self.original = ""
            self.caja.value = ""
            self.comentario.value = ""
            self.candado.set_visibility(False)
            self.pintar_pretty()
            return
        self.es_ws = self.fila["origen"] == "websocket"
        if self.es_ws:
            self.mostrar_frame_ws()
            return
        url = self.fila["url"]
        self.base = http_crudo.base_de(url)
        self.titulo.text = f"Request to {http_crudo.destino(url)}   (#{self.fila['id']}, {self.fila['fecha'][11:]})"
        self.candado.set_visibility(url.startswith("https://"))
        self.original = http_crudo.texto_peticion_burp(self.fila)
        self.caja.value = self.original
        self.comentario.value = self.fila["nota"]
        self.pintar_pretty()

    def mostrar_frame_ws(self):
        """Un frame de WebSocket solo tiene contenido (ni método/URL/headers): en la
        caja se edita ese contenido, y con Forward sale así (o se descarta con Drop)."""
        f = self.fila
        self.base = ""
        sentido = "client → server" if f["metodo"] == "WS→" else "server → client"
        self.titulo.text = f"WebSocket frame ({sentido})   (#{f['id']}, {f['fecha'][11:]})"
        self.candado.set_visibility(f["url"].startswith("https://"))  # wss://
        self.original = http_crudo.body_a_texto(f["req_body"], recortar=False)
        self.caja.value = self.original
        self.comentario.value = f["nota"]
        self.pintar_pretty()

    def pintar_pretty(self):
        """Redibuja Pretty con lo que hay en Raw. Solo si se está viendo: con bodies
        grandes, armar el HTML en cada tecla sería lento. El Inspector va siempre."""
        if self.es_ws:
            # Un frame no es HTTP: el Inspector no aplica y Pretty solo muestra el texto
            self.inspector.mostrar("")
            if self.pestanas.value == self.tab_pretty or self.pestanas.value == "Pretty":
                self.vista_pretty.set_content(
                    "<pre style='white-space:pre-wrap;word-break:break-word;margin:0;"
                    "font-family:ui-monospace,monospace;font-size:13px'>"
                    f"{html.escape(self.caja.value)}</pre>"
                )
            return
        self.inspector.mostrar(self.caja.value)
        if self.pestanas.value == self.tab_pretty or self.pestanas.value == "Pretty":
            self.vista_pretty.set_content(pretty.a_html(self.caja.value))

    def editado_en_inspector(self, texto):
        """El Inspector cambió un parámetro: queda en Raw y sale así con Forward."""
        self.caja.value = texto
        self.pintar_pretty()

    def restaurar(self):
        """Deshace tus cambios en la caja: vuelve a la petición como llegó."""
        self.caja.value = self.original
        self.pintar_pretty()

    # ----- Forward / Drop -----

    def decidir(self, decision):
        con = db.conectar()
        try:
            self.guardar_comentario(con)
            if decision == "soltar":
                self.soltar(con)
            else:
                db.decidir(con, self.elegida, decision)
        finally:
            con.close()
        self.refrescar()  # así pasa a la siguiente al instante, sin esperar al timer

    def guardar_comentario(self, con):
        comentario = (self.comentario.value or "").strip()
        if self.fila is not None and comentario != self.fila["nota"]:
            db.guardar_nota_tags(con, self.elegida, comentario, self.fila["tags"])

    def soltar(self, con):
        """Forward de la elegida. Si editaste la caja, sale con tus cambios."""
        fila = db.obtener(con, self.elegida)
        if fila is None:
            ui.notify("That request no longer exists", type="warning")
            return
        if self.es_ws:
            self.soltar_ws(con, fila)
            return
        try:
            edicion = http_crudo.armar_edicion(self.caja.value, self.original, fila["req_body"], self.base)
        except ValueError as error:
            ui.notify(f"Not forwarded: {error}", type="negative")
            return
        if edicion is None:
            db.decidir(con, self.elegida, "soltar")  # sin cambios: sale como llegó
            return
        if db.soltar_editada(con, self.elegida, *edicion):
            ui.notify("Forwarded with your edits", type="positive")
        else:
            ui.notify("It was no longer held: your edits were not applied", type="warning")

    def soltar_ws(self, con, fila):
        """Forward de un frame de WebSocket. Si cambiaste el contenido, sale editado."""
        if self.caja.value == self.original:
            db.decidir(con, self.elegida, "soltar")  # sin cambios: sale como llegó
            return
        nuevo = self.caja.value.encode("utf-8")
        # Solo cambia el contenido (req_body); método, URL y headers quedan igual
        if db.soltar_editada(con, self.elegida, fila["metodo"], fila["url"],
                             json.loads(fila["req_headers"] or "[]"), nuevo):
            ui.notify("Frame forwarded with your edits", type="positive")
        else:
            ui.notify("It was no longer held: your edits were not applied", type="warning")

    # ----- Action -----

    def texto_completo(self):
        """La caja (con tus cambios) en el formato de URL completa de las otras pestañas.
        Para un frame de WebSocket va el contenido tal cual (lo usa el Comparer)."""
        if self.es_ws:
            return self.caja.value
        try:
            return http_crudo.burp_a_completo(self.caja.value, self.base, self.original, self.fila["req_body"])
        except ValueError as error:
            ui.notify(f"Can't read the request: {error}", type="negative")
            return None

    def enviar(self, destino):
        if self.es_ws:
            ui.notify("Send to Repeater/Fuzzer is not available for a WebSocket frame", type="warning")
            return
        texto = self.texto_completo()
        if texto is not None:
            destino(texto)

    def al_comparer(self, lado):
        texto = self.texto_completo()
        if texto is not None:
            self.a_comparer(lado, texto, self.elegida, "peticion")

    async def copiar_url(self):
        if self.es_ws:
            url = self.fila["url"]
        else:
            try:
                url = http_crudo.parsear(self.caja.value, self.base)[1]
            except ValueError as error:
                ui.notify(f"Can't read the request: {error}", type="negative")
                return
        copiado = await ui.run_javascript(
            f"try {{ await navigator.clipboard.writeText({json.dumps(url)}); return true; }}"
            " catch (error) { return false; }"
        )
        if copiado:
            ui.notify("URL copied", type="positive")
        else:
            ui.notify("The browser blocked the copy. Click on the page and try again.", type="warning")

    # ----- Refresco -----

    def refrescar(self):
        con = db.conectar()
        try:
            prendido = db.interceptando(con)
            filas = db.frenadas(con)
        finally:
            con.close()

        # El interruptor sigue a la base: el motor lo apaga al arrancar
        if self.interruptor.value != prendido:
            self.interruptor.value = prendido
        self.pintar_interruptor(prendido)
        # El Inspector sigue lo que vas editando en Raw (un frame de WS no es HTTP:
        # queda vacío). Solo se redibuja si cambió.
        self.inspector.mostrar("" if self.es_ws else self.caja.value)

        self.insignia.text = str(len(filas))
        self.insignia.set_visibility(bool(filas))
        if filas:
            self.contador.text = f"1 of {len(filas)} held" if len(filas) > 1 else "1 held"
        elif prendido:
            self.contador.text = ""
            self.titulo.text = "Intercept is on: waiting for the next request..."
        else:
            self.contador.text = ""
            self.titulo.text = "Intercept is off: requests go through without stopping."

        firma = tuple(f["id"] for f in filas)
        if firma == self.firma:
            return
        self.firma = firma

        # Como en Burp, siempre se muestra la más vieja. Si sigue en pantalla, no se
        # toca la caja (para no borrarte lo que estás editando).
        primera = firma[0] if firma else None
        if primera != self.elegida:
            self.elegida = primera
            self.mostrar_elegida()
