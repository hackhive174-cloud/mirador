# Tests de la censura para la revisión con IA (sin red ni pantalla). Todos los datos son
# inventados; los que tienen forma de clave se arman por partes para no parecer reales.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_censurar -v

import json
import time
import unittest

from mirador.interfaz import censurar, revision_ia, scope

JWT = "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiJhbmEifQ" + ".c2lnbmF0dXJhLWZhbHNh"
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
GITHUB = "ghp_" + "a1B2" * 9
UUID = "123e4567-e89b-12d3-a456-426614174000"


def fila(url="https://a.com/x", req=(), body=None, resp=(), resp_body=None, metodo="GET", status=200):
    return {"metodo": metodo, "url": url, "req_headers": json.dumps([list(h) for h in req]),
            "req_body": body, "status": status, "resp_headers": json.dumps([list(h) for h in resp]),
            "resp_body": resp_body}


def hallazgo(evidencia="e", clase="csrf-candidate"):
    return {"clase": clase, "nombre": "n", "severidad": "low", "evidencia": evidencia}


def texto(evidencia="e", **datos):
    return censurar.texto_issue(hallazgo(evidencia), fila(**datos))["texto"]


FORM = [("Content-Type", "application/x-www-form-urlencoded")]
JSON = [("Content-Type", "application/json")]
HTML = [("Content-Type", "text/html")]


class Base(unittest.TestCase):
    def sin(self, salida, *secretos):
        for s in secretos:
            self.assertNotIn(s, salida)


class TestNombres(unittest.TestCase):
    def test_sensibles(self):
        for n in ["password", "userEmail", "user_email", "X-Api-Key", "apiKey", "access_token",
                  "csrfmiddlewaretoken", "firstName", "PHPSESSID_token", "user[password]"]:
            self.assertTrue(censurar.es_sensible(n), n)

    def test_comunes(self):
        for n in ["author", "page", "next", "id", "passenger", "Content-Type", "compass", "code"]:
            self.assertFalse(censurar.es_sensible(n), n)
        self.assertTrue(censurar.es_sensible("code", parametro=True))


class TestHeaders(Base):
    def test_cookies_conserva_nombres_y_atributos(self):
        t = texto(req=[("cookie", "sid=abc123def456; tema=oscuro")],
                  resp=[("Set-Cookie", "sid=nuevo987654; Path=/; Secure; SameSite=None")])
        self.sin(t, "abc123def456", "oscuro", "nuevo987654")
        self.assertIn("cookie: sid=<cookie-1>; tema=<cookie-2>", t)
        self.assertIn("Set-Cookie: sid=<cookie-3>; Path=/; Secure; SameSite=None", t)

    def test_autorizacion_conserva_el_esquema(self):
        t = texto(req=[("Authorization", "Bearer " + JWT), ("X-Api-Key", "corta12")])
        self.sin(t, JWT, "corta12")
        self.assertIn("Authorization: Bearer <jwt-1>", t)

    def test_no_toca_headers_utiles(self):
        utiles = [("Access-Control-Allow-Credentials", "true"), ("Access-Control-Allow-Origin", "*"),
                  ("X-Frame-Options", "DENY"), ("Content-Security-Policy", "default-src 'self'"),
                  ("User-Agent", "Mozilla/5.0 Chrome/148.0.0.0")]
        t = texto(resp=utiles)
        for n, v in utiles:
            self.assertIn(f"{n}: {v}", t)


class TestParametros(Base):
    def test_url(self):
        t = texto(url=f"https://a.com/reset/{'x9Y8' * 6}?token=abc&code=zz9&page=2&next=/inicio")
        self.sin(t, "x9Y8x9Y8", "token=abc", "zz9")
        self.assertIn("page=2&next=/inicio", t)

    def test_url_y_json_codificados_adentro(self):
        t = texto(url="https://a.com/ir?u=https%3A%2F%2Fb.com%2F%3Ftoken%3Dhunter2x%26p%3D1"
                      "&d=%7B%22password%22%3A%22clave%20rara%22%7D")
        self.sin(t, "hunter2x", "clave rara", "clave%20rara")
        self.assertIn("https://b.com/", t)

    def test_formulario(self):
        t = texto(metodo="POST", req=FORM, body=b"user=ana&password=a%26b;c%22d&email=ana%40mail.com&qty=3")
        self.sin(t, "=ana", "a%26b", ";c", "mail.com")
        self.assertIn("qty=3", t)

    def test_multipart(self):
        cuerpo = b'--L\r\nContent-Disposition: form-data; name="password"\r\n\r\nlinea uno\r\ndos\r\n--L\r\n' \
                 b'Content-Disposition: form-data; name="color"\r\n\r\nrojo\r\n--L--'
        t = texto(metodo="POST", req=[("Content-Type", "multipart/form-data; boundary=L")], body=cuerpo)
        self.sin(t, "linea uno", "dos\n")
        self.assertIn("rojo", t)


class TestCuerpos(Base):
    def test_json_anidado(self):
        datos = {"password": 'co"milla', "id": 1001, "ok": True, "emails": ["raro sin arroba"],
                 "address": {"street": "Calle Falsa 123"}, "ssn": 123456789, "plan": "gratis",
                 "interno": json.dumps({"token": "corto77"})}
        t = texto(resp=JSON, resp_body=json.dumps(datos).encode())
        self.sin(t, "milla", "raro sin", "Calle Falsa", "123456789", "corto77")
        for util in ['"id": 1001', '"ok": true', '"plan": "gratis"']:
            self.assertIn(util, t)

    def test_html(self):
        t = texto(resp=HTML, resp_body=(
            '<form><input type="hidden" name="csrf_token" value="q1w2"><input value=\'zorro\' type=password>'
            '<input name="q" value="buscar"></form><script>var apiKey = "corta55"; x.userName="ana_p"</script>'
            '<password>pez espada</password> tel +598 99 123 456, 555-123-4567, ssn 123-45-6789').encode())
        self.sin(t, "q1w2", "zorro", "corta55", "pez espada", "99 123 456", "555-123", "123-45")
        self.assertIn('name="q" value="buscar"', t)
        self.assertIn('name="csrf_token"', t)

    def test_por_forma(self):
        cuerpo = " ".join(["ver", AWS, GITHUB, JWT, UUID, "ana@mail.com", "4111 1111 1111 1111",
                           "10.20.30.40", "postgres://u:clave@db/x", "https://pepe:secreta@a.com/"])
        t = texto(resp_body=cuerpo.encode())
        self.sin(t, AWS, GITHUB, JWT, UUID, "ana@mail", "4111", "10.20.30.40", "clave@", "secreta")
        self.assertIn("<aws-access-key-id-1>", t)
        self.assertIn("<github-token-1>", t)

    def test_clave_privada_entera(self):
        pem = "-----BEGIN RSA " + "PRIVATE KEY-----\nabc\ndef\n-----END RSA PRIVATE KEY-----"
        t = texto(resp_body=f"antes {pem} fin".encode())
        self.sin(t, "abc", "def")
        self.assertIn("antes <private-key-1> fin", t)

    def test_binario_afuera(self):
        t = texto(resp_body=b"\x89PNG\x00\xff secreto")
        self.sin(t, "secreto")
        self.assertIn("binary content", t)

    def test_sin_respuesta(self):
        self.assertIn("(no response)", texto(status=None))


class TestMarcadores(Base):
    def test_mismo_valor_mismo_marcador(self):
        """Una cookie que vuelve en el HTML se tiene que notar."""
        t = texto(req=[("Cookie", "s=valor98765")], resp=HTML, resp_body=b"<b>valor98765</b>")
        self.assertIn("<b><cookie-1></b>", t)

    def test_valor_de_la_respuesta_tapa_la_peticion(self):
        t = texto(url="https://a.com/x?q=perro77", resp=JSON, resp_body=b'{"password": "perro77"}')
        self.sin(t, "perro77")

    def test_otras_codificaciones(self):
        t = texto(metodo="POST", req=FORM, body=b"password=a%3Cb%26c99", resp=HTML,
                  resp_body=b"uno a&lt;b&amp;c99 dos a%3Cb%26c99 tres a<b&c99")
        self.sin(t, "c99")

    def test_no_rompe_marcadores_ni_palabras(self):
        t = texto(req=[("Cookie", "token=cookie; accept=accept")], resp=HTML,
                  resp_body=b"cookies accept-all")
        self.assertIn("cookies accept-all", t)
        self.assertIn("token=<cookie-1>", t)

    def test_evidencia(self):
        t = texto("token=ghp77zz; mail ana@mail.com")
        self.sin(t, "ghp77zz", "ana@mail")

    def test_payload_reflejado_se_ve(self):
        """Un valor común no se toca: hace falta para razonar un XSS."""
        t = texto(url="https://a.com/?q=%3Cb%3Ehola", resp=HTML, resp_body=b"buscaste <b>hola")
        self.assertIn("q=%3Cb%3Ehola", t)
        self.assertIn("buscaste <b>hola", t)


class TestRecorte(Base):
    def test_recorta_cerca_de_la_evidencia(self):
        cuerpo = "a " * 20000 + "AQUI_ESTA" + " b" * 20000
        t = texto("AQUI_ESTA", resp=HTML, resp_body=cuerpo.encode())
        self.assertIn("AQUI_ESTA", t[t.index("RESPONSE"):])
        self.assertIn("characters omitted", t)
        self.assertLess(len(t), 12000)

    def test_reflejado_busca_el_valor_del_parametro(self):
        cuerpo = "a " * 20000 + "[zanahoria]" + " b" * 20000
        t = texto("param q", url="https://a.com/?q=zanahoria", resp=HTML, resp_body=cuerpo.encode())
        self.assertIn("[zanahoria]", t)

    def test_no_se_cuelga_con_bodies_grandes(self):
        for cuerpo in (b"aB3" * 500_000, b'{"a": "' + b"x." * 500_000, b"a=" * 600_000,
                       b"<input " * 200_000, b"1 " * 600_000, b"\\" * 300_000, b'"a":"' * 200_000,
                       b"\n\n" * 400_000, b"a:" * 500_000):
            inicio = time.perf_counter()
            texto(resp=HTML, resp_body=cuerpo)
            self.assertLess(time.perf_counter() - inicio, 8, cuerpo[:10])


class TestScope(unittest.TestCase):
    """Regla dura: nada fuera de scope llega a prepararse para la IA."""
    def reglas(self, *pares):
        return scope.preparar([{"tipo": t, "patron": p, "activa": 1} for t, p in pares])

    def test_en_scope(self):
        r = self.reglas(("incluir", "a.com"))
        self.assertIn("ISSUE", revision_ia.preparar(hallazgo(), fila(), r)["texto"])

    def test_fuera_excluido_o_sin_reglas(self):
        for r in (self.reglas(("incluir", "b.com")), self.reglas(),
                  self.reglas(("incluir", "a.com"), ("excluir", "a.com"))):
            with self.assertRaises(ValueError):
                revision_ia.preparar(hallazgo(), fila(), r)


if __name__ == "__main__":
    unittest.main()
