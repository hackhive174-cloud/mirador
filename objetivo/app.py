# Servidor objetivo de prueba: un sitio chiquito y local para probar mirador
# sin tocar internet ni sitios reales.
# Escucha solo en 127.0.0.1. Las claves son de mentira, a propósito.

from flask import Flask, jsonify, make_response, redirect, render_template_string, request

app = Flask(__name__)

# Usuario de prueba para el login
USUARIO = "admin"
CLAVE = "admin123"
# Valor fijo de la cookie de sesión: así es fácil reconocerla en el Historial
SESION_VALIDA = "sesion-de-prueba-123"


PAGINA_INICIO = """<!doctype html>
<meta charset="utf-8">
<title>objetivo</title>
<h1>objetivo — servidor de prueba de mirador</h1>
<ul>
  <li><a href="/login">/login</a> — formulario (usuario <b>admin</b>, clave <b>admin123</b>)</li>
  <li><a href="/reflejar?q=hola&pagina=1">/reflejar?q=hola&amp;pagina=1</a> — devuelve los parámetros</li>
  <li><a href="/headers">/headers</a> — devuelve los headers que llegaron</li>
  <li><a href="/cookies">/cookies</a> — setea cookies y muestra las que llegaron</li>
  <li><a href="/ir?next=/reflejar">/ir?next=/reflejar</a> — redirige a "next" (open redirect A PROPÓSITO)</li>
  <li><a href="/ir-seguro?next=/reflejar">/ir-seguro?next=/reflejar</a> — redirige solo a rutas locales</li>
</ul>
"""

PAGINA_LOGIN = """<!doctype html>
<meta charset="utf-8">
<title>login</title>
<h1>Login</h1>
{% if error %}<p style="color:red">{{ error }}</p>{% endif %}
<form method="post" action="/login">
  <label>Usuario <input name="usuario" value="{{ usuario }}"></label><br>
  <label>Clave <input name="clave" type="password"></label><br>
  <button type="submit">Entrar</button>
</form>
"""

PAGINA_BIENVENIDA = """<!doctype html>
<meta charset="utf-8">
<title>bienvenido</title>
<h1>Bienvenido, {{ usuario }}</h1>
<p>Login correcto. Te dejé la cookie <code>sesion</code>.</p>
<p><a href="/cookies">Ver cookies</a> · <a href="/">Inicio</a></p>
"""


@app.get("/")
def inicio():
    return PAGINA_INICIO


@app.route("/login", methods=["GET", "POST"])
def login():
    # GET: muestra el formulario vacío
    if request.method == "GET":
        return render_template_string(PAGINA_LOGIN, error=None, usuario="")

    # POST: revisa usuario y clave del formulario
    usuario = request.form.get("usuario", "")
    clave = request.form.get("clave", "")
    if usuario == USUARIO and clave == CLAVE:
        resp = make_response(render_template_string(PAGINA_BIENVENIDA, usuario=usuario))
        resp.set_cookie("sesion", SESION_VALIDA, httponly=True, samesite="Lax")
        return resp

    # Clave mala: 401 y el formulario otra vez (render_template_string escapa el usuario)
    html = render_template_string(PAGINA_LOGIN, error="Usuario o clave incorrectos", usuario=usuario)
    return html, 401


@app.route("/reflejar", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def reflejar():
    # Devuelve en JSON todo lo que vino en la URL (y el body, si hay).
    # El body se lee ANTES que el formulario: si no, leer el formulario lo consume.
    # getlist() para no perder parámetros repetidos (?a=1&a=2)
    body = request.get_data(as_text=True)
    return jsonify({
        "metodo": request.method,
        "url": request.url,
        "parametros": {k: request.args.getlist(k) for k in request.args},
        "formulario": {k: request.form.getlist(k) for k in request.form},
        "body": body,
    })


@app.route("/headers", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def headers():
    # Devuelve los headers tal como los recibió el servidor
    return jsonify({"metodo": request.method, "headers": dict(request.headers)})


@app.get("/cookies")
def cookies():
    # Muestra las cookies que mandó el navegador y setea unas nuevas:
    # - 3 fijas, con distintos atributos (para ver Set-Cookie en el Historial)
    # - una más por cada parámetro de la URL: /cookies?color=rojo setea color=rojo
    resp = jsonify({
        "cookies_recibidas": request.cookies,
        "cookies_seteadas": ["visitas", "preferencia", "rastreo"] + list(request.args),
    })
    # Contador de visitas: si la cookie no es un número, arranca de nuevo
    anterior = request.cookies.get("visitas", "0")
    visitas = int(anterior) + 1 if anterior.isdigit() else 1
    resp.set_cookie("visitas", str(visitas))
    resp.set_cookie("preferencia", "oscuro", max_age=3600, samesite="Lax")
    resp.set_cookie("rastreo", "abc123", httponly=True, samesite="Strict", path="/")
    for nombre, valor in request.args.items():
        resp.set_cookie(nombre, valor)
    return resp


@app.get("/panel/")
def panel():
    # Un "directorio" para probar Discovery: /panel redirige (308) a /panel/,
    # y adentro hay /panel/config. No está enlazado desde ninguna página.
    return "<!doctype html><title>panel</title><h1>Panel interno</h1>"


@app.get("/panel/config")
def panel_config():
    return jsonify({"debug": True, "version": "1.0"})


@app.get("/ir")
def ir():
    # Open redirect A PROPÓSITO (para probar Issues > Test this): redirige a lo que
    # venga en ?next=, aunque sea otro sitio.
    return redirect(request.args.get("next", "/"))


@app.get("/ir-seguro")
def ir_seguro():
    # La versión bien hecha: solo acepta rutas locales ("/algo", no "//otro" ni "https://").
    destino = request.args.get("next", "/")
    if not destino.startswith("/") or destino.startswith("//"):
        destino = "/"
    return redirect(destino)


@app.get("/salir")
def salir():
    # Borra la cookie de sesión
    resp = redirect("/login")
    resp.delete_cookie("sesion")
    return resp
