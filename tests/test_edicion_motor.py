# Tests de Intercept: editar, del lado del motor (mirador/motor/edicion.py) y de la base.
# Se corren con el entorno del motor:
#   .\.venv-motor\Scripts\python.exe -m unittest tests.test_edicion_motor -v

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from mitmproxy import http

from mirador.guardado import db
from mirador.motor import edicion


def pedido():
    return http.Request.make("GET", "https://127.0.0.1:5443/headers?q=1", b"",
                             {"Host": "127.0.0.1:5443", "User-Agent": "Chrome", "Accept": "*/*"})


def fila(metodo="GET", url="https://127.0.0.1:5443/headers?q=1", headers=None, body=None):
    headers = headers or [["Host", "127.0.0.1:5443"], ["User-Agent", "Chrome"], ["Accept", "*/*"]]
    return {"metodo": metodo, "url": url, "req_headers": json.dumps(headers), "req_body": body}


class TestAplicar(unittest.TestCase):
    def test_cambia_un_header(self):
        p = pedido()
        edicion.aplicar(p, fila(headers=[["Host", "127.0.0.1:5443"], ["User-Agent", "editado"], ["Accept", "*/*"]]))
        self.assertEqual(p.headers["User-Agent"], "editado")
        # Sin body: no aparece un Content-Length de la nada
        self.assertNotIn("Content-Length", p.headers)

    def test_agrega_y_saca_headers(self):
        p = pedido()
        edicion.aplicar(p, fila(headers=[["Host", "127.0.0.1:5443"], ["X-Nuevo", "1"]]))
        self.assertEqual(p.headers["X-Nuevo"], "1")
        self.assertNotIn("User-Agent", p.headers)

    def test_cambia_metodo_url_y_body(self):
        p = pedido()
        edicion.aplicar(p, fila(metodo="POST", url="https://127.0.0.1:5443/reflejar?x=2",
                                headers=[["Host", "127.0.0.1:5443"], ["Content-Type", "text/plain"]],
                                body=b"hola"))
        self.assertEqual(p.method, "POST")
        self.assertEqual(p.path, "/reflejar?x=2")
        self.assertEqual(p.content, b"hola")
        self.assertEqual(p.headers["Content-Length"], "4")  # mitmproxy lo calcula

    def test_otro_host_y_host_header_escrito_manda(self):
        # Cambiar la URL a otro host cambia a dónde se conecta; el Host escrito se respeta
        p = pedido()
        edicion.aplicar(p, fila(url="http://localhost:5000/headers", headers=[["Host", "inyectado.com"]]))
        self.assertEqual((p.scheme, p.host, p.port), ("http", "localhost", 5000))
        self.assertEqual(p.headers["Host"], "inyectado.com")

    def test_content_length_viejo_se_corrige(self):
        p = http.Request.make("POST", "https://a.com/", b"usuario=ana", {"Content-Length": "11"})
        edicion.aplicar(p, fila(metodo="POST", url="https://a.com/",
                                headers=[["Content-Length", "11"]], body=b"usuario=pepe123"))
        self.assertEqual(p.headers["Content-Length"], "15")

    def test_body_gzip_se_vuelve_a_comprimir(self):
        p = http.Request.make("POST", "https://a.com/", b"", {"Content-Encoding": "gzip"})
        p.raw_content = gzip.compress(b"hola ana")
        edicion.aplicar(p, fila(metodo="POST", url="https://a.com/",
                                headers=[["Content-Encoding", "gzip"]], body=b"hola pepe"))
        self.assertEqual(gzip.decompress(p.raw_content), b"hola pepe")

    def test_body_igual_no_se_toca(self):
        p = http.Request.make("POST", "https://a.com/", b"x", {})
        p.headers.pop("Content-Length", None)
        edicion.aplicar(p, fila(metodo="POST", url="https://a.com/", headers=[["A", "1"]], body=b"x"))
        self.assertNotIn("Content-Length", p.headers)  # no se recalculó nada

    def test_url_rota_lanza_error(self):
        with self.assertRaises(Exception):
            edicion.aplicar(pedido(), fila(url="https://[rota/"))


class TestBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "prueba.db")
        self.id = db.guardar_peticion(self.con, "GET", "https://a.com/", [["A", "1"]], b"", intercepto="frenada")

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def test_soltar_editada(self):
        ok = db.soltar_editada(self.con, self.id, "POST", "https://a.com/x", [("A", "2")], b"hola")
        self.assertTrue(ok)
        f = db.obtener(self.con, self.id)
        self.assertEqual((f["metodo"], f["url"], f["req_body"], f["editada"], f["intercepto"]),
                         ("POST", "https://a.com/x", b"hola", 1, "soltar"))
        self.assertEqual(json.loads(f["req_headers"]), [["A", "2"]])

    def test_no_aplica_si_ya_no_esta_frenada(self):
        db.poner_intercepto(self.con, self.id, "")  # el motor ya la soltó
        self.assertFalse(db.soltar_editada(self.con, self.id, "POST", "https://a.com/x", [], b""))
        f = db.obtener(self.con, self.id)
        self.assertEqual((f["metodo"], f["editada"]), ("GET", 0))  # quedó como estaba

    def test_columna_nueva_en_base_vieja(self):
        # Una base de antes de esta fase no tiene "editada": se agrega sola, en 0
        ruta = Path(self.dir.name) / "vieja.db"
        import sqlite3
        vieja = sqlite3.connect(ruta)
        vieja.execute(db.ESQUEMA)
        vieja.execute("INSERT INTO peticiones (fecha, metodo, url, req_headers) VALUES ('x', 'GET', 'u', '[]')")
        vieja.commit()
        vieja.close()
        con = db.conectar(ruta)
        self.assertEqual(con.execute("SELECT editada FROM peticiones").fetchone()[0], 0)
        con.close()


if __name__ == "__main__":
    unittest.main()
