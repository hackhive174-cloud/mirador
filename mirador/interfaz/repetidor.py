# Editar y reenviar una petición (estilo Repeater de Burp) (Paso 5).

from nicegui import ui

from mirador.interfaz import http_crudo, scope
from mirador.interfaz.comun import caja_texto, confirmar_fuera_scope

EJEMPLO = "GET https://example.com/\nUser-Agent: mirador\n\n"


class Repetidor:
    def __init__(self):
        with ui.row().classes("w-full items-center"):
            self.boton = ui.button("Enviar", on_click=self.enviar).props("color=orange")
            self.info = ui.label("Editá la petición y apretá Enviar.")

        with ui.grid(columns=2).classes("w-full"):
            self.caja_peticion = caja_texto("Petición (editable)", filas=28)
            self.caja_respuesta = caja_texto("Respuesta", editable=False, filas=28)
        self.caja_peticion.value = EJEMPLO

    def cargar(self, texto):
        """Recibe una petición desde el Historial."""
        self.caja_peticion.value = texto
        self.caja_respuesta.value = ""
        self.info.text = "Petición cargada. Editala y apretá Enviar."

    async def enviar(self):
        # Aviso de seguridad: si la URL está fuera de scope, se pide confirmación
        if not await confirmar_fuera_scope(self.caja_peticion.value):
            return
        self.boton.disable()
        self.info.text = "Enviando..."
        try:
            resultado = await http_crudo.enviar(self.caja_peticion.value, "repeater")
        finally:
            self.boton.enable()

        if "error" in resultado:
            self.info.text = f"Error: {resultado['error']}"
            self.caja_respuesta.value = ""
            return
        self.info.text = (
            f"Status {resultado['status']}  ·  {resultado['largo']} bytes  ·  {resultado['milis']} ms"
        )
        self.caja_respuesta.value = resultado["texto"]
