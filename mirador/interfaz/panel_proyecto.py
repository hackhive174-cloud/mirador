# Botón "New project" (arriba a la derecha): backup de la base y borrado de lo elegido,
# para empezar un programa nuevo de cero. La lógica está en guardado/proyecto.py.

from nicegui import ui

from mirador.guardado import db, proyecto
from mirador.interfaz import discovery, panel_issues

# Qué se ofrece borrar: (parte, texto; {n} = cuántas filas hay ahora)
OPCIONES = [
    (proyecto.HISTORIAL, "HTTP history · {n} requests (also WebSockets and Discover / Repeater / "
                         "Intruder hits)"),
    (proyecto.ISSUES, "Issues · {n}"),
    (proyecto.SCOPE, "Scope rules and the \"Outside mirador's reach\" box · {n}"),
    (proyecto.REGLAS, "Match and replace rules · {n}"),
]


def boton_nuevo_proyecto():
    """Pone el botón y arma su diálogo (se llama dentro de la barra de arriba)."""
    tildes = {}

    with ui.dialog() as dialogo, ui.card().classes("w-[560px]"):
        ui.label("New project").classes("text-lg font-bold")
        ui.label("Start from zero. First a full copy of the database is saved in "
                 "datos/backups/, then the checked parts are deleted.").classes("text-sm")
        with ui.column().classes("gap-0"):
            for parte, _ in OPCIONES:
                tildes[parte] = ui.checkbox("", value=True)
        ui.label("Always kept: settings (dark mode, scanner on/off, Intercept on/off). "
                 "Deleting the history also deletes the issues (they point to its requests)."
                 ).classes("text-xs text-gray-500")
        resultado = ui.label("").classes("text-sm text-green-800 whitespace-pre-line")
        with ui.row().classes("w-full justify-end") as botones:
            ui.button("Cancel", on_click=dialogo.close).props("flat")
            boton_borrar = ui.button("Back up and delete", icon="delete_forever").props("color=red")
        with ui.row().classes("w-full justify-end") as fin:
            ui.button("Reload", icon="refresh", on_click=ui.navigate.reload).props("color=orange")

    def ajustar_issues(*_):
        # Con el historial tildado, los issues van sí o sí
        if tildes[proyecto.HISTORIAL].value:
            tildes[proyecto.ISSUES].value = True
            tildes[proyecto.ISSUES].disable()
        else:
            tildes[proyecto.ISSUES].enable()

    tildes[proyecto.HISTORIAL].on_value_change(ajustar_issues)

    def abrir():
        if discovery.BUSQUEDA.corriendo:
            ui.notify("A discovery is running: stop it first", type="warning")
            return
        con = db.conectar()
        try:
            cuentas = proyecto.contar(con)
        finally:
            con.close()
        for parte, texto in OPCIONES:
            tildes[parte].text = texto.format(n=cuentas[parte])
            tildes[parte].value = True
            tildes[parte].enable()
        ajustar_issues()
        resultado.text = ""
        botones.set_visibility(True)
        fin.set_visibility(False)
        dialogo.open()

    def borrar():
        partes = [p for p, t in tildes.items() if t.value]
        if not partes:
            ui.notify("Nothing checked", type="warning")
            return
        if discovery.BUSQUEDA.corriendo:
            ui.notify("A discovery is running: stop it first", type="warning")
            return
        con = db.conectar()
        try:
            ruta, borrados = proyecto.nuevo_proyecto(con, partes)
        except Exception as error:  # si el backup falla, no se borró nada
            ui.notify(f"Nothing was deleted: {error}", type="negative")
            return
        finally:
            con.close()
        # Lo que vive en memoria y sale del historial: la tabla de Discover y los Status del lote
        if proyecto.HISTORIAL in borrados:
            b = discovery.BUSQUEDA
            b.filas, b.progreso, b.fraccion, b.estados = [], "", 0.0, {}
            b.cambio()
        panel_issues.ESCANEO.cambio()
        detalle = "\n".join(f"· {parte}: {n} deleted" for parte, n in borrados.items())
        resultado.text = f"Done. Backup saved in:\n{ruta}\n{detalle}\nReload to see every tab empty."
        botones.set_visibility(False)
        fin.set_visibility(True)

    boton_borrar.on_click(borrar)
    ui.button("New project", icon="restart_alt", on_click=abrir).props(
        "flat dense no-caps color=white").tooltip("Back up the database and start from zero")
