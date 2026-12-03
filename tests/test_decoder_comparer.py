# Tests de la Fase 4: Decoder y Comparer (sin red ni pantalla).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_decoder_comparer -v

import json
import unittest

from mirador.interfaz import comparer, decoder

# El ejemplo público de jwt.io (HS256, clave "your-256-bit-secret")
JWT_EJEMPLO = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
               "eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ."
               "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c")


class TestDecoder(unittest.TestCase):
    def ida_y_vuelta(self, tipo, texto):
        self.assertEqual(decoder.decodificar(tipo, decoder.codificar(tipo, texto)), texto)

    def test_ida_y_vuelta(self):
        for tipo in ("base64", "url", "hex"):
            for texto in ["hola", "ñandú & <script>", "a/b?c=d e+f", "", "línea\nnueva"]:
                self.ida_y_vuelta(tipo, texto)

    def test_valores_conocidos(self):
        self.assertEqual(decoder.codificar("base64", "hola"), "aG9sYQ==")
        self.assertEqual(decoder.codificar("url", "a b/c&d"), "a%20b%2Fc%26d")
        self.assertEqual(decoder.codificar("hex", "AB"), "4142")

    def test_base64_url_safe_y_sin_relleno(self):
        self.assertEqual(decoder.decodificar("base64", "aG9sYQ"), "hola")
        self.assertEqual(decoder.decodificar("base64", "-_8"), decoder.decodificar("base64", "+/8="))

    def test_hex_con_separadores(self):
        for texto in ["68 6f 6c 61", "0x68 0x6F 0x6c 0x61", "68:6f:6c:61", "\\x68\\x6f\\x6c\\x61"]:
            self.assertEqual(decoder.decodificar("hex", texto), "hola", texto)

    def test_binario_no_se_pierde(self):
        self.assertEqual(decoder.decodificar("hex", "ff00"), "\\xff\x00")

    def test_errores_claros(self):
        for tipo, malo in (("base64", "no es base64!"), ("hex", "zz"), ("jwt", "solo.una"), ("jwt", "a")):
            with self.assertRaises(ValueError, msg=(tipo, malo)):
                decoder.decodificar(tipo, malo)

    def test_jwt_decodificar(self):
        texto = decoder.decodificar("jwt", JWT_EJEMPLO)
        header, payload, firma = [p.strip() for p in texto.split("\n.\n")]
        self.assertEqual(json.loads(header), {"alg": "HS256", "typ": "JWT"})
        self.assertEqual(json.loads(payload)["name"], "John Doe")
        self.assertEqual(firma, "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c")
        self.assertIn("alg: HS256", decoder.info_jwt(JWT_EJEMPLO))
        self.assertIn("issued: 2018-01-", decoder.info_jwt(JWT_EJEMPLO))

    def test_jwt_firmar_con_clave_da_el_de_jwt_io(self):
        texto = decoder.decodificar("jwt", JWT_EJEMPLO)
        self.assertEqual(decoder.codificar("jwt", texto, "your-256-bit-secret"), JWT_EJEMPLO)

    def test_jwt_sin_clave_mantiene_la_firma(self):
        texto = decoder.decodificar("jwt", JWT_EJEMPLO).replace("John Doe", "admin")
        nuevo = decoder.codificar("jwt", texto)
        self.assertTrue(nuevo.endswith(".SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"))
        self.assertIn('"name": "admin"', decoder.decodificar("jwt", nuevo))

    def test_jwt_alg_none(self):
        texto = decoder.decodificar("jwt", JWT_EJEMPLO).replace('"HS256"', '"none"')
        nuevo = decoder.codificar("jwt", texto)
        self.assertTrue(nuevo.endswith("."))
        self.assertEqual(nuevo.count("."), 2)
        self.assertIn('"alg": "none"', decoder.decodificar("jwt", nuevo))

    def test_jwt_errores(self):
        with self.assertRaises(ValueError):
            decoder.codificar("jwt", "{no es json}\n.\n{}")
        with self.assertRaises(ValueError):  # RS256 con clave: no sé firmar eso
            decoder.codificar("jwt", '{"alg":"RS256"}\n.\n{}', "clave")
        with self.assertRaises(ValueError):  # HS256 sin clave ni firma
            decoder.codificar("jwt", '{"alg":"HS256"}\n.\n{"a":1}')


class TestComparer(unittest.TestCase):
    def test_iguales(self):
        filas, resumen = comparer.comparar("a\nb", "a\nb")
        self.assertTrue(resumen.startswith("They are identical."))
        self.assertTrue(all(f[0] == "igual" for f in filas))

    def test_linea_cambiada_marca_caracteres(self):
        filas, resumen = comparer.comparar("HTTP 200\nLargo: 10", "HTTP 404\nLargo: 10")
        self.assertEqual(filas[0][0], "cambiada")
        self.assertIn('<mark class="menos">2</mark>', filas[0][2])
        self.assertIn('<mark class="mas">4</mark>', filas[0][4])
        self.assertEqual(filas[1][0], "igual")
        self.assertIn("1 different lines", resumen)

    def test_agregadas_y_borradas(self):
        filas, _ = comparer.comparar("a\nb\nc", "a\nc\nd")
        clases = [f[0] for f in filas]
        self.assertIn("borrada", clases)
        self.assertIn("agregada", clases)

    def test_escapa_html(self):
        filas, _ = comparer.comparar("<script>alert(1)</script>", "<b>x</b>")
        html = comparer.a_html(filas)
        self.assertNotIn("<script", html)
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;", html)
        # Línea igual: queda entera y escapada
        filas, _ = comparer.comparar("<img src=x onerror=alert(1)>", "<img src=x onerror=alert(1)>")
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", comparer.a_html(filas))

    def test_texto_de_fila(self):
        fila = {"metodo": "GET", "url": "https://a.com/", "req_headers": json.dumps([["A", "1"]]),
                "req_body": b"", "status": 200, "resp_headers": json.dumps([["B", "2"]]), "resp_body": b"ok"}
        self.assertTrue(comparer.texto_de(fila, "peticion").startswith("GET https://a.com/"))
        self.assertTrue(comparer.texto_de(fila, "respuesta").startswith("HTTP 200"))


if __name__ == "__main__":
    unittest.main()
