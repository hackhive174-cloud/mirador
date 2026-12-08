# Vista "Pretty" de Intercept (como la de Burp): la misma petición que la pestaña Raw,
# pero con colores, números de línea y el body JSON con sangría.
# Es solo para leer: se edita en Raw.

import html
import json
import re

# Colores parecidos a los de Burp
ESTILO = """
.pretty { font-family: ui-monospace, monospace; font-size: 12px; line-height: 1.45;
          border: 1px solid #ddd; border-radius: 4px; padding: 6px 0;
          max-height: 560px; overflow: auto; color: #111; background: white; }
.pretty .l { display: flex; }
.pretty .n { flex: none; width: 3em; padding-right: .8em; text-align: right;
             color: #9e9e9e; user-select: none; }
.pretty .t { flex: 1; white-space: pre-wrap; word-break: break-all; }
.pretty .m { color: #000; font-weight: bold; }
.pretty .v { color: #757575; }
.pretty .h { color: #1a237e; font-weight: 600; }
.pretty .k { color: #1a237e; }
.pretty .s { color: #c2410c; }
.pretty .x { color: #6a1b9a; }
"""


def _span(clase, texto):
    return f'<span class="{clase}">{html.escape(texto)}</span>'


def _pares(texto, separador):
    """'a=1&b=2' -> nombres en azul y valores en naranja (sirve para query, form y cookies)."""
    trozos = []
    for i, par in enumerate(texto.split(separador)):
        if i:
            trozos.append(html.escape(separador))
        nombre, igual, valor = par.partition("=")
        trozos.append(_span("k", nombre) + (html.escape(igual) + _span("s", valor) if igual else ""))
    return "".join(trozos)


def _primera_linea(linea):
    partes = linea.split(" ")
    if len(partes) < 2:
        return html.escape(linea)
    metodo, destino, resto = partes[0], partes[1], " ".join(partes[2:])
    ruta, pregunta, query = destino.partition("?")
    salida = _span("m", metodo) + " " + html.escape(ruta)
    if pregunta:
        salida += "?" + _pares(query, "&")
    if resto:
        salida += " " + _span("v", resto)
    return salida


def _header(linea):
    nombre, dos_puntos, valor = linea.partition(":")
    if not dos_puntos:
        return html.escape(linea)
    valor_limpio = valor.lstrip()
    espacio = valor[: len(valor) - len(valor_limpio)]
    if nombre.strip().lower() == "cookie":
        pintado = _pares(valor_limpio, "; ")
    else:
        pintado = html.escape(valor_limpio)
    return _span("h", nombre) + ":" + html.escape(espacio) + pintado


# Claves y textos de un JSON ya formateado: "clave": ... y "texto"
_JSON = re.compile(r'("(?:[^"\\]|\\.)*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)')


def _json(texto):
    salida, ultimo = [], 0
    for m in _JSON.finditer(texto):
        salida.append(html.escape(texto[ultimo:m.start()]))
        if m.group(1):
            clase = "k" if m.group(2) else "s"
            salida.append(_span(clase, m.group(1)) + html.escape(m.group(2) or ""))
        else:
            salida.append(_span("x", m.group(0)))
        ultimo = m.end()
    salida.append(html.escape(texto[ultimo:]))
    return "".join(salida)


def _body(body, content_type):
    """Devuelve una lista de líneas ya en HTML."""
    if not body:
        return []
    try:
        datos = json.loads(body)
    except ValueError:
        datos = None
    if isinstance(datos, (dict, list)):
        return _json(json.dumps(datos, indent=2, ensure_ascii=False)).split("\n")
    parece_form = "=" in body and "\n" not in body.strip() and " " not in body.strip()
    if "x-www-form-urlencoded" in content_type or parece_form:
        return [_pares(body, "&")]
    return [html.escape(linea) for linea in body.split("\n")]


def a_html(texto):
    """Pasa el texto de la caja Raw (formato Burp) a HTML con colores y números de línea.
    Todo lo que viene de la petición se escapa: es contenido del sitio, no de confianza."""
    texto = (texto or "").replace("\r\n", "\n")
    if not texto.strip():
        return '<div class="pretty"></div>'
    cabeza, _, body = texto.partition("\n\n")
    lineas_cabeza = cabeza.split("\n")
    content_type = ""
    for linea in lineas_cabeza[1:]:
        if linea.lower().startswith("content-type:"):
            content_type = linea.split(":", 1)[1].strip().lower()

    lineas = [_primera_linea(lineas_cabeza[0])] + [_header(l) for l in lineas_cabeza[1:]]
    lineas.append("")  # la línea vacía entre headers y body
    lineas += _body(body, content_type)
    filas = "".join(
        f'<div class="l"><span class="n">{i}</span><span class="t">{linea or " "}</span></div>'
        for i, linea in enumerate(lineas, 1)
    )
    return f'<div class="pretty">{filas}</div>'
