# Tests de las pruebas ACTIVAS (fase 2): arman la variante y confirman el open redirect.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_pruebas_activas -v

import asyncio
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from mirador.interfaz import http_crudo, pruebas_activas as pa

FORM = "application/x-www-form-urlencoded"


class TestPrepararOpenRedirect(unittest.TestCase):
    def test_param_en_query(self):
        p = pa.preparar("open-redirect-candidate", "GET", "https://s.com/login?next=/home")
        self.assertIsNotNone(p)
        self.assertIn(pa.CANARIO, p.url)
        self.assertEqual(p.clase, "open-redirect-candidate")

    def test_conserva_los_otros_params(self):
        p = pa.preparar("open-redirect-candidate", "GET",
                        "https://s.com/login?lang=es&next=/home")
        self.assertIn("lang=es", p.url)

    def test_param_en_body_urlencoded(self):
        headers = [("Content-Type", FORM)]
        p = pa.preparar("open-redirect-candidate", "POST", "https://s.com/go",
                        headers, "x=1&redirect=/panel")
        self.assertIsNotNone(p)
        self.assertIn(pa.CANARIO, p.body)
        self.assertNotIn(pa.CANARIO, p.url)  # el body cambia, la URL no

    def test_sin_param_de_redir_devuelve_none(self):
        p = pa.preparar("open-redirect-candidate", "GET", "https://s.com/x?foo=bar")
        self.assertIsNone(p)

    def test_clase_sin_prueba_devuelve_none(self):
        # CSRF/privilege/mass-assignment NO se prueban solos (cambian datos)
        for clase in ("csrf-candidate", "privilege-param", "mass-assignment-hint", "idor-candidate"):
            self.assertIsNone(pa.preparar(clase, "GET", "https://s.com/x?next=/a"))

    def test_texto_es_parseable_por_http_crudo(self):
        # La variante tiene que poder enviarse: http_crudo.parsear no debe fallar
        headers = [("Cookie", "session=abc"), ("Content-Type", FORM)]
        p = pa.preparar("open-redirect-candidate", "POST", "https://s.com/go",
                        headers, "redirect=/panel")
        metodo, url, hs, body = http_crudo.parsear(p.texto)
        self.assertEqual(metodo, "POST")
        self.assertEqual(url, "https://s.com/go")
        self.assertIn(("Cookie", "session=abc"), hs)

    def test_tiene_prueba(self):
        self.assertTrue(pa.tiene_prueba("open-redirect-candidate"))
        self.assertFalse(pa.tiene_prueba("csrf-candidate"))


class TestConfirmarOpenRedirect(unittest.TestCase):
    def confirmar(self, status, headers, cuerpo=""):
        p = pa.preparar("open-redirect-candidate", "GET", "https://s.com/x?next=/a")
        return p.confirmar(status, headers, cuerpo)

    def test_302_al_centinela_confirma(self):
        ok, ev = self.confirmar(302, [("Location", pa.URL_CANARIO)])
        self.assertTrue(ok)
        self.assertIn(pa.CANARIO, ev)

    def test_protocol_relative_al_centinela_confirma(self):
        ok, _ = self.confirmar(302, [("Location", "//" + pa.CANARIO + "/x")])
        self.assertTrue(ok)

    def test_302_a_otro_host_no_confirma(self):
        ok, _ = self.confirmar(302, [("Location", "https://s.com/home")])
        self.assertFalse(ok)

    def test_200_no_confirma(self):
        ok, _ = self.confirmar(200, [])
        self.assertFalse(ok)

    def test_sin_location_no_confirma(self):
        ok, _ = self.confirmar(302, [("Server", "nginx")])
        self.assertFalse(ok)


class TestPrepararDePeticion(unittest.TestCase):
    def test_lee_una_fila_dict(self):
        pet = {
            "metodo": "GET", "url": "https://s.com/login?next=/home",
            "req_headers": '[["Cookie", "a=1"]]', "req_body": None,
        }
        p = pa.preparar_de_peticion("open-redirect-candidate", pet)
        self.assertIsNotNone(p)
        self.assertIn(pa.CANARIO, p.url)
        # los headers vienen del JSON guardado, como listas [nombre, valor]
        self.assertIn(["Cookie", "a=1"], p.headers)

    def test_body_en_bytes(self):
        pet = {
            "metodo": "POST", "url": "https://s.com/go",
            "req_headers": '[["Content-Type", "application/x-www-form-urlencoded"]]',
            "req_body": b"redirect=/panel",
        }
        p = pa.preparar_de_peticion("open-redirect-candidate", pet)
        self.assertIn(pa.CANARIO, p.body)


class TestEvaluar(unittest.TestCase):
    def setUp(self):
        self.p = pa.preparar("open-redirect-candidate", "GET", "https://s.com/x?next=/a")

    def test_confirmado(self):
        r = {"status": 302, "headers": [("Location", pa.URL_CANARIO)], "body": "", "id": 7}
        resultado, detalle = pa.evaluar(self.p, r)
        self.assertEqual(resultado, "confirmado")
        self.assertIn("#7", detalle)
        self.assertIn("next =", detalle)

    def test_no_confirmado(self):
        r = {"status": 200, "headers": [], "body": "ok"}
        self.assertEqual(pa.evaluar(self.p, r)[0], "no-confirmado")

    def test_error_de_red(self):
        resultado, detalle = pa.evaluar(self.p, {"error": "ConnectError: refused"})
        self.assertEqual(resultado, "error")
        self.assertIn("ConnectError", detalle)
        self.assertEqual(pa.evaluar(self.p, None)[0], "error")


class TestRechequeo(unittest.TestCase):
    HTML = [("Content-Type", "text/html; charset=utf-8")]

    def test_solo_get_y_sin_headers_de_body(self):
        self.assertIsNone(pa.preparar("clickjacking", "POST", "https://s.com/", [], "a=1"))
        p = pa.preparar("clickjacking", "GET", "https://s.com/",
                        [("Cookie", "s=1"), ("Content-Length", "3")])
        self.assertEqual((p.metodo, p.url, p.body), ("GET", "https://s.com/", ""))
        self.assertEqual(p.headers, [("Cookie", "s=1")])
        self.assertEqual(p.nota, pa.NOTA_RECHEQUEO)

    def test_clickjacking_sigue_o_no(self):
        p = pa.preparar("clickjacking", "GET", "https://s.com/")
        self.assertTrue(p.confirmar(200, self.HTML, "<p>hola</p>")[0])
        self.assertFalse(p.confirmar(200, self.HTML + [("X-Frame-Options", "DENY")], "")[0])
        self.assertFalse(p.confirmar(500, self.HTML, "")[0])  # no es una página 2xx

    def test_hsts_csp_y_banner(self):
        self.assertTrue(pa.preparar("missing-hsts", "GET", "https://s.com/").confirmar(200, self.HTML)[0])
        self.assertFalse(pa.preparar("missing-hsts", "GET", "https://s.com/").confirmar(
            200, self.HTML + [("Strict-Transport-Security", "max-age=31536000")])[0])
        self.assertTrue(pa.preparar("missing-csp", "GET", "https://s.com/").confirmar(200, self.HTML)[0])
        ok, ev = pa.preparar("tech-banner", "GET", "https://s.com/").confirmar(
            200, [("Server", "nginx/1.18.0")])
        self.assertTrue(ok)
        self.assertIn("nginx/1.18.0", ev)

    def test_form_sin_token_usa_la_cookie_original(self):
        p = pa.preparar("csrf-form", "GET", "https://s.com/perfil", [("Cookie", "s=1")])
        form = '<form method="post" action="/guardar"><input name="email"></form>'
        self.assertTrue(p.confirmar(200, self.HTML, form)[0])
        con_token = form.replace("<input", '<input type="hidden" name="csrf_token" value="x"><input')
        self.assertFalse(p.confirmar(200, self.HTML, con_token)[0])

    def test_clases_que_no_se_rechequean(self):
        for clase in ("cookie-flags", "cookie-samesite", "csrf-candidate"):
            self.assertFalse(pa.tiene_prueba(clase), clase)


class TestPuntaAPunta(unittest.TestCase):
    """Manda la variante de verdad (http_crudo.enviar) a un servidor local de mentira,
    con una base temporal. Sin internet: todo en 127.0.0.1."""

    def setUp(self):
        import tempfile
        from functools import partial
        from pathlib import Path
        from unittest import mock
        from mirador.guardado import db

        class Redirige(BaseHTTPRequestHandler):
            # HTTP/1.1: el servidor no corta la conexión apenas responde (en Windows ese
            # corte a veces llega antes que la respuesta y httpx da ReadError)
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                # /pagina: HTML sin headers de seguridad (para el re-chequeo)
                if self.path.startswith("/pagina"):
                    cuerpo = b"<p>hola</p>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(cuerpo)))
                    self.end_headers()
                    self.wfile.write(cuerpo)
                    return
                # /vuln redirige a lo que venga en next; /seguro siempre a /
                query = dict(parse_qsl(urlsplit(self.path).query))
                destino = query.get("next", "/") if self.path.startswith("/vuln") else "/"
                self.send_response(302)
                self.send_header("Location", destino)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Redirige)
        self.servidor.daemon_threads = True
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.servidor.server_port}"
        self.dir = tempfile.TemporaryDirectory()
        ruta = Path(self.dir.name) / "p.db"
        self.conectar_real, self.ruta = db.conectar, ruta  # guardado ANTES del parche
        # http_crudo.enviar guarda en la base: que use la temporal, no datos/mirador.db
        parche = mock.patch.object(http_crudo.db, "conectar", partial(db.conectar, ruta))
        parche.start()
        self.addCleanup(parche.stop)

    def tearDown(self):
        self.servidor.shutdown()
        self.servidor.server_close()
        self.dir.cleanup()

    def probar(self, ruta):
        p = pa.preparar("open-redirect-candidate", "GET", f"{self.base}{ruta}?next=/home")
        respuesta = asyncio.run(http_crudo.enviar(p.texto, "scanner"))
        return pa.evaluar(p, respuesta)

    def test_vulnerable_confirma_y_se_guarda_como_scanner(self):
        resultado, _ = self.probar("/vuln")
        self.assertEqual(resultado, "confirmado")
        con = self.conectar_real(self.ruta)
        try:
            fila = con.execute("SELECT origen, status FROM peticiones").fetchone()
        finally:
            con.close()
        self.assertEqual((fila["origen"], fila["status"]), ("scanner", 302))

    def test_rechequeo_clickjacking_real(self):
        p = pa.preparar("clickjacking", "GET", f"{self.base}/pagina")
        respuesta = asyncio.run(http_crudo.enviar(p.texto, "scanner"))
        self.assertEqual(pa.evaluar(p, respuesta)[0], "confirmado", respuesta.get("error"))

    def test_seguro_no_confirma(self):
        self.assertEqual(self.probar("/seguro")[0], "no-confirmado")


if __name__ == "__main__":
    unittest.main()
