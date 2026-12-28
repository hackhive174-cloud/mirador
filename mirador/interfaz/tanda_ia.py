# Tanda de Review with AI: revisa varios issues, de a uno. Sin NiceGUI, para poder testearla.
#
# La tanda es UNA sola para todo el programa (como ESCANEO): sigue aunque se recargue la página.
# Cada opinión se guarda apenas llega, así que si se corta no se pierde lo hecho.

import asyncio
import json

from mirador.guardado import db
from mirador.interfaz import revision_ia, scope

FALLAS_SEGUIDAS = 3   # con tantas fallas al hilo se corta: seguir solo gastaría cuota

# Issues que la IA está revisando ahora mismo (de a uno o en tanda)
REVISANDO = set()


def candidatos(filas, preparadas) -> list:
    """De las filas que se ven en la tabla, las que faltan revisar: nuevas, en scope y sin
    opinión de la IA."""
    return [f for f in filas
            if f["estado"] == "nuevo" and not f["ia_veredicto"] and f["id"] not in REVISANDO
            and not revision_ia.motivo_no_revisable(f["url"], preparadas)]


def preparar(filas) -> list:
    """Censura cada issue: [{"id", "clase", "nombre", "url", "texto", "conteo"}]. Es lo que se
    muestra antes de mandar y lo que se manda. Tarda: llamarla en un hilo."""
    lista = []
    con = db.conectar()
    try:
        preparadas = scope.cargar(con)
        for f in filas:
            peticion = db.obtener(con, f["id_peticion"])
            if peticion is None:
                continue
            try:
                datos = revision_ia.preparar(f, peticion, preparadas)
            except ValueError:   # salió del scope mientras tanto
                continue
            lista.append({"id": f["id"], "clase": f["clase"], "nombre": f["nombre"],
                          "url": f["url"], **datos})
    finally:
        con.close()
    return lista


def motivo_salteo(item) -> str:
    """Por qué ya no corresponde mandar este issue, o "". Se mira justo antes de cada envío:
    en el medio se pudo borrar, revisar o cambiar el scope."""
    con = db.conectar()
    try:
        actual = next((f for f in db.hallazgos(con) if f["id"] == item["id"]), None)
        if actual is None:
            return "deleted"
        if actual["estado"] != "nuevo" or actual["ia_veredicto"] or item["id"] in REVISANDO:
            return "already handled"
        return revision_ia.motivo_no_revisable(actual["url"], scope.cargar(con))
    finally:
        con.close()


def revisar_y_guardar(id_hallazgo, clase, texto, preguntar, motor) -> dict:
    """Le pregunta a la IA y guarda su opinión. Bloquea: llamarla en un hilo."""
    r = revision_ia.revisar(clase, texto, preguntar)
    con = db.conectar()
    try:
        db.guardar_revision_ia(con, id_hallazgo, r["veredicto"], json.dumps(r, ensure_ascii=False), motor)
    finally:
        con.close()
    return r


class Tanda:
    def __init__(self):
        self.corriendo = False
        self.parar = False
        self.total = self.hechos = self.fallas = self.salteados = 0
        self.mensaje = ""   # cómo terminó la última

    @property
    def progreso(self) -> str:
        if not self.corriendo:
            return self.mensaje
        actual = min(self.hechos + self.fallas + self.salteados + 1, self.total)
        return (f"Stopping after issue {actual}..." if self.parar
                else f"AI reviewing {actual} of {self.total}...")

    def detener(self):
        """Termina el issue que está en curso (ya se mandó) y no manda ninguno más."""
        self.parar = True

    async def correr(self, items, preguntar, motor, al_cambiar=lambda: None):
        """Revisa los items de a uno. al_cambiar() avisa a las páginas que se redibujen."""
        if self.corriendo:
            return
        self.corriendo, self.parar, self.mensaje = True, False, ""
        self.total, self.hechos, self.fallas, self.salteados = len(items), 0, 0, 0
        seguidas, corte = 0, ""
        try:
            for item in items:
                if self.parar:
                    corte = "Stopped"
                    break
                if motivo_salteo(item):
                    self.salteados += 1
                    continue
                REVISANDO.add(item["id"])
                al_cambiar()
                try:
                    await asyncio.to_thread(revisar_y_guardar, item["id"], item["clase"],
                                            item["texto"], preguntar, motor)
                    self.hechos += 1
                    seguidas = 0
                except revision_ia.ErrorIA as error:
                    self.fallas += 1
                    seguidas += 1
                    if error.corta or seguidas >= FALLAS_SEGUIDAS:
                        corte = f"Stopped: {error}"
                        break
                finally:
                    REVISANDO.discard(item["id"])
        except Exception as error:   # que un imprevisto no deje la tanda "corriendo" para siempre
            corte = f"Stopped by an unexpected error: {error}"
        finally:
            self.corriendo = False
            partes = [f"{self.hechos} of {self.total} reviewed"]
            if self.fallas:
                partes.append(f"{self.fallas} failed")
            if self.salteados:
                partes.append(f"{self.salteados} skipped")
            self.mensaje = " · ".join([corte or "AI review finished", *partes])
            al_cambiar()


TANDA = Tanda()
