# Piezas visuales que se repiten en varias pantallas.

from nicegui import ui

from mirador.interfaz import scope


def caja_texto(etiqueta="", editable=True, filas=20):
    """Caja de texto grande con letra monoespaciada (para HTTP crudo)."""
    caja = ui.textarea(etiqueta).classes("w-full")
    caja.props(f'outlined rows={filas} input-class="font-mono text-xs"')
    if not editable:
        caja.props("readonly")
    return caja


def ver_peticion_respuesta(fila, abierta=True, filas=14):
    """Petición y respuesta crudas completas (headers + body), una al lado de la otra,
    dentro de un plegable. Para ver todo sin salir de la pestaña (Discover, Issues).
    fila: una fila de peticiones (db.obtener)."""
    from mirador.interfaz import http_crudo  # acá adentro para no cruzar imports al cargar
    with ui.expansion("Request / Response", icon="swap_horiz", value=abierta).classes("w-full"):
        with ui.grid(columns=2).classes("w-full"):
            pet = caja_texto("Request", editable=False, filas=filas)
            pet.value = http_crudo.texto_peticion(fila)
            resp = caja_texto("Response", editable=False, filas=filas)
            resp.value = http_crudo.texto_respuesta(fila)


def _url_de(texto_crudo):
    """Saca la URL de la primera línea de una petición cruda (o de una plantilla del
    Fuzzer, sacando las marcas §). Devuelve "" si no la encuentra."""
    primera = (texto_crudo or "").replace("\r\n", "\n").split("\n", 1)[0]
    partes = primera.replace("§", "").split()
    if len(partes) >= 2 and partes[1].startswith(("http://", "https://")):
        return partes[1]
    return ""


async def confirmar_fuera_scope(texto_crudo):
    """Antes de enviar desde Repeater/Fuzzer: si la URL está FUERA de scope, pide
    confirmación. Devuelve True si se puede enviar (en scope, sin reglas, o confirmaste)."""
    url = _url_de(texto_crudo)
    if not url:
        return True  # si no se entiende la URL, no se bloquea (el envío ya avisará su error)
    motivo = scope.aviso_si_fuera(url)
    if not motivo:
        return True
    with ui.dialog() as dialogo, ui.card():
        ui.label("⚠ Out of scope").classes("text-lg text-red-700")
        ui.label(f"{url}")
        ui.label(motivo).classes("text-sm text-gray-600")
        ui.label("Send anyway?")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=lambda: dialogo.submit(False)).props("flat")
            ui.button("Send anyway", on_click=lambda: dialogo.submit(True)).props("color=red")
    return await dialogo is True
