# Tests de los ayudantes del Repeater (vistas Hex y buscador de la respuesta).
# Se corren con el entorno de la interfaz:
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_repetidor -v

import base64
import unittest

from mirador.interfaz import http_crudo, repetidor


class TestVolcadoHex(unittest.TestCase):
    def test_vacio(self):
        self.assertEqual(repetidor.volcado_hex(""), "(empty)")

    def test_una_linea_con_offset_hex_y_ascii(self):
        linea = repetidor.volcado_hex("ABC")
        self.assertTrue(linea.startswith("00000000  "))
        self.assertIn("41 42 43", linea)   # A B C en hex
        self.assertTrue(linea.rstrip().endswith("ABC"))

    def test_no_imprimibles_van_como_punto(self):
        linea = repetidor.volcado_hex("\x00\x01")
        self.assertIn("00 01", linea)
        self.assertTrue(linea.rstrip().endswith(".."))  # ambos no imprimibles

    def test_parte_cada_16_bytes(self):
        salida = repetidor.volcado_hex("A" * 20)
        self.assertEqual(len(salida.splitlines()), 2)
        self.assertIn("00000010", salida)  # segunda línea arranca en offset 16


class TestResaltar(unittest.TestCase):
    def test_sin_termino_no_resalta_y_escapa(self):
        html_, cuenta = repetidor.resaltar("<a> & b", "")
        self.assertEqual(cuenta, 0)
        self.assertNotIn("<mark>", html_)
        self.assertIn("&lt;a&gt;", html_)   # se escapa el HTML del contenido

    def test_cuenta_y_marca_las_coincidencias(self):
        html_, cuenta = repetidor.resaltar("id=1 id=2 id=3", "id")
        self.assertEqual(cuenta, 3)
        self.assertEqual(html_.count("<mark>"), 3)

    def test_es_insensible_a_mayusculas(self):
        _, cuenta = repetidor.resaltar("Error ERROR error", "error")
        self.assertEqual(cuenta, 3)

    def test_el_termino_marcado_tambien_se_escapa(self):
        html_, cuenta = repetidor.resaltar("busca <script> aca", "<script>")
        self.assertEqual(cuenta, 1)
        self.assertIn("<mark>&lt;script&gt;</mark>", html_)


class TestEstiloLegible(unittest.TestCase):
    """El Raw/Hex se ve sobre fondo blanco: tiene que fijar el color del texto,
    o en modo oscuro quedaría blanco sobre blanco (invisible). Regresión."""

    def test_estilo_pre_fija_color_y_fondo(self):
        self.assertIn("background:white", repetidor.ESTILO_PRE)
        self.assertIn("color:#111", repetidor.ESTILO_PRE)

    def test_el_raw_envuelve_el_texto_con_ese_estilo(self):
        bloque = repetidor._pre("hola")
        self.assertIn("color:#111", bloque)
        self.assertIn("hola", bloque)


class TestRenderHtml(unittest.TestCase):
    def test_imagen_se_dibuja_como_img_en_base64(self):
        contenido = b"\x89PNG\r\n\x1a\n datos de la imagen"
        html_ = repetidor.render_html("image/png", contenido, "[binary content: 24 bytes, not shown]")
        self.assertIn("<img ", html_)
        self.assertIn("data:image/png;base64,", html_)
        self.assertIn(base64.b64encode(contenido).decode("ascii"), html_)
        self.assertNotIn("<iframe", html_)

    def test_imagen_ignora_parametros_del_content_type(self):
        html_ = repetidor.render_html("image/jpeg; charset=binary", b"\xff\xd8\xff", "")
        self.assertIn("data:image/jpeg;base64,", html_)

    def test_binario_no_imagen_avisa_sin_dibujar(self):
        html_ = repetidor.render_html("application/pdf", b"%PDF-1.4", "[binary content: 8 bytes, not shown]")
        self.assertIn("nothing to render", html_)
        self.assertNotIn("<img", html_)
        self.assertNotIn("<iframe", html_)

    def test_html_va_en_iframe_aislado(self):
        html_ = repetidor.render_html("text/html", b"<h1>hola</h1>", "<h1>hola</h1>")
        self.assertIn("<iframe sandbox=''", html_)
        self.assertIn("&lt;h1&gt;", html_)   # el body va escapado en srcdoc

    def test_body_vacio_avisa(self):
        html_ = repetidor.render_html("text/html", b"", "")
        self.assertIn("no body to render", html_)


class TestUnirCookies(unittest.TestCase):
    def test_varias_cookies_se_juntan_en_una(self):
        # Como manda el navegador por HTTP/2: dos headers 'cookie' separados.
        headers = [("host", "x"), ("cookie", "Admin=false"),
                   ("cookie", "session=abc"), ("accept", "*/*")]
        self.assertEqual(http_crudo.unir_cookies(headers), [
            ("host", "x"), ("cookie", "Admin=false; session=abc"), ("accept", "*/*")])

    def test_mantiene_el_orden_y_la_posicion_de_la_primera(self):
        headers = [("cookie", "a=1"), ("x-test", "1"), ("cookie", "b=2")]
        self.assertEqual(http_crudo.unir_cookies(headers), [
            ("cookie", "a=1; b=2"), ("x-test", "1")])

    def test_una_sola_cookie_queda_igual(self):
        headers = [("cookie", "a=1"), ("accept", "*/*")]
        self.assertEqual(http_crudo.unir_cookies(headers), headers)

    def test_sin_cookies_queda_igual(self):
        headers = [("host", "x"), ("accept", "*/*")]
        self.assertEqual(http_crudo.unir_cookies(headers), headers)

    def test_no_es_sensible_a_mayusculas(self):
        headers = [("Cookie", "a=1"), ("cookie", "b=2")]
        self.assertEqual(http_crudo.unir_cookies(headers), [("Cookie", "a=1; b=2")])


if __name__ == "__main__":
    unittest.main()
