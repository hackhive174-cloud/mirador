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
        self.assertIn("[contenido binario", original)
        editado = original.replace("User-Agent: Chrome", "User-Agent: mirador")
        _, _, _, body = http_crudo.armar_edicion(editado, original, binario["req_body"])
        self.assertEqual(body, b"\x00\x01\xffdatos")  # no el texto "[contenido binario...]"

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


if __name__ == "__main__":
    unittest.main()
