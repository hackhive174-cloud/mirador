# Tests de las posiciones del Intruder (marcar §): Add § por selección (insertar_marcas),
# Auto § (marcar_todos) y los ayudantes marcar / detectar_parametros. Sin red ni pantalla.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_posiciones -v

import unittest

from mirador.interfaz import fuzzer

M = fuzzer.MARCA


class TestInsertarMarcas(unittest.TestCase):
    def test_envuelve_la_seleccion(self):
        # "GET /image?filename=31.jpg" -> marcar "31.jpg" (desde el índice 20 al 26)
        texto = "GET /image?filename=31.jpg HTTP/1.1"
        s = texto.index("31.jpg")
        e = s + len("31.jpg")
        self.assertEqual(fuzzer.insertar_marcas(texto, s, e),
                         f"GET /image?filename={M}31.jpg{M} HTTP/1.1")

    def test_seleccion_vacia_no_cambia_nada(self):
        texto = "GET /a HTTP/1.1"
        self.assertEqual(fuzzer.insertar_marcas(texto, 4, 4), texto)

    def test_start_mayor_que_end_no_cambia_nada(self):
        texto = "GET /a HTTP/1.1"
        self.assertEqual(fuzzer.insertar_marcas(texto, 6, 4), texto)

    def test_offsets_fuera_de_rango_se_recortan(self):
        texto = "abc"
        self.assertEqual(fuzzer.insertar_marcas(texto, 0, 999), f"{M}abc{M}")

    def test_none_no_rompe(self):
        self.assertEqual(fuzzer.insertar_marcas("abc", None, 2), "abc")

    def test_se_pueden_sumar_dos_posiciones(self):
        texto = "a=1&b=2"
        # marca "1"
        p1 = fuzzer.insertar_marcas(texto, 2, 3)
        self.assertEqual(p1, f"a={M}1{M}&b=2")
        # ahora marca "2" en el texto ya marcado (corrido por las 2 §)
        s = p1.index("2", p1.index("b="))
        p2 = fuzzer.insertar_marcas(p1, s, s + 1)
        self.assertEqual(p2, f"a={M}1{M}&b={M}2{M}")


class TestMarcarTodos(unittest.TestCase):
    def test_marca_los_parametros_de_la_url(self):
        texto = "GET /buscar?q=hola&pagina=1 HTTP/1.1\nHost: x\n\n"
        marcado = fuzzer.marcar_todos(texto)
        self.assertIn(f"q={M}hola{M}", marcado)
        self.assertIn(f"pagina={M}1{M}", marcado)

    def test_marca_los_parametros_del_body_de_formulario(self):
        texto = "POST /login HTTP/1.1\nHost: x\n\nusuario=admin&clave=1234"
        marcado = fuzzer.marcar_todos(texto)
        self.assertIn(f"usuario={M}admin{M}", marcado)
        self.assertIn(f"clave={M}1234{M}", marcado)

    def test_marca_los_valores_del_json(self):
        texto = 'POST /api HTTP/1.1\nHost: x\n\n{"nombre": "ana", "edad": 30}'
        marcado = fuzzer.marcar_todos(texto)
        self.assertIn(f'"{M}ana{M}"', marcado)
        self.assertIn(f'{M}30{M}', marcado)

    def test_sin_parametros_devuelve_igual(self):
        texto = "GET / HTTP/1.1\nHost: x\n\n"
        self.assertEqual(fuzzer.marcar_todos(texto), texto)


class TestDetectarParametros(unittest.TestCase):
    def test_detecta_url_body_y_json_por_separado(self):
        url = fuzzer.detectar_parametros("GET /x?a=1 HTTP/1.1\n\n")
        self.assertIn("url:a", url)
        form = fuzzer.detectar_parametros("POST /x HTTP/1.1\n\nb=2")
        self.assertIn("body:b", form)
        js = fuzzer.detectar_parametros('POST /x HTTP/1.1\n\n{"c": 3}')
        self.assertIn("json:c", js)


if __name__ == "__main__":
    unittest.main()
