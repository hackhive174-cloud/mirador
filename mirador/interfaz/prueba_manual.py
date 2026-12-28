# Aplica la "receta" de prueba que devuelve la IA (prueba_manual) sobre la petición REAL, para
# dejarla lista en el Repeater o el Intruder. Lógica pura, sin NiceGUI. NO envía nada.
#
# La IA solo vio el texto censurado, así que la receta habla por NOMBRE de campo (sacá este header,
# poné este Origin, probá payloads en el parámetro `next`). Acá eso se aplica sobre la petición real.
# Si un valor de la receta trae un marcador (<token-1>), se cambia por el valor verdadero usando el
# mapa que arma censurar.mapa_marcadores (así la IA nunca ve el secreto pero el test funciona).

from urllib.parse import urlsplit, urlunsplit

from mirador.interfaz import fuzzer, http_crudo
from mirador.interfaz.censurar import RE_MARCADOR

HERRAMIENTAS = ("repeater", "intruder", "ninguna")
TIPOS_CAMBIO = ("header-set", "header-quitar", "param-set", "posicion")
UBICACIONES = ("query", "body", "header")
MAX_CAMBIOS = 20
MAX_PAYLOADS = fuzzer.intruder.MAXIMO_ENVIOS
MAX_LARGO = 4000

# Para el schema de la IA (lo arma revision_ia)
SCHEMA = {
    "type": "object",
    "properties": {
        "herramienta": {"type": "string", "enum": list(HERRAMIENTAS)},
        "nota": {"type": "string"},
        "cambios": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tipo": {"type": "string", "enum": list(TIPOS_CAMBIO)},
                    "ubicacion": {"type": "string", "enum": list(UBICACIONES)},
                    "nombre": {"type": "string"},
                    "valor": {"type": "string"},
                },
                "required": ["tipo", "nombre"],
                "additionalProperties": False,
            },
        },
        "payloads": {"type": "array", "items": {"type": "string"}},
        "modo": {"type": "string", "enum": list(fuzzer.intruder.MODOS)},
    },
    "required": ["herramienta", "nota", "cambios", "payloads", "modo"],
    "additionalProperties": False,
}


def _texto(valor):
    return valor.strip()[:MAX_LARGO] if isinstance(valor, str) else ""


def validar(receta) -> dict:
    """Deja la receta de la IA en una forma segura. Siempre devuelve un dict con las mismas claves;
    si algo no sirve, queda vacío. No lanza: una receta rota no debe romper el veredicto."""
    vacia = {"herramienta": "ninguna", "nota": "", "cambios": [], "payloads": [], "modo": "sniper"}
    if not isinstance(receta, dict):
        return vacia
    herramienta = receta.get("herramienta")
    if herramienta not in HERRAMIENTAS:
        return vacia
    cambios = []
    for c in receta.get("cambios") or []:
        if not isinstance(c, dict) or c.get("tipo") not in TIPOS_CAMBIO:
            continue
        nombre = _texto(c.get("nombre"))
        if not nombre:
            continue
        ubicacion = c.get("ubicacion") if c.get("ubicacion") in UBICACIONES else "header"
        cambios.append({"tipo": c["tipo"], "ubicacion": ubicacion,
                        "nombre": nombre, "valor": _texto(c.get("valor"))})
        if len(cambios) >= MAX_CAMBIOS:
            break
    payloads = [p.strip() for p in (receta.get("payloads") or [])
                if isinstance(p, str) and p.strip()][:MAX_PAYLOADS]
    modo = receta.get("modo") if receta.get("modo") in fuzzer.intruder.MODOS else "sniper"
    # Para Intruder la IA a veces manda "param-set" sin valor donde quería una "posicion"
    # (marcar el parámetro para los payloads): se corrige para que el § termine puesto.
    if herramienta == "intruder":
        for c in cambios:
            if c["tipo"] == "param-set" and not c["valor"] and c["ubicacion"] in ("query", "body"):
                c["tipo"] = "posicion"
    return {"herramienta": herramienta, "nota": _texto(receta.get("nota")),
            "cambios": cambios, "payloads": payloads, "modo": modo}


def hay_prueba(receta) -> bool:
    """True si vale la pena mostrar el botón: una herramienta y algo que hacer con ella."""
    r = validar(receta)
    return r["herramienta"] in ("repeater", "intruder") and bool(r["cambios"] or r["payloads"])


# ---------- Aplicar los cambios al texto crudo ----------

def _sin_marcadores(valor, mapa) -> str:
    """Cambia los <marcador> del valor por su valor real (los que no estén quedan como texto)."""
    return RE_MARCADOR.sub(lambda m: mapa.get(m.group(0), m.group(0)), valor)


def _partir(texto):
    cabeza, _, body = texto.replace("\r\n", "\n").partition("\n\n")
    lineas = cabeza.split("\n")
    return lineas[0], lineas[1:], body


def _unir(primera, headers, body):
    return "\n".join([primera, *headers]) + "\n\n" + body


def _header_set(headers, nombre, valor):
    for i, h in enumerate(headers):
        actual = h.split(":", 1)[0].strip()
        if actual.lower() == nombre.lower():
            headers[i] = f"{actual}: {valor}"   # conserva el nombre original del header
            return headers
    return headers + [f"{nombre}: {valor}"]


def _header_quitar(headers, nombre):
    return [h for h in headers if h.split(":", 1)[0].strip().lower() != nombre.lower()]


def _set_param_en_pares(texto_pares, nombre, valor):
    """'a=1&b=2' con nombre=a, valor=9 -> 'a=9&b=2'. Si no está, lo agrega."""
    pares = [p for p in texto_pares.split("&") if p != ""]
    for i, par in enumerate(pares):
        if par.split("=", 1)[0] == nombre:
            pares[i] = f"{nombre}={valor}"
            return "&".join(pares)
    pares.append(f"{nombre}={valor}")
    return "&".join(pares)


def _param_set(primera, body, ubicacion, nombre, valor):
    if ubicacion == "query":
        partes = primera.split(" ")
        if len(partes) >= 2:
            p = urlsplit(partes[1])
            nueva = _set_param_en_pares(p.query, nombre, valor)
            partes[1] = urlunsplit((p.scheme, p.netloc, p.path, nueva, p.fragment))
            primera = " ".join(partes)
    else:  # body (formulario)
        body = _set_param_en_pares(body, nombre, valor)
    return primera, body


def aplicar(receta, texto_real) -> dict:
    """Aplica la receta a la petición real (texto crudo, URL completa). Devuelve
    {"herramienta", "texto", "payloads", "modo", "posiciones", "nota"}. No envía nada."""
    r = validar(receta)
    mapa = receta.get("_mapa", {}) if isinstance(receta, dict) else {}
    primera, headers, body = _partir(texto_real)
    claves_posicion = []
    for c in r["cambios"]:
        valor = _sin_marcadores(c["valor"], mapa)
        if c["tipo"] == "header-set":
            headers = _header_set(headers, c["nombre"], valor)
        elif c["tipo"] == "header-quitar":
            headers = _header_quitar(headers, c["nombre"])
        elif c["tipo"] == "param-set":
            primera, body = _param_set(primera, body, c["ubicacion"], c["nombre"], valor)
        elif c["tipo"] == "posicion":
            lugar = "url" if c["ubicacion"] == "query" else "body"
            claves_posicion.append(f"{lugar}:{c['nombre']}")
    texto = _unir(primera, headers, body)
    # Las posiciones § se ponen con la misma función que el Intruder usa a mano
    for clave in claves_posicion:
        texto = fuzzer.marcar(texto, clave)
    return {"herramienta": r["herramienta"], "texto": texto, "payloads": r["payloads"],
            "modo": r["modo"], "posiciones": len(claves_posicion), "nota": r["nota"]}
