# Pestaña Intercept: frenar peticiones y decidir de a una (estilo Burp).
# Quien retiene las peticiones es el motor; acá se muestra la cola y se anota
# la decisión en la base, que es por donde se hablan los dos programas.

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import http_crudo
from mirador.interfaz.comun import caja_texto

COLUMNAS = [
    {"name": "id", "label": "#", "field": "id", "align": "left"},
    {"name": "hora", "label": "Hora", "field": "hora", "align": "left"},
    {"name": "metodo", "label": "Método", "field": "metodo", "align": "left"},
    {"name": "url", "label": "URL", "field": "url", "align": "left",
     "classes": "ellipsis", "style": "max-width: 900px"},
]


class Intercept:
    def __init__(self, interruptor, insignia):
        """interruptor e insignia están en la barra de arriba, para verlos desde
        cualquier pestaña: insignia es el numerito de peticiones frenadas."""
        self.interruptor = interruptor
        self.insignia = insignia
        self.elegida = None  # id de la petición que se está mostrando
        self.original = ""   # texto de la elegida tal como llegó (para ver si la editaste)
        self.firma = None    # para no redibujar la cola si nada cambió

        interruptor.on_value_change(self.al_cambiar)

        # La fila elegida de la cola se pinta igual que en el Historial
        ui.add_css(".tabla-intercept tbody tr.selected td { background-color: #bbdefb; }")

        with ui.row().classes("w-full items-center"):
            self.boton_soltar = ui.button("Soltar", on_click=lambda: self.decidir("soltar")).props("color=green")
            self.boton_descartar = ui.button("Descartar", on_click=lambda: self.decidir("descartar")).props("color=red")
            self.boton_restaurar = ui.button("Restaurar", on_click=self.restaurar).props("flat")
            self.aviso = ui.label("")

        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="id", pagination=8,
        ).classes("w-full cursor-pointer tabla-intercept").props("dense flat bordered")
        self.tabla.on("rowClick", lambda e: self.elegir(e.args[1]["id"]))

        # Editable: lo que cambies acá sale al apretar Soltar (método, URL, headers y body)
        self.caja = caja_texto("Petición frenada (podés editarla antes de soltarla)", filas=16)

        self.mostrar_elegida()
        self.refrescar()
        ui.timer(0.5, self.refrescar)

    def al_cambiar(self, evento):
        con = db.conectar()
        try:
            db.cambiar_interceptar(con, evento.value)
        finally:
            con.close()

    def elegir(self, id_):
        self.elegida = id_
        self.mostrar_elegida()

    def mostrar_elegida(self):
        hay = self.elegida is not None
        self.boton_soltar.set_enabled(hay)
        self.boton_descartar.set_enabled(hay)
        self.boton_restaurar.set_enabled(hay)
        self.tabla.selected = [{"id": self.elegida}] if hay else []
        self.tabla.update()
        if not hay:
            self.original = ""
            self.caja.value = ""
            return
        con = db.conectar()
        try:
            fila = db.obtener(con, self.elegida)
        finally:
            con.close()
        self.original = http_crudo.texto_peticion(fila) if fila else ""
        self.caja.value = self.original

    def restaurar(self):
        """Deshace tus cambios en la caja: vuelve a la petición como llegó."""
        self.caja.value = self.original

    def decidir(self, decision):
        con = db.conectar()
        try:
            if decision == "soltar":
                self.soltar(con)
            else:
                db.decidir(con, self.elegida, decision)
        finally:
            con.close()
        self.refrescar()  # así sale de la cola al instante, sin esperar al timer

    def soltar(self, con):
        """Suelta la elegida. Si editaste la caja, sale con tus cambios."""
        fila = db.obtener(con, self.elegida)
        if fila is None:
            ui.notify("La petición ya no existe", type="warning")
            return
        try:
            edicion = http_crudo.armar_edicion(self.caja.value, self.original, fila["req_body"])
        except ValueError as error:
            ui.notify(f"No la solté: {error}", type="negative")
            return
        if edicion is None:
            db.decidir(con, self.elegida, "soltar")  # sin cambios: igual que siempre
            return
        if db.soltar_editada(con, self.elegida, *edicion):
            ui.notify("Soltada con tus cambios", type="positive")
        else:
            ui.notify("Ya no estaba frenada: tus cambios no se aplicaron", type="warning")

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

        self.insignia.text = str(len(filas))
        self.insignia.set_visibility(bool(filas))
        if filas:
            self.aviso.text = f"{len(filas)} frenadas. Editala si querés, y elegí Soltar o Descartar."
        elif prendido:
            self.aviso.text = "Interceptar prendido: la próxima petición va a aparecer acá."
        else:
            self.aviso.text = "Interceptar apagado: todo pasa normal."

        firma = tuple(f["id"] for f in filas)
        if firma == self.firma:
            return
        self.firma = firma

        self.tabla.rows = [
            {"id": f["id"], "hora": f["fecha"][11:], "metodo": f["metodo"], "url": f["url"]}
            for f in filas
        ]
        self.tabla.update()

        # Si la elegida ya salió de la cola, se pasa a la más vieja que quede
        if self.elegida not in firma:
            self.elegida = firma[0] if firma else None
            self.mostrar_elegida()
