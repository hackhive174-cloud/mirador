# Editar y reenviar una petición (estilo Repeater de Burp) (Paso 5).
# Layout como Burp: Request con pestañas Pretty/Raw/Hex + Inspector editable a la
# derecha, y Response abajo con Pretty/Raw/Hex/Render y un buscador.

import asyncio
import base64
import html
import re

from nicegui import ui

from mirador.interfaz import (censurar, http_crudo, ia_claude, pretty, prueba_manual,
                              revision_ia)
from mirador.interfaz.comun import caja_texto, confirmar_fuera_scope
from mirador.interfaz.inspector import Inspector

EJEMPLO = "GET https://example.com/\nUser-Agent: mirador\n\n"

# Estilo de las vistas de solo lectura (Raw/Hex de la respuesta y Hex del request).
# color fijo junto al fondo blanco: en modo oscuro el texto heredaría el color claro
# del tema y quedaría blanco sobre blanco (invisible). Así siempre se lee.
ESTILO_PRE = ("white-space:pre-wrap;word-break:break-all;font-family:ui-monospace,monospace;"
              "font-size:12px;line-height:1.45;margin:0;max-height:560px;overflow:auto;"
              "border:1px solid #ddd;border-radius:4px;padding:6px;color:#111;background:white")


def _pre(texto: str) -> str:
    """Texto plano escapado dentro de un <pre> con scroll (solo lectura)."""
    return f"<pre style='{ESTILO_PRE}'>{html.escape(texto)}</pre>"


def volcado_hex(texto: str) -> str:
    """Volcado hexadecimal estilo Burp: offset, 16 bytes en hex y su ASCII."""
    datos = (texto or "").encode("utf-8", "surrogateescape")
    if not datos:
        return "(empty)"
    lineas = []
    for off in range(0, len(datos), 16):
        trozo = datos[off:off + 16]
        hexs = " ".join(f"{b:02x}" for b in trozo)
        ascii_ = "".join(chr(b) if 32 <= b < 127 else "." for b in trozo)
        lineas.append(f"{off:08x}  {hexs:<47}  {ascii_}")
    return "\n".join(lineas)


def render_html(content_type: str, content: bytes, body: str) -> str:
    """Decide cómo dibujar una respuesta en la pestaña Render (lógica pura, sin UI):
    - Imagen -> <img> con los bytes en base64 (data URI), se ve de verdad.
    - HTML/texto -> iframe aislado (sandbox vacío = sin scripts ni red).
    - Otro binario (pdf, fuente, zip...) -> aviso de que no hay nada para dibujar.
    - Vacío -> aviso de body vacío."""
    tipo = (content_type or "").split(";")[0].strip().lower()
    if tipo.startswith("image/") and content:
        b64 = base64.b64encode(content).decode("ascii")
        return (f"<div style='padding:6px'><img src='data:{tipo};base64,{b64}' "
                f"alt='response image' style='max-width:100%;height:auto;"
                f"border:1px solid #ddd;border-radius:4px;background:white'></div>")
    if (body or "").strip().startswith("[binary content:"):
        return ("<div class='text-gray-500 text-sm' style='padding:6px'>"
                f"(binary response, {len(content or b'')} bytes — not an image, "
                "nothing to render)</div>")
    if not (body or "").strip():
        return "<div class='text-gray-500 text-sm' style='padding:6px'>(no body to render)</div>"
    srcdoc = html.escape(body, quote=True)
    return (f"<iframe sandbox='' style='width:100%;height:540px;border:1px solid #ddd;"
            f"border-radius:4px;background:white' srcdoc=\"{srcdoc}\"></iframe>")


def resaltar(texto: str, termino: str) -> tuple:
    """Escapa el texto y envuelve cada aparición de 'termino' en <mark>.
    Devuelve (html, cantidad de coincidencias). Sin término, no resalta nada."""
    if not termino:
        return html.escape(texto), 0
    patron = re.compile(re.escape(termino), re.IGNORECASE)
    partes, ultimo, cuenta = [], 0, 0
    for m in patron.finditer(texto):
        partes.append(html.escape(texto[ultimo:m.start()]))
        partes.append(f"<mark>{html.escape(m.group(0))}</mark>")
        ultimo = m.end()
        cuenta += 1
    partes.append(html.escape(texto[ultimo:]))
    return "".join(partes), cuenta


class Repetidor:
    def __init__(self, a_fuzzer=None):
        """a_fuzzer(armada): si está, "Ask AI to set up a test" puede mandar una prueba de
        tipo Intruder ya armada. Sin él, esas pruebas se dejan en la caja de acá."""
        self.a_fuzzer = a_fuzzer
        ui.add_css(pretty.ESTILO)
        self.resp_texto = ""      # respuesta cruda (para Raw/Hex/Pretty y el buscador)
        self.resp_body = ""       # solo el body como texto (para Render de HTML/texto)
        self.resp_content = b""   # body en bytes crudos (para dibujar imágenes en Render)
        self.resp_content_type = ""  # content-type de la respuesta (decide cómo dibujar)

        with ui.row().classes("w-full items-center gap-2"):
            self.boton = ui.button("Send", on_click=self.enviar).props("color=orange")
            self.boton_ia = ui.button("Ask AI to set up a test", icon="psychology",
                                      on_click=self.pedir_prueba_ia).props("flat dense color=primary")
            self.info = ui.label("Edit the request and click Send.")

        # ----- Request (izquierda) + Inspector (derecha) -----
        with ui.row().classes("w-full no-wrap items-start gap-3"):
            with ui.column().classes("grow min-w-0 gap-0"):
                ui.label("Request").classes("text-sm font-bold")
                with ui.tabs().props("dense align=left no-caps").classes("text-sm") as self.tabs_req:
                    self.req_pretty_tab = ui.tab("Pretty")
                    req_raw_tab = ui.tab("Raw")
                    self.req_hex_tab = ui.tab("Hex")
                with ui.tab_panels(self.tabs_req, value=self.req_pretty_tab).classes("w-full"):
                    with ui.tab_panel(self.req_pretty_tab).classes("p-0"):
                        self.req_pretty = ui.html("", sanitize=False).classes("w-full")
                        ui.label("Read only: edit in the Raw tab.").classes("text-xs text-gray-500")
                    with ui.tab_panel(req_raw_tab).classes("p-0"):
                        # Editable: lo que escribís acá es lo que se envía
                        self.caja_peticion = caja_texto("", filas=24)
                    with ui.tab_panel(self.req_hex_tab).classes("p-0"):
                        self.req_hex = ui.html("", sanitize=False).classes("w-full")
                self.tabs_req.on_value_change(lambda _: self.pintar_request())
            with ui.column().classes("w-[24rem] flex-none gap-0"):
                # Espaciador invisible: copia el label "Request" + las pestañas de la
                # izquierda, para que el buscador arranque a la altura del borde de
                # arriba de la caja Raw (ocupa lugar, no se ve).
                ui.label("Request").classes("text-sm font-bold").style("visibility:hidden")
                with ui.tabs().props("dense align=left no-caps").classes("text-sm").style("visibility:hidden"):
                    ui.tab("Pretty")
                # Buscador de la respuesta, arriba del Inspector y alineado con la caja Raw.
                with ui.row().classes("w-full items-center gap-2 no-wrap mb-2"):
                    self.buscar = ui.input(placeholder="Search response").props(
                        "dense outlined clearable").classes("grow")
                    self.buscar.on_value_change(lambda _: self.pintar_response())
                    self.buscar_info = ui.label("").classes(
                        "text-xs text-gray-500 w-16 flex-none text-right")
                # Clic en un parámetro -> se reescribe la caja Raw (como en Intercept)
                self.inspector = Inspector(al_editar=self.editado_en_inspector)

        # ----- Response (abajo, ancho completo) -----
        with ui.column().classes("w-full gap-0"):
            ui.label("Response").classes("text-sm font-bold")
            with ui.tabs().props("dense align=left no-caps").classes("text-sm") as self.tabs_resp:
                self.resp_pretty_tab = ui.tab("Pretty")
                resp_raw_tab = ui.tab("Raw")
                self.resp_hex_tab = ui.tab("Hex")
                self.resp_render_tab = ui.tab("Render")
            with ui.tab_panels(self.tabs_resp, value=self.resp_pretty_tab).classes("w-full"):
                with ui.tab_panel(self.resp_pretty_tab).classes("p-0"):
                    self.resp_pretty = ui.html("", sanitize=False).classes("w-full")
                with ui.tab_panel(resp_raw_tab).classes("p-0"):
                    self.resp_raw = ui.html("", sanitize=False).classes("w-full")
                with ui.tab_panel(self.resp_hex_tab).classes("p-0"):
                    self.resp_hex = ui.html("", sanitize=False).classes("w-full")
                with ui.tab_panel(self.resp_render_tab).classes("p-0"):
                    self.resp_render = ui.html("", sanitize=False).classes("w-full")
            self.tabs_resp.on_value_change(lambda _: self.pintar_response())

        self.caja_peticion.value = EJEMPLO
        self.pintar_request()
        self.pintar_response()
        # El Inspector sigue en vivo lo que editás en Raw (barato: solo si cambió)
        ui.timer(0.5, lambda: self.inspector.mostrar(self.caja_peticion.value))

    # ----- Request -----

    def _tab_es(self, valor, tab, nombre):
        """Las pestañas de NiceGUI se comparan por el objeto o por su nombre."""
        return valor == tab or valor == nombre

    def pintar_request(self):
        texto = self.caja_peticion.value
        self.inspector.mostrar(texto)
        v = self.tabs_req.value
        if self._tab_es(v, self.req_pretty_tab, "Pretty"):
            self.req_pretty.set_content(pretty.a_html(texto))
        elif self._tab_es(v, self.req_hex_tab, "Hex"):
            self.req_hex.set_content(_pre(volcado_hex(texto)))

    def editado_en_inspector(self, texto):
        """El Inspector cambió un parámetro: queda en Raw y sale así al enviar."""
        self.caja_peticion.value = texto
        self.pintar_request()

    # ----- Response -----

    def pintar_response(self):
        termino = (self.buscar.value or "").strip()
        _, cuenta = resaltar(self.resp_texto, termino)
        self.buscar_info.text = f"{cuenta} matches" if termino else ""
        v = self.tabs_resp.value
        if self._tab_es(v, self.resp_pretty_tab, "Pretty"):
            self.resp_pretty.set_content(pretty.a_html(self.resp_texto))
        elif self._tab_es(v, self.resp_hex_tab, "Hex"):
            self.resp_hex.set_content(_pre(volcado_hex(self.resp_texto)))
        elif self._tab_es(v, self.resp_render_tab, "Render"):
            self.resp_render.set_content(self._render(self.resp_body))
        else:  # Raw (con el buscador resaltado)
            cuerpo, _ = resaltar(self.resp_texto, termino)
            self.resp_raw.set_content(f"<pre style='{ESTILO_PRE}'>{cuerpo}</pre>")

    def _render(self, body):
        """Dibuja el body de la respuesta en la pestaña Render (la lógica está en
        render_html, acá solo se le pasan los datos de la última respuesta)."""
        return render_html(self.resp_content_type, self.resp_content, body)

    # ----- Cargar / enviar -----

    def cargar(self, texto):
        """Recibe una petición desde el Historial, el Intercept o el detalle."""
        self.caja_peticion.value = texto
        self.resp_texto = ""
        self.resp_body = ""
        self.resp_content = b""
        self.resp_content_type = ""
        self.buscar.value = ""
        self.info.text = "Request loaded. Edit it and click Send."
        self.pintar_request()
        self.pintar_response()

    # ----- Armar un test con la IA (sobre la request de la caja) -----

    async def pedir_prueba_ia(self):
        texto = self.caja_peticion.value or ""
        if not texto.strip() or texto.strip() == EJEMPLO.strip():
            ui.notify("Load or write a request first", type="warning")
            return
        self.boton_ia.disable()
        try:
            censurado = await asyncio.to_thread(censurar.texto_crudo, texto)
        finally:
            self.boton_ia.enable()
        if not await self._vista_previa_prueba(censurado):
            return
        self.boton_ia.disable()
        try:
            receta = await asyncio.to_thread(
                revision_ia.armar_prueba, censurado["texto"], ia_claude.preguntar)
        except revision_ia.ErrorIA as error:
            ui.notify(str(error), type="negative")
            return
        finally:
            self.boton_ia.enable()
        if not prueba_manual.hay_prueba(receta):
            ui.notify("The AI did not suggest a test for this request", type="info")
            return
        armada = prueba_manual.aplicar(dict(receta, _mapa=censurado["mapa"]), texto)
        if armada["herramienta"] == "intruder" and self.a_fuzzer:
            self.a_fuzzer(armada)
            ui.notify(f"Test set up in Intruder · {armada['posiciones']} position(s), "
                      f"{len(armada['payloads'])} payloads. Review it and click Start attack.",
                      type="positive")
        else:
            self.cargar(armada["texto"])
            extra = (" (Intruder test: open Intruder to run the payloads)"
                     if armada["herramienta"] == "intruder" else "")
            self.info.text = f"AI test ready{extra}. Review it and click Send."
            if armada["nota"]:
                ui.notify(armada["nota"], type="info", timeout=8000)

    async def _vista_previa_prueba(self, censurado) -> bool:
        with ui.dialog() as dialogo, ui.card().classes("w-full max-w-5xl"):
            with ui.row().classes("w-full items-center"):
                ui.label("Ask AI to set up a test · preview").classes("text-lg")
                ui.space()
                ui.button("Cancel", on_click=lambda: dialogo.submit(False)).props("flat")
                ui.button("Send", on_click=lambda: dialogo.submit(True)).props("color=primary")
            ui.label(f"Sends this redacted request to {ia_claude.NOMBRE} and applies its test recipe "
                     "to the real request here. Nothing is sent to the target.").classes("text-sm")
            ui.label(censurar.resumen(censurado["conteo"])).classes("text-sm")
            ui.label("Redaction is pattern-based and can miss something. Check that the program "
                     "allows external AI.").classes("text-xs text-amber-800")
            caja_texto("Redacted request", editable=False, filas=18).value = censurado["texto"]
        enviar = await dialogo is True
        dialogo.delete()
        return enviar

    async def enviar(self):
        # Aviso de seguridad: si la URL está fuera de scope, se pide confirmación
        if not await confirmar_fuera_scope(self.caja_peticion.value):
            return
        self.boton.disable()
        self.info.text = "Sending..."
        try:
            resultado = await http_crudo.enviar(self.caja_peticion.value, "repeater")
        finally:
            self.boton.enable()

        if "error" in resultado:
            self.info.text = f"Error: {resultado['error']}"
            self.resp_texto = ""
            self.resp_body = ""
            self.resp_content = b""
            self.resp_content_type = ""
            self.pintar_response()
            return
        self.info.text = (
            f"Status {resultado['status']}  ·  {resultado['largo']} bytes  ·  {resultado['milis']} ms"
        )
        self.resp_texto = resultado["texto"]
        self.resp_body = resultado.get("body", "")
        self.resp_content = resultado.get("content", b"")
        self.resp_content_type = resultado.get("content_type", "")
        self.pintar_response()
