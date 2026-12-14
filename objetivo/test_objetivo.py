# Tests del servidor objetivo (sin red: usa el cliente de prueba de Flask).
# Correr: .\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo -v

import unittest

from objetivo.app import app


class TestObjetivo(unittest.TestCase):
    def setUp(self):
        self.cliente = app.test_client()

    def test_inicio(self):
        r = self.cliente.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"/login", r.data)

    def test_login_formulario(self):
        r = self.cliente.get("/login")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'name="usuario"', r.data)

    def test_login_correcto_setea_sesion(self):
        r = self.cliente.post("/login", data={"usuario": "admin", "clave": "admin123"})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Bienvenido", r.data)
        cookie = r.headers.get("Set-Cookie", "")
        self.assertIn("sesion=sesion-de-prueba-123", cookie)
        self.assertIn("HttpOnly", cookie)

    def test_login_incorrecto(self):
        r = self.cliente.post("/login", data={"usuario": "<b>x</b>", "clave": "mal"})
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("Set-Cookie", r.headers)
        # El usuario se devuelve escapado, no como HTML
        self.assertIn(b"&lt;b&gt;x&lt;/b&gt;", r.data)

    def test_reflejar_parametros(self):
        r = self.cliente.get("/reflejar?q=hola&pagina=1&a=1&a=2")
        datos = r.get_json()
        self.assertEqual(datos["parametros"]["q"], ["hola"])
        self.assertEqual(datos["parametros"]["a"], ["1", "2"])
        self.assertEqual(datos["metodo"], "GET")

    def test_reflejar_post(self):
        r = self.cliente.post("/reflejar?x=1", data={"usuario": "ana"})
        datos = r.get_json()
        self.assertEqual(datos["formulario"]["usuario"], ["ana"])
        self.assertEqual(datos["body"], "usuario=ana")

    def test_headers(self):
        r = self.cliente.get("/headers", headers={"X-Prueba": "mirador"})
        self.assertEqual(r.get_json()["headers"]["X-Prueba"], "mirador")

    def test_cookies_setea_y_lee(self):
        r = self.cliente.get("/cookies?color=rojo")
        seteadas = r.headers.getlist("Set-Cookie")
        nombres = [c.split("=")[0] for c in seteadas]
        self.assertEqual(nombres, ["visitas", "preferencia", "rastreo", "color"])
        # Segunda visita: el cliente devuelve las cookies y el contador sube
        r2 = self.cliente.get("/cookies")
        recibidas = r2.get_json()["cookies_recibidas"]
        self.assertEqual(recibidas["visitas"], "1")
        self.assertEqual(recibidas["color"], "rojo")
        self.assertIn("visitas=2", r2.headers.getlist("Set-Cookie")[0])

    def test_salir_borra_sesion(self):
        r = self.cliente.get("/salir")
        self.assertEqual(r.status_code, 302)
        self.assertIn("sesion=;", r.headers.get("Set-Cookie", ""))

    def test_panel_es_un_directorio(self):
        # Para Discovery: sin la barra redirige a la ruta con barra, y adentro hay config
        r = self.cliente.get("/panel")
        self.assertEqual(r.status_code, 308)
        self.assertTrue(r.headers["Location"].endswith("/panel/"))
        self.assertEqual(self.cliente.get("/panel/").status_code, 200)
        self.assertEqual(self.cliente.get("/panel/config").get_json()["debug"], True)

    def test_ir_es_open_redirect(self):
        r = self.cliente.get("/ir?next=https://mirador-oob.example/")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Location"], "https://mirador-oob.example/")

    def test_ir_seguro_no_sale_del_sitio(self):
        for malo in ["https://mirador-oob.example/", "//mirador-oob.example/"]:
            r = self.cliente.get("/ir-seguro", query_string={"next": malo})
            self.assertEqual(r.status_code, 302)
            self.assertNotIn("mirador-oob", r.headers["Location"])
        self.assertEqual(self.cliente.get("/ir-seguro?next=/reflejar").headers["Location"], "/reflejar")


if __name__ == "__main__":
    unittest.main()
