# Tests de Intercept: editar, del lado de la interfaz (http_crudo.armar_edicion).
# Se corren con el entorno de la interfaz:
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_edicion_interfaz -v

import json
import unittest

from mirador.interfaz import http_crudo


def texto(fila):
    return http_crudo.texto_peticion(fila)


FILA = {
    "metodo": "POST",
    "url": "https://127.0.0.1:5443/reflejar",
    "req_headers": json.dumps([["User-Agent", "Chrome"], ["Content-Type", "application/x-www-form-urlencoded"]]),
    "req_body": b"usuario=ana",
}


class TestArmarEdicion(unittest.TestCase):
    def test_sin_cambios_devuelve_none(self):
        self.assertIsNone(http_crudo.armar_edicion(texto(FILA), texto(FILA), FILA["req_body"]))

    def test_saltos_de_linea_de_windows_no_cuentan_como_cambio(self):
        # El navegador puede devolver \r\n en vez de \n: no es una edición
        original = texto(FILA)
        self.assertIsNone(http_crudo.armar_edicion(original.replace("\n", "\r\n"), original, FILA["req_body"]))

    def test_cambia_header(self):
        editado = texto(FILA).replace("User-Agent: Chrome", "User-Agent: mirador")
        metodo, url, headers, body = http_crudo.armar_edicion(editado, texto(FILA), FILA["req_body"])
        self.assertEqual(dict(headers)["User-Agent"], "mirador")
        self.assertEqual(body, b"usuario=ana")

    def test_cambia_metodo_url_y_body(self):
        editado = texto(FILA).replace("POST https://127.0.0.1:5443/reflejar", "PUT https://127.0.0.1:5443/otro")
        editado = editado.replace("usuario=ana", "usuario=pepe")
        metodo, url, headers, body = http_crudo.armar_edicion(editado, texto(FILA), FILA["req_body"])
        self.assertEqual((metodo, url, body), ("PUT", "https://127.0.0.1:5443/otro", b"usuario=pepe"))

    def test_body_binario_sin_tocar_conserva_bytes(self):
        binario = {**FILA, "req_body": b"\x00\x01\xffdatos"}
        original = texto(binario)
        self.assertIn("[binary content", original)
        editado = original.replace("User-Agent: Chrome", "User-Agent: mirador")
        _, _, _, body = http_crudo.armar_edicion(editado, original, binario["req_body"])
        self.assertEqual(body, b"\x00\x01\xffdatos")  # no el texto "[binary content...]"

    def test_body_recortado_sin_tocar_sale_entero(self):
        grande = {**FILA, "req_body": b"a" * (http_crudo.LIMITE_PANTALLA + 10)}
        original = texto(grande)
        editado = original.replace("User-Agent: Chrome", "User-Agent: x")
        _, _, _, body = http_crudo.armar_edicion(editado, original, grande["req_body"])
        self.assertEqual(len(body), http_crudo.LIMITE_PANTALLA + 10)

    def test_texto_mal_escrito(self):
        with self.assertRaises(ValueError):
            http_crudo.armar_edicion("cualquier cosa", texto(FILA), FILA["req_body"])

    def test_body_con_acentos(self):
        editado = texto(FILA).replace("usuario=ana", "usuario=ñandú")
        _, _, _, body = http_crudo.armar_edicion(editado, texto(FILA), FILA["req_body"])
        self.assertEqual(body, "usuario=ñandú".encode("utf-8"))


class TestFormatoBurp(unittest.TestCase):
    """Intercept muestra la petición como Burp: "GET /ruta HTTP/1.1" + "Request to"."""

    FILA = {**FILA, "url": "https://127.0.0.1:5443/reflejar?x=1",
            "req_headers": json.dumps([["Host", "127.0.0.1:5443"], ["User-Agent", "Chrome"]])}
    BASE = "https://127.0.0.1:5443"

    def burp(self, fila=None):
        return http_crudo.texto_peticion_burp(fila or self.FILA)

    def test_primera_linea_con_ruta_y_version(self):
        self.assertTrue(self.burp().startswith("POST /reflejar?x=1 HTTP/1.1\nHost: 127.0.0.1:5443\n"))

    def test_sin_host_es_http2(self):
        fila = {**self.FILA, "req_headers": json.dumps([["User-Agent", "Chrome"]])}
        self.assertTrue(self.burp(fila).startswith("POST /reflejar?x=1 HTTP/2\n"))

    def test_destino_siempre_con_puerto(self):
        self.assertEqual(http_crudo.destino("https://zsecurity.org/"), "https://zsecurity.org:443")
        self.assertEqual(http_crudo.destino("http://a.com/x"), "http://a.com:80")
        self.assertEqual(http_crudo.destino("https://a.com:8443/x"), "https://a.com:8443")

    def test_sin_cambios_devuelve_none(self):
        self.assertIsNone(http_crudo.armar_edicion(self.burp(), self.burp(), FILA["req_body"], self.BASE))

    def test_cambiar_ruta_mantiene_el_destino(self):
        editado = self.burp().replace("POST /reflejar?x=1", "GET /admin")
        metodo, url, _, _ = http_crudo.armar_edicion(editado, self.burp(), FILA["req_body"], self.BASE)
        self.assertEqual((metodo, url), ("GET", "https://127.0.0.1:5443/admin"))

    def test_url_completa_tambien_vale(self):
        editado = self.burp().replace("/reflejar?x=1", "https://otro.com/y")
        _, url, _, _ = http_crudo.armar_edicion(editado, self.burp(), FILA["req_body"], self.BASE)
        self.assertEqual(url, "https://otro.com/y")

    def test_ruta_sin_barra_es_error(self):
        editado = self.burp().replace("/reflejar?x=1", "reflejar")
        with self.assertRaises(ValueError):
            http_crudo.armar_edicion(editado, self.burp(), FILA["req_body"], self.BASE)

    def test_burp_a_completo_para_repeater(self):
        completo = http_crudo.burp_a_completo(self.burp(), self.BASE, self.burp(), FILA["req_body"])
        self.assertTrue(completo.startswith("POST https://127.0.0.1:5443/reflejar?x=1\nHost: 127.0.0.1:5443\n"))
        self.assertTrue(completo.endswith("\n\nusuario=ana"))


if __name__ == "__main__":
    unittest.main()
