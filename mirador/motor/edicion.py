# Intercept con edición: le pone a una petición frenada lo que escribiste en la
# pestaña Intercept. La interfaz deja la versión editada en la fila de la base
# (con editada=1) y el motor la aplica justo antes de soltarla.

import json

from mitmproxy import http


def _a_bytes(texto: str) -> bytes:
    # surrogateescape: así mitmproxy lee los headers, y conserva los bytes raros
    return texto.encode("utf-8", "surrogateescape")


def aplicar(pedido: http.Request, fila) -> None:
    """Cambia método, URL, headers y body de la petición por los de la fila.
    Si algo está mal escrito, lanza una excepción (el motor entonces NO la envía)."""
    pedido.method = fila["metodo"]

    # La URL va antes que los headers: al cambiarla, mitmproxy reescribe el Host.
    # Así, el Host que escribiste en la caja es el que sale.
    if fila["url"] != pedido.pretty_url:
        pedido.url = fila["url"]

    pedido.headers = http.Headers(
        [(_a_bytes(nombre), _a_bytes(valor)) for nombre, valor in json.loads(fila["req_headers"])]
    )

    # El body solo se toca si cambió: al asignarlo, mitmproxy pone Content-Length
    # (también en un GET sin body) y lo vuelve a comprimir si hay Content-Encoding.
    nuevo = fila["req_body"] or b""
    try:
        actual = pedido.content or b""
    except ValueError:  # comprimido de una forma que no se puede leer
        actual = pedido.raw_content or b""
    if nuevo != actual:
        pedido.content = nuevo
