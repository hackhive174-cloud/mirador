# Tests del clasificador de secretos por subtipo (secretos.py) y su uso en Discovery.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_secretos -v
#
# Todos los valores son FALSOS y se arman por partes, para que ningún escáner de
# secretos (ni GitHub push protection) los confunda con claves reales.

import unittest

from mirador.interfaz import discovery, escaner, revisar, secretos

G = "AIza" + "S" * 35  # forma de Google API key (falsa)

# (texto, nombre esperado, severidad, público por diseño)
CASOS = [
    # A) INFO, público por diseño
    ('<div data-sitekey="6L' + "c" * 38 + '">', "reCAPTCHA site key", "info", True),
    ("turnstile.render({sitekey: '0x4AAAAAA" + "Bc12" + "'})", "Cloudflare Turnstile site key", "info", True),
    ('data-sitekey="10000000-ffff-ffff-ffff-000000000001"', "hCaptcha site key", "info", True),
    ("Stripe('pk_" + "live_" + "a1" * 12 + "')", "Stripe publishable key", "info", True),
    ("client_id=1234567890-abc123def.apps.googleusercontent.com", "Google OAuth client ID", "info", True),
    ('firebase.initializeApp({apiKey: "' + G + '", authDomain: "x.firebaseapp.com", projectId: "x"})',
     "Firebase config", "info", True),
    # B) LOW, verificar restricción
    ('maps.js?key=' + G, "Google API key (verify restriction)", "low", False),
    ("mapboxgl.accessToken = 'pk." + "eyJ1Ijoi" + "abc.def'", "Mapbox public token", "low", False),
    # C) HIGH, secreto de servidor
    ("aws=AKIA" + "IOSFODNN7EXAMPLE", "AWS Access Key ID", "high", False),
    ("key=sk_" + "live_" + "4" * 24, "Stripe secret key", "high", False),
    ("key=rk_" + "live_" + "4" * 24, "Stripe secret key", "high", False),
    ("t=ghp_" + "a" * 36, "GitHub token", "high", False),
    ("t=github_" + "pat_" + "A" * 30, "GitHub token", "high", False),
    ("xox" + "b-1234567890-abcdef", "Slack token", "high", False),
    ("secret=GOCSPX-" + "x" * 24, "Google OAuth client secret", "high", False),
    ("SG." + "a" * 22 + "." + "b" * 43, "SendGrid API key", "high", False),
    ("sid=SK" + "0123456789abcdef" * 2, "Twilio API key SID", "high", False),
    ("-----BEGIN OPENSSH PRIVATE KEY-----\nb3Bl...", "Private key (PEM)", "high", False),
    ("DB=postgres://admin:hunter2@db.local:5432/app", "Connection string with password", "high", False),
]

# Parecidos que NO tienen que saltar
NEGATIVOS = [
    "6Lshort",
    "sk_test_" + "4" * 24,             # Stripe secret de test: no es live
    "ghp_short",
    "AKIA is a prefix",
    "postgres://db.local:5432/app",     # sin usuario:password
    "-----BEGIN PUBLIC KEY-----",
    "SK" + "Z" * 32,                    # no es hex
]


class TestClasificar(unittest.TestCase):
    def test_cada_subtipo(self):
        for texto, nombre, severidad, publico in CASOS:
            with self.subTest(nombre=nombre):
                r = secretos.clasificar(texto)
                self.assertEqual(len(r), 1, r)
                self.assertEqual((r[0]["nombre"], r[0]["severidad"], r[0]["publico"]),
                                 (nombre, severidad, publico))

    def test_negativos(self):
        for texto in NEGATIVOS:
            with self.subTest(texto=texto):
                self.assertEqual(secretos.clasificar(texto), [])

    def test_mismo_valor_repetido_cuenta_una_vez(self):
        texto = f"a={G}; b={G}; c={G}"
        r = secretos.clasificar(texto)
        self.assertEqual(len(r), 1)
        otro = "AIza" + "T" * 35
        self.assertEqual(len(secretos.clasificar(texto + " " + otro)), 2)  # valores distintos sí

    def test_apikey_sin_resto_de_firebase_es_google_key(self):
        r = secretos.clasificar('{apiKey: "' + G + '"}')
        self.assertEqual(r[0]["nombre"], "Google API key (verify restriction)")

    def test_mas_grave_primero_y_etiqueta(self):
        texto = "6L" + "c" * 38 + " " + G + " AKIA" + "IOSFODNN7EXAMPLE"
        r = secretos.clasificar(texto)
        self.assertEqual([x["severidad"] for x in r], ["high", "low", "info"])
        self.assertEqual(secretos.etiqueta(r[0]), "HIGH · AWS Access Key ID")
        self.assertEqual(secretos.etiqueta(r[1]), "LOW · Google API key (verify restriction)")

    def test_vacio(self):
        self.assertEqual(secretos.clasificar(""), [])


class TestIntegracion(unittest.TestCase):
    def test_revisar_agrupa_por_subtipo(self):
        body = (G + " " + "AIza" + "T" * 35).encode()
        r = revisar.analizar("https://s.com/app.js", body)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["severidad"], "low")
        self.assertIn("+1 more distinct", r[0]["evidencia"])
        self.assertIn("UNRESTRICTED", r[0]["nota"])

    def test_peor_sin_publicos(self):
        r = revisar.analizar("https://s.com/", ('sitekey="6L' + "c" * 38 + '"').encode())
        self.assertEqual(revisar.peor(r), "info")
        self.assertEqual(revisar.peor(r, incluir_publicos=False), "")

    def test_escaner_ignora_publicos(self):
        pet = {"id": 1, "method": "GET", "url": "https://s.com/", "headers": [], "body": b"",
               "status": 200, "resp_headers": [], "resp_body": ("6L" + "c" * 38).encode()}
        self.assertEqual([h for h in escaner.analizar_peticion(pet) if h["clase"] == "disclosure"], [])

    def test_tabla_discovery_oculta_ruido_y_ordena(self):
        def hallazgo(body):
            return {"url": "https://s.com/x", "status": 200, "largo": 1, "milis": 1, "tipo": "archivo",
                    "profundidad": 0, "revision": revisar.analizar("https://s.com/x", body)}
        filas = [
            discovery.fila_tabla(1, 1, hallazgo(("6L" + "c" * 38).encode())),   # info pública
            discovery.fila_tabla(2, 2, hallazgo(G.encode())),                    # low
            discovery.fila_tabla(3, 3, hallazgo(b"nada")),                       # sin hallazgos
            discovery.fila_tabla(4, 4, hallazgo(("AKIA" + "IOSFODNN7EXAMPLE").encode())),  # high
        ]
        self.assertEqual(filas[0]["findings"], "INFO · reCAPTCHA site key")
        self.assertTrue(filas[0]["solo_publico"])
        self.assertEqual(filas[1]["findings"], "LOW · Google API key (verify restriction)")
        self.assertEqual(filas[3]["findings"], "HIGH · AWS Access Key ID")
        vista = discovery.filtrar_filas(filas, solo_revision=True, incluir_publicos=False)
        self.assertEqual([f["n"] for f in vista], [4, 2])
        vista = discovery.filtrar_filas(filas, solo_revision=True, incluir_publicos=True)
        self.assertEqual([f["n"] for f in vista], [4, 2, 1])
        self.assertEqual(len(discovery.filtrar_filas(filas, False, False)), 4)


if __name__ == "__main__":
    unittest.main()
