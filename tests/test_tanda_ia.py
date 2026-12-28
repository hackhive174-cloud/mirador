# Tests de la tanda de Review with AI, con base temporal y motor simulado (no llama a ninguna IA).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_tanda_ia -v

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mirador.guardado import db
from mirador.interfaz import scope, tanda_ia
from mirador.interfaz.revision_ia import ErrorIA

BUENA = {"veredicto": "no-paga", "motivo": "m", "impacto": "", "falta_verificar": "", "pasos": []}


class TestTanda(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ruta = Path(carpeta.name) / "p.db"
        original = db.conectar
        parche = mock.patch.object(db, "conectar", lambda *a: original(ruta))
        parche.start()
        self.addCleanup(parche.stop)
        self.con = db.conectar()
        self.addCleanup(self.con.close)
        db.agregar_regla_scope(self.con, "incluir", "a.com")
        self.ids = [self.nuevo(f"https://a.com/{i}") for i in range(4)]
        self.textos, self.fallar = [], {}
        self.tanda = tanda_ia.Tanda()
        tanda_ia.REVISANDO.clear()

    def nuevo(self, url):
        p = db.guardar_peticion(self.con, "GET", url, [["Cookie", "s=secreto12345"]], None)
        db.guardar_respuesta(self.con, p, 200, [], b"x")
        return db.guardar_hallazgo(self.con, p, "clickjacking", "low", "n")

    def filas(self):
        return {f["id"]: f for f in db.hallazgos(self.con)}

    def items(self):
        filas = sorted(self.filas().values(), key=lambda f: f["id"])
        return tanda_ia.preparar(tanda_ia.candidatos(filas, scope.cargar(self.con)))

    def preguntar(self, sistema, usuario, schema):
        self.textos.append(usuario)
        error = self.fallar.get(len(self.textos))
        if error:
            raise error
        return BUENA

    async def correr(self, al_cambiar=lambda: None):
        await self.tanda.correr(self.items(), self.preguntar, "falso", al_cambiar)

    async def test_revisa_todos_censurados_y_no_toca_el_estado(self):
        await self.correr()
        self.assertEqual(len(self.textos), 4)
        self.assertNotIn("secreto12345", "".join(self.textos))
        for f in self.filas().values():
            self.assertEqual((f["ia_veredicto"], f["estado"]), ("no-paga", "nuevo"))
        self.assertEqual(self.tanda.mensaje, "AI review finished · 4 of 4 reviewed")
        self.assertEqual(self.items(), [])   # ya no queda nada pendiente

    def test_candidatos(self):
        self.nuevo("https://tercero.com/")
        db.cambiar_estado_hallazgo(self.con, self.ids[0], "descartado")
        db.guardar_revision_ia(self.con, self.ids[1], "dudoso", "{}", "x")
        self.assertEqual([i["id"] for i in self.items()], self.ids[2:])
        self.assertEqual(tanda_ia.candidatos(self.filas().values(), scope.preparar([])), [])

    async def test_stop_termina_el_actual_y_no_manda_mas(self):
        def al_cambiar():
            if len(self.textos) == 1:
                self.tanda.detener()
        await self.correr(al_cambiar)
        self.assertEqual(len(self.textos), 2)
        self.assertEqual(self.tanda.mensaje, "Stopped · 2 of 4 reviewed")
        self.assertFalse(self.tanda.corriendo)
        self.assertEqual(len(self.items()), 2)   # se puede seguir después

    async def test_sin_cuota_corta_y_guarda_lo_hecho(self):
        self.fallar = {2: ErrorIA("limit reached", corta=True)}
        await self.correr()
        self.assertEqual(len(self.textos), 2)
        self.assertIn("limit reached", self.tanda.mensaje)
        self.assertEqual(self.filas()[self.ids[0]]["ia_veredicto"], "no-paga")

    async def test_una_falla_suelta_no_corta(self):
        self.fallar = {2: ErrorIA("timeout")}
        await self.correr()
        self.assertEqual((self.tanda.hechos, self.tanda.fallas), (3, 1))

    async def test_varias_fallas_seguidas_cortan(self):
        self.fallar = {n: ErrorIA("timeout") for n in range(1, 9)}
        await self.correr()
        self.assertEqual(len(self.textos), tanda_ia.FALLAS_SEGUIDAS)

    async def test_error_inesperado_no_la_deja_trabada(self):
        self.fallar = {1: RuntimeError("x")}
        await self.correr()
        self.assertFalse(self.tanda.corriendo)
        self.assertEqual(tanda_ia.REVISANDO, set())

    async def test_vuelve_a_mirar_antes_de_cada_envio(self):
        """Si en el medio se borra, se descarta o sale del scope, no se manda."""
        items = self.items()
        db.borrar_hallazgo(self.con, self.ids[0])
        db.cambiar_estado_hallazgo(self.con, self.ids[1], "descartado")
        db.agregar_regla_scope(self.con, "excluir", "a.com/2")
        await self.tanda.correr(items, self.preguntar, "falso")
        self.assertEqual(len(self.textos), 1)
        self.assertIn("https://a.com/3", self.textos[0])
        self.assertEqual(self.tanda.salteados, 3)


if __name__ == "__main__":
    unittest.main()
