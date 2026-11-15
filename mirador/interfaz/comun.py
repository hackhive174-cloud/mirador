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
        ui.label("⚠ Fuera de scope").classes("text-lg text-red-700")
        ui.label(f"{url}")
        ui.label(motivo).classes("text-sm text-gray-600")
        ui.label("¿Enviar igual?")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=lambda: dialogo.submit(False)).props("flat")
            ui.button("Enviar igual", on_click=lambda: dialogo.submit(True)).props("color=red")
    return await dialogo is True
