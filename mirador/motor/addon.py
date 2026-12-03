# Addon de mitmproxy: intercepta cada petición y respuesta,
# las imprime en la consola y las guarda en SQLite.

import asyncio

from mitmproxy import http

from mirador.guardado import db
from mirador.motor import edicion, reglas

# Cada cuántos segundos se mira si ya decidiste qué hacer con una petición frenada
ESPERA_DECISION = 0.2


def leer_body(mensaje) -> bytes:
    """Devuelve el body ya descomprimido (gzip, br, etc.).
    Si no se puede descomprimir, devuelve los bytes tal cual llegaron."""
    try:
        return mensaje.content or b""
    except ValueError:
        return mensaje.raw_content or b""


def leer_headers(mensaje) -> list:
    """Headers como lista de pares [nombre, valor] (mantiene repetidos)."""
    return [[nombre, valor] for nombre, valor in mensaje.headers.items(multi=True)]


class Mirador:
    def __init__(self):
        self.con = db.conectar()
        db.reiniciar_intercepto(self.con)

    # mitmproxy llama a este método cada vez que llega una petición completa.
    # Es "async" para poder esperar una decisión sin frenar a las demás peticiones.
    async def request(self, flow: http.HTTPFlow) -> None:
        pedido = flow.request
        # Las reglas van antes de guardar: así se guarda lo que de verdad se envía
        modificada = reglas.aplicar(pedido, db.reglas_activas(self.con))
        frenar = db.interceptando(self.con)
        id_peticion = db.guardar_peticion(
            self.con,
            pedido.method,
            pedido.pretty_url,
            leer_headers(pedido),
            leer_body(pedido),
            intercepto="frenada" if frenar else "",
            modificada=modificada,
        )
        # Anotamos el id en el flow para encontrar la fila cuando llegue la respuesta
        flow.metadata["mirador_id"] = id_peticion
        print(f">>> #{id_peticion} {pedido.method} {pedido.pretty_url}")

        if frenar:
            await self.esperar_decision(flow, id_peticion)

    async def esperar_decision(self, flow: http.HTTPFlow, id_peticion: int) -> None:
        """Retiene la petición hasta saber qué hacer. Nada frenado sale sin tu OK:
        si la fila se borró, el navegador cerró o hubo un error, NO se envía."""
        print(f"||| #{id_peticion} frenada")
        try:
            while True:
                await asyncio.sleep(ESPERA_DECISION)
                estado = db.estado_intercepto(self.con, id_peticion)
                if estado is None:  # borraste la fila mientras estaba frenada
                    self.no_enviar(flow, id_peticion)
                    return
                # Descartar va primero: una decisión tuya pesa más que apagar el interruptor
                if estado == "descartar" or flow.client_conn.timestamp_end is not None:
                    self.no_enviar(flow, id_peticion)
                    return
                if estado == "soltar" or not db.interceptando(self.con):
                    # Si la editaste antes de soltarla, sale con tus cambios.
                    # Si la edición no se puede aplicar, NO sale (ni la original)
                    if estado == "soltar" and not self.aplicar_edicion(flow, id_peticion):
                        self.no_enviar(flow, id_peticion)
                        return
                    db.poner_intercepto(self.con, id_peticion, "")
                    print(f"--> #{id_peticion} soltada")
                    return
        except Exception as error:
            print(f"!!! #{id_peticion} error esperando la decisión: {error}")
            self.no_enviar(flow, id_peticion)

    def aplicar_edicion(self, flow: http.HTTPFlow, id_peticion: int) -> bool:
        """Si la fila tiene editada=1, le pone a la petición lo que escribiste en
        Intercept. Devuelve False si no se pudo (entonces no se envía)."""
        fila = db.obtener(self.con, id_peticion)
        if fila is None or not fila["editada"]:
            return True  # sin edición: sale como venía, igual que antes
        pedido = flow.request
        try:
            edicion.aplicar(pedido, fila)
        except Exception as error:
            print(f"!!! #{id_peticion} no pude aplicar tu edición ({error}): no se envía")
            return False
        # Se guarda lo que de verdad sale (mitmproxy pudo ajustar Content-Length, etc.).
        # pedido.url y no pretty_url: pretty_url usa el header Host, y si lo editaste
        # (ej: para probar inyección de Host) mostraría un destino que no es el real
        db.actualizar_peticion(
            self.con, id_peticion, pedido.method, pedido.url,
            leer_headers(pedido), leer_body(pedido),
        )
        print(f"~~~ #{id_peticion} editada: {pedido.method} {pedido.url}")
        return True

    def no_enviar(self, flow: http.HTTPFlow, id_peticion: int) -> None:
        # Si la fila ya no existe, este UPDATE no hace nada
        db.poner_intercepto(self.con, id_peticion, "descartada")
        if flow.killable:
            flow.kill()
        print(f"xxx #{id_peticion} descartada")

    # mitmproxy llama a este método cada vez que llega una respuesta completa
    def response(self, flow: http.HTTPFlow) -> None:
        id_peticion = flow.metadata.get("mirador_id")
        if id_peticion is None:
            return
        respuesta = flow.response
        db.guardar_respuesta(
            self.con,
            id_peticion,
            respuesta.status_code,
            leer_headers(respuesta),
            leer_body(respuesta),
        )
        print(f"<<< #{id_peticion} {respuesta.status_code} {flow.request.pretty_url}")

    # mitmproxy llama a este método por cada mensaje de un WebSocket ya abierto
    # (cada "Send" del chat, en los dos sentidos). Lo capturamos en el Historial y,
    # si Interceptar está prendido, lo frenamos igual que a una petición HTTP: se
    # puede editar su contenido en la pestaña Intercept y soltarlo o descartarlo.
    # Es "async" para esperar la decisión sin frenar las otras conexiones: mitmproxy
    # suspende este WebSocket hasta que el método termina, y solo reenvía el frame
    # si no se hizo drop() (con el contenido que tenga, por si lo editaste).
    async def websocket_message(self, flow: http.HTTPFlow) -> None:
        # El último mensaje de la lista es el que acaba de llegar
        mensaje = flow.websocket.messages[-1]
        frenar = db.interceptando(self.con)
        # from_client: lo mandó el navegador (ida, "WS→"). Si no, vino del servidor
        # (vuelta, "WS←"). Las flechas solo se guardan/muestran en la interfaz (web,
        # UTF-8); en la consola se imprime ASCII para no romper en Windows.
        metodo = "WS→" if mensaje.from_client else "WS←"
        id_mensaje = db.guardar_peticion(
            self.con,
            metodo,
            flow.request.pretty_url,
            [],  # un frame de WebSocket no tiene headers propios
            bytes(mensaje.content),
            origen="websocket",
            intercepto="frenada" if frenar else "",
        )
        direccion = "OUT" if mensaje.from_client else "IN "
        print(f"=W= #{id_mensaje} {direccion} {flow.request.pretty_url} ({len(mensaje.content)} bytes)")
        if frenar:
            await self.esperar_decision_ws(flow, id_mensaje, mensaje)

    async def esperar_decision_ws(self, flow: http.HTTPFlow, id_mensaje: int, mensaje) -> None:
        """Retiene un frame hasta tu decisión. Nada frenado se reenvía sin tu OK: si
        descartás, se hace drop() (el frame no llega al otro lado); si lo soltás y lo
        editaste, sale con tu contenido; si se cierra el socket o hay error, drop()."""
        print(f"||| #{id_mensaje} WS frenada")
        try:
            while True:
                await asyncio.sleep(ESPERA_DECISION)
                estado = db.estado_intercepto(self.con, id_mensaje)
                if estado is None:  # borraste la fila mientras estaba frenada
                    self.descartar_ws(mensaje, id_mensaje)
                    return
                # Descartar pesa más que apagar el interruptor; si el socket ya cerró,
                # el frame no tiene a dónde ir
                if estado == "descartar" or flow.websocket.timestamp_end is not None:
                    self.descartar_ws(mensaje, id_mensaje)
                    return
                if estado == "soltar" or not db.interceptando(self.con):
                    # Si lo editaste antes de soltarlo, sale con tus cambios
                    if estado == "soltar":
                        self.aplicar_edicion_ws(id_mensaje, mensaje)
                    db.poner_intercepto(self.con, id_mensaje, "")
                    print(f"--> #{id_mensaje} WS soltada")
                    return
        except Exception as error:
            print(f"!!! #{id_mensaje} error esperando la decisión (WS): {error}")
            self.descartar_ws(mensaje, id_mensaje)

    def descartar_ws(self, mensaje, id_mensaje: int) -> None:
        mensaje.drop()  # mitmproxy no reenvía un frame con dropped=True
        db.poner_intercepto(self.con, id_mensaje, "descartada")
        print(f"xxx #{id_mensaje} WS descartada")

    def aplicar_edicion_ws(self, id_mensaje: int, mensaje) -> None:
        """Si la fila tiene editada=1, le pone al frame el contenido que escribiste."""
        fila = db.obtener(self.con, id_mensaje)
        if fila is None or not fila["editada"]:
            return  # sin edición: sale como venía
        mensaje.content = bytes(fila["req_body"] or b"")
        print(f"~~~ #{id_mensaje} WS editada ({len(mensaje.content)} bytes)")

    # Al apagar mitmproxy, cerramos la base prolijamente
    def done(self) -> None:
        self.con.close()


# mitmproxy busca esta variable para saber qué addons cargar
addons = [Mirador()]
