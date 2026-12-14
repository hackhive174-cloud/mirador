# Tests de importar el scope desde el CSV de HackerOne (sin red ni pantalla).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope_csv -v

import sqlite3
import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db
from mirador.interfaz import scope, scope_csv

EJEMPLO = Path(__file__).with_name("ejemplo_scope_h1.csv")
CABEZA = "identifier,asset_type,eligible_for_submission,eligible_for_bounty\n"


class TestParsearCsv(unittest.TestCase):
    def test_csv_de_ejemplo(self):
        r = scope_csv.parsear_csv(EJEMPLO.read_text(encoding="utf-8"))
        self.assertEqual(r.error, "")
        self.assertEqual(r.incluir, ["*.ejemplo.com", "*.pagos-ejemplo.com", "app.otro-ejemplo.com"])
        self.assertEqual(r.excluir, [])
        self.assertEqual([(a.identificador, a.tipo) for a in r.fuera],
                         [("10.0.0.0/24", "CIDR"), ("https://github.com/ejemplo/app", "SOURCE_CODE")])
        # eligible_for_bounty se conserva para mostrarlo
        sin_bounty = [a.identificador for a in r.web if not a.recompensa]
        self.assertEqual(sin_bounty, ["*.pagos-ejemplo.com"])

    def test_no_enviable_va_a_excluir(self):
        r = scope_csv.parsear_csv(CABEZA + "*.a.com,WILDCARD,true,true\nadmin.a.com,URL,false,false\n")
        self.assertEqual((r.incluir, r.excluir), (["*.a.com"], ["admin.a.com"]))

    def test_mapeo_por_tipo(self):
        texto = CABEZA + (
            "a.com,WILDCARD,true,true\n"               # wildcard sin '*.': se agrega
            "https://B.com:8443/login,URL,true,true\n"  # URL: solo el host
            "c.com,DOMAIN,true,true\n"
            "1.2.3.4,IP_ADDRESS,true,true\n"
            "com.ejemplo.app,GOOGLE_PLAY_APP_ID,true,true\n"
            "123456,APPLE_STORE_APP_ID,true,true\n"
            "algo,OTHER,true,true\n"
        )
        r = scope_csv.parsear_csv(texto)
        self.assertEqual(r.incluir, ["*.a.com", "b.com", "c.com"])
        self.assertEqual([a.tipo for a in r.fuera],
                         ["IP_ADDRESS", "GOOGLE_PLAY_APP_ID", "APPLE_STORE_APP_ID", "OTHER"])

    def test_comodin_de_tld_queda_afuera_con_motivo(self):
        r = scope_csv.parsear_csv(CABEZA + "*.ejemplo.*,WILDCARD,true,true\n")
        self.assertEqual(r.incluir, [])
        self.assertEqual(len(r.fuera), 1)
        self.assertIn("not supported", r.fuera[0].motivo)

    def test_varios_dominios_en_una_celda(self):
        r = scope_csv.parsear_csv(CABEZA + '"a.com, b.com",DOMAIN,true,true\n')
        self.assertEqual(r.incluir, ["a.com", "b.com"])

    def test_encabezados_con_bom_y_mayusculas(self):
        texto = "﻿Identifier, Asset_Type ,ELIGIBLE_FOR_SUBMISSION,eligible_for_bounty\n*.a.com,wildcard,TRUE,false\n"
        r = scope_csv.parsear_csv(texto)
        self.assertEqual((r.error, r.incluir), ("", ["*.a.com"]))


class TestErrores(unittest.TestCase):
    def test_vacio(self):
        self.assertIn("empty", scope_csv.parsear_csv("").error)

    def test_falta_columna(self):
        r = scope_csv.parsear_csv("identifier,asset_type\n*.a.com,WILDCARD\n")
        self.assertIn("eligible_for_submission", r.error)
        self.assertIn("eligible_for_bounty", r.error)
        self.assertEqual(r.incluir, [])

    def test_no_es_csv(self):
        self.assertIn("missing column", scope_csv.parsear_csv("hola, esto no es\nun csv").error)

    def test_fila_rota(self):
        r = scope_csv.parsear_csv(CABEZA + "*.a.com,WILDCARD,true,true,de,mas\n")
        self.assertIn("line 2", r.error)

    def test_sin_assets(self):
        self.assertIn("no assets", scope_csv.parsear_csv(CABEZA).error)

    def test_comillas_sin_cerrar_no_tira_excepcion(self):
        r = scope_csv.parsear_csv(CABEZA + '"*.a.com,WILDCARD,true,true\n')
        self.assertTrue(r.error)


class TestImportarALaBase(unittest.TestCase):
    def test_convive_con_las_manuales_sin_duplicar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            con = db.conectar(Path(carpeta) / "p.db")
            db.agregar_regla_scope(con, "incluir", "*.ejemplo.com")  # cargada a mano
            r = scope_csv.parsear_csv(EJEMPLO.read_text(encoding="utf-8"))
            self.assertEqual(scope.importar_patrones(con, r.incluir, r.excluir), (2, 0))
            # Importar de nuevo no agrega nada
            self.assertEqual(scope.importar_patrones(con, r.incluir, r.excluir), (0, 0))
            patrones = [f["patron"] for f in db.reglas_scope(con)]
            self.assertEqual(sorted(patrones),
                             ["*.ejemplo.com", "*.pagos-ejemplo.com", "app.otro-ejemplo.com"])
            preparadas = scope.cargar(con)
            self.assertTrue(scope.en_scope("https://api.pagos-ejemplo.com/x", preparadas))
            self.assertTrue(scope.en_scope("https://app.otro-ejemplo.com/", preparadas))
            self.assertFalse(scope.en_scope("https://x.app.otro-ejemplo.com/", preparadas))  # host exacto
            self.assertFalse(scope.en_scope("http://10.0.0.5/", preparadas))  # el CIDR no entró
            con.close()


class TestPersistencia(unittest.TestCase):
    """Bounty por regla y cuadro "Outside mirador's reach" guardados en la base (CSV-4/5)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.ruta = Path(self.dir.name) / "p.db"

    def tearDown(self):
        self.dir.cleanup()

    def importar(self, con):
        r = scope_csv.parsear_csv(EJEMPLO.read_text(encoding="utf-8"))
        scope.importar_patrones(con, r.incluir, r.excluir, r.bounty)
        db.guardar_fuera_scope(con, r.fuera_para_guardar())

    def bounty_de(self, con):
        return {f["patron"]: f["bounty"] for f in db.reglas_scope(con)}

    def test_bounty_se_guarda_y_manual_queda_sin_dato(self):
        con = db.conectar(self.ruta)
        db.agregar_regla_scope(con, "incluir", "manual.com")
        self.importar(con)
        con.close()
        con = db.conectar(self.ruta)  # "reabrir mirador"
        self.assertEqual(self.bounty_de(con), {
            "manual.com": None, "*.ejemplo.com": 1, "*.pagos-ejemplo.com": 0, "app.otro-ejemplo.com": 1,
        })
        con.close()

    def test_regla_manual_existente_recibe_el_dato(self):
        con = db.conectar(self.ruta)
        db.agregar_regla_scope(con, "incluir", "*.pagos-ejemplo.com")  # a mano: sin dato
        self.assertIsNone(self.bounty_de(con)["*.pagos-ejemplo.com"])
        self.importar(con)
        self.assertEqual(self.bounty_de(con)["*.pagos-ejemplo.com"], 0)
        self.assertEqual(len(db.reglas_scope(con)), 3)  # no se duplicó
        con.close()

    def test_excluir_no_lleva_bounty(self):
        con = db.conectar(self.ruta)
        r = scope_csv.parsear_csv(CABEZA + "admin.a.com,URL,false,true\n")
        scope.importar_patrones(con, r.incluir, r.excluir, r.bounty)
        self.assertIsNone(db.reglas_scope(con)[0]["bounty"])
        con.close()

    def test_fuera_de_alcance_sobrevive_y_no_se_duplica(self):
        con = db.conectar(self.ruta)
        self.importar(con)
        con.close()
        con = db.conectar(self.ruta)
        self.importar(con)  # importar otra vez no duplica
        filas = db.fuera_scope(con)
        self.assertEqual([(f["identificador"], f["tipo"]) for f in filas],
                         [("10.0.0.0/24", "CIDR"), ("https://github.com/ejemplo/app", "SOURCE_CODE")])
        self.assertEqual((filas[0]["enviable"], filas[0]["recompensa"]), (1, 0))
        self.assertEqual(filas[1]["motivo"], "not a web asset")
        db.borrar_fuera_scope(con)
        self.assertEqual(db.fuera_scope(con), [])
        con.close()

    def test_base_vieja_sin_campos_nuevos_carga_igual(self):
        # Base creada por una versión anterior: scope_reglas sin "bounty" y sin tabla scope_fuera
        vieja = sqlite3.connect(self.ruta)
        vieja.execute("CREATE TABLE scope_reglas (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                      " tipo TEXT NOT NULL, patron TEXT NOT NULL, activa INTEGER NOT NULL DEFAULT 1)")
        vieja.execute("INSERT INTO scope_reglas (tipo, patron) VALUES ('incluir', '*.vieja.com')")
        vieja.commit()
        vieja.close()
        con = db.conectar(self.ruta)
        self.assertEqual(self.bounty_de(con), {"*.vieja.com": None})
        self.assertEqual(db.fuera_scope(con), [])
        self.importar(con)  # y el import funciona encima
        self.assertEqual(self.bounty_de(con)["*.ejemplo.com"], 1)
        self.assertTrue(scope.en_scope("https://x.vieja.com/", scope.cargar(con)))
        con.close()


if __name__ == "__main__":
    unittest.main()
