# Arranca la interfaz: "py -m mirador.interfaz" (con .venv-interfaz activado)
# Abre en http://localhost:8081 una página con pestañas anidadas como Burp:
#   Target (Site map, Scope) · Proxy (Intercept, HTTP history, Options) · Fuzzer ·
#   Repeater · Decoder · Comparer · Discovery
# Para programar con recarga automática: dev.py (mirador-dev.bat).

from nicegui import ui

from mirador.config import PUERTO_INTERFAZ
from mirador.guardado import db
from mirador.interfaz import scope
from mirador.interfaz.comparer import Comparer
from mirador.interfaz.decoder import Decoder
from mirador.interfaz.detalle import Detalle
from mirador.interfaz.discovery import Discovery
from mirador.interfaz.panel_tecnologia import PanelTecnologia
from mirador.interfaz.fuzzer import Fuzzer
from mirador.interfaz.git_expuesto import GitExpuesto
from mirador.interfaz.historial import Historial
from mirador.interfaz.interceptar import Intercept
from mirador.interfaz.panel_issues import Issues
from mirador.interfaz.panel_proyecto import boton_nuevo_proyecto
from mirador.interfaz.panel_scope import PanelScope
from mirador.interfaz.reglas import Reglas
from mirador.interfaz.repetidor import Repetidor
from mirador.interfaz.sitemap import Sitemap
from mirador.interfaz.ws_historial import WsHistorial

# Pestañas de arriba, en el orden de Burp. Las que tienen sub-pestañas muestran una
# 2ª fila (como Target y Proxy en Burp). Cada sub-pestaña (o pestaña suelta) es un panel.
GRUPOS = [
    ("target", "Target", [("sitemap", "Site map"), ("scope", "Scope")]),
    ("proxy", "Proxy", [("intercept", "Intercept"), ("historial", "HTTP history"),
                        ("ws-historial", "WebSockets history"), ("opciones", "Options")]),
    ("fuzzer", "Intruder", []),
    ("repeater", "Repeater", []),
    ("decoder", "Decoder", []),
    ("comparer", "Comparer", []),
    ("discovery", "Discovery", [("disco", "Discover"), ("git-exposed", "Git Exposed"),
                                ("tecnologias", "Technologies")]),
    ("issues", "Issues", []),
]

# Como en Burp, si no entran, las pestañas bajan a otro renglón (en vez de flechitas)
CSS = """
    .pestanas-burp .q-tabs__content { flex-wrap: wrap; justify-content: flex-start; }
    .pestanas-burp .q-tab { flex: 0 0 auto; }
    .pestanas-burp .q-tabs__arrow { display: none; }
"""


@ui.page("/")
def pagina():
    ui.add_css(CSS)

    # Dark mode: se recuerda en la base (tabla ajustes, clave "tema"). Al abrir la página
    # se lee lo guardado y se aplica; al tocar el switch se guarda para la próxima vez.
    con = db.conectar()
    try:
        tema_guardado = db.leer_ajuste(con, "tema", "claro")
    finally:
        con.close()
    modo_oscuro = ui.dark_mode(value=(tema_guardado == "oscuro"))

    def cambiar_tema(oscuro):
        con = db.conectar()
        try:
            db.guardar_ajuste(con, "tema", "oscuro" if oscuro else "claro")
        finally:
            con.close()

    # De qué grupo es cada panel, y qué sub-pestaña quedó elegida en cada grupo
    # (al volver a Proxy, vuelve a la última que miraste, como Burp)
    grupo_de = {}
    ultima = {}
    for grupo, _, subs in GRUPOS:
        for hoja, _ in subs or [(grupo, None)]:
            grupo_de[hoja] = grupo
        ultima[grupo] = subs[0][0] if subs else grupo
    ultima["proxy"] = "historial"

    with ui.header().classes("py-1"):
        with ui.row().classes("w-full items-start no-wrap gap-2"):
            with ui.column().classes("min-w-0 grow gap-0"):
                with ui.tabs().classes("pestanas-burp w-full").props("align=left") as arriba:
                    for grupo, nombre, _ in GRUPOS:
                        with ui.tab(grupo, nombre):
                            if grupo == "proxy":
                                # Numerito con las peticiones frenadas en Intercept:
                                # va en Proxy para verlo desde cualquier pestaña
                                insignia = ui.badge("0", color="red").props("floating")
                # 2ª fila: las sub-pestañas del grupo elegido (una fila por grupo,
                # se ve solo la del grupo de arriba que está marcado)
                filas_sub = {}
                for grupo, _, subs in GRUPOS:
                    if subs:
                        with ui.tabs().classes("pestanas-burp w-full").props(
                                "align=left dense") as fila:
                            for hoja, nombre in subs:
                                ui.tab(hoja, nombre)
                        filas_sub[grupo] = fila
            # Esquina superior derecha: New project (backup + borrar) y switch de dark mode
            with ui.row().classes("shrink-0 items-center gap-1 q-mt-xs"):
                boton_nuevo_proyecto()
                ui.icon("dark_mode").classes("text-sm")
                ui.switch(value=(tema_guardado == "oscuro")).props("dense") \
                    .on_value_change(lambda e: cambiar_tema(e.value)) \
                    .bind_value(modo_oscuro) \
                    .tooltip("Dark mode")

    def ir_a(hoja):
        """Muestra un panel y marca su pestaña de arriba y su sub-pestaña."""
        grupo = grupo_de[hoja]
        ultima[grupo] = hoja
        # Primero el panel: así, cuando las pestañas avisen del cambio, ven que ya
        # está y no vuelven a llamar acá (si no, sería un bucle)
        paneles.set_value(hoja)
        arriba.set_value(grupo)
        for g, fila in filas_sub.items():
            fila.set_visibility(g == grupo)
            if g == grupo:
                fila.set_value(hoja)

    def elegir_grupo(grupo):
        if grupo and paneles.value != ultima[grupo]:
            ir_a(ultima[grupo])

    def elegir_hoja(hoja):
        if hoja and paneles.value != hoja:
            ir_a(hoja)

    arriba.on_value_change(lambda e: elegir_grupo(e.value))
    for fila in filas_sub.values():
        fila.on_value_change(lambda e: elegir_hoja(e.value))

    # Las pestañas se mandan cosas entre sí (ej: el Detalle al Repeater), pero se crean
    # en orden. Por eso las guardamos en este diccionario y las buscamos recién al usarlas.
    partes = {}

    def a_repeater(texto):
        partes["repeater"].cargar(texto)
        ir_a("repeater")

    def a_fuzzer(texto):
        partes["fuzzer"].cargar(texto)
        ir_a("fuzzer")

    def a_discovery(url):
        partes["disco"].cargar(url)
        ir_a("disco")

    def a_git_exposed(url):
        partes["git-exposed"].cargar(url)
        ir_a("git-exposed")

    def a_comparer(lado, texto, id_peticion, que):
        partes["comparer"].cargar(lado, texto, id_peticion, que)
        ir_a("comparer")

    def ver_en_historial(id_peticion):
        partes["historial"].elegir(id_peticion)
        ir_a("historial")

    with ui.tab_panels(value="historial").classes("w-full") as paneles:
        with ui.tab_panel("historial"):
            partes["historial"] = Historial(
                al_elegir=lambda id_: partes["detalle"].mostrar(id_),
                al_borrar=lambda: partes["detalle"].limpiar(),
            )
            ui.separator()
            partes["detalle"] = Detalle(a_repeater, a_fuzzer, a_comparer, a_discovery,
                                        al_guardar=lambda: partes["historial"].refrescar())
        with ui.tab_panel("intercept"):
            Intercept(insignia, a_repeater, a_fuzzer, a_comparer)
        with ui.tab_panel("ws-historial"):
            partes["ws-historial"] = WsHistorial()
        with ui.tab_panel("opciones"):
            # Como Proxy > Options en Burp: ahí vive "Match and replace"
            # (ej: cambiar siempre el valor de una cookie)
            Reglas()
        with ui.tab_panel("repeater"):
            partes["repeater"] = Repetidor()
        with ui.tab_panel("fuzzer"):
            partes["fuzzer"] = Fuzzer()
        with ui.tab_panel("disco"):
            partes["disco"] = Discovery(ver_en_historial)
        with ui.tab_panel("git-exposed"):
            partes["git-exposed"] = GitExpuesto()
        with ui.tab_panel("tecnologias"):
            PanelTecnologia()
        with ui.tab_panel("scope"):
            PanelScope()
        with ui.tab_panel("sitemap"):
            Sitemap(partes["historial"].solo_scope, ver_en_historial)
        with ui.tab_panel("decoder"):
            Decoder()
        with ui.tab_panel("comparer"):
            partes["comparer"] = Comparer()
        with ui.tab_panel("issues"):
            partes["issues"] = Issues(a_repeater, ver_en_historial)

    # Recién ahora existen los paneles: se arranca en Proxy > HTTP history
    ir_a("historial")


if __name__ in {"__main__", "__mp_main__"}:
    # Si venís de B1, el campo de dominios del Scope pasa a reglas de incluir (una sola vez).
    # Se hace al arrancar, antes de abrir cualquier página. La pestaña Scope lo cuenta.
    con = db.conectar()
    try:
        scope.migrar_campo_viejo(con)
    finally:
        con.close()

    # host="127.0.0.1": solo accesible desde esta PC (la base tiene cookies/tokens,
    #   no queremos que otros en la red la vean)
    # reload=False: la recarga de NiceGUI no anda con "py -m" en Windows. Para que se
    #   reinicie sola al guardar, usá dev.py (mirador-dev.bat)
    # show=False: no abre el navegador solo; entrás vos a la URL
    ui.run(host="127.0.0.1", port=PUERTO_INTERFAZ, title="mirador", reload=False, show=False)
