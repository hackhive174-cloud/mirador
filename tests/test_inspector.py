# Tests del Inspector de Intercept.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_inspector -v

import unittest

from mirador.interfaz import inspector

PETICION = (
    "GET /cart/?remove_item=afc27&_wpnonce=asd%20x HTTP/2\n"
    "Host: zsecurity.org\n"
    "Cookie: _fbp=fb.1; PHPSESSID=r15pp; moove=%7B%22a%22%7D\n"
    "User-Agent: Mozilla\n"
    "\n"
)


class TestSecciones(unittest.TestCase):
    def test_atributos(self):
        s = inspector.secciones(PETICION)
        self.assertEqual(s["atributos"], [("Method", "GET"), ("Path", "/cart/"), ("Protocol", "HTTP/2")])

    def test_query_decodificada(self):
        s = inspector.secciones(PETICION)
        self.assertEqual(s["query"], [("remove_item", "afc27"), ("_wpnonce", "asd x")])

    def test_cookies_decodificadas(self):
        s = inspector.secciones(PETICION)
        self.assertEqual(s["cookies"], [("_fbp", "fb.1"), ("PHPSESSID", "r15pp"), ("moove", '{"a"}')])

    def test_headers(self):
        s = inspector.secciones(PETICION)
        self.assertEqual([n for n, _ in s["headers"]], ["Host", "Cookie", "User-Agent"])
        self.assertEqual(s["body"], [])

    def test_body_form(self):
        s = inspector.secciones("POST /login HTTP/1.1\nContent-Type: application/x-www-form-urlencoded\n\nuser=ana&pass=a%26b")
        self.assertEqual(s["body"], [("user", "ana"), ("pass", "a&b")])

    def test_body_json(self):
        s = inspector.secciones('POST /api HTTP/1.1\nContent-Type: application/json\n\n{"id": 5, "rol": "user", "x": [1]}')
        self.assertEqual(s["body"], [("id", "5"), ("rol", "user"), ("x", "[1]")])

    def test_texto_roto_no_falla(self):
        for texto in ("", "cualquier cosa", "GET", "\n\n\n", "GET /?%zz=&&= HTTP/1.1\nsin dos puntos\n\n{roto"):
            inspector.secciones(texto)

    def test_tabla_escapa(self):
        h = inspector.tabla_html([("<b>", "<script>alert(1)</script>")])
        self.assertNotIn("<script", h)
        self.assertNotIn("<b>", h)
        self.assertIn("(none)", inspector.tabla_html([]))


class TestAplicar(unittest.TestCase):
    """Editar un parámetro desde el Inspector reescribe la petición de Raw."""

    def test_cookie_entre_varias_lineas(self):
        # Como el lab de PortSwigger: dos líneas Cookie, se cambia Admin=false
        texto = "GET /admin HTTP/2\ncookie: Admin=false\ncookie: session=abc\n\n"
        nuevo = inspector.aplicar(texto, "cookies", 0, "Admin", "true")
        self.assertEqual(nuevo, "GET /admin HTTP/2\ncookie: Admin=true\ncookie: session=abc\n\n")
        nuevo = inspector.aplicar(texto, "cookies", 1, "session", "xyz")
        self.assertIn("cookie: session=xyz", nuevo)
        self.assertIn("cookie: Admin=false", nuevo)

    def test_cookie_misma_linea_no_toca_las_demas(self):
        nuevo = inspector.aplicar(PETICION, "cookies", 1, "PHPSESSID", "otro")
        self.assertIn("Cookie: _fbp=fb.1; PHPSESSID=otro; moove=%7B%22a%22%7D", nuevo)

    def test_query_codifica_y_respeta_el_resto(self):
        nuevo = inspector.aplicar(PETICION, "query", 0, "remove_item", "a b&c")
        self.assertTrue(nuevo.startswith("GET /cart/?remove_item=a%20b%26c&_wpnonce=asd%20x HTTP/2\n"))
        self.assertEqual(inspector.secciones(nuevo)["query"][0], ("remove_item", "a b&c"))

    def test_sin_cambios_queda_igual(self):
        for clave, pares in inspector.secciones(PETICION).items():
            for i, (n, v) in enumerate(pares):
                self.assertEqual(inspector.aplicar(PETICION, clave, i, n, v), PETICION, (clave, n))

    def test_header_y_atributos(self):
        nuevo = inspector.aplicar(PETICION, "headers", 2, "User-Agent", "mirador")
        self.assertIn("\nUser-Agent: mirador\n", nuevo)
        nuevo = inspector.aplicar(PETICION, "atributos", 0, "Method", "POST")
        self.assertTrue(nuevo.startswith("POST /cart/?remove_item"))
        nuevo = inspector.aplicar(PETICION, "atributos", 1, "Path", "/admin")
        self.assertTrue(nuevo.startswith("GET /admin?remove_item=afc27"))

    def test_body_form_y_json(self):
        form = "POST /login HTTP/1.1\nContent-Type: application/x-www-form-urlencoded\n\nuser=ana&pass=a%26b"
        nuevo = inspector.aplicar(form, "body", 0, "user", "admin")
        self.assertTrue(nuevo.endswith("\n\nuser=admin&pass=a%26b"))
        js = 'POST /api HTTP/1.1\nContent-Type: application/json\n\n{"id": 5, "rol": "user"}'
        nuevo = inspector.aplicar(js, "body", 1, "rol", "admin")
        self.assertTrue(nuevo.endswith('{"id": 5, "rol": "admin"}'))
        # Un número sigue siendo número si escribís un número
        nuevo = inspector.aplicar(js, "body", 0, "id", "6")
        self.assertTrue(nuevo.endswith('{"id": 6, "rol": "user"}'))

    def test_no_rompe_la_peticion(self):
        # Un salto de línea en el valor no puede partir los headers; sin nombre no cambia nada
        nuevo = inspector.aplicar(PETICION, "headers", 0, "Host", "a\nEvil: 1")
        self.assertIn("Host: a Evil: 1\n", nuevo)
        self.assertEqual(inspector.aplicar(PETICION, "headers", 0, "", "x"), PETICION)
        self.assertEqual(inspector.aplicar(PETICION, "cookies", 99, "x", "y"), PETICION)

    def test_filas_clicables(self):
        h = inspector.tabla_html([("a", "b")], "ev-1", "cookies")
        self.assertIn("emitEvent('ev-1', {clave: 'cookies', indice: 0})", h)
        self.assertNotIn("onclick", inspector.tabla_html([("a", "b")]))


class TestAgregar(unittest.TestCase):
    def test_header_nuevo_al_final(self):
        nuevo = inspector.agregar(PETICION, "headers", "X-Test", "1")
        self.assertIn("X-Test: 1", nuevo)
        # El nuevo aparece como una fila más del Inspector
        self.assertIn(("X-Test", "1"), inspector.secciones(nuevo)["headers"])

    def test_query_nueva_se_suma(self):
        nuevo = inspector.agregar(PETICION, "query", "roleid", "1")
        self.assertIn("roleid=1", nuevo)
        self.assertIn(("roleid", "1"), inspector.secciones(nuevo)["query"])

    def test_cookie_nueva_se_suma_al_header_existente(self):
        nuevo = inspector.agregar(PETICION, "cookies", "admin", "true")
        self.assertIn("; admin=true", nuevo)
        self.assertIn(("admin", "true"), inspector.secciones(nuevo)["cookies"])

    def test_cookie_se_crea_si_no_hay(self):
        sin_cookie = "GET / HTTP/1.1\nHost: x\n\n"
        nuevo = inspector.agregar(sin_cookie, "cookies", "a", "1")
        self.assertIn("Cookie: a=1", nuevo)

    def test_body_form_agrega_parametro(self):
        form = "POST /x HTTP/1.1\nContent-Type: application/x-www-form-urlencoded\n\nuser=ana"
        nuevo = inspector.agregar(form, "body", "roleid", "1")
        self.assertTrue(nuevo.endswith("user=ana&roleid=1"))

    def test_body_json_agrega_clave_tipada(self):
        js = 'POST /x HTTP/1.1\nContent-Type: application/json\n\n{"user": "ana"}'
        nuevo = inspector.agregar(js, "body", "roleid", "1")
        # Valor JSON válido -> queda como número
        self.assertTrue(nuevo.endswith('{"user": "ana", "roleid": 1}'))

    def test_sin_nombre_no_cambia(self):
        self.assertEqual(inspector.agregar(PETICION, "headers", "", "x"), PETICION)


if __name__ == "__main__":
    unittest.main()
