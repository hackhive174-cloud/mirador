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
    {"name": "posicion", "label": "Dónde", "field": "posicion", "sortable": True, "align": "left"},
    {"name": "valor", "label": "Valores", "field": "valor", "align": "left",
     "classes": "ellipsis", "style": "max-width: 440px"},
    {"name": "status", "label": "Status", "field": "status", "sortable": True},
    {"name": "largo", "label": "Largo", "field": "largo", "sortable": True},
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


# ---------- Interfaz ----------

class Fuzzer:
    def __init__(self):
        self.corriendo = False
        self.detener = False
        self.respuestas = {}  # n -> texto de la respuesta, para verla al clickear

        ui.label(
            f"1) Cargá una petición  2) Marcá una o varias posiciones (botón, o a mano con {MARCA}valor{MARCA})  "
            "3) Elegí el modo y poné los valores  4) Iniciar"
        ).classes("text-sm text-gray-500")

        with ui.grid(columns=2).classes("w-full"):
            with ui.column().classes("w-full"):
                self.caja_plantilla = caja_texto("Petición (plantilla)", filas=16)
                with ui.row().classes("w-full items-center"):
                    self.selector = ui.select({}, label="Marcar parámetro", on_change=self.al_elegir_parametro).classes("w-56")
                    ui.button("Detectar", on_click=self.actualizar_parametros).props("flat")
                    ui.button("Limpiar marcas", on_click=self.limpiar_marcas).props("flat")
                    self.marcas = ui.label("").classes("text-sm text-gray-600")
            with ui.column().classes("w-full"):
                with ui.row().classes("w-full items-center"):
                    self.modo = ui.select(intruder.MODOS, value="sniper", label="Modo",
                                          on_change=self.al_cambiar_modo).classes("w-48")
                    self.ayuda_modo = ui.label("").classes("text-sm text-gray-500")
                self.caja_valores = caja_texto("Valores (uno por línea)", filas=10)
                self.caja_valores2 = caja_texto("Valores de la posición 2 (uno por línea)", filas=10)
                self.caja_valores2.set_visibility(False)
                with ui.row().classes("items-center"):
                    self.codificar = ui.checkbox("URL-encodear valores", value=True)
                    self.rps = ui.number("Máx. por segundo (0 = sin límite)", value=0, min=0, step=1).classes("w-56")
                with ui.row().classes("items-center"):
                    self.boton_iniciar = ui.button("Iniciar", on_click=self.iniciar).props("color=orange")
                    self.boton_detener = ui.button("Detener", on_click=self.pedir_detener).props("flat")
                    self.boton_detener.disable()
                    self.progreso = ui.label("")

        self.tabla = ui.table(
            columns=COLUMNAS, rows=[], row_key="n",
            pagination={"rowsPerPage": 25, "sortBy": "n"},
        ).classes("w-full cursor-pointer").props("dense flat bordered")
        self.tabla.on("rowClick", lambda e: self.ver_respuesta(e.args[1]["n"]))

        # Ventana para ver la respuesta completa de un resultado
        with ui.dialog() as self.dialogo, ui.card().classes("w-full max-w-5xl"):
            self.dialogo_titulo = ui.label("").classes("text-lg")
            self.dialogo_caja = caja_texto(editable=False, filas=28)
            ui.button("Cerrar", on_click=self.dialogo.close)

        self.caja_plantilla.on_value_change(self.contar_marcas)
        self.al_cambiar_modo()

    def cargar(self, texto):
        """Recibe una petición desde el Historial."""
        self.caja_plantilla.value = texto
        self.actualizar_parametros()
        self.contar_marcas()

    def actualizar_parametros(self):
        opciones = detectar_parametros(self.caja_plantilla.value or "")
        self.selector.set_options(opciones, value=None)
        if not opciones:
            ui.notify(f"No encontré parámetros. Podés marcar la posición a mano con {MARCA}valor{MARCA}.")

    def al_elegir_parametro(self, evento):
        if not evento.value:
            return
        self.caja_plantilla.value = marcar(self.caja_plantilla.value, evento.value)
        # En JSON no conviene URL-encodear; en URL y formularios sí
        self.codificar.value = not evento.value.startswith("json:")
        self.contar_marcas()

    def limpiar_marcas(self):
        self.caja_plantilla.value = (self.caja_plantilla.value or "").replace(MARCA, "")
        self.contar_marcas()

    def contar_marcas(self, *_):
        n = (self.caja_plantilla.value or "").count(MARCA)
        if n % 2 == 0 and n > 0:
            self.marcas.text = f"{n // 2} posición(es)"
        elif n == 0:
            self.marcas.text = "sin posiciones"
        else:
            self.marcas.text = f"⚠ {n} marcas (tienen que ser pares)"
        self.al_cambiar_modo()

    def al_cambiar_modo(self, *_):
        varias = self.modo.value in intruder.MODOS_VARIAS_LISTAS
        posiciones = (self.caja_plantilla.value or "").count(MARCA) // 2
        # La 2ª caja de valores solo se muestra en pitchfork/cluster con 2+ posiciones
        self.caja_valores2.set_visibility(varias and posiciones >= 2)
        textos = {
            "sniper": "Un valor por vez en cada posición (las otras quedan con su valor original).",
            "battering": "El mismo valor en todas las posiciones a la vez.",
            "pitchfork": "Una lista por posición; avanzan en paralelo (1º con 1º, 2º con 2º...).",
            "cluster": "Una lista por posición; prueba todas las combinaciones.",
        }
        self.ayuda_modo.text = textos.get(self.modo.value, "")

    def pedir_detener(self):
        self.detener = True

    def ver_respuesta(self, n):
        self.dialogo_titulo.text = f"Resultado #{n}"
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
            estado = "detenido" if self.detener else "terminado"
            self.progreso.text = f"{estado}: {len(self.tabla.rows)} resultados"
