# Tests del fingerprint de tecnología (Discovery > Technologies). Sin red ni pantalla.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_tecnologia -v

import json
import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db
from mirador.interfaz import tecnologia

HTML = ["Content-Type", "text/html; charset=utf-8"]


def pet(url="https://s.com/", headers=(), body=None):
    return {"url": url, "resp_headers": json.dumps([list(h) for h in headers]), "resp_body": body}


def tecs(p):
    """Tecnologías de una petición, ya juntadas como en la pestaña (gana la que trae versión)."""
    filas = next(iter(tecnologia.huellas_por_host([p]).values()), [])
    return {h["tecnologia"]: h for h in filas}


class TestHuellas(unittest.TestCase):
    def test_server_y_powered_by_con_version(self):
        t = tecs(pet(headers=[("Server", "Apache/2.4.41 (Ubuntu)"), ("X-Powered-By", "PHP/7.4.3")]))
        self.assertEqual(t["Apache HTTP Server"]["version"], "2.4.41")
        self.assertEqual(t["PHP"]["version"], "7.4.3")
        self.assertEqual(t["PHP"]["categoria"], "Language")
        self.assertNotIn("Ubuntu", t)  # lo que no conoce no se inventa

    def test_server_sin_version(self):
        t = tecs(pet(headers=[("Server", "cloudflare"), ("CF-RAY", "8a1b-EZE")]))
        self.assertEqual(t["Cloudflare"]["version"], "")

    def test_werkzeug_del_objetivo_local(self):
        t = tecs(pet(headers=[("Server", "Werkzeug/3.0.1 Python/3.10.11")]))
        self.assertEqual((t["Werkzeug"]["version"], t["Python"]["version"]), ("3.0.1", "3.10.11"))

    def test_headers_de_version_y_cookies(self):
        t = tecs(pet(headers=[("X-AspNet-Version", "4.0.30319"),
                              ("Set-Cookie", "ASP.NET_SessionId=abc; path=/"),
                              ("Set-Cookie", "laravel_session=x; HttpOnly"),
                              ("Set-Cookie", "wordpress_logged_in_123=x")]))
        self.assertEqual(t["ASP.NET"]["version"], "4.0.30319")
        self.assertIn("Laravel", t)
        self.assertIn("WordPress", t)

    def test_cookie_generica_no_dice_nada(self):
        self.assertEqual(tecs(pet(headers=[("Set-Cookie", "XSRF-TOKEN=x")])), {})

    def test_html(self):
        body = (b'<meta name="generator" content="WordPress 6.4.2">'
                b'<script src="/wp-includes/js/jquery/jquery-3.7.1.min.js"></script>'
                b'<script id="__NEXT_DATA__">{}</script>')
        t = tecs(pet(headers=[HTML], body=body))
        self.assertEqual(t["WordPress"]["version"], "6.4.2")  # /wp-includes/ + el generator
        self.assertEqual(t["jQuery"]["version"], "3.7.1")
        self.assertIn("Next.js", t)
        gen = [h for h in tecnologia.huellas_de_peticion(pet(headers=[HTML], body=body))
               if h["categoria"] == "Generator"][0]
        self.assertEqual((gen["tecnologia"], gen["version"]), ("WordPress", "6.4.2"))

    def test_body_no_html_no_se_mira(self):
        body = b'{"x": "/wp-content/uploads"}'
        self.assertEqual(tecs(pet(headers=[["Content-Type", "application/json"]], body=body)), {})

    def test_datos_rotos_no_explotan(self):
        self.assertEqual(tecnologia.huellas_de_peticion({"url": "x", "resp_headers": "no-json",
                                                         "resp_body": None}), [])
        self.assertEqual(tecnologia.huellas_de_peticion({}), [])


class TestPorHost(unittest.TestCase):
    def test_junta_por_host_y_se_queda_con_la_version(self):
        peticiones = [
            pet("https://a.com/1", [("Server", "nginx")]),
            pet("https://a.com/2", [("Server", "nginx/1.18.0")]),
            pet("https://a.com/3", [("Server", "nginx/1.18.0")]),
            pet("https://b.com/", [("X-Powered-By", "Express")]),
            pet("no-es-url", [("Server", "nginx/1.0")]),
        ]
        r = tecnologia.huellas_por_host(peticiones)
        self.assertEqual(list(r), ["a.com", "b.com"])
        nginx = r["a.com"][0]
        self.assertEqual((nginx["tecnologia"], nginx["version"], nginx["veces"]), ("nginx", "1.18.0", 3))
        self.assertIn("1.18.0", nginx["evidencia"])
        self.assertEqual(r["b.com"][0]["tecnologia"], "Express")

    def test_varias_versiones_se_muestran(self):
        r = tecnologia.huellas_por_host([pet("https://a.com/", [("Server", "nginx/1.18.0")]),
                                         pet("https://a.com/x", [("Server", "nginx/1.20.1")])])
        self.assertEqual(r["a.com"][0]["version"], "1.18.0, 1.20.1")

    def test_filtro_scope(self):
        r = tecnologia.huellas_por_host(
            [pet("https://a.com/", [("Server", "nginx/1")]), pet("https://b.com/", [("Server", "nginx/1")])],
            en_scope=lambda url: "a.com" in url)
        self.assertEqual(list(r), ["a.com"])


class TestDesdeLaBase(unittest.TestCase):
    def test_respuestas_para_huellas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            con = db.conectar(Path(carpeta) / "p.db")
            idp = db.guardar_peticion(con, "GET", "https://a.com/", [], None)
            db.guardar_respuesta(con, idp, 200, [HTML, ["Server", "nginx/1.18.0"]],
                                 b"<script src='/wp-content/x.js'></script>" + b"x" * 300_000)
            db.guardar_peticion(con, "GET", "https://sin-respuesta.com/", [], None)  # sin status
            filas = db.respuestas_para_huellas(con)
            self.assertEqual(len(filas), 1)
            self.assertEqual(len(filas[0]["resp_body"]), 200_000)  # cortado en la base
            r = tecnologia.huellas_por_host(filas)
            self.assertEqual({h["tecnologia"] for h in r["a.com"]}, {"nginx", "WordPress"})
            con.close()


if __name__ == "__main__":
    unittest.main()
