# Rueda de Settings (arriba a la derecha, como la tuerca de runa): preferencias de la
# interfaz que se recuerdan entre usos. Hoy: Dark mode.
#
# Se guardan en la base (tabla ajustes), así sobreviven a reiniciar y a "New project"
# (que nunca borra ajustes).

from nicegui import ui

from mirador.guardado import db

CLAVE_TEMA = "tema"   # "oscuro" o "claro"


def leer_oscuro() -> bool:
    con = db.conectar()
    try:
        return db.leer_ajuste(con, CLAVE_TEMA, "claro") == "oscuro"
    finally:
        con.close()


def guardar_oscuro(oscuro: bool) -> None:
    con = db.conectar()
    try:
        db.guardar_ajuste(con, CLAVE_TEMA, "oscuro" if oscuro else "claro")
    finally:
        con.close()


def boton_configuracion(modo_oscuro):
    """Pone la rueda y arma su diálogo. modo_oscuro: el ui.dark_mode de la página."""

    def cambiar_modo(e):
        modo_oscuro.value = e.value
        guardar_oscuro(e.value)

    with ui.dialog() as dialogo, ui.card().classes("min-w-96"):
        ui.label("Settings").classes("text-lg font-bold")
        switch = ui.switch("Dark mode", value=modo_oscuro.value, on_change=cambiar_modo)
        ui.label("Only this mirador panel. The proxy Chrome follows its own appearance "
                 "(chrome://settings/appearance) or the Windows theme.").classes("text-xs text-gray-500")
        with ui.row().classes("w-full justify-end"):
            ui.button("Close", on_click=dialogo.close).props("flat")

    def abrir():
        switch.value = modo_oscuro.value   # por si cambió desde otra pestaña
        dialogo.open()

    ui.button(icon="settings", on_click=abrir).props("flat round dense color=white").tooltip("Settings")
