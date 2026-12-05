# Pestaña Comparer (Fase 4): elegir dos peticiones o respuestas y ver las diferencias
# resaltadas, como el Comparer de Burp. Compara por líneas y, dentro de una línea que
# cambió, marca los caracteres distintos.

import difflib
import html

from nicegui import ui

from mirador.guardado import db
from mirador.interfaz import http_crudo
from mirador.interfaz.comun import caja_texto

# Más líneas que esto no se comparan (el navegador se pone lento)
MAXIMO_LINEAS = 5000

QUE = {"peticion": "Request", "respuesta": "Response"}

ESTILO = """
.diff { font-family: monospace; font-size: 12px; border-collapse: collapse; width: 100%; table-layout: fixed; }
.diff td { padding: 0 6px; vertical-align: top; white-space: pre-wrap; word-break: break-all; }
.diff td.n { width: 3.5em; color: #999; text-align: right; user-select: none; }
.diff tr.igual td.t { color: #444; }
.diff td.borrada { background: #ffebee; }
.diff td.agregada { background: #e8f5e9; }
.diff td.cambiada { background: #fff8e1; }
.diff mark.menos { background: #ef9a9a; }
.diff mark.mas { background: #a5d6a7; }
"""


# ---------- Lógica (sin interfaz) ----------

def _marcar(a: str, b: str):
    """Dentro de un par de líneas distintas, marca los caracteres que cambian.
    Devuelve (html_a, html_b), con todo el texto escapado."""
    html_a, html_b = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        trozo_a, trozo_b = html.escape(a[i1:i2]), html.escape(b[j1:j2])
        if op == "equal":
            html_a.append(trozo_a)
            html_b.append(trozo_b)
        else:
            if trozo_a:
                html_a.append(f'<mark class="menos">{trozo_a}</mark>')
            if trozo_b:
                html_b.append(f'<mark class="mas">{trozo_b}</mark>')
    return "".join(html_a), "".join(html_b)


def comparar(texto_a: str, texto_b: str):
    """Devuelve (filas, resumen). Cada fila es (clase, n_a, html_a, n_b, html_b):
    clase = igual | borrada | agregada | cambiada."""
    lineas_a = texto_a.replace("\r\n", "\n").split("\n")[:MAXIMO_LINEAS]
    lineas_b = texto_b.replace("\r\n", "\n").split("\n")[:MAXIMO_LINEAS]
    filas = []
    distintas = 0
    matcher = difflib.SequenceMatcher(None, lineas_a, lineas_b, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                linea = html.escape(lineas_a[i1 + k])
                filas.append(("igual", i1 + k + 1, linea, j1 + k + 1, linea))
            continue
        bloque_a, bloque_b = lineas_a[i1:i2], lineas_b[j1:j2]
        distintas += max(len(bloque_a), len(bloque_b))
        for k in range(max(len(bloque_a), len(bloque_b))):
            a = bloque_a[k] if k < len(bloque_a) else None
            b = bloque_b[k] if k < len(bloque_b) else None
            if a is not None and b is not None:
                html_a, html_b = _marcar(a, b)
                filas.append(("cambiada", i1 + k + 1, html_a, j1 + k + 1, html_b))
            elif a is not None:
                filas.append(("borrada", i1 + k + 1, html.escape(a), "", ""))
            else:
                filas.append(("agregada", "", "", j1 + k + 1, html.escape(b)))
    if distintas == 0:
        resumen = "They are identical."
    else:
        resumen = f"{distintas} different lines (of {len(lineas_a)} in A and {len(lineas_b)} in B)."
    resumen += f"  Length: A {len(texto_a)} · B {len(texto_b)} characters."
    recortado = max(texto_a.count("\n"), texto_b.count("\n")) >= MAXIMO_LINEAS
    if recortado:
        resumen += f"  Only the first {MAXIMO_LINEAS} lines were compared."
    return filas, resumen


def a_html(filas) -> str:
    """Tabla de dos columnas (A | B). Los textos ya vienen escapados."""
    partes = ['<table class="diff">']
    for clase, n_a, html_a, n_b, html_b in filas:
        clase_a = clase if clase in ("borrada", "cambiada") else ""
        clase_b = clase if clase in ("agregada", "cambiada") else ""
        partes.append(
            f'<tr class="{clase}"><td class="n">{n_a}</td><td class="t {clase_a}">{html_a}</td>'
            f'<td class="n">{n_b}</td><td class="t {clase_b}">{html_b}</td></tr>'
        )
    partes.append("</table>")
    return "".join(partes)


def texto_de(fila, que) -> str:
    """El texto crudo de la petición o la respuesta de una fila guardada (sin recortar)."""
    if que == "respuesta":
        return http_crudo.texto_respuesta(fila)
    return http_crudo.texto_peticion(fila, recortar=False)


# ---------- Interfaz ----------

class Comparer:
    def __init__(self):
        ui.add_css(ESTILO)
        ui.label(
            "Load two requests or responses by their # from the HTTP history (or paste text), and click Compare. "
            "Also from the HTTP history: Comparer button."
        ).classes("text-sm text-gray-500")

        self.lados = {}
        with ui.grid(columns=2).classes("w-full"):
            for lado in ("A", "B"):
                with ui.column().classes("w-full"):
                    with ui.row().classes("w-full items-center"):
                        numero = ui.number(f"# for {lado}", min=1, step=1, format="%d").classes("w-28")
                        que = ui.select(QUE, value="respuesta", label="What").classes("w-36")
                        ui.button("Load", on_click=lambda l=lado: self.cargar_por_numero(l)).props("flat")
                        uid = lado.lower()
                        # El input y el botón viven en JS puro para que el navegador
                        # no bloquee el file picker (el roundtrip WebSocket rompe el user gesture)
                        ui.html(f'''
<input type="file" id="fi-{uid}" style="display:none" accept="*/*"
  onchange="var f=this.files[0];if(!f)return;var r=new FileReader();
    r.onload=function(e){{emitEvent('file_{uid}',{{n:f.name,c:e.target.result}})}};
    r.readAsText(f);this.value=''">
<button onclick="document.getElementById('fi-{uid}').click()"
  class="q-btn q-btn--flat q-btn--round q-btn--actionable q-focusable q-hoverable"
  title="Load from file" style="color:#9e9e9e;padding:7px">
  <span class="q-btn__content items-center justify-center row">
    <i class="material-icons" style="font-size:1.5em">folder_open</i>
  </span>
</button>''', sanitize=False)
                        ui.on(f'file_{uid}', lambda e, l=lado: self._cargar_archivo_js(e.args, l))
                    caja = caja_texto(lado, filas=10)
                    self.lados[lado] = {"numero": numero, "que": que, "caja": caja}

        with ui.row().classes("w-full items-center"):
            ui.button("Compare", on_click=self.comparar).props("color=orange")
            ui.button("Swap A and B", on_click=self.intercambiar).props("flat")
            self.resumen = ui.label("")
        self.resultado = ui.html("", sanitize=False).classes("w-full")

    def _cargar_archivo_js(self, args, lado):
        nombre = args.get("n", "file") if isinstance(args, dict) else "file"
        contenido = args.get("c", "") if isinstance(args, dict) else ""
        self.lados[lado]["caja"].value = contenido
        self.resultado.set_content("")
        self.resumen.text = f"{lado} loaded from '{nombre}'. Load the other side and click Compare."

    def cargar_por_numero(self, lado):
        partes = self.lados[lado]
        if not partes["numero"].value:
            ui.notify(f"Type the request # for {lado}", type="warning")
            return
        con = db.conectar()
        try:
            fila = db.obtener(con, int(partes["numero"].value))
        finally:
            con.close()
        if fila is None:
            ui.notify(f"Request #{int(partes['numero'].value)} does not exist", type="warning")
            return
        partes["caja"].value = texto_de(fila, partes["que"].value)

    def cargar(self, lado, texto, id_peticion=None, que=None):
        """Recibe un texto desde el Historial."""
        partes = self.lados[lado]
        partes["caja"].value = texto
        if id_peticion is not None:
            partes["numero"].value = id_peticion
            partes["que"].value = que
        self.resultado.set_content("")
        self.resumen.text = f"{lado} loaded. Load the other side and click Compare."

    def intercambiar(self):
        a, b = self.lados["A"], self.lados["B"]
        for campo in ("numero", "que", "caja"):
            a[campo].value, b[campo].value = b[campo].value, a[campo].value

    def comparar(self):
        texto_a = self.lados["A"]["caja"].value or ""
        texto_b = self.lados["B"]["caja"].value or ""
        if not texto_a and not texto_b:
            ui.notify("Load something in A and in B", type="warning")
            return
        filas, resumen = comparar(texto_a, texto_b)
        self.resumen.text = resumen
        self.resultado.set_content(a_html(filas))
