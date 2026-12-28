# Segundo check con IA de los issues (Review with AI). Lógica pura, sin NiceGUI.
#
# Fase 1: decide si un issue se puede revisar y arma el texto censurado. Todavía NO hay
# ninguna IA conectada: este módulo no manda nada.

from mirador.interfaz import censurar, scope


def motivo_no_revisable(url, preparadas) -> str:
    """Por qué NO se puede mandar a revisar esa URL, o "" si se puede. Más estricto que el
    aviso del Repeater: sin reglas de incluir tampoco se puede."""
    if not preparadas[0]:
        return "Add an include rule in Target > Scope first"
    dentro, motivo = scope.explicar(url, preparadas)
    return "" if dentro else f"Out of scope: {motivo}"


def preparar(hallazgo, fila, preparadas) -> dict:
    """El texto exacto a revisar: {"texto", "conteo"}. ValueError si no está en scope."""
    motivo = motivo_no_revisable(fila["url"], preparadas)
    if motivo:
        raise ValueError(motivo)
    return censurar.texto_issue(hallazgo, fila)
