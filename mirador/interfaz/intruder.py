# Lógica de los modos del Fuzzer (Fase 5), sin interfaz, para poder testearla sola.
#
# Una plantilla tiene una o varias posiciones, cada una entre dos marcas §:
#     usuario=§admin§&clave=§1234§
# Según el modo, se arman las tandas de valores (una por posición) y se reemplaza
# cada § por su valor. La fila 0 siempre es la original (los valores que estaban).

import itertools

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
        raise ValueError(f"No hay ninguna posición. Marcá al menos una con {MARCA}valor{MARCA}.")
    if cuenta % 2 != 0:
        raise ValueError(f"Las marcas {MARCA} tienen que venir de a pares. Hay {cuenta} (impar).")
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
            raise ValueError("Poné al menos un valor en la lista.")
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
            combinaciones = [("todas", [cod(v)] * n) for v in valores]
            total = len(valores)

    elif modo == "pitchfork":
        if len(listas_texto) != n or any(not lista for lista in listas_texto):
            raise ValueError(f"Pitchfork necesita una lista de valores por cada posición ({n}).")
        largo = min(len(lista) for lista in listas_texto)
        combinaciones = [("en paralelo", [cod(listas_texto[p][i]) for p in range(n)]) for i in range(largo)]
        total = largo

    elif modo == "cluster":
        if len(listas_texto) != n or any(not lista for lista in listas_texto):
            raise ValueError(f"Cluster bomb necesita una lista de valores por cada posición ({n}).")
        total = 1
        for lista in listas_texto:
            total *= len(lista)
        if total > MAXIMO_ENVIOS:
            raise ValueError(f"Serían {total} envíos (máx. {MAXIMO_ENVIOS}). Achicá las listas.")
        combinaciones = [("combinación", [cod(v) for v in combo])
                         for combo in itertools.product(*listas_texto)]
    else:
        raise ValueError(f"Modo desconocido: {modo}")

    if total > MAXIMO_ENVIOS:
        raise ValueError(f"Serían {total} envíos (máx. {MAXIMO_ENVIOS}). Achicá las listas.")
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
