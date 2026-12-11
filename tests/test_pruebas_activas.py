# Tests de las pruebas ACTIVAS (fase 2): arman la variante y confirman el open redirect.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_pruebas_activas -v

import unittest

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


if __name__ == "__main__":
    unittest.main()
