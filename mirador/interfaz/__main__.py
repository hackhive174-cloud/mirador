# Arranca la interfaz: "py -m mirador.interfaz" (con .venv-interfaz activado)
# Abre en http://localhost:8081 una página con pestañas:
# Historial (tabla + detalle), Intercept, Repeater, Fuzzer, Reglas, Scope, Sitemap,
# Decoder y Comparer.

from nicegui import ui

from mirador.config import PUERTO_INTERFAZ
from mirador.guardado import db
from mirador.interfaz import scope
from mirador.interfaz.comparer import Comparer
from mirador.interfaz.decoder import Decoder
from mirador.interfaz.detalle import Detalle
from mirador.interfaz.fuzzer import Fuzzer
from mirador.interfaz.historial import Historial
from mirador.interfaz.interceptar import Intercept
from mirador.interfaz.panel_scope import PanelScope
from mirador.interfaz.reglas import Reglas
from mirador.interfaz.repetidor import Repetidor
from mirador.interfaz.sitemap import Sitemap


@ui.page("/")
def pagina():
    with ui.header().classes("items-center"):
        ui.label("mirador").classes("text-xl font-bold")
        with ui.tabs() as pestanas:
            tab_historial = ui.tab("Historial")
            with ui.tab("Intercept") as tab_intercept:
                # Numerito con las peticiones frenadas: se ve desde cualquier pestaña
                insignia = ui.badge("0", color="red").props("floating")
            tab_repeater = ui.tab("Repeater")
            tab_fuzzer = ui.tab("Fuzzer")
            tab_reglas = ui.tab("Reglas")
            tab_scope = ui.tab("Scope")
            tab_sitemap = ui.tab("Sitemap")
            tab_decoder = ui.tab("Decoder")
            tab_comparer = ui.tab("Comparer")
        ui.space()
        interruptor = ui.switch("Interceptar").props("color=orange")

    # Las pestañas se mandan cosas entre sí (ej: el Detalle al Repeater), pero se crean
    # en orden. Por eso las guardamos en este diccionario y las buscamos recién al usarlas.
    partes = {}

    def a_repeater(texto):
        partes["repeater"].cargar(texto)
        pestanas.set_value(tab_repeater)

    def a_fuzzer(texto):
        partes["fuzzer"].cargar(texto)
        pestanas.set_value(tab_fuzzer)

    def a_comparer(lado, texto, id_peticion, que):
        partes["comparer"].cargar(lado, texto, id_peticion, que)
        pestanas.set_value(tab_comparer)

    def ver_en_historial(id_peticion):
        partes["historial"].elegir(id_peticion)
        pestanas.set_value(tab_historial)

    with ui.tab_panels(pestanas, value=tab_historial).classes("w-full"):
        with ui.tab_panel(tab_historial):
            partes["historial"] = Historial(
                al_elegir=lambda id_: partes["detalle"].mostrar(id_),
                al_borrar=lambda: partes["detalle"].limpiar(),
            )
            ui.separator()
            partes["detalle"] = Detalle(a_repeater, a_fuzzer, a_comparer,
                                        al_guardar=lambda: partes["historial"].refrescar())
        with ui.tab_panel(tab_intercept):
            Intercept(interruptor, insignia)
        with ui.tab_panel(tab_repeater):
            partes["repeater"] = Repetidor()
        with ui.tab_panel(tab_fuzzer):
            partes["fuzzer"] = Fuzzer()
        with ui.tab_panel(tab_reglas):
            Reglas()
        with ui.tab_panel(tab_scope):
            PanelScope()
        with ui.tab_panel(tab_sitemap):
            Sitemap(partes["historial"].solo_scope, ver_en_historial)
        with ui.tab_panel(tab_decoder):
            Decoder()
        with ui.tab_panel(tab_comparer):
            partes["comparer"] = Comparer()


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
    # reload=False: sin recarga automática (es más estable con "py -m")
    # show=False: no abre el navegador solo; entrás vos a la URL
    ui.run(host="127.0.0.1", port=PUERTO_INTERFAZ, title="mirador", reload=False, show=False)
