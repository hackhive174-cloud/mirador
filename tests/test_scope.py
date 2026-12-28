# Tests de la Fase 3: scope incluir/excluir y Sitemap (sin red ni pantalla).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope -v

import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db
from mirador.interfaz import scope, sitemap


def reglas(*pares):
    """reglas(("incluir", "*.a.com"), ("excluir", "/static")) -> como filas de la base."""
    return scope.preparar([{"tipo": t, "patron": p, "activa": 1} for t, p in pares])


class TestSepararFilas(unittest.TestCase):
    """Filtro "In scope only" de la pestaña Issues."""
    FILAS = [{"url": "https://www.a.com/x"}, {"url": "https://ads.tercero.com/p"},
             {"url": "https://docs.a.com/"}, {"url": "https://a.com/login"}]

    def test_separa_y_cuenta_los_de_afuera(self):
        dentro, fuera = scope.separar_filas(
            self.FILAS, reglas(("incluir", "*.a.com"), ("excluir", "docs.a.com")))
        self.assertEqual([f["url"] for f in dentro], ["https://www.a.com/x", "https://a.com/login"])
        self.assertEqual(fuera, 2)

    def test_sin_reglas_de_incluir_muestra_todo(self):
        self.assertEqual(scope.separar_filas(self.FILAS, reglas()), (self.FILAS, 0))
        self.assertEqual(scope.separar_filas(self.FILAS, reglas(("excluir", "docs.a.com"))),
                         (self.FILAS, 0))


class TestPatrones(unittest.TestCase):
    def test_parsear(self):
        self.assertEqual(scope.parsear_patron("*.Ejemplo.com")["host"], "ejemplo.com")
        self.assertTrue(scope.parsear_patron("*.ejemplo.com")["comodin"])
        p = scope.parsear_patron("https://api.ejemplo.com:8443/v2/*")
        self.assertEqual((p["esquema"], p["host"], p["puerto"], p["ruta"]),
                         ("https", "api.ejemplo.com", 8443, "/v2"))
        self.assertEqual(scope.parsear_patron("/static/")["ruta"], "/static")

    def test_patrones_invalidos(self):
        for malo in ["", "   ", "ftp://a.com", "a.com:abc", "a.*.com", "/", "https://"]:
            self.assertIsNone(scope.parsear_patron(malo), malo)

    def test_host_exacto_no_incluye_subdominios(self):
        p = scope.parsear_patron("ejemplo.com")
        self.assertTrue(scope.coincide_patron("https://ejemplo.com/x", p))
        self.assertFalse(scope.coincide_patron("https://api.ejemplo.com/x", p))

    def test_comodin(self):
        p = scope.parsear_patron("*.ejemplo.com")
        for url in ["https://ejemplo.com/", "https://a.b.ejemplo.com/", "http://api.ejemplo.com:8080/"]:
            self.assertTrue(scope.coincide_patron(url, p), url)
        for url in ["https://noejemplo.com/", "https://ejemplo.com.malo.net/"]:
            self.assertFalse(scope.coincide_patron(url, p), url)

    def test_ruta_por_tramos(self):
        p = scope.parsear_patron("/static")
        self.assertTrue(scope.coincide_patron("https://x.com/static", p))
        self.assertTrue(scope.coincide_patron("https://x.com/static/app.js?v=1", p))
        self.assertFalse(scope.coincide_patron("https://x.com/staticos/a", p))
        self.assertFalse(scope.coincide_patron("https://x.com/a/static", p))

    def test_esquema_y_puerto(self):
        p = scope.parsear_patron("https://a.com")
        self.assertTrue(scope.coincide_patron("https://a.com/", p))
        self.assertFalse(scope.coincide_patron("http://a.com/", p))
        p = scope.parsear_patron("a.com:443")
        self.assertTrue(scope.coincide_patron("https://a.com/", p))  # 443 es el de https
        self.assertFalse(scope.coincide_patron("https://a.com:8443/", p))

    def test_url_rota_no_coincide(self):
        self.assertFalse(scope.coincide_patron("https://[rota/", scope.parsear_patron("*.a.com")))


class TestReglas(unittest.TestCase):
    def test_el_ejemplo_del_pedido(self):
        r = reglas(("incluir", "*.ejemplo.com"), ("excluir", "/static"))
        self.assertTrue(scope.en_scope("https://www.ejemplo.com/login", r))
        self.assertFalse(scope.en_scope("https://www.ejemplo.com/static/a.css", r))
        self.assertFalse(scope.en_scope("https://otro.com/login", r))

    def test_excluir_gana(self):
        r = reglas(("incluir", "*.ejemplo.com"), ("excluir", "admin.ejemplo.com"))
        dentro, motivo = scope.explicar("https://admin.ejemplo.com/", r)
        self.assertFalse(dentro)
        self.assertIn("admin.ejemplo.com", motivo)
        self.assertTrue(scope.en_scope("https://www.ejemplo.com/", r))

    def test_sin_incluir_nada_esta_en_scope(self):
        r = reglas(("excluir", "/static"))
        self.assertEqual(scope.explicar("https://a.com/", r), (False, "no active include rules"))

    def test_apagadas_y_rotas_se_ignoran(self):
        r = scope.preparar([
            {"tipo": "incluir", "patron": "a.com", "activa": 0},
            {"tipo": "incluir", "patron": "a.*.com", "activa": 1},
            {"tipo": "incluir", "patron": "b.com", "activa": 1},
        ])
        self.assertEqual([t for t, _ in r[0]], ["b.com"])


class TestBaseYMigracion(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "p.db")

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def test_guardar_alternar_borrar(self):
        db.agregar_regla_scope(self.con, "incluir", "*.a.com")
        db.agregar_regla_scope(self.con, "excluir", "/static")
        filas = db.reglas_scope(self.con)
        self.assertEqual(len(filas), 2)
        db.alternar_regla_scope(self.con, filas[0]["id"])
        self.assertEqual(len(db.reglas_scope(self.con, solo_activas=True)), 1)
        db.borrar_regla_scope(self.con, filas[0]["id"])
        self.assertEqual(len(db.reglas_scope(self.con)), 1)

    def test_migra_el_campo_de_b1_una_sola_vez(self):
        db.guardar_ajuste(self.con, scope.CLAVE, "mormon.garden, https://es.wikipedia.org/wiki/Hola")
        self.assertEqual(scope.migrar_campo_viejo(self.con), 2)
        patrones = sorted(r["patron"] for r in db.reglas_scope(self.con))
        self.assertEqual(patrones, ["*.es.wikipedia.org", "*.mormon.garden"])
        self.assertIn("*.mormon.garden", scope.aviso_migracion(self.con))
        # Igual que en B1: el dominio incluye sus subdominios
        r = scope.cargar(self.con)
        self.assertTrue(scope.en_scope("https://mu.mormon.garden/", r))
        # Una segunda vez no hace nada, aunque borres las reglas
        for f in db.reglas_scope(self.con):
            db.borrar_regla_scope(self.con, f["id"])
        self.assertEqual(scope.migrar_campo_viejo(self.con), 0)
        self.assertEqual(db.reglas_scope(self.con), [])

    def test_sin_campo_viejo_no_migra_nada(self):
        self.assertEqual(scope.migrar_campo_viejo(self.con), 0)
        self.assertEqual(scope.aviso_migracion(self.con), "")


class TestSitemap(unittest.TestCase):
    FILAS = [
        {"id": 1, "url": "https://a.com/login"},
        {"id": 2, "url": "https://a.com/api/v1/users?id=1"},
        {"id": 3, "url": "https://a.com/api/v1/users?id=2"},
        {"id": 4, "url": "http://127.0.0.1:5000/reflejar?q=1"},
        {"id": 5, "url": "https://a.com:443/"},
    ]

    def test_partir_url(self):
        self.assertEqual(sitemap.partir_url("https://a.com:8443/x/y?z=1"), ("https://a.com:8443", ["x", "y"]))
        self.assertEqual(sitemap.partir_url("https://a.com:443/"), ("https://a.com", []))

    def test_arbol(self):
        arbol = sitemap.armar_arbol(self.FILAS)
        self.assertEqual([n["id"] for n in arbol], ["http://127.0.0.1:5000", "https://a.com"])
        a = arbol[1]
        self.assertEqual(a["label"], "https://a.com  (4)")
        hijos = {h["label"]: h for h in a["children"]}
        self.assertEqual(set(hijos), {"api  (2)", "login  (1)"})
        users = hijos["api  (2)"]["children"][0]["children"][0]
        self.assertEqual((users["id"], users["label"]), ("https://a.com/api/v1/users", "users  (2)"))
        self.assertNotIn("children", users)

    def test_en_rama(self):
        self.assertTrue(sitemap.en_rama("https://a.com/api/v1/users?id=1", "https://a.com/api"))
        self.assertTrue(sitemap.en_rama("https://a.com/api", "https://a.com/api"))
        self.assertFalse(sitemap.en_rama("https://a.com/apis/x", "https://a.com/api"))
        self.assertTrue(sitemap.en_rama("https://a.com/x", "https://a.com"))
        self.assertFalse(sitemap.en_rama("https://a.com.ar/x", "https://a.com"))


if __name__ == "__main__":
    unittest.main()
