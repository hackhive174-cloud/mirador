# Match & Replace: cambia las peticiones que pasan por el proxy según las reglas
# guardadas en la base. Cada regla dice dónde actúa (header, body o url), qué
# busca y por qué lo reemplaza.

import re


def reemplazar(texto, regla, ignorar_mayusculas=False):
    """Aplica una regla a un texto. Sin regex, busca y pone el texto tal cual."""
    opciones = re.IGNORECASE if ignorar_mayusculas else 0
    if regla["regex"]:
        return re.sub(regla["buscar"], regla["reemplazar"], texto, flags=opciones)
    # Con una función, re.sub no interpreta las barras \ del texto a poner
    return re.sub(re.escape(regla["buscar"]), lambda _: regla["reemplazar"], texto, flags=opciones)


def _agregar_header(pedido, linea):
    """Como Burp: una regla de header con Match vacío agrega el header de Replace."""
    nombre, separador, valor = linea.partition(":")
    if not separador or not nombre.strip():
        raise ValueError(f"para agregar un header, Replace va como 'Nombre: valor': {linea!r}")
    pedido.headers.add(nombre.strip(), valor.strip())
    return True


def _en_headers(pedido, regla):
    """La regla mira cada header como la línea 'Nombre: valor'.
    Ignora mayúsculas: por HTTP/2 los navegadores mandan los nombres en minúscula.
    Si la línea queda vacía, el header se elimina. Con Match vacío, lo agrega."""
    if not regla["buscar"]:
        return _agregar_header(pedido, regla["reemplazar"])
    nuevos = []
    cambio = False
    for nombre, valor in pedido.headers.items(multi=True):
        linea = f"{nombre}: {valor}"
        nueva = reemplazar(linea, regla, ignorar_mayusculas=True)
        if nueva == linea:
            nuevos.append((nombre, valor))
            continue
        if not nueva.strip():
            cambio = True
            continue
        nuevo_nombre, separador, nuevo_valor = nueva.partition(":")
        if not separador or not nuevo_nombre.strip():
            raise ValueError(f"el header quedaría mal escrito: {nueva!r}")
        nuevos.append((nuevo_nombre.strip(), nuevo_valor.strip()))
        cambio = True

    if cambio:
        # surrogateescape: así mitmproxy lee los headers, y conserva los bytes raros
        pedido.headers.fields = tuple(
            (n.encode("utf-8", "surrogateescape"), v.encode("utf-8", "surrogateescape"))
            for n, v in nuevos
        )
    return cambio


def _en_body(pedido, regla):
    if not regla["buscar"]:
        return False  # buscar "nada" pondría el texto entre cada letra
    try:
        contenido = pedido.content
    except ValueError:  # comprimido de una forma que no se puede leer
        return False
    if not contenido:
        return False
    # surrogateescape: un body binario vuelve con sus bytes intactos
    texto = contenido.decode("utf-8", "surrogateescape")
    nuevo = reemplazar(texto, regla)
    if nuevo == texto:
        return False
    pedido.content = nuevo.encode("utf-8", "surrogateescape")  # mitmproxy ajusta Content-Length
    return True


def _en_url(pedido, regla):
    if not regla["buscar"]:
        return False
    nueva = reemplazar(pedido.pretty_url, regla)
    if nueva == pedido.pretty_url:
        return False
    pedido.url = nueva
    return True


ACCIONES = {"header": _en_headers, "body": _en_body, "url": _en_url}


def aplicar(pedido, reglas) -> bool:
    """Aplica las reglas en orden y devuelve True si alguna cambió algo.
    Una regla rota se saltea: nunca debe impedir que la petición se capture."""
    cambio = False
    for regla in reglas:
        try:
            cambio = ACCIONES[regla["lugar"]](pedido, regla) or cambio
        except Exception as error:
            print(f"!!! regla #{regla['id']} salteada: {error}")
    return cambio
