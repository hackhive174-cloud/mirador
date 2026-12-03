# Tests del panel Match and replace (Proxy > Options): base y validación, sin red.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_panel_reglas -v

import sqlite3
import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db
from mirador.interfaz import reglas


class TestBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.ruta = Path(self.dir.name) / "p.db"
        self.con = db.conectar(self.ruta)

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def ids(self):
        return [r["id"] for r in db.todas_las_reglas(self.con)]

    def test_agregar_editar_con_comentario(self):
        id_ = db.agregar_regla(self.con, "header", "^Cookie: a=.*$", "Cookie: a=1", True, "lab admin")
        db.editar_regla(self.con, id_, "header", "^Cookie: b=.*$", "Cookie: b=2", False, "otro")
        r = db.todas_las_reglas(self.con)[0]
        self.assertEqual((r["buscar"], r["reemplazar"], r["regex"], r["comentario"]),
                         ("^Cookie: b=.*$", "Cookie: b=2", 0, "otro"))

    def test_up_down_cambia_el_orden_del_motor(self):
        a = db.agregar_regla(self.con, "header", "a", "x", False)
        b = db.agregar_regla(self.con, "header", "b", "x", False)
        c = db.agregar_regla(self.con, "header", "c", "x", False)
        db.mover_regla(self.con, c, -1)
        self.assertEqual(self.ids(), [a, c, b])
        db.mover_regla(self.con, a, -1)  # ya es la primera: no pasa nada
        db.mover_regla(self.con, a, 1)
        self.assertEqual(self.ids(), [c, a, b])
        # El motor las aplica en ese mismo orden
        self.assertEqual([r["id"] for r in db.reglas_activas(self.con)], [c, a, b])

    def test_base_vieja_sin_columnas_nuevas(self):
        # Una base de antes no tenía orden ni comentario: se agregan y respeta el orden por id
        self.con.close()
        ruta = Path(self.dir.name) / "vieja.db"
        vieja = sqlite3.connect(ruta)
        vieja.execute("CREATE TABLE reglas (id INTEGER PRIMARY KEY AUTOINCREMENT, lugar TEXT NOT NULL,"
                      " buscar TEXT NOT NULL, reemplazar TEXT NOT NULL,"
                      " regex INTEGER NOT NULL DEFAULT 0, activa INTEGER NOT NULL DEFAULT 1)")
        vieja.execute("INSERT INTO reglas (lugar, buscar, reemplazar) VALUES ('header', 'a', 'x'), ('body', 'b', 'y')")
        vieja.commit()
        vieja.close()
        self.con = db.conectar(ruta)
        filas = db.todas_las_reglas(self.con)
        self.assertEqual([(r["buscar"], r["comentario"]) for r in filas], [("a", ""), ("b", "")])
        db.mover_regla(self.con, filas[1]["id"], -1)
        self.assertEqual([r["buscar"] for r in db.todas_las_reglas(self.con)], ["b", "a"])
        # Una nueva va al final
        db.agregar_regla(self.con, "url", "c", "z", False)
        self.assertEqual([r["buscar"] for r in db.todas_las_reglas(self.con)], ["b", "a", "c"])


class TestValidar(unittest.TestCase):
    def test_match_vacio_en_header_agrega(self):
        self.assertIsNone(reglas.validar("header", "", "X-Admin: true", False))
        self.assertIsNotNone(reglas.validar("header", "", "sin dos puntos", False))
        self.assertIsNotNone(reglas.validar("body", "", "algo", False))

    def test_regex(self):
        self.assertIsNone(reglas.validar("header", "^Cookie: a=.*$", "Cookie: a=1", True))
        self.assertIn("Invalid regex", reglas.validar("header", "(", "x", True))
        self.assertIsNone(reglas.validar("header", "(", "x", False))  # literal: vale

    def test_texto_reemplazo(self):
        self.assertEqual(reglas.texto_reemplazo({"reemplazar": "", "lugar": "header"}),
                         "(remove the matched header)")
        self.assertEqual(reglas.texto_reemplazo({"reemplazar": "z", "lugar": "body"}), "z")


if __name__ == "__main__":
    unittest.main()
