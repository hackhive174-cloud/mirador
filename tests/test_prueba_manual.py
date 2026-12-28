# Tests de la receta de prueba (prueba_manual) y su validación. Sin red ni pantalla. Datos inventados.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_prueba_manual -v

import unittest

from mirador.interfaz import http_crudo, intruder, prueba_manual

REAL = ("POST https://a.com/cuenta?id=5&next=/inicio\n"
        "Host: a.com\nCookie: s=secretoreal123\nX-CSRF-Token: tok-abc-999\n"
        "Content-Type: application/x-www-form-urlencoded\n\nemail=ana@mail.com&rol=user")


def receta(**kw):
    base = {"herramienta": "repeater", "nota": "n", "cambios": [], "payloads": [], "modo": "sniper"}
    base.update(kw)
    return base


class TestValidar(unittest.TestCase):
    def test_vacia_si_no_sirve(self):
        for malo in [None, "x", {}, receta(herramienta="borrar")]:
            r = prueba_manual.validar(malo)
            self.assertEqual(r["herramienta"], "ninguna")
            self.assertEqual((r["cambios"], r["payloads"]), ([], []))

    def test_filtra_cambios_y_topes(self):
        cambios = [{"tipo": "header-set", "nombre": "A", "valor": "1"},
                   {"tipo": "inventado", "nombre": "B"}, {"tipo": "header-quitar", "nombre": ""},
                   {"tipo": "posicion", "ubicacion": "rara", "nombre": "q"}]
        r = prueba_manual.validar(receta(cambios=cambios, payloads=["a", "", " ", "b"],
                                         modo="cluster"))
        self.assertEqual([c["tipo"] for c in r["cambios"]], ["header-set", "posicion"])
        self.assertEqual(r["cambios"][1]["ubicacion"], "header")   # default
        self.assertEqual(r["payloads"], ["a", "b"])
        self.assertEqual(r["modo"], "cluster")

    def test_intruder_param_set_vacio_se_vuelve_posicion(self):
        r = prueba_manual.validar(receta(herramienta="intruder", payloads=["1", "2"],
            cambios=[{"tipo": "param-set", "ubicacion": "query", "nombre": "id", "valor": ""}]))
        self.assertEqual(r["cambios"][0]["tipo"], "posicion")
        a = prueba_manual.aplicar(r, REAL)
        self.assertEqual(a["texto"].count(intruder.MARCA), 2)

    def test_intruder_param_set_con_valor_no_cambia(self):
        r = prueba_manual.validar(receta(herramienta="intruder",
            cambios=[{"tipo": "param-set", "ubicacion": "query", "nombre": "id", "valor": "6"}]))
        self.assertEqual(r["cambios"][0]["tipo"], "param-set")

    def test_hay_prueba(self):
        self.assertFalse(prueba_manual.hay_prueba(receta()))                 # sin cambios ni payloads
        self.assertFalse(prueba_manual.hay_prueba(receta(herramienta="ninguna",
                                                         cambios=[{"tipo": "header-quitar", "nombre": "A"}])))
        self.assertTrue(prueba_manual.hay_prueba(receta(cambios=[{"tipo": "header-quitar", "nombre": "A"}])))
        self.assertTrue(prueba_manual.hay_prueba(receta(herramienta="intruder", payloads=["x"])))


class TestAplicar(unittest.TestCase):
    def aplicar(self, **kw):
        return prueba_manual.aplicar(receta(**kw), REAL)

    def test_header_set_y_quitar(self):
        a = self.aplicar(cambios=[{"tipo": "header-set", "nombre": "Origin", "valor": "https://x.example"},
                                  {"tipo": "header-set", "nombre": "cookie", "valor": "s=otra"},
                                  {"tipo": "header-quitar", "nombre": "X-CSRF-Token"}])
        self.assertIn("Origin: https://x.example", a["texto"])
        self.assertNotIn("X-CSRF-Token", a["texto"])
        self.assertIn("Cookie: s=otra", a["texto"])      # reemplaza, no duplica
        self.assertEqual(a["texto"].lower().count("cookie:"), 1)

    def test_param_set_query_y_body(self):
        a = self.aplicar(cambios=[{"tipo": "param-set", "ubicacion": "query", "nombre": "id", "valor": "6"},
                                  {"tipo": "param-set", "ubicacion": "body", "nombre": "rol", "valor": "admin"}])
        self.assertIn("id=6", a["texto"])
        self.assertIn("rol=admin", a["texto"])

    def test_posicion_arma_template_valido_para_intruder(self):
        a = self.aplicar(herramienta="intruder",
                         cambios=[{"tipo": "posicion", "ubicacion": "query", "nombre": "next"}],
                         payloads=["//x.example", "https://x.example"])
        self.assertEqual(a["texto"].count(intruder.MARCA), 2)
        self.assertEqual(a["posiciones"], 1)
        trozos, tandas, total = intruder.generar(a["texto"], "sniper", [a["payloads"]])
        self.assertEqual(total, 2)

    def test_marcador_se_cambia_por_el_valor_real(self):
        r = dict(receta(cambios=[{"tipo": "header-set", "nombre": "X-Repeat", "valor": "<token-1>"}]),
                 _mapa={"<token-1>": "tok-abc-999"})
        a = prueba_manual.aplicar(r, REAL)
        self.assertIn("X-Repeat: tok-abc-999", a["texto"])

    def test_el_texto_resultante_sigue_parseando(self):
        a = self.aplicar(cambios=[{"tipo": "header-set", "nombre": "Origin", "valor": "https://x.example"}])
        metodo, url, headers, body = http_crudo.parsear(a["texto"])
        self.assertEqual(metodo, "POST")
        self.assertTrue(url.startswith("https://a.com/cuenta"))


if __name__ == "__main__":
    unittest.main()
