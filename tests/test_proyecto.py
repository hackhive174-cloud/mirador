# Tests de "New project": backup + borrado por partes (sin red ni navegador).
import sqlite3
import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db, proyecto


class TestNuevoProyecto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.carpeta = Path(self.dir.name)
        self.con = db.conectar(self.carpeta / "p.db")
        idp = db.guardar_peticion(self.con, "GET", "https://a.com/", [], None)
        db.guardar_respuesta(self.con, idp, 200, [], b"x")
        db.guardar_hallazgo(self.con, idp, "disclosure", "high", "AWS access key")
        db.agregar_regla_scope(self.con, "incluir", "*.a.com", bounty=1)
        db.guardar_fuera_scope(self.con, [{"identificador": "10.0.0.0/8", "tipo": "CIDR",
                                           "enviable": True, "recompensa": False, "motivo": "x"}])
        self.con.execute("INSERT INTO reglas (lugar, buscar, reemplazar) VALUES ('header', 'a', 'b')")
        self.con.commit()
        db.guardar_ajuste(self.con, "tema", "oscuro")

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def test_contar(self):
        self.assertEqual(proyecto.contar(self.con),
                         {"historial": 1, "issues": 1, "scope": 2, "reglas": 1})

    def test_backup_tiene_todo(self):
        ruta = proyecto.respaldar(self.con, self.carpeta / "backups")
        self.assertTrue(ruta.exists())
        copia = sqlite3.connect(ruta)
        try:
            self.assertEqual(copia.execute("SELECT count(*) FROM peticiones").fetchone()[0], 1)
            self.assertEqual(copia.execute("SELECT count(*) FROM scope_reglas").fetchone()[0], 1)
        finally:
            copia.close()
        # Dos backups seguidos no se pisan
        otra = proyecto.respaldar(self.con, self.carpeta / "backups")
        self.assertNotEqual(ruta, otra)

    def test_borrar_todo_conserva_ajustes(self):
        ruta, borrados = proyecto.nuevo_proyecto(self.con, proyecto.PARTES, self.carpeta / "backups")
        self.assertTrue(ruta.exists())
        self.assertEqual(borrados, {"historial": 1, "issues": 1, "scope": 2, "reglas": 1})
        self.assertEqual(proyecto.contar(self.con),
                         {"historial": 0, "issues": 0, "scope": 0, "reglas": 0})
        self.assertEqual(db.leer_ajuste(self.con, "tema", "claro"), "oscuro")

    def test_historial_arrastra_issues(self):
        borrados = proyecto.reiniciar(self.con, ["historial"])
        self.assertEqual(set(borrados), {"historial", "issues"})
        c = proyecto.contar(self.con)
        self.assertEqual((c["historial"], c["issues"], c["scope"], c["reglas"]), (0, 0, 2, 1))

    def test_historial_borra_resultados_y_lote_de_discover(self):
        db.agregar_fila_discover(self.con, 1, {"n": 1})
        db.guardar_lote(self.con, [{"base": "https://a.com/", "host": "a.com", "perfil": "web",
                                    "motivo": "", "regla": "", "vistas": 0, "bounty": None}], {})
        proyecto.reiniciar(self.con, ["scope"])           # sin historial: quedan
        self.assertEqual(len(db.filas_discover(self.con)), 1)
        proyecto.reiniciar(self.con, ["historial"])
        self.assertEqual(db.filas_discover(self.con), [])
        self.assertEqual(db.leer_lote(self.con), (None, []))

    def test_solo_issues_deja_el_resto(self):
        proyecto.reiniciar(self.con, ["issues"])
        self.assertEqual(proyecto.contar(self.con),
                         {"historial": 1, "issues": 0, "scope": 2, "reglas": 1})

    def test_partes_desconocidas_se_ignoran(self):
        self.assertEqual(proyecto.reiniciar(self.con, ["ajustes", "nada"]), {})
        self.assertEqual(proyecto.contar(self.con)["historial"], 1)


class TestPreferenciaTema(unittest.TestCase):
    """La rueda de Settings guarda el Dark mode en ajustes y New project no lo borra."""

    def test_guardar_leer_y_sobrevive_a_new_project(self):
        from unittest import mock
        from mirador.interfaz import panel_configuracion as conf
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "p.db"
            conectar_real = db.conectar   # el patch cambia db.conectar para todos
            with mock.patch.object(conf.db, "conectar", lambda: conectar_real(ruta)):
                self.assertFalse(conf.leer_oscuro())   # por defecto: claro
                conf.guardar_oscuro(True)
                self.assertTrue(conf.leer_oscuro())
                con = conectar_real(ruta)
                try:
                    proyecto.nuevo_proyecto(con, proyecto.PARTES, Path(d) / "backups")
                finally:
                    con.close()
                self.assertTrue(conf.leer_oscuro())
                conf.guardar_oscuro(False)
                self.assertFalse(conf.leer_oscuro())


if __name__ == "__main__":
    unittest.main()
