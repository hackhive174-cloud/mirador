# Lógica de los modos del Fuzzer (Fase 5), sin interfaz, para poder testearla sola.
#
# Una plantilla tiene una o varias posiciones, cada una entre dos marcas §:
#     usuario=§admin§&clave=§1234§
# Según el modo, se arman las tandas de valores (una por posición) y se reemplaza
# cada § por su valor. La fila 0 siempre es la original (los valores que estaban).

import itertools
import re

MARCA = "§"

MODOS = {
    "sniper": "Sniper",
    "battering": "Battering ram",
    "pitchfork": "Pitchfork",
    "cluster": "Cluster bomb",
}
# Modos que usan una lista de valores por posición. Los otros usan una sola lista.
MODOS_VARIAS_LISTAS = {"pitchfork", "cluster"}

# Tope de envíos (un cluster bomb crece muy rápido): se avisa y no se pasa de acá.
MAXIMO_ENVIOS = 10_000


def partir_plantilla(plantilla):
    """Divide la plantilla en trozos de texto y los valores originales de cada posición.
    Para N posiciones devuelve (trozos, originales) con len(trozos) == N+1, de modo que
    'trozos[0] + v0 + trozos[1] + v1 + ... + trozos[N]' reconstruye la petición.
    Lanza ValueError si el número de marcas § es impar o es cero."""
    cuenta = plantilla.count(MARCA)
    if cuenta == 0:
        raise ValueError(f"There are no positions. Mark at least one with {MARCA}value{MARCA}.")
    if cuenta % 2 != 0:
        raise ValueError(f"The {MARCA} marks must come in pairs. There are {cuenta} (odd).")
    partes = plantilla.split(MARCA)
    # partes = [trozo, valor, trozo, valor, ..., trozo]  (siempre impar)
    trozos = partes[0::2]
    originales = partes[1::2]
    return trozos, originales


def _reemplazar(trozos, valores):
    """Reconstruye la petición: trozos[0] + valores[0] + trozos[1] + ..."""
    salida = [trozos[0]]
    for i, valor in enumerate(valores):
        salida.append(valor)
        salida.append(trozos[i + 1])
    return "".join(salida)


def preparar_listas(modo, originales, listas_texto, codificar):
    """A partir del modo y de las listas de valores (ya en Python), arma las combinaciones.
    'originales' son los valores que estaban (para las posiciones que no se tocan en Sniper).
    'listas_texto' es una lista de listas de strings (una por posición en pitchfork/cluster,
    o una sola en sniper/battering). 'codificar' aplica el URL-encode a cada valor.

    Devuelve [(etiqueta_posicion, [valores_por_posicion]), ...], SIN la original, y el total.
    Lanza ValueError si falta algo o si se pasa de MAXIMO_ENVIOS."""
    n = len(originales)

    def cod(valor):
        return codificar(valor) if codificar else valor

    if modo in ("sniper", "battering"):
        valores = listas_texto[0]
        if not valores:
            raise ValueError("Add at least one payload to the list.")
        if modo == "sniper":
            # Cada valor en una posición por vez; las otras quedan con su original.
            combinaciones = []
            for pos in range(n):
                for v in valores:
                    fila = list(originales)
                    fila[pos] = cod(v)
                    combinaciones.append((f"pos {pos + 1}", fila))
            total = n * len(valores)
        else:  # battering ram: el mismo valor en todas las posiciones
            combinaciones = [("all", [cod(v)] * n) for v in valores]
            total = len(valores)

    elif modo == "pitchfork":
        if len(listas_texto) != n or any(not lista for lista in listas_texto):
            raise ValueError(f"Pitchfork needs one payload list per position ({n}).")
        largo = min(len(lista) for lista in listas_texto)
        combinaciones = [("parallel", [cod(listas_texto[p][i]) for p in range(n)]) for i in range(largo)]
        total = largo

    elif modo == "cluster":
        if len(listas_texto) != n or any(not lista for lista in listas_texto):
            raise ValueError(f"Cluster bomb needs one payload list per position ({n}).")
        total = 1
        for lista in listas_texto:
            total *= len(lista)
        if total > MAXIMO_ENVIOS:
            raise ValueError(f"That would be {total} requests (max. {MAXIMO_ENVIOS}). Make the lists smaller.")
        combinaciones = [("combination", [cod(v) for v in combo])
                         for combo in itertools.product(*listas_texto)]
    else:
        raise ValueError(f"Unknown attack type: {modo}")

    if total > MAXIMO_ENVIOS:
        raise ValueError(f"That would be {total} requests (max. {MAXIMO_ENVIOS}). Make the lists smaller.")
    return combinaciones, total


def generar(plantilla, modo, listas_texto, codificar=None):
    """Junta todo: devuelve (trozos, tandas, total). La tanda 0 es la original.
    Cada tanda es (etiqueta_posicion, [valores_por_posicion]).
    Para armar la petición N: _reemplazar(trozos, tandas[N][1])."""
    trozos, originales = partir_plantilla(plantilla)
    combinaciones, total = preparar_listas(modo, originales, listas_texto, codificar)
    tandas = [("original", list(originales))] + combinaciones
    return trozos, tandas, total


def texto_de(trozos, valores):
    """La petición completa de una tanda (público, para la interfaz)."""
    return _reemplazar(trozos, valores)


def generar_numeros(desde, hasta, paso):
    """Payload type "Numbers" de Burp: lista de números de 'desde' a 'hasta' (inclusive)
    avanzando de a 'paso'. Devuelve strings (enteros si los tres lo son, si no decimales
    compactos). Vacío si el paso es 0 o el rango no avanza hacia el límite.
    Se corta en MAXIMO_ENVIOS para no generar listas gigantes."""
    try:
        desde, hasta, paso = float(desde), float(hasta), float(paso)
    except (TypeError, ValueError):
        return []
    if paso == 0:
        return []
    if (hasta - desde) * paso < 0:  # el paso va para el lado contrario al límite
        return []
    enteros = all(float(x).is_integer() for x in (desde, hasta, paso))
    valores, actual = [], desde
    while (actual <= hasta + 1e-9) if paso > 0 else (actual >= hasta - 1e-9):
        valores.append(str(int(round(actual))) if enteros else f"{actual:g}")
        actual += paso
        if len(valores) >= MAXIMO_ENVIOS:
            break
    return valores


def grep_match(texto, terminos, sensible=False):
    """Grep - Match de Burp: para cada término devuelve True si aparece en la respuesta.
    Por defecto no distingue mayúsculas/minúsculas."""
    base = texto or ""
    if not sensible:
        base = base.lower()
    salida = {}
    for termino in terminos:
        if not termino:
            continue
        aguja = termino if sensible else termino.lower()
        salida[termino] = aguja in base
    return salida


def grep_extract(texto, patrones):
    """Grep - Extract de Burp: para cada regex devuelve el primer grupo capturado (o el match
    entero si la regex no tiene grupos), "" si no matchea, o "(bad regex)" si la regex está mal."""
    texto = texto or ""
    salida = {}
    for patron in patrones:
        if not patron:
            continue
        try:
            encontrado = re.search(patron, texto)
        except re.error:
            salida[patron] = "(bad regex)"
            continue
        if not encontrado:
            salida[patron] = ""
        elif encontrado.groups():
            salida[patron] = encontrado.group(1)
        else:
            salida[patron] = encontrado.group(0)
    return salida


def estimar_peticiones(modo, posiciones, listas):
    """Cantidad de peticiones que haría el ataque (sin contar la original), para mostrarla
    en vivo ("Request count"). Devuelve 0 si falta algo. No lanza errores (solo estima)."""
    if posiciones <= 0 or not listas or not listas[0]:
        return 0
    if modo == "sniper":
        return posiciones * len(listas[0])
    if modo == "battering":
        return len(listas[0])
    if modo in ("pitchfork", "cluster"):
        usadas = listas[:posiciones]
        if len(usadas) < posiciones or any(not lista for lista in usadas):
            return 0
        if modo == "pitchfork":
            return min(len(lista) for lista in usadas)
        total = 1
        for lista in usadas:
            total *= len(lista)
        return total
    return 0
