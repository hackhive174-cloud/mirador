# Escáner pasivo: mira una petición YA guardada (request + response) y marca
# señales de posibles vulnerabilidades. NO hace peticiones: solo lee lo que ya
# pasó por el proxy / Repeater / Fuzzer. Todo es "posible": sirve para saber
# dónde mirar primero; se confirma a mano (como en revisar.py / Discovery).
#
# Acá está solo la lógica (sin pantalla), para poder testearla. La pestaña Issues
# y el bucle que recorre el historial van en panel_issues.py.
#
# Un hallazgo es: {"clase", "severidad", "nombre", "evidencia"}.
#   clase     -> familia de la señal (disclosure, idor-candidate, ...)
#   severidad -> high / medium / info (mismo orden que revisar.py)
#   nombre    -> qué se encontró (texto corto, en inglés estilo Burp)
#   evidencia -> el fragmento/param que lo disparó (una línea)

from mirador.interfaz import revisar


def _campo(pet, nombre, por_defecto=None):
    """Lee un campo de la petición, venga como fila de SQLite o como dict."""
    try:
        valor = pet[nombre]
    except (KeyError, IndexError):
        return por_defecto
    return por_defecto if valor is None else valor


def _disclosure(pet) -> list:
    """Filtraciones en el body de la respuesta. Reusa el clasificador de revisar.py
    (secretos, .git/.env, stack traces, tokens, debug pages, firmas binarias)."""
    url = _campo(pet, "url", "")
    resp_body = _campo(pet, "resp_body")
    return [
        {
            "clase": "disclosure",
            "severidad": r["severidad"],
            "nombre": r["nombre"],
            "evidencia": r["evidencia"],
        }
        for r in revisar.analizar(url, resp_body)
    ]


# Los detectores que miran la respuesta y/o la request. Se suman de a uno
# (v1b agrega idor-candidate, reflected-input, csrf-candidate, etc.).
DETECTORES = [
    _disclosure,
]


def analizar_peticion(pet) -> list:
    """Analiza una petición completa y devuelve sus hallazgos, del más grave al
    menos grave. pet puede ser una fila de SQLite o un dict con, al menos:
    metodo, url, req_headers, req_body, status, resp_headers, resp_body."""
    hallazgos = []
    vistos = set()
    for detector in DETECTORES:
        for h in detector(pet):
            clave = (h["clase"], h["nombre"])
            if clave not in vistos:  # un hallazgo por (clase, nombre) por petición
                vistos.add(clave)
                hallazgos.append(h)
    hallazgos.sort(key=lambda h: -revisar.ORDEN.get(h["severidad"], 0))
    return hallazgos
