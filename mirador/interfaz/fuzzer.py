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

from mirador.interfaz import http_crudo, intruder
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

        # Barra de arriba: sub-pestañas (como Burp: Positions / Payloads / Options) y,
        # a la derecha, los botones del ataque (Start attack / Stop) + el progreso.
        with ui.row().classes("w-full items-center justify-between no-wrap"):
            with ui.tabs().props("dense align=left no-caps").classes("text-sm") as subtabs:
                tab_pos = ui.tab("Positions")
                tab_pay = ui.tab("Payloads")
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
            with ui.tab_panel(tab_opt).classes("p-0"):
                ui.label("Coming soon: Grep - Match / Extract, redirections, etc.").classes(
                    "text-sm text-gray-500 p-2")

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
            ui.label("Payloads").classes("text-sm font-bold text-orange-700")
            self.caja_valores = caja_texto("Payloads (one per line)", filas=10)
            self.caja_valores2 = caja_texto("Payloads for position 2 (one per line)", filas=10)
            self.caja_valores2.set_visibility(False)
            with ui.row().classes("items-center gap-4"):
                self.codificar = ui.checkbox("URL-encode payloads", value=True)
                self.rps = ui.number("Max per second (0 = no limit)", value=0, min=0, step=1).classes("w-56")

    # ----- Acciones de Positions -----

    def cargar(self, texto):
        """Recibe una petición desde el Historial o el detalle."""
        self.caja_plantilla.value = texto
        self.contar_marcas()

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
        varias = self.modo.value in intruder.MODOS_VARIAS_LISTAS
        posiciones = (self.caja_plantilla.value or "").count(MARCA) // 2
        # La 2ª caja de valores solo se muestra en pitchfork/cluster con 2+ posiciones
        self.caja_valores2.set_visibility(varias and posiciones >= 2)
        textos = {
            "sniper": "One payload at a time in each position (the others keep their original value).",
            "battering": "The same payload in every position at once.",
            "pitchfork": "One list per position; they advance in parallel (1st with 1st, 2nd with 2nd...).",
            "cluster": "One list per position; tries every combination.",
        }
        self.ayuda_modo.text = textos.get(self.modo.value, "")

    def pedir_detener(self):
        self.detener = True

    def ver_respuesta(self, n):
        self.dialogo_titulo.text = f"Result #{n}"
        self.dialogo_caja.value = self.respuestas.get(n, "")
        self.dialogo.open()

    def _listas(self, posiciones):
        """Arma las listas de valores según el modo (una o varias)."""
        v1 = [v for v in (self.caja_valores.value or "").splitlines() if v != ""]
        if self.modo.value in intruder.MODOS_VARIAS_LISTAS and posiciones >= 2:
            v2 = [v for v in (self.caja_valores2.value or "").splitlines() if v != ""]
            # pitchfork/cluster con N posiciones: la 1ª lista vale para la 1ª, la 2ª para el resto
            return [v1] + [v2] * (posiciones - 1)
        if self.modo.value in intruder.MODOS_VARIAS_LISTAS:
            return [v1]  # una sola posición
        return [v1]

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
            trozos, tandas, total = intruder.generar(plantilla, self.modo.value, self._listas(posiciones), codificar)
        except ValueError as error:
            ui.notify(str(error), type="warning")
            return

        self.corriendo, self.detener = True, False
        self.boton_iniciar.disable()
        self.boton_detener.enable()
        self.respuestas = {}
        self.tabla.rows = []
        self.tabla.update()
        # Máx. por segundo -> pausa mínima entre envíos
        rps = self.rps.value or 0
        pausa = (1.0 / rps) if rps > 0 else 0

        try:
            for n, (posicion, valores) in enumerate(tandas):
                if self.detener:
                    break
                inicio = asyncio.get_event_loop().time()
                self.progreso.text = f"{n}/{total}..."
                texto = intruder.texto_de(trozos, valores)
                etiqueta = "original" if n == 0 else ", ".join(valores)
                r = await http_crudo.enviar(texto, "fuzzer")

                if "error" in r:
                    fila = {"n": n, "posicion": posicion, "valor": etiqueta, "status": "ERROR", "largo": 0, "milis": 0}
                    self.respuestas[n] = r["error"]
                else:
                    fila = {"n": n, "posicion": posicion, "valor": etiqueta,
                            "status": r["status"], "largo": r["largo"], "milis": r["milis"]}
                    self.respuestas[n] = r["texto"]
                self.tabla.rows.append(fila)
                self.tabla.update()

                if pausa:
                    resto = pausa - (asyncio.get_event_loop().time() - inicio)
                    if resto > 0:
                        await asyncio.sleep(resto)
        finally:
            self.corriendo = False
            self.boton_iniciar.enable()
            self.boton_detener.disable()
            estado = "stopped" if self.detener else "finished"
            self.progreso.text = f"{estado}: {len(self.tabla.rows)} results"
