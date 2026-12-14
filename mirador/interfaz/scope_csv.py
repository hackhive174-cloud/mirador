# Importar scope desde el CSV que exporta HackerOne (página del programa > Scope > "Download CSV").
# Lógica pura, sin NiceGUI: recibe el texto del CSV y devuelve qué patrones van a Scope
# y qué assets quedan fuera del alcance de mirador. La UI (panel_scope.py) lo consume.
#
# Mapeo por asset_type:
#   WILDCARD        -> patrón comodín '*.dominio' (mismo formato que el alta manual)
#   URL / DOMAIN    -> host exacto
#   todo lo demás   -> NO va al Scope (CIDR, IP_ADDRESS, SOURCE_CODE, *_APP_ID, OTHER...):
#                      se lista aparte para verlo, el proxy no lo usa
# eligible_for_submission = true  -> regla de incluir
# eligible_for_submission = false -> regla de excluir (en HackerOne es lo "out of scope")

import csv
import io
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from mirador.interfaz import scope

COLUMNAS = ("identifier", "asset_type", "eligible_for_submission", "eligible_for_bounty")
TIPOS_WEB = ("WILDCARD", "URL", "DOMAIN")
VERDADERO = ("true", "t", "yes", "y", "1")


@dataclass
class Asset:
    """Una fila del CSV, tal como se muestra en pantalla."""
    identificador: str
    tipo: str
    enviable: bool    # eligible_for_submission
    recompensa: bool  # eligible_for_bounty
    motivo: str = ""  # por qué no entró al Scope (solo para los que quedan afuera)


@dataclass
class ResultadoCsv:
    error: str = ""                                   # si no está vacío, no se importa nada
    incluir: list = field(default_factory=list)       # patrones de mirador
    excluir: list = field(default_factory=list)
    web: list = field(default_factory=list)           # Asset que sí entraron (para el resumen)
    fuera: list = field(default_factory=list)         # Asset fuera del alcance de mirador

    @property
    def bounty(self) -> dict:
        """{patrón de incluir: eligible_for_bounty}. Si un patrón se repite, gana 'paga'."""
        salida = {}
        for a in self.web:
            if a.enviable:
                salida[a.identificador] = salida.get(a.identificador, False) or a.recompensa
        return salida

    def fuera_para_guardar(self) -> list:
        """Los assets fuera de alcance como dicts, listos para db.guardar_fuera_scope."""
        return [{"identificador": a.identificador, "tipo": a.tipo, "enviable": a.enviable,
                 "recompensa": a.recompensa, "motivo": a.motivo} for a in self.fuera]


def _booleano(valor):
    return (valor or "").strip().lower() in VERDADERO


def _host(texto):
    """'https://App.Ejemplo.com:443/x' -> 'app.ejemplo.com'. '*.a.com' -> '*.a.com'. '' si no se entiende."""
    t = texto.strip()
    # urlsplit no acepta '*' en el host: se saca el '*.' del principio y se vuelve a poner al final
    t = re.sub(r"^(?i:https?)://", "", t)
    comodin = t.startswith("*.")
    if comodin:
        t = t[2:]
    if "://" not in t:
        t = "//" + t
    try:
        host = (urlsplit(t).hostname or "").strip(".")
    except ValueError:
        return ""
    if not host:
        return ""
    return ("*." if comodin else "") + host


def patron_de_asset(identificador, tipo):
    """Pasa un identifier de HackerOne a un patrón de mirador. Devuelve (patrón, motivo_si_falla)."""
    host = _host(identificador)
    if tipo == "WILDCARD" and host and not host.startswith("*."):
        host = "*." + host  # 'ejemplo.com' marcado como WILDCARD = con subdominios
    if not host or not scope.parsear_patron(host):
        return "", "pattern not supported by mirador (e.g. TLD wildcard like example.*)"
    return host, ""


def parsear_csv(texto):
    """Lee el CSV de scope de HackerOne. Nunca tira excepción: los problemas van en .error."""
    resultado = ResultadoCsv()
    texto = (texto or "").lstrip("﻿")  # BOM que deja Excel
    if not texto.strip():
        resultado.error = "The file is empty."
        return resultado

    try:
        lector = csv.DictReader(io.StringIO(texto), strict=True)  # strict: comillas rotas = error
        encabezados = [(h or "").strip().lower() for h in (lector.fieldnames or [])]
        faltan = [c for c in COLUMNAS if c not in encabezados]
        if faltan:
            resultado.error = (
                f"This does not look like a HackerOne scope CSV: missing column(s) {', '.join(faltan)}. "
                f"Expected: {', '.join(COLUMNAS)}."
            )
            return resultado
        lector.fieldnames = encabezados  # para leer las columnas sin importar mayúsculas/espacios

        for numero, fila in enumerate(lector, start=2):  # la 1 es el encabezado
            if None in fila:  # más celdas que encabezados: fila rota
                resultado.error = f"Malformed CSV: line {numero} has more cells than the header."
                return resultado
            identificador = (fila.get("identifier") or "").strip()
            if not identificador:
                continue
            tipo = (fila.get("asset_type") or "").strip().upper()
            enviable = _booleano(fila.get("eligible_for_submission"))
            recompensa = _booleano(fila.get("eligible_for_bounty"))

            if tipo not in TIPOS_WEB:
                resultado.fuera.append(Asset(identificador, tipo or "(empty)", enviable, recompensa,
                                             "not a web asset"))
                continue

            # Una celda a veces trae varios dominios separados por coma
            for parte in [p for p in re.split(r"[,\s]+", identificador) if p]:
                patron, motivo = patron_de_asset(parte, tipo)
                if not patron:
                    resultado.fuera.append(Asset(parte, tipo, enviable, recompensa, motivo))
                    continue
                (resultado.incluir if enviable else resultado.excluir).append(patron)
                resultado.web.append(Asset(patron, tipo, enviable, recompensa))
    except csv.Error as error:
        resultado = ResultadoCsv(error=f"Malformed CSV: {error}")

    if not resultado.error and not resultado.web and not resultado.fuera:
        resultado.error = "The CSV has the right columns but no assets."
    return resultado
