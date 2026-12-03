# Tests de Match & Replace (mirador/motor/reglas.py), sin red ni base.
# Se corren con el entorno del motor:
#   .\.venv-motor\Scripts\python.exe -m unittest tests.test_reglas -v

import gzip
import unittest

from mitmproxy import http

from mirador.motor import reglas


def pedido(url="https://127.0.0.1:5443/headers?q=hola", body=b"", headers=None):
    """Arma una petición de mitmproxy en memoria."""
    headers = headers or {"User-Agent": "Chrome/1.0", "Accept": "*/*"}
    return http.Request.make("POST" if body else "GET", url, body, headers)


def regla(lugar, buscar, reemplazar, regex=False, id=1):
    # El motor recibe filas de la base; un dict con las mismas claves sirve igual
    return {"id": id, "lugar": lugar, "buscar": buscar, "reemplazar": reemplazar, "regex": int(regex)}


class TestHeaders(unittest.TestCase):
    def test_user_agent_con_regex(self):
        p = pedido()
        cambio = reglas.aplicar(p, [regla("header", "User-Agent: .*", "User-Agent: mirador", regex=True)])
        self.assertTrue(cambio)
        self.assertEqual(p.headers["User-Agent"], "mirador")
        self.assertEqual(p.headers["Accept"], "*/*")  # los otros quedan igual

    def test_ignora_mayusculas_en_el_nombre(self):
        # Por HTTP/2 los navegadores mandan "user-agent" en minúscula
        p = pedido(headers={"user-agent": "Chrome/1.0"})
        reglas.aplicar(p, [regla("header", "User-Agent: .*", "User-Agent: mirador", regex=True)])
        self.assertEqual(p.headers["User-Agent"], "mirador")

    def test_sin_regex_es_texto_literal(self):
        p = pedido(headers={"X-Prueba": "a.b"})
        # "." sin regex no es "cualquier caracter": "axb" no debe coincidir
        self.assertFalse(reglas.aplicar(pedido(headers={"X-Prueba": "axb"}), [regla("header", "a.b", "z")]))
        self.assertTrue(reglas.aplicar(p, [regla("header", "a.b", "z")]))
        self.assertEqual(p.headers["X-Prueba"], "z")

    def test_linea_vacia_elimina_el_header(self):
        p = pedido()
        reglas.aplicar(p, [regla("header", "Accept: */*", "")])
        self.assertNotIn("Accept", p.headers)
        self.assertIn("User-Agent", p.headers)

    def test_header_mal_escrito_se_saltea(self):
        # Sin ":" el header quedaría roto: la regla se saltea y la petición sigue igual
        p = pedido()
        self.assertFalse(reglas.aplicar(p, [regla("header", "User-Agent: Chrome/1.0", "roto")]))
        self.assertEqual(p.headers["User-Agent"], "Chrome/1.0")

    def test_match_vacio_agrega_header(self):
        # Como Burp: Match vacío + Replace "Nombre: valor" agrega ese header
        p = pedido()
        self.assertTrue(reglas.aplicar(p, [regla("header", "", "X-Admin: true")]))
        self.assertEqual(p.headers["X-Admin"], "true")
        self.assertEqual(p.headers["User-Agent"], "Chrome/1.0")
        # Mal escrito: se saltea
        self.assertFalse(reglas.aplicar(pedido(), [regla("header", "", "roto")]))

    def test_match_vacio_en_body_o_url_no_hace_nada(self):
        p = pedido(body=b"abc")
        self.assertFalse(reglas.aplicar(p, [regla("body", "", "X"), regla("url", "", "X")]))
        self.assertEqual(p.content, b"abc")

    def test_sin_coincidencia_no_cambia(self):
        p = pedido()
        self.assertFalse(reglas.aplicar(p, [regla("header", "X-No-Existe", "algo")]))


class TestBody(unittest.TestCase):
    def test_reemplaza_y_ajusta_largo(self):
        p = pedido(body=b"usuario=ana&clave=1", headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertTrue(reglas.aplicar(p, [regla("body", "ana", "pepe")]))
        self.assertEqual(p.content, b"usuario=pepe&clave=1")
        self.assertEqual(p.headers["Content-Length"], str(len(b"usuario=pepe&clave=1")))

    def test_body_con_gzip(self):
        p = pedido(headers={"Content-Encoding": "gzip"})
        p.raw_content = gzip.compress(b"hola ana")  # comprimido, como llega del navegador
        self.assertTrue(reglas.aplicar(p, [regla("body", "ana", "pepe")]))
        self.assertEqual(p.content, b"hola pepe")
        # Lo que se envía sigue comprimido con gzip
        self.assertEqual(gzip.decompress(p.raw_content), b"hola pepe")

    def test_body_binario_conserva_bytes(self):
        crudo = b"\xff\xfe ana \x00\x80"
        p = pedido(body=crudo)
        reglas.aplicar(p, [regla("body", "ana", "pepe")])
        self.assertEqual(p.content, b"\xff\xfe pepe \x00\x80")

    def test_barra_invertida_literal(self):
        p = pedido(body=b"x")
        reglas.aplicar(p, [regla("body", "x", r"C:\nada")])
        self.assertEqual(p.content, b"C:\\nada")

    def test_body_vacio(self):
        self.assertFalse(reglas.aplicar(pedido(), [regla("body", "a", "b")]))


class TestUrl(unittest.TestCase):
    def test_cambia_ruta(self):
        p = pedido()
        self.assertTrue(reglas.aplicar(p, [regla("url", "/headers", "/reflejar")]))
        self.assertEqual(p.path, "/reflejar?q=hola")

    def test_cambia_parametro_con_grupo(self):
        p = pedido()
        reglas.aplicar(p, [regla("url", r"q=(\w+)", r"q=\1-mod", regex=True)])
        self.assertEqual(p.query["q"], "hola-mod")


class TestVariasReglas(unittest.TestCase):
    def test_en_orden_y_rota_se_saltea(self):
        p = pedido()
        lista = [
            regla("header", "(", "x", regex=True, id=1),      # regex rota: se saltea
            regla("header", "Chrome", "Firefox", id=2),
            regla("header", "Firefox", "mirador", id=3),      # ve el resultado de la anterior
        ]
        self.assertTrue(reglas.aplicar(p, lista))
        self.assertEqual(p.headers["User-Agent"], "mirador/1.0")

    def test_sin_reglas(self):
        self.assertFalse(reglas.aplicar(pedido(), []))


if __name__ == "__main__":
    unittest.main()
