# Tests de la Fase 6: importar scope, evidencia y exportar revisión (sin red ni pantalla).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_integracion -v

import json
import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db
from mirador.interfaz import integracion, scope


def fila(id=1, metodo="GET", url="https://api.ejemplo.com/v1/x?a=1", status=200,
         marcada=0, nota="", tags="", origen="proxy"):
    return {
        "id": id, "fecha": "2026-11-02T10:00:00", "metodo": metodo, "url": url,
        "req_headers": json.dumps([["Host", "api.ejemplo.com"], ["User-Agent", "mirador"]]),
        "req_body": b"", "status": status, "resp_headers": json.dumps([["Content-Type", "application/json"]]),
        "resp_body": b'{"ok":true}', "origen": origen, "marcada": marcada, "nota": nota, "tags": tags,
    }


class TestImportarScope(unittest.TestCase):
    def test_desde_scope_json(self):
        datos = {
            "in_scope": ["*.ejemplo.com", "api.example.net", "example.com.*", "foo.*.com"],
            "out_of_scope": ["admin.ejemplo.com", "/static"],
        }
        incluir, excluir = integracion.patrones_desde_scope_json(datos)
        self.assertEqual(incluir, ["*.ejemplo.com", "api.example.net"])  # se saltan los comodines raros
        self.assertEqual(excluir, ["admin.ejemplo.com", "/static"])

    def test_desde_lista(self):
        texto = "*.ejemplo.com\n# comentario\n  \napi.example.net\n!admin.ejemplo.com\n- /static\na.*.com"
        incluir, excluir = integracion.patrones_desde_lista(texto)
        self.assertEqual(incluir, ["*.ejemplo.com", "api.example.net"])
        self.assertEqual(excluir, ["admin.ejemplo.com", "/static"])

    def test_importar_a_la_base_sin_duplicar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            con = db.conectar(Path(carpeta) / "p.db")
            n_inc, n_exc = scope.importar_patrones(con, ["*.a.com", "*.a.com", "b.com"], ["/static"])
            self.assertEqual((n_inc, n_exc), (2, 1))
            # Repetir no agrega nada
            self.assertEqual(scope.importar_patrones(con, ["*.a.com"], ["/static"]), (0, 0))
            r = scope.cargar(con)
            self.assertTrue(scope.en_scope("https://x.a.com/", r))
            self.assertFalse(scope.en_scope("https://x.a.com/static", r))
            con.close()


class TestArchivosAsistente(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.base = Path(self.dir.name)
        (self.base / "scope").mkdir()
        (self.base / "scope" / "demo.scope.json").write_text(
            json.dumps({"in_scope": ["*.demo.com"], "out_of_scope": ["/admin"]}), encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def test_programas_y_leer(self):
        self.assertEqual(integracion.programas(self.base), ["demo"])
        incluir, excluir = integracion.leer_scope_programa(self.base, "demo")
        self.assertEqual((incluir, excluir), (["*.demo.com"], ["/admin"]))

    def test_programas_carpeta_inexistente(self):
        self.assertEqual(integracion.programas(self.base / "no-hay"), [])

    def test_guardar_evidencia_escribe_json_y_txt(self):
        ruta = integracion.guardar_evidencia(self.base, "demo", fila(id=7), nota="probar IDOR")
        self.assertTrue(ruta.exists() and ruta.suffix == ".json")
        self.assertTrue(ruta.with_suffix(".txt").exists())
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        self.assertEqual((datos["id_mirador"], datos["programa"], datos["nota"]), (7, "demo", "probar IDOR"))
        self.assertIn("GET https://api.ejemplo.com", datos["peticion_cruda"])
        self.assertIn("carpeta" if False else "evidencia-mirador", str(ruta))

    def test_programa_con_nombre_peligroso_no_escapa(self):
        ruta = integracion.guardar_evidencia(self.base, "../escape", fila())
        self.assertIn("evidencia-mirador", str(ruta))
        # Lo importante: el archivo queda DENTRO de base/findings, sin salirse con ../
        self.assertTrue(ruta.resolve().is_relative_to((self.base / "findings").resolve()))


class TestEvidenciaYRevision(unittest.TestCase):
    def test_evidencia_texto(self):
        texto = integracion.evidencia_texto(fila(tags="idor, auth", nota="revisar"), "miprog")
        self.assertIn("Programa: miprog", texto)
        self.assertIn("Tags: idor, auth", texto)
        self.assertIn("Nota: revisar", texto)
        self.assertIn("===== PETICIÓN =====", texto)
        self.assertIn("===== RESPUESTA =====", texto)

    def test_revision_json(self):
        datos = json.loads(integracion.revision_json([fila(id=1, marcada=1), fila(id=2)], solo_marcadas=False))
        self.assertEqual(datos["cantidad"], 2)
        self.assertEqual([p["id_mirador"] for p in datos["peticiones"]], [1, 2])

    def test_revision_texto(self):
        txt = integracion.revision_texto([fila(id=5, marcada=1, tags="xss", nota="ojo")], solo_marcadas=True).decode("utf-8")
        self.assertIn("solo marcadas", txt)
        self.assertIn("★ #5", txt)
        self.assertIn("tags: xss", txt)
        self.assertIn("nota: ojo", txt)

    def test_leer_tags(self):
        self.assertEqual(integracion.leer_tags("xss, idor ,,  auth \n sqli"), ["xss", "idor", "auth", "sqli"])
        self.assertEqual(integracion.leer_tags(""), [])


if __name__ == "__main__":
    unittest.main()
