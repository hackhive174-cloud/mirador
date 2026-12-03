# Tests de la captura de WebSockets del motor (mirador/motor/addon.py).
# Solo capturamos los frames para verlos en el Historial; no se frenan ni editan.
# Se corren con el entorno del motor:
#   .\.venv-motor\Scripts\python.exe -m unittest tests.test_websocket_motor -v

import tempfile
import unittest
from pathlib import Path

from mitmproxy.test import tflow
from mitmproxy.websocket import WebSocketMessage

from mirador.guardado import db
from mirador.motor import addon

TEXTO = 1  # Opcode TEXT de RFC 6455 (2 sería BINARY)


class TestCapturaWebSocket(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "p.db")
        # Instanciamos el addon sin tocar la base real y lo apuntamos a la temporal
        self.mirador = addon.Mirador.__new__(addon.Mirador)
        self.mirador.con = self.con

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def capturar(self, contenido, from_client, tipo=TEXTO):
        """Arma un flow de WebSocket con 'contenido' como último mensaje y lo captura."""
        flow = tflow.twebsocketflow()
        flow.websocket.messages.append(WebSocketMessage(tipo, from_client, contenido))
        self.mirador.websocket_message(flow)
        return flow

    def test_mensaje_del_cliente_se_guarda_como_WS_ida(self):
        flow = self.capturar(b"hola", from_client=True)
        filas = db.resumen(self.con)
        self.assertEqual(len(filas), 1)
        f = filas[0]
        self.assertEqual(f["metodo"], "WS→")   # WS→ (ida: navegador -> servidor)
        self.assertEqual(f["origen"], "websocket")
        self.assertEqual(f["url"], flow.request.pretty_url)
        self.assertEqual(f["largo"], len(b"hola"))   # el largo sale del req_body
        self.assertIsNone(f["status"])               # un frame no tiene respuesta

    def test_mensaje_del_servidor_se_guarda_como_WS_vuelta(self):
        self.capturar(b"Ask Alexa.", from_client=False)
        f = db.resumen(self.con)[0]
        self.assertEqual(f["metodo"], "WS←")    # WS← (vuelta: servidor -> navegador)
        self.assertEqual(f["largo"], len(b"Ask Alexa."))

    def test_el_contenido_del_frame_queda_en_req_body(self):
        self.capturar(b'{"user":"carlos"}', from_client=True)
        fila = db.obtener(self.con, db.resumen(self.con)[0]["id"])
        self.assertEqual(fila["req_body"], b'{"user":"carlos"}')
        self.assertEqual(fila["req_headers"], "[]")  # un frame no tiene headers propios
        self.assertIsNone(fila["resp_body"])

    def test_varios_frames_quedan_en_orden(self):
        self.capturar(b"uno", from_client=True)
        self.capturar(b"dos", from_client=False)
        self.capturar(b"tres", from_client=True)
        filas = db.resumen(self.con)  # más nuevo primero
        self.assertEqual([f["metodo"] for f in filas], ["WS→", "WS←", "WS→"])
        self.assertEqual([f["largo"] for f in filas], [4, 3, 3])

    def test_frame_binario_se_guarda_entero(self):
        datos = bytes(range(256))
        self.capturar(datos, from_client=True, tipo=2)  # BINARY
        fila = db.obtener(self.con, db.resumen(self.con)[0]["id"])
        self.assertEqual(fila["req_body"], datos)
        self.assertEqual(db.resumen(self.con)[0]["largo"], 256)


if __name__ == "__main__":
    unittest.main()
