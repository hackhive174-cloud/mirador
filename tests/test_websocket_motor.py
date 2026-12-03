# Tests de WebSockets del motor (mirador/motor/addon.py):
#   - captura: cada frame se guarda en el Historial
#   - intercept: con el interruptor prendido se frena, y se puede editar, soltar o descartar
# Se corren con el entorno del motor:
#   .\.venv-motor\Scripts\python.exe -m unittest tests.test_websocket_motor -v

import asyncio
import tempfile
import unittest
from pathlib import Path

from mitmproxy.test import tflow
from mitmproxy.websocket import WebSocketMessage

from mirador.guardado import db
from mirador.motor import addon

TEXTO = 1  # Opcode TEXT de RFC 6455 (2 sería BINARY)


class TestWebSocketMotor(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "p.db")
        # Instanciamos el addon sin tocar la base real y lo apuntamos a la temporal
        self.mirador = addon.Mirador.__new__(addon.Mirador)
        self.mirador.con = self.con

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def frame(self, contenido, from_client, tipo=TEXTO):
        flow = tflow.twebsocketflow()
        # El flow de prueba viene "cerrado"; en un chat real el socket sigue abierto
        flow.websocket.timestamp_end = None
        flow.websocket.messages.append(WebSocketMessage(tipo, from_client, contenido))
        return flow, flow.websocket.messages[-1]

    # ---------- Captura (interruptor apagado) ----------

    async def test_mensaje_del_cliente_se_guarda_como_WS_ida(self):
        flow, _ = self.frame(b"hola", from_client=True)
        await self.mirador.websocket_message(flow)
        filas = db.resumen(self.con)
        self.assertEqual(len(filas), 1)
        f = filas[0]
        self.assertEqual(f["metodo"], "WS→")   # WS→ (ida: navegador -> servidor)
        self.assertEqual(f["origen"], "websocket")
        self.assertEqual(f["url"], flow.request.pretty_url)
        self.assertEqual(f["largo"], len(b"hola"))   # el largo sale del req_body
        self.assertIsNone(f["status"])               # un frame no tiene respuesta

    async def test_mensaje_del_servidor_se_guarda_como_WS_vuelta(self):
        flow, _ = self.frame(b"Ask Alexa.", from_client=False)
        await self.mirador.websocket_message(flow)
        f = db.resumen(self.con)[0]
        self.assertEqual(f["metodo"], "WS←")    # WS← (vuelta: servidor -> navegador)
        self.assertEqual(f["largo"], len(b"Ask Alexa."))

    async def test_el_contenido_del_frame_queda_en_req_body(self):
        flow, _ = self.frame(b'{"user":"carlos"}', from_client=True)
        await self.mirador.websocket_message(flow)
        fila = db.obtener(self.con, db.resumen(self.con)[0]["id"])
        self.assertEqual(fila["req_body"], b'{"user":"carlos"}')
        self.assertEqual(fila["req_headers"], "[]")  # un frame no tiene headers propios
        self.assertIsNone(fila["resp_body"])

    async def test_captura_no_frena_cuando_el_interruptor_esta_apagado(self):
        flow, msg = self.frame(b"hola", from_client=True)
        await self.mirador.websocket_message(flow)  # no debe bloquear
        self.assertFalse(msg.dropped)
        self.assertEqual(db.resumen(self.con)[0]["intercepto"], "")

    async def test_frame_binario_se_guarda_entero(self):
        datos = bytes(range(256))
        flow, _ = self.frame(datos, from_client=True, tipo=2)  # BINARY
        await self.mirador.websocket_message(flow)
        fila = db.obtener(self.con, db.resumen(self.con)[0]["id"])
        self.assertEqual(fila["req_body"], datos)
        self.assertEqual(db.resumen(self.con)[0]["largo"], 256)

    # ---------- Intercept (interruptor prendido) ----------

    async def correr_frenado(self, contenido, decidir, from_client=True):
        """Prende Interceptar, captura un frame (que queda frenado) y, cuando aparece
        como 'frenada', ejecuta decidir(id) para soltarlo/editarlo/descartarlo.
        Devuelve (mensaje, id) una vez que el frame terminó su decisión."""
        db.cambiar_interceptar(self.con, True)
        flow, msg = self.frame(contenido, from_client=from_client)
        tarea = asyncio.ensure_future(self.mirador.websocket_message(flow))
        # Esperamos a que el motor lo registre como frenado
        idm = None
        for _ in range(100):
            await asyncio.sleep(0.02)
            frenadas = db.frenadas(self.con)
            if frenadas:
                idm = frenadas[-1]["id"]
                break
        self.assertIsNotNone(idm, "el frame nunca quedó frenado")
        decidir(idm)
        await asyncio.wait_for(tarea, timeout=5)
        return msg, idm

    async def test_frenado_y_forward_sin_cambios(self):
        msg, idm = await self.correr_frenado(
            b"hola", lambda i: db.decidir(self.con, i, "soltar"))
        self.assertFalse(msg.dropped)           # se reenvía
        self.assertEqual(msg.content, b"hola")  # tal cual llegó
        self.assertEqual(db.estado_intercepto(self.con, idm), "")

    async def test_frenado_y_descartar_hace_drop(self):
        msg, idm = await self.correr_frenado(
            b"hola", lambda i: db.decidir(self.con, i, "descartar"))
        self.assertTrue(msg.dropped)            # NO se reenvía
        self.assertEqual(db.estado_intercepto(self.con, idm), "descartada")

    async def test_frenado_editar_y_forward_cambia_el_contenido(self):
        def editar(i):
            db.soltar_editada(self.con, i, "WS→", "http://example.com/ws", [], b"editado")
        msg, idm = await self.correr_frenado(b"hola", editar)
        self.assertFalse(msg.dropped)
        self.assertEqual(msg.content, b"editado")   # sale con lo que escribiste
        self.assertEqual(db.estado_intercepto(self.con, idm), "")

    async def test_apagar_el_interruptor_suelta_el_frame_sin_tocarlo(self):
        msg, idm = await self.correr_frenado(
            b"hola", lambda i: db.cambiar_interceptar(self.con, False))
        self.assertFalse(msg.dropped)
        self.assertEqual(msg.content, b"hola")
        self.assertEqual(db.estado_intercepto(self.con, idm), "")

    async def test_borrar_la_fila_frenada_hace_drop(self):
        msg, idm = await self.correr_frenado(
            b"hola", lambda i: db.borrar_peticion(self.con, i))
        self.assertTrue(msg.dropped)


if __name__ == "__main__":
    unittest.main()
