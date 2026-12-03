# Inspector de Intercept (como el de Burp): reparte todo lo que lleva la petición en
# categorías (atributos, query, body, cookies y headers), con los valores decodificados.
# Lee el texto de la caja Raw, así que también muestra lo que vas editando.

import html
import json
from urllib.parse import parse_qsl, quote, unquote_plus

from nicegui import ui

ESTILO = """
.inspector .q-expansion-item { border-bottom: 1px solid #eee; }
.inspector table { width: 100%; border-collapse: collapse; font-size: 12px; table-layout: fixed; }
.inspector th { text-align: left; color: #757575; font-weight: 500; padding: 2px 6px; }
.inspector td { padding: 2px 6px; vertical-align: top; font-family: ui-monospace, monospace;
                word-break: break-all; border-top: 1px solid #f3f3f3; }
.inspector td.nombre { color: #1a237e; width: 38%; }
.inspector td.valor { color: #c2410c; }
.inspector .vacio { color: #9e9e9e; font-size: 12px; padding: 4px 6px; }
.inspector tr.editable { cursor: pointer; }
.inspector tr.editable:hover td { background: #fff3e0; }
"""

# (clave, título) en el mismo orden que Burp
SECCIONES = [
    ("atributos", "Request attributes"),
    ("query", "Request query parameters"),
    ("body", "Request body parameters"),
    ("cookies", "Request cookies"),
    ("headers", "Request headers"),
]


def _pares_url(texto):
    """'a=1&b=%20x' -> [('a', '1'), ('b', ' x')]. No falla con texto roto."""
    try:
        return parse_qsl(texto, keep_blank_values=True)
    except ValueError:
        return []


def _parametros_body(body, content_type):
    body = body.strip()
    if not body:
        return []
    if "json" in content_type or body.startswith(("{", "[")):
        try:
            datos = json.loads(body)
        except ValueError:
            datos = None
        if isinstance(datos, dict):
            # Los valores que no son texto se muestran como JSON (números, listas, objetos...)
            return [(k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
                    for k, v in datos.items()]
        if datos is not None:
            return []
    if "x-www-form-urlencoded" in content_type or ("=" in body and "\n" not in body and " " not in body):
        return _pares_url(body)
    return []


def secciones(texto):
    """Lee la caja Raw (formato Burp) y devuelve {clave: [(nombre, valor), ...]}.
    Es tolerante: si algo está mal escrito, simplemente no aparece."""
    resultado = {clave: [] for clave, _ in SECCIONES}
    texto = (texto or "").replace("\r\n", "\n")
    if not texto.strip():
        return resultado
    cabeza, _, body = texto.partition("\n\n")
    lineas = cabeza.split("\n")

    primera = lineas[0].split()
    if primera:
        resultado["atributos"].append(("Method", primera[0]))
    if len(primera) >= 2:
        ruta, _, query = primera[1].partition("?")
        resultado["atributos"].append(("Path", unquote_plus(ruta)))
        resultado["query"] = _pares_url(query)
    if len(primera) >= 3:
        resultado["atributos"].append(("Protocol", primera[2]))

    content_type = ""
    for linea in lineas[1:]:
        nombre, dos_puntos, valor = linea.partition(":")
        if not dos_puntos or not nombre.strip():
            continue
        nombre, valor = nombre.strip(), valor.strip()
        resultado["headers"].append((nombre, valor))
        if nombre.lower() == "cookie":
            for cookie in valor.split(";"):
                if cookie.strip():
                    n, _, v = cookie.strip().partition("=")
                    resultado["cookies"].append((n, unquote_plus(v)))
        elif nombre.lower() == "content-type":
            content_type = valor.lower()

    resultado["body"] = _parametros_body(body, content_type)
    return resultado


# ----- Editar desde el Inspector -----
# Como en Burp: elegís un parámetro, cambiás nombre o valor (ya decodificados) y se
# reescribe la petición en Raw. Lo que no tocaste queda exactamente como estaba.

# Para query, body de formulario y cookies: se codifica lo que rompería el formato
# (espacios, & = ; # ? % + y no-ASCII); lo demás queda legible
SEGUROS_URL = "-._~!$'()*,/:@"


def _codificar(texto):
    return quote(texto, safe=SEGUROS_URL)


def _cambiar_par(crudo, indice, nombre, valor, separador="&"):
    """Cambia el par número `indice` de 'a=1&b=2' (mismo orden que muestra el Inspector).
    Si el nombre o el valor no cambiaron, quedan con su codificación original."""
    piezas = crudo.split(separador)
    n = -1
    for k, pieza in enumerate(piezas):
        if not pieza.strip():
            continue  # parse_qsl salta las vacías: así los números coinciden
        n += 1
        if n != indice:
            continue
        espacio = pieza[:len(pieza) - len(pieza.lstrip())]  # el " " de "; b=2" en cookies
        viejo_n, igual, viejo_v = pieza.strip().partition("=")
        nuevo_n = viejo_n if unquote_plus(viejo_n) == nombre else _codificar(nombre)
        nuevo_v = viejo_v if unquote_plus(viejo_v) == valor else _codificar(valor)
        piezas[k] = f"{espacio}{nuevo_n}={nuevo_v}" if (igual or valor) else f"{espacio}{nuevo_n}"
        break
    return separador.join(piezas)


def _lineas_header(lineas):
    """Índices de las líneas que son headers (las mismas que lista el Inspector)."""
    return [k for k, linea in enumerate(lineas[1:], start=1)
            if linea.partition(":")[1] and linea.partition(":")[0].strip()]


def aplicar(texto, clave, indice, nombre, valor):
    """Devuelve la petición (texto de Raw) con el parámetro `indice` de la sección
    `clave` cambiado a nombre/valor. Si no lo encuentra, devuelve el texto igual."""
    texto = (texto or "").replace("\r\n", "\n")
    cabeza, sep, body = texto.partition("\n\n")
    lineas = cabeza.split("\n")
    # Un salto de línea en un valor partiría la petición en dos
    nombre = nombre.replace("\n", " ").strip() if clave != "body" else nombre
    valor = valor.replace("\n", " ") if clave != "body" else valor
    if clave != "atributos" and not nombre.strip():
        return texto  # sin nombre no hay parámetro (ni header) que escribir

    if clave == "atributos":
        partes = lineas[0].split(" ")
        if indice == 0 and partes:
            partes[0] = valor.strip()
        elif indice == 1 and len(partes) >= 2:
            ruta, interrogacion, query = partes[1].partition("?")
            if unquote_plus(ruta) != valor:
                ruta = quote(valor.strip(), safe=SEGUROS_URL + "&=+;%")
            partes[1] = ruta + interrogacion + query
        elif indice == 2 and len(partes) >= 3:
            partes[2] = valor.strip()
        lineas[0] = " ".join(partes)

    elif clave == "query":
        partes = lineas[0].split(" ")
        if len(partes) >= 2:
            ruta, _, query = partes[1].partition("?")
            partes[1] = f"{ruta}?{_cambiar_par(query, indice, nombre, valor)}"
            lineas[0] = " ".join(partes)

    elif clave == "headers":
        cuales = _lineas_header(lineas)
        if indice < len(cuales):
            lineas[cuales[indice]] = f"{nombre}: {valor.strip()}"

    elif clave == "cookies":
        n = indice
        for k in _lineas_header(lineas):
            nombre_h, _, crudo = lineas[k].partition(":")
            if nombre_h.strip().lower() != "cookie":
                continue
            cuantas = len([c for c in crudo.split(";") if c.strip()])
            if n < cuantas:
                lineas[k] = f"{nombre_h}:{_cambiar_par(crudo, n, nombre, valor, ';')}"
                break
            n -= cuantas

    elif clave == "body":
        content_type = next((v.strip().lower() for n, v in secciones(texto)["headers"]
                             if n.lower() == "content-type"), "")
        body = _body_cambiado(body, content_type, indice, nombre, valor)

    return "\n".join(lineas) + sep + body


def _body_cambiado(body, content_type, indice, nombre, valor):
    limpio = body.strip()
    if "json" in content_type or limpio.startswith(("{", "[")):
        try:
            datos = json.loads(limpio)
        except ValueError:
            datos = None
        if isinstance(datos, dict):
            if indice >= len(datos):
                return body
            viejo = list(datos)[indice]
            if isinstance(datos[viejo], str):
                nuevo = valor
            else:
                # Era número, lista, true... : si escribiste JSON válido queda de ese tipo
                try:
                    nuevo = json.loads(valor)
                except ValueError:
                    nuevo = valor
            # Se rearma en el mismo orden, cambiando solo esa clave
            datos = {(nombre if k == viejo else k): (nuevo if k == viejo else v)
                     for k, v in datos.items()}
            return json.dumps(datos, ensure_ascii=False)
        if datos is not None:
            return body
    return _cambiar_par(limpio, indice, nombre, valor)


def agregar(texto, clave, nombre, valor):
    """Agrega un parámetro NUEVO a la sección `clave` (query, body, cookies o headers)
    y devuelve la petición (texto de Raw). Como en Burp: escribís nombre y valor y se
    suma al final. Para 'atributos' no aplica (método/ruta/protocolo ya existen)."""
    texto = (texto or "").replace("\r\n", "\n")
    cabeza, sep, body = texto.partition("\n\n")
    lineas = cabeza.split("\n")
    nombre = nombre.replace("\n", " ").strip() if clave != "body" else nombre.strip()
    if not nombre:
        return texto

    if clave == "query":
        partes = lineas[0].split(" ")
        if len(partes) >= 2:
            ruta, _, query = partes[1].partition("?")
            nuevo = f"{_codificar(nombre)}={_codificar(valor)}"
            query = f"{query}&{nuevo}" if query else nuevo
            partes[1] = f"{ruta}?{query}"
            lineas[0] = " ".join(partes)

    elif clave == "headers":
        lineas.append(f"{nombre}: {valor.strip()}")

    elif clave == "cookies":
        nuevo = f"{_codificar(nombre)}={_codificar(valor)}"
        for k in _lineas_header(lineas):  # si ya hay un header Cookie, se suma ahí
            nombre_h, dos_puntos, crudo = lineas[k].partition(":")
            if nombre_h.strip().lower() == "cookie":
                lineas[k] = (f"{nombre_h}:{crudo.rstrip()}; {nuevo}"
                             if crudo.strip() else f"{nombre_h}: {nuevo}")
                break
        else:  # no había Cookie: se crea uno
            lineas.append(f"Cookie: {nuevo}")

    elif clave == "body":
        content_type = next((v.strip().lower() for n, v in secciones(texto)["headers"]
                             if n.lower() == "content-type"), "")
        body = _body_agregado(body, content_type, nombre, valor)
        if body and not sep:  # si no había body, hace falta la línea en blanco
            sep = "\n\n"

    return "\n".join(lineas) + sep + body


def _body_agregado(body, content_type, nombre, valor):
    limpio = body.strip()
    if "json" in content_type or limpio.startswith(("{", "[")):
        try:
            datos = json.loads(limpio) if limpio else {}
        except ValueError:
            datos = None
        if isinstance(datos, dict):
            # Si escribís un valor JSON válido (1, true, [..]) queda con ese tipo; si no, texto
            try:
                datos[nombre] = json.loads(valor)
            except ValueError:
                datos[nombre] = valor
            return json.dumps(datos, ensure_ascii=False)
        if datos is not None:
            return body  # era una lista u otra cosa: no la tocamos
    nuevo = f"{_codificar(nombre)}={_codificar(valor)}"
    return f"{body.rstrip()}&{nuevo}" if limpio else nuevo


def tabla_html(pares, evento=None, clave=""):
    """Tabla Name / Value. Todo se escapa: son datos del sitio, no de confianza.
    Con `evento`, cada fila avisa al hacerle clic (para editarla). En el JS solo van
    la sección y el número de fila, nunca datos del sitio."""
    if not pares:
        return '<div class="vacio">(none)</div>'
    filas = []
    for i, (n, v) in enumerate(pares):
        clic = (f' class="editable" title="Click to edit"'
                f' onclick="emitEvent(\'{evento}\', {{clave: \'{clave}\', indice: {i}}})"'
                if evento else "")
        filas.append(f'<tr{clic}><td class="nombre">{html.escape(n)}</td>'
                     f'<td class="valor">{html.escape(v)}</td></tr>')
    return f"<table><tr><th>Name</th><th>Value</th></tr>{''.join(filas)}</table>"


class Inspector:
    """Panel con una sección desplegable por categoría y su cantidad al lado.
    Con `al_editar`, hacer clic en una fila abre un cuadro para cambiarla, y
    al_editar(texto_nuevo) recibe la petición ya cambiada (para ponerla en Raw)."""

    def __init__(self, al_editar=None):
        ui.add_css(ESTILO)
        self.ultimo = None  # último texto mostrado: para no redibujar si no cambió
        self.partes = {}
        self.al_editar = al_editar
        self.evento = None
        if al_editar:
            # Nombre único por si hay más de un Inspector en la página
            self.evento = f"inspector-editar-{id(self)}"
            ui.on(self.evento, lambda e: self.abrir_edicion(e.args["clave"], e.args["indice"]))
            self.armar_dialogo()
        with ui.card().classes("w-full inspector").props("flat bordered"):
            ui.label("Inspector").classes("text-base font-bold")
            for clave, titulo in SECCIONES:
                with ui.expansion().classes("w-full").props("dense") as expansion:
                    with expansion.add_slot("header"):
                        with ui.row().classes("w-full items-center no-wrap"):
                            ui.label(titulo).classes("text-sm")
                            ui.space()
                            cuenta = ui.badge("0", color="grey-4", text_color="black")
                    contenido = ui.html("", sanitize=False).classes("w-full")
                    # Con edición activada, cada sección (menos atributos) deja sumar uno nuevo
                    if al_editar and clave != "atributos":
                        ui.button("+ Add", on_click=lambda c=clave: self.abrir_agregar(c)).props(
                            "flat dense no-caps size=sm color=orange").classes("mt-1")
                self.partes[clave] = (cuenta, contenido)

    def mostrar(self, texto):
        if texto == self.ultimo:
            return
        self.ultimo = texto
        for clave, pares in secciones(texto).items():
            cuenta, contenido = self.partes[clave]
            cuenta.text = str(len(pares))
            contenido.set_content(tabla_html(pares, self.evento, clave))

    # ----- Cuadro para editar un parámetro -----

    def armar_dialogo(self):
        self.editando = None  # (clave, indice) de la fila abierta
        with ui.dialog() as self.dialogo, ui.card().classes("w-[32rem]"):
            self.titulo_dialogo = ui.label("").classes("text-base font-bold")
            self.campo_nombre = ui.input("Name").classes("w-full").props("dense outlined")
            self.campo_valor = ui.textarea("Value (decoded)").classes("w-full").props(
                "dense outlined autogrow")
            ui.label("It is encoded again when applied, like in Burp.").classes(
                "text-xs text-gray-500")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=self.dialogo.close).props("flat")
                ui.button("Apply changes", on_click=self.aplicar_edicion).props("color=orange")

    def abrir_edicion(self, clave, indice):
        pares = secciones(self.ultimo)[clave]
        if indice >= len(pares):
            return  # la petición cambió mientras tanto
        nombre, valor = pares[indice]
        self.editando = (clave, indice)
        self.titulo_dialogo.text = dict(SECCIONES)[clave]
        self.campo_nombre.value = nombre
        # En atributos (método, ruta, protocolo) el nombre es fijo
        self.campo_nombre.set_enabled(clave != "atributos")
        self.campo_valor.value = valor
        self.dialogo.open()

    def abrir_agregar(self, clave):
        """Abre el mismo cuadro pero en blanco, para sumar un parámetro nuevo."""
        self.editando = (clave, None)  # indice None = modo agregar
        self.titulo_dialogo.text = f"Add to {dict(SECCIONES)[clave]}"
        self.campo_nombre.value = ""
        self.campo_nombre.set_enabled(True)
        self.campo_valor.value = ""
        self.dialogo.open()

    def aplicar_edicion(self):
        clave, indice = self.editando
        nombre, valor = self.campo_nombre.value or "", self.campo_valor.value or ""
        if indice is None:
            nuevo = agregar(self.ultimo, clave, nombre, valor)
        else:
            nuevo = aplicar(self.ultimo, clave, indice, nombre, valor)
        self.dialogo.close()
        if nuevo != self.ultimo:
            self.al_editar(nuevo)
