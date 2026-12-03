# Tests de los ayudantes del Repeater (vistas Hex y buscador de la respuesta).
# Se corren con el entorno de la interfaz:
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_repetidor -v

import unittest

from mirador.interfaz import repetidor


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


if __name__ == "__main__":
    unittest.main()
