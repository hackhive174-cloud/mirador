# Discovery > Technologies: qué tecnología usa cada host, deducido de lo ya capturado
# (headers, cookies, HTML). No manda nada. La lógica está en tecnologia.py (testeable).

import asyncio

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import scope, tecnologia

TODOS = ""

COLUMNAS = [
    {"name": "host", "label": "Host", "field": "host", "sortable": True, "align": "left",
     "classes": "font-mono"},
    {"name": "tecnologia", "label": "Technology", "field": "tecnologia", "sortable": True, "align": "left"},
    {"name": "categoria", "label": "Category", "field": "categoria", "sortable": True, "align": "left"},
    {"name": "version", "label": "Version", "field": "version", "sortable": True, "align": "left"},
    {"name": "veces", "label": "Seen", "field": "veces", "sortable": True},
    {"name": "evidencia", "label": "Evidence", "field": "evidencia", "align": "left",
     "classes": "font-mono ellipsis", "style": "max-width: 480px"},
]


def _calcular(solo_scope):
    """Lee la base y arma las huellas por host (corre en un hilo: no frena la interfaz)."""
    con = db.conectar()
    try:
        filas = db.respuestas_para_huellas(con)
        preparadas = scope.cargar(con) if solo_scope else None
    finally:
        con.close()
    # Sin reglas de incluir no se filtra (si no, la tabla quedaría vacía sin explicación)
    en_scope = (lambda url: scope.en_scope(url, preparadas)) if preparadas and preparadas[0] else None
    return tecnologia.huellas_por_host(filas, en_scope)


class PanelTecnologia:
    def __init__(self):
        self.por_host = {}
        ui.label(
            "Technology fingerprint per host, from what mirador already captured (Server / "
            "X-Powered-By headers, cookies, HTML). Nothing is sent. Versions only when a "
            "response states them."
        ).classes("text-sm text-gray-500")
        with ui.row().classes("w-full items-center gap-4"):
            self.solo_scope = ui.switch("In-scope hosts only", value=False, on_change=self.refrescar)
            self.host = ui.select({TODOS: "All hosts"}, value=TODOS, label="Host", with_input=True,
                                  on_change=self.dibujar).classes("w-72")
            ui.button("Refresh", icon="refresh", on_click=self.refrescar).props("flat")
            ui.space()
            self.resumen = ui.label("").classes("text-sm text-gray-600")
        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="clave",
            pagination={"rowsPerPage": 50, "sortBy": "host"},
        ).classes("w-full").props("dense flat bordered no-data-label='No technologies detected yet. Browse the target through the proxy and press Refresh.'")
        # Primera carga apenas se dibuja la página (sin frenar el arranque)
        ui.timer(0.2, self.refrescar, once=True)

    async def refrescar(self, *_):
        self.resumen.text = "reading captured traffic..."
        self.por_host = await asyncio.to_thread(_calcular, bool(self.solo_scope.value))
        opciones = {TODOS: "All hosts", **{h: h for h in self.por_host}}
        self.host.options = opciones
        if self.host.value not in opciones:
            self.host.value = TODOS
        self.host.update()
        self.dibujar()

    def dibujar(self, *_):
        elegido = self.host.value or TODOS
        filas = []
        for host, huellas in self.por_host.items():
            if elegido != TODOS and host != elegido:
                continue
            for h in huellas:
                filas.append({"clave": f"{host}|{h['tecnologia']}", "host": host, **h})
        self.tabla.rows = filas
        self.tabla.update()
        self.resumen.text = f"{len(self.por_host)} hosts · {len(filas)} technologies"
