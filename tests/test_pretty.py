# Tests de la vista Pretty de Intercept.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_pretty -v

import unittest

from mirador.interfaz import pretty

PETICION = (
    "POST /login?next=/home HTTP/1.1\n"
    "Host: sitio.com\n"
    "Cookie: sesion=abc; tema=oscuro\n"
    "Content-Type: application/json\n"
    "\n"
    '{"usuario": "ana", "admin": false, "edad": 30}'
)


class TestPretty(unittest.TestCase):
    def test_primera_linea(self):
        h = pretty.a_html(PETICION)
        self.assertIn('<span class="m">POST</span> /login?<span class="k">next</span>=<span class="s">/home</span>', h)
        self.assertIn('<span class="v">HTTP/1.1</span>', h)

    def test_headers_y_cookies(self):
        h = pretty.a_html(PETICION)
        self.assertIn('<span class="h">Host</span>: sitio.com', h)
        self.assertIn('<span class="k">sesion</span>=<span class="s">abc</span>; <span class="k">tema</span>', h)

    def test_json_con_sangria(self):
        h = pretty.a_html(PETICION)
        self.assertIn('<span class="k">&quot;usuario&quot;</span>: <span class="s">&quot;ana&quot;</span>', h)
        self.assertIn('<span class="x">false</span>', h)
        # 4 líneas de cabeza + vacía + 5 del JSON con sangría ({, 3 claves, })
        self.assertEqual(h.count('class="n"'), 10)

    def test_form(self):
        h = pretty.a_html("POST / HTTP/1.1\nHost: a\n\nuser=a&pass=b")
        self.assertIn('<span class="k">user</span>=<span class="s">a</span>&amp;<span class="k">pass</span>', h)

    def test_escapa_html_del_sitio(self):
        h = pretty.a_html('GET /<script>alert(1)</script> HTTP/1.1\nX-A: <img src=x onerror=alert(1)>\n\n<b>hola</b>')
        self.assertNotIn("<script", h)
        self.assertNotIn("<img", h)
        self.assertNotIn("<b>", h)
        self.assertIn("&lt;script&gt;", h)

    def test_vacio(self):
        self.assertEqual(pretty.a_html(""), '<div class="pretty"></div>')


if __name__ == "__main__":
    unittest.main()
