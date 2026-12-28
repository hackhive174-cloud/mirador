# Probar listas de valores en una o varias posiciones (estilo Intruder de Burp) (Paso 6 y Fase 5).
#
# Cómo funciona:
#   1. La petición tiene una o varias posiciones, cada una entre dos §, por ejemplo:
#        POST /login\n\nusuario=§admin§&clave=§1234§
#   2. Según el modo (sniper, battering ram, pitchfork, cluster bomb) se arman las tandas
#      de valores y se envía cada una. La fila 0 es la original, para comparar.
#   La combinatoria de los modos vive en interfaz/intruder.py (se testea sola).

import asyncio
import json
import re
from urllib.parse import quote

from nicegui import ui

from mirador.interfaz import descubrir, http_crudo, intruder
from mirador.interfaz.comun import caja_texto, confirmar_fuera_scope

MARCA = intruder.MARCA

COLUMNAS = [
    {"name": "n", "label": "#", "field": "n", "sortable": True, "align": "left"},
    {"name": "posicion", "label": "Position", "field": "posicion", "sortable": True, "align": "left"},
    {"name": "valor", "label": "Payloads", "field": "valor", "align": "left",
     "classes": "ellipsis", "style": "max-width: 440px"},
    {"name": "status", "label": "Status", "field": "status", "sortable": True},
    {"name": "largo", "label": "Length", "field": "largo", "sortable": True},
    {"name": "milis", "label": "ms", "field": "milis", "sortable": True},
]

# Wordlists incluidas en el repo que se pueden cargar de un click (las de Discovery)
LISTAS_INCLUIDAS = [
    (descubrir.LISTA_OCULTOS, "hidden-files.txt"),
    (descubrir.LISTA_INCLUIDA, "common.txt"),
]


# ---------- Lógica (sin interfaz) ----------

def detectar_parametros(texto):
    """Busca parámetros en la URL, en un body de formulario o en un body JSON.
    Devuelve {clave: etiqueta}, ej: {"url:q": "q  (URL)"}."""
    texto = texto.replace(MARCA, "").replace("\r\n", "\n")
    cabeza, _, body = texto.partition("\n\n")
    opciones = {}

    partes = cabeza.split("\n")[0].split()
    if len(partes) >= 2 and "?" in partes[1]:
        query = partes[1].split("?", 1)[1].split("#")[0]
        for par in query.split("&"):
            nombre = par.partition("=")[0]
            if nombre:
                opciones[f"url:{nombre}"] = f"{nombre}  (URL)"

    cuerpo = body.strip()
    if cuerpo.startswith("{"):
        try:
            datos = json.loads(cuerpo)
            for nombre, valor in datos.items():
                # Solo valores simples del primer nivel (texto o número)
                if isinstance(valor, (str, int, float)) and not isinstance(valor, bool):
                    opciones[f"json:{nombre}"] = f"{nombre}  (JSON)"
        except (ValueError, AttributeError):
            pass
    elif "=" in cuerpo:
        for par in cuerpo.split("&"):
            nombre = par.partition("=")[0]
            if nombre:
                opciones[f"body:{nombre}"] = f"{nombre}  (body)"

    return opciones


def _marcar_en_pares(texto_pares, nombre):
    """En 'a=1&b=2', marca el valor del primer parámetro 'nombre': 'a=§1§&b=2'.
    Si ese valor ya estaba marcado, lo deja como está (para sumar varias posiciones)."""
    pares = texto_pares.split("&")
    for i, par in enumerate(pares):
        n, igual, v = par.partition("=")
        if n == nombre:
            if MARCA in v:
                break
            limpio = v.rstrip("\n")
            pares[i] = f"{n}={MARCA}{limpio}{MARCA}{v[len(limpio):]}"
            break
    return "&".join(pares)


def marcar(texto, clave):
    """Pone las marcas § alrededor del valor del parámetro elegido.
    Las marcas que ya había se mantienen, así se pueden sumar varias posiciones."""
    texto = texto.replace("\r\n", "\n")
    lugar, nombre = clave.split(":", 1)
    cabeza, separador, body = texto.partition("\n\n")

    if lugar == "url":
        lineas = cabeza.split("\n")
        partes = lineas[0].split(" ")
        base, _, query = partes[1].partition("?")
        partes[1] = f"{base}?{_marcar_en_pares(query, nombre)}"
        lineas[0] = " ".join(partes)
        cabeza = "\n".join(lineas)
    elif lugar == "body":
        body = _marcar_en_pares(body, nombre)
    elif lugar == "json":
        # Busca "nombre": "valor"  o  "nombre": 123
        patron = r'("%s"\s*:\s*)("(?:[^"\\]|\\.)*"|-?[0-9][0-9.eE+-]*)' % re.escape(nombre)
        encontrado = re.search(patron, body)
        if encontrado and MARCA not in encontrado.group(2):
            valor = encontrado.group(2)
            if valor.startswith('"'):
                marcado = f'"{MARCA}{valor[1:-1]}{MARCA}"'  # marca adentro de las comillas
            else:
                marcado = f"{MARCA}{valor}{MARCA}"
            body = body[:encontrado.start(2)] + marcado + body[encontrado.end(2):]

    return cabeza + separador + body


def insertar_marcas(texto, start, end):
    """Add §: envuelve con §…§ el rango [start, end) del texto (la selección del usuario
    en la caja de la request). Si la selección está vacía o es inválida, devuelve el
    texto sin tocar. Los offsets vienen del textarea del navegador."""
    texto = texto or ""
    if start is None or end is None:
        return texto
    start = max(0, min(int(start), len(texto)))
    end = max(0, min(int(end), len(texto)))
    if start >= end:
        return texto
    return texto[:start] + MARCA + texto[start:end] + MARCA + texto[end:]


def marcar_todos(texto):
    """Auto §: marca de una todos los parámetros detectados (valores de la URL, del
    body de formulario y del JSON de primer nivel). Las marcas que ya había se mantienen."""
    for clave in detectar_parametros(texto):
        texto = marcar(texto, clave)
    return texto


# ---------- Interfaz ----------

class Fuzzer:
    def __init__(self):
        self.corriendo = False
        self.detener = False
        self.respuestas = {}  # n -> texto de la respuesta, para verla al clickear
        # Payload sets estilo Burp: un set por índice (1..N). En sniper/battering se usa
        # el set 1; en pitchfork/cluster, uno por posición. Cada set es "list" o "numbers".
        self.payload_sets = {1: {"tipo": "list", "texto": "", "desde": 1, "hasta": 100, "paso": 1}}
        self.set_actual = 1
        self._cargando = False  # True mientras se vuelca un set al editor (no re-guardar)

        # Barra de arriba: sub-pestañas (como Burp: Positions / Payloads / Options) y,
        # a la derecha, los botones del ataque (Start attack / Stop) + el progreso.
        with ui.row().classes("w-full items-center justify-between no-wrap"):
            with ui.tabs().props("dense align=left no-caps").classes("text-sm") as subtabs:
                tab_pos = ui.tab("Positions")
                tab_pay = ui.tab("Payloads")
                tab_pool = ui.tab("Resource Pool")
                tab_opt = ui.tab("Options")
            with ui.row().classes("items-center gap-2 flex-none"):
                self.progreso = ui.label("").classes("text-sm text-gray-600")
                self.boton_detener = ui.button("Stop", on_click=self.pedir_detener).props("flat")
                self.boton_detener.disable()
                self.boton_iniciar = ui.button("Start attack", on_click=self.iniciar).props("color=orange")

        with ui.tab_panels(subtabs, value=tab_pos).classes("w-full"):
            with ui.tab_panel(tab_pos).classes("p-0"):
                self._panel_positions()
            with ui.tab_panel(tab_pay).classes("p-0"):
                self._panel_payloads()
            with ui.tab_panel(tab_pool).classes("p-0"):
                self._panel_pool()
            with ui.tab_panel(tab_opt).classes("p-0"):
                self._panel_options()

        # ----- Resultados (siempre visibles, abajo) -----
        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="n",
            pagination={"rowsPerPage": 25, "sortBy": "n"},
        ).classes("w-full cursor-pointer").props("dense flat bordered")
        self.tabla.on("rowClick", lambda e: self.ver_respuesta(e.args[1]["n"]))

        # Ventana para ver la respuesta completa de un resultado
        with ui.dialog() as self.dialogo, ui.card().classes("w-full max-w-5xl"):
            self.dialogo_titulo = ui.label("").classes("text-lg")
            self.dialogo_caja = caja_texto(editable=False, filas=28)
            ui.button("Close", on_click=self.dialogo.close)

        self.al_cambiar_modo()

    # ----- Sub-pestaña Positions (marcar posiciones estilo Burp) -----

    def _panel_positions(self):
        with ui.column().classes("w-full gap-1 p-2"):
            with ui.row().classes("w-full items-center gap-2"):
                self.modo = ui.select(intruder.MODOS, value="sniper", label="Attack type",
                                      on_change=self.al_cambiar_modo).classes("w-56")
                self.ayuda_modo = ui.label("").classes("text-sm text-gray-500")
            ui.label("Payload Positions").classes("text-sm font-bold text-orange-700")
            ui.label(f"Select text in the request and click Add {MARCA} to mark a position. "
                     f"Clear {MARCA} removes them; Auto {MARCA} marks the usual parameters.").classes(
                "text-xs text-gray-500")
            with ui.row().classes("w-full no-wrap items-start gap-2"):
                self.caja_plantilla = caja_texto("Request (template)", filas=18)
                self.caja_plantilla.classes("plantilla-intruder grow")
                with ui.column().classes("flex-none w-24 gap-1"):
                    ui.button(f"Add {MARCA}", on_click=self.add_marca).props("outline size=sm").classes("w-full")
                    ui.button(f"Clear {MARCA}", on_click=self.limpiar_marcas).props("outline size=sm").classes("w-full")
                    ui.button(f"Auto {MARCA}", on_click=self.auto_marcar).props("outline size=sm").classes("w-full")
                    ui.button("Refresh", on_click=self.refrescar).props("outline size=sm").classes("w-full")
                    self.marcas = ui.label("").classes("text-xs text-gray-600 pt-1")
            self.caja_plantilla.on_value_change(self.contar_marcas)

    # ----- Sub-pestaña Payloads -----

    def _panel_payloads(self):
        with ui.column().classes("w-full gap-2 p-2"):
            # Payload Sets (como Burp): elegir qué set editar, su tipo y ver los contadores.
            ui.label("Payload Sets").classes("text-sm font-bold text-orange-700")
            with ui.row().classes("w-full items-center gap-4"):
                self.sel_set = ui.select({1: "1"}, value=1, label="Payload set",
                                         on_change=self.al_cambiar_set).classes("w-28")
                self.sel_tipo = ui.select({"list": "Simple list", "numbers": "Numbers"},
                                          value="list", label="Payload type",
                                          on_change=self.al_cambiar_tipo).classes("w-40")
                self.lbl_count = ui.label("Payload count: 0").classes("text-sm text-gray-600")
                self.lbl_reqs = ui.label("Request count: 0").classes("text-sm text-gray-600")

            # Payload Options [Simple list]: la caja + utilidades (incluye cargar de archivo).
            self.cont_lista = ui.column().classes("w-full gap-2")
            with self.cont_lista:
                ui.label("Payload Options [Simple list]").classes("text-sm font-bold text-orange-700")
                self.caja_valores = caja_texto("Payloads (one per line)", filas=10)
                self.caja_valores.on_value_change(self.al_editar_payloads)
                with ui.row().classes("items-center gap-2"):
                    self._boton_cargar_archivo()
                    # Las wordlists que vienen con mirador (las mismas de Discovery)
                    with ui.button("Load bundled list", icon="list").props("outline size=sm"):
                        with ui.menu():
                            for ruta, nombre in LISTAS_INCLUIDAS:
                                ui.menu_item(nombre, on_click=lambda _, r=ruta, n=nombre:
                                             self._cargar_lista_incluida(r, n))
                    ui.button("Clear", on_click=self.limpiar_payloads).props("outline size=sm")
                    ui.button("Deduplicate", on_click=self.deduplicar).props("outline size=sm")
                    self.caja_add = ui.input(placeholder="Add a new item").props("dense outlined").classes("w-48")
                    ui.button("Add", on_click=self.agregar_item).props("outline size=sm")

            # Payload Options [Numbers]: rango desde/hasta/paso (oculto hasta elegir el tipo).
            self.cont_numeros = ui.column().classes("w-full gap-2")
            with self.cont_numeros:
                ui.label("Payload Options [Numbers]").classes("text-sm font-bold text-orange-700")
                with ui.row().classes("items-center gap-2"):
                    self.num_desde = ui.number("From", value=1, step=1).classes("w-28")
                    self.num_hasta = ui.number("To", value=100, step=1).classes("w-28")
                    self.num_paso = ui.number("Step", value=1, step=1).classes("w-24")
                    for c in (self.num_desde, self.num_hasta, self.num_paso):
                        c.on_value_change(self.al_editar_numeros)
            self.cont_numeros.set_visibility(False)

            with ui.row().classes("items-center gap-4"):
                self.codificar = ui.checkbox("URL-encode payloads", value=True)

    # ----- Sub-pestaña Resource Pool (concurrencia / throttling, estilo Burp) -----

    def _panel_pool(self):
        with ui.column().classes("w-full gap-2 p-2"):
            ui.label("Resource Pool").classes("text-sm font-bold text-orange-700")
            ui.label("How many requests run at the same time, and an optional rate limit. "
                     "Lower them to respect a program's rules.").classes("text-xs text-gray-500")
            with ui.row().classes("items-center gap-4"):
                self.concurrencia = ui.number("Concurrent requests", value=10, min=1, max=50,
                                              step=1).classes("w-56")
                self.rps = ui.number("Max per second (0 = no limit)", value=0, min=0,
                                     step=1).classes("w-56")

    # ----- Sub-pestaña Options (Grep - Match / Extract, estilo Burp) -----

    def _panel_options(self):
        with ui.column().classes("w-full gap-2 p-2"):
            with ui.row().classes("w-full items-center gap-3"):
                ui.label("Grep - Match").classes("text-sm font-bold text-orange-700")
                self.chk_sensible = ui.checkbox("Case sensitive", value=False)
            ui.label("Flag responses that contain these strings (one per line). Each one adds a "
                     "✓/✗ column in the results.").classes("text-xs text-gray-500")
            self.caja_match = caja_texto("Match strings (one per line)", filas=5)
            ui.label("Grep - Extract").classes("text-sm font-bold text-orange-700 pt-2")
            ui.label("Extract text from each response with a regex (one per line). Shows the first "
                     "capture group, or the whole match. Each one adds a column.").classes(
                "text-xs text-gray-500")
            self.caja_extract = caja_texto("Extract regexes (one per line)", filas=5)

    def _boton_cargar_archivo(self):
        """Botón "Load from file" con file picker en JS puro (sin roundtrip WebSocket, igual
        que el Comparer): input file oculto + botón que lo dispara y manda el texto por evento."""
        ui.html('''
        <input type="file" id="fi-intruder" style="display:none" accept="*/*"
          onchange="var f=this.files[0];if(!f)return;var r=new FileReader();
            r.onload=function(e){emitEvent('file_intruder',{n:f.name,c:e.target.result})};
            r.readAsText(f);this.value=''">
        <button onclick="document.getElementById('fi-intruder').click()"
          class="q-btn q-btn--outline q-btn--rectangle q-btn--actionable q-focusable q-hoverable"
          style="padding:4px 10px;font-size:13px;border:1px solid currentColor;border-radius:4px">
          <span class="q-btn__content row items-center no-wrap">
            <i class="material-icons" style="font-size:1.1em;margin-right:4px">folder_open</i>Load from file
          </span>
        </button>''', sanitize=False)
        ui.on('file_intruder', lambda e: self._archivo_cargado(e.args))

    def _cargar_lista_incluida(self, ruta, nombre):
        """Carga una de las wordlists que vienen con mirador como si fuera un archivo."""
        palabras = descubrir.cargar_lista_incluida(ruta)
        self._archivo_cargado({"n": nombre, "c": "\n".join(palabras)})

    def _archivo_cargado(self, args):
        """Llega el contenido del archivo elegido: pasa el set a "Simple list" y lo carga."""
        contenido = args.get("c", "") if isinstance(args, dict) else ""
        nombre = args.get("n", "file") if isinstance(args, dict) else "file"
        self.sel_tipo.value = "list"   # dispara al_cambiar_tipo (muestra la caja)
        self.caja_valores.value = contenido
        self.al_editar_payloads()
        n = len([v for v in contenido.splitlines() if v != ""])
        ui.notify(f"Loaded {n} payloads from '{nombre}'")

    # ----- Acciones de Payloads (sets, tipos, utilidades) -----

    def al_cambiar_set(self, evento):
        """Cambió el "Payload set": se vuelca ese set al editor (el anterior ya se fue
        guardando solo en cada edición)."""
        if evento.value is None:
            return
        self.set_actual = evento.value
        self._cargar_set_en_editor()
        self.actualizar_contadores()

    def al_cambiar_tipo(self, *_):
        if self._cargando:
            return
        self.payload_sets[self.set_actual]["tipo"] = self.sel_tipo.value
        self._toggle_tipo()
        self.actualizar_contadores()

    def al_editar_payloads(self, *_):
        if self._cargando:
            return
        self.payload_sets[self.set_actual]["texto"] = self.caja_valores.value or ""
        self.actualizar_contadores()

    def al_editar_numeros(self, *_):
        if self._cargando:
            return
        s = self.payload_sets[self.set_actual]
        s["desde"], s["hasta"], s["paso"] = self.num_desde.value, self.num_hasta.value, self.num_paso.value
        self.actualizar_contadores()

    def _cargar_set_en_editor(self):
        """Vuelca los datos del set elegido a los controles (sin re-guardar mientras tanto)."""
        s = self.payload_sets.get(self.set_actual, {})
        self._cargando = True
        self.sel_tipo.value = s.get("tipo", "list")
        self.caja_valores.value = s.get("texto", "")
        self.num_desde.value = s.get("desde", 1)
        self.num_hasta.value = s.get("hasta", 100)
        self.num_paso.value = s.get("paso", 1)
        self._cargando = False
        self._toggle_tipo()

    def _toggle_tipo(self):
        es_num = self.sel_tipo.value == "numbers"
        self.cont_numeros.set_visibility(es_num)
        self.cont_lista.set_visibility(not es_num)

    def actualizar_sets(self):
        """Ajusta la cantidad de payload sets según el modo y las posiciones: 1 en
        sniper/battering, uno por posición en pitchfork/cluster. Conserva lo ya cargado."""
        posiciones = (self.caja_plantilla.value or "").count(MARCA) // 2
        n = max(1, posiciones) if self.modo.value in intruder.MODOS_VARIAS_LISTAS else 1
        for i in range(1, n + 1):
            self.payload_sets.setdefault(i, {"tipo": "list", "texto": "", "desde": 1, "hasta": 100, "paso": 1})
        opciones = {i: str(i) for i in range(1, n + 1)}
        valor = self.set_actual if self.set_actual in opciones else 1
        self.set_actual = valor
        self.sel_set.set_options(opciones, value=valor)
        self._cargar_set_en_editor()
        self.actualizar_contadores()

    def valores_de_set(self, i):
        """Lista de payloads de un set (resuelve "numbers" a su rango)."""
        s = self.payload_sets.get(i)
        if not s:
            return []
        if s["tipo"] == "numbers":
            return intruder.generar_numeros(s["desde"], s["hasta"], s["paso"])
        return [v for v in (s["texto"] or "").splitlines() if v != ""]

    def listas_para_ataque(self, posiciones):
        """Arma las listas de valores que espera intruder.generar según el modo."""
        if self.modo.value in intruder.MODOS_VARIAS_LISTAS:
            return [self.valores_de_set(i + 1) for i in range(max(1, posiciones))]
        return [self.valores_de_set(1)]

    def actualizar_contadores(self):
        posiciones = (self.caja_plantilla.value or "").count(MARCA) // 2
        self.lbl_count.text = f"Payload count: {len(self.valores_de_set(self.set_actual))}"
        total = intruder.estimar_peticiones(self.modo.value, posiciones, self.listas_para_ataque(posiciones))
        self.lbl_reqs.text = f"Request count: {total}"

    def limpiar_payloads(self):
        self.caja_valores.value = ""
        self.al_editar_payloads()

    def deduplicar(self):
        """Saca duplicados de la lista manteniendo el orden (como Burp)."""
        vistos, salida = set(), []
        for linea in (self.caja_valores.value or "").splitlines():
            if linea not in vistos:
                vistos.add(linea)
                salida.append(linea)
        self.caja_valores.value = "\n".join(salida)
        self.al_editar_payloads()

    def agregar_item(self):
        """Agrega una línea nueva a la lista (campo "Add a new item")."""
        nuevo = (self.caja_add.value or "").strip()
        if not nuevo:
            return
        actual = self.caja_valores.value or ""
        self.caja_valores.value = (actual + "\n" + nuevo) if actual else nuevo
        self.caja_add.value = ""
        self.al_editar_payloads()

    # ----- Acciones de Positions -----

    def cargar(self, texto):
        """Recibe una petición desde el Historial o el detalle."""
        self.caja_plantilla.value = texto
        self.contar_marcas()

    def cargar_con_payloads(self, texto, payloads, modo="sniper"):
        """Como cargar(), pero además deja el modo y el payload set 1 puestos (lo usa
        "Set up test in Intruder" de Issues). No arranca el ataque."""
        self.caja_plantilla.value = texto
        if modo in intruder.MODOS:
            self.modo.value = modo
        self.payload_sets[1] = {"tipo": "list", "texto": "\n".join(payloads),
                                "desde": 1, "hasta": 100, "paso": 1}
        self.set_actual = 1
        self.contar_marcas()      # recalcula posiciones y, con al_cambiar_modo, los sets
        self.sel_set.value = 1
        self._cargar_set_en_editor()
        self.actualizar_contadores()

    async def add_marca(self):
        """Add §: envuelve con § el texto que el usuario seleccionó en la request (como Burp).
        Lee la selección del textarea del navegador (selectionStart/End)."""
        sel = await ui.run_javascript(
            "const t=document.querySelector('.plantilla-intruder textarea');"
            "return t ? {s:t.selectionStart, e:t.selectionEnd, v:t.value} : null;",
            timeout=3.0)
        if not sel or sel.get("s") is None or sel["s"] == sel["e"]:
            ui.notify(f"Select the text to mark, then click Add {MARCA}.", type="warning")
            return
        base = sel.get("v") or (self.caja_plantilla.value or "")
        self.caja_plantilla.value = insertar_marcas(base, sel["s"], sel["e"])
        self.contar_marcas()

    def auto_marcar(self):
        """Auto §: marca de una todos los parámetros detectados (URL, formulario, JSON)."""
        texto = self.caja_plantilla.value or ""
        nuevo = marcar_todos(texto)
        if nuevo == texto:
            ui.notify("No parameters detected to auto-mark.", type="warning")
            return
        self.caja_plantilla.value = nuevo
        self.contar_marcas()

    def refrescar(self):
        """Refresh: vuelve a contar las posiciones del texto actual."""
        self.contar_marcas()

    def limpiar_marcas(self):
        self.caja_plantilla.value = (self.caja_plantilla.value or "").replace(MARCA, "")
        self.contar_marcas()

    def contar_marcas(self, *_):
        n = (self.caja_plantilla.value or "").count(MARCA)
        if n % 2 == 0 and n > 0:
            self.marcas.text = f"{n // 2} position(s)"
        elif n == 0:
            self.marcas.text = "no positions"
        else:
            self.marcas.text = f"⚠ {n} marks (they must come in pairs)"
        self.al_cambiar_modo()

    def al_cambiar_modo(self, *_):
        textos = {
            "sniper": "One payload at a time in each position (the others keep their original value).",
            "battering": "The same payload in every position at once.",
            "pitchfork": "One list per position; they advance in parallel (1st with 1st, 2nd with 2nd...).",
            "cluster": "One list per position; tries every combination.",
        }
        self.ayuda_modo.text = textos.get(self.modo.value, "")
        # El modo/las posiciones cambian cuántos payload sets hay (uno por posición en
        # pitchfork/cluster), así que se recalculan.
        self.actualizar_sets()

    def pedir_detener(self):
        self.detener = True

    def ver_respuesta(self, n):
        self.dialogo_titulo.text = f"Result #{n}"
        self.dialogo_caja.value = self.respuestas.get(n, "")
        self.dialogo.open()

    async def iniciar(self):
        if self.corriendo:
            return
        plantilla = self.caja_plantilla.value or ""
        # Aviso de seguridad: si la URL de la plantilla está fuera de scope, se confirma
        if not await confirmar_fuera_scope(plantilla):
            return
        codificar = (lambda v: quote(v, safe="")) if self.codificar.value else None
        posiciones = plantilla.count(MARCA) // 2
        try:
            trozos, tandas, total = intruder.generar(
                plantilla, self.modo.value, self.listas_para_ataque(posiciones), codificar)
        except ValueError as error:
            ui.notify(str(error), type="warning")
            return

        # Grep - Match / Extract (Options): se arman columnas dinámicas, una por término/regex.
        terminos = [t for t in (self.caja_match.value or "").splitlines() if t.strip()]
        patrones = [p for p in (self.caja_extract.value or "").splitlines() if p.strip()]
        sensible = self.chk_sensible.value
        columnas = list(COLUMNAS)
        for i, t in enumerate(terminos):
            columnas.append({"name": f"m{i}", "label": f"Match: {t[:20]}", "field": f"m{i}", "align": "center"})
        for i, p in enumerate(patrones):
            columnas.append({"name": f"x{i}", "label": f"Extract: {p[:20]}", "field": f"x{i}",
                             "align": "left", "classes": "ellipsis", "style": "max-width: 220px"})
        self.tabla.columns = columnas

        self.corriendo, self.detener = True, False
        self.boton_iniciar.disable()
        self.boton_detener.enable()
        self.respuestas = {}
        self.tabla.rows = []
        self.tabla.update()

        # Resource Pool: cuántas peticiones van en paralelo + límite opcional por segundo.
        # El semáforo frena cuántas están "en el aire" a la vez; la pausa entre lanzamientos
        # respeta el máximo por segundo. La tabla ordena por # así que el orden de llegada da igual.
        concurrencia = max(1, min(int(self.concurrencia.value or 1), 50))
        rps = self.rps.value or 0
        pausa_lanzar = (1.0 / rps) if rps > 0 else 0
        semaforo = asyncio.Semaphore(concurrencia)
        total_tandas = len(tandas)
        self._hechas = 0

        async def correr(n, posicion, valores):
            async with semaforo:
                if self.detener:
                    return
                texto = intruder.texto_de(trozos, valores)
                etiqueta = "original" if n == 0 else ", ".join(valores)
                r = await http_crudo.enviar(texto, "fuzzer")
                if "error" in r:
                    fila = {"n": n, "posicion": posicion, "valor": etiqueta,
                            "status": "ERROR", "largo": 0, "milis": 0}
                    self.respuestas[n] = r["error"]
                else:
                    fila = {"n": n, "posicion": posicion, "valor": etiqueta,
                            "status": r["status"], "largo": r["largo"], "milis": r["milis"]}
                    self.respuestas[n] = r["texto"]
                    # Grep sobre la respuesta: llena las columnas dinámicas
                    coincidencias = intruder.grep_match(r["texto"], terminos, sensible)
                    extraidos = intruder.grep_extract(r["texto"], patrones)
                    for i, t in enumerate(terminos):
                        fila[f"m{i}"] = "✓" if coincidencias.get(t) else ""
                    for i, p in enumerate(patrones):
                        fila[f"x{i}"] = extraidos.get(p, "")
                self.tabla.rows.append(fila)
                self._hechas += 1
                self.progreso.text = f"{self._hechas}/{total_tandas}..."
                self.tabla.update()

        try:
            tareas = []
            for n, (posicion, valores) in enumerate(tandas):
                if self.detener:
                    break
                tareas.append(asyncio.create_task(correr(n, posicion, valores)))
                if pausa_lanzar:
                    await asyncio.sleep(pausa_lanzar)
            # Espera a que terminen todas las que se lanzaron (las frenadas salen solas)
            await asyncio.gather(*tareas, return_exceptions=True)
        finally:
            self.corriendo = False
            self.boton_iniciar.enable()
            self.boton_detener.disable()
            estado = "stopped" if self.detener else "finished"
            self.progreso.text = f"{estado}: {len(self.tabla.rows)} results"
