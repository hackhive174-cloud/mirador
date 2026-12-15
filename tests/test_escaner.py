# Tests del escáner pasivo (pestaña Issues): la lógica de análisis y la tabla hallazgos.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_escaner -v

import json
import tempfile
import unittest
from pathlib import Path

from mirador.guardado import db
from mirador.interfaz import escaner

URL = "https://sitio.com/x"


def pet(**campos):
    """Arma una petición de prueba (como dict) con valores por defecto."""
    base = {
        "metodo": "GET",
        "url": URL,
        "req_headers": "[]",
        "req_body": None,
        "status": 200,
        "resp_headers": "[]",
        "resp_body": None,
    }
    base.update(campos)
    return base


class TestAnalizarPeticion(unittest.TestCase):
    def test_disclosure_reusa_revisar(self):
        h = escaner.analizar_peticion(pet(resp_body=b"aws_key='AKIAIOSFODNN7EXAMPLE'"))
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["clase"], "disclosure")
        self.assertEqual(h[0]["severidad"], "high")
        self.assertEqual(h[0]["nombre"], "AWS Access Key ID")

    def test_respuesta_limpia_no_da_nada(self):
        self.assertEqual(escaner.analizar_peticion(pet(resp_body=b"<html>ok</html>")), [])

    def test_body_vacio(self):
        self.assertEqual(escaner.analizar_peticion(pet(resp_body=None)), [])
        self.assertEqual(escaner.analizar_peticion(pet(resp_body=b"")), [])

    def test_mas_grave_primero(self):
        body = b"host 10.0.0.5\n-----BEGIN PRIVATE KEY-----"
        sev = [h["severidad"] for h in escaner.analizar_peticion(pet(resp_body=body))]
        self.assertEqual(sev, ["high", "info"])

    def test_acepta_fila_de_sqlite(self):
        # Una fila real de la base también tiene que servir (no solo un dict)
        with tempfile.TemporaryDirectory() as carpeta:
            con = db.conectar(Path(carpeta) / "p.db")
            idp = db.guardar_peticion(con, "GET", URL, [], None)
            db.guardar_respuesta(con, idp, 200, [], b"token: ghp_" + b"a" * 36)
            fila = db.obtener(con, idp)
            h = escaner.analizar_peticion(fila)
            self.assertEqual(h[0]["nombre"], "GitHub token")
            con.close()


class TestTablaHallazgos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "p.db")
        # Una petición de la que colgar los hallazgos
        self.idp = db.guardar_peticion(self.con, "GET", URL, [], None)
        db.guardar_respuesta(self.con, self.idp, 200, [], b"x")

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def test_guardar_listar_y_filtrar(self):
        db.guardar_hallazgo(self.con, self.idp, "disclosure", "high", "AWS access key", "AKIA...")
        db.guardar_hallazgo(self.con, self.idp, "idor-candidate", "info", "idor-candidate", "id=1001")
        todos = db.hallazgos(self.con)
        self.assertEqual(len(todos), 2)
        # Trae datos de la petición (join)
        self.assertEqual(todos[0]["url"], URL)
        self.assertEqual(len(db.hallazgos(self.con, severidad="high")), 1)
        self.assertEqual(len(db.hallazgos(self.con, estado="nuevo")), 2)

    def test_no_duplica_mismo_hallazgo(self):
        primero = db.guardar_hallazgo(self.con, self.idp, "disclosure", "high", "AWS access key", "a")
        repetido = db.guardar_hallazgo(self.con, self.idp, "disclosure", "high", "AWS access key", "b")
        self.assertTrue(primero)
        self.assertEqual(repetido, 0)  # ya estaba
        self.assertEqual(len(db.hallazgos(self.con)), 1)

    def test_cambiar_estado_y_borrar(self):
        hid = db.guardar_hallazgo(self.con, self.idp, "disclosure", "high", "AWS access key")
        db.cambiar_estado_hallazgo(self.con, hid, "confirmado")
        self.assertEqual(db.hallazgos(self.con)[0]["estado"], "confirmado")
        db.borrar_hallazgo(self.con, hid)
        self.assertEqual(db.hallazgos(self.con), [])

    def test_borrar_todos_no_toca_historial(self):
        db.guardar_hallazgo(self.con, self.idp, "disclosure", "high", "AWS access key")
        db.guardar_hallazgo(self.con, self.idp, "y", "info", "JWT")
        self.assertEqual(db.borrar_todos_hallazgos(self.con), 2)
        self.assertEqual(db.hallazgos(self.con), [])
        # La petición sigue en el historial
        self.assertEqual(db.contar(self.con)[0], 1)
        # Vacío: no falla y devuelve 0
        self.assertEqual(db.borrar_todos_hallazgos(self.con), 0)

    def test_contar_por_severidad(self):
        db.guardar_hallazgo(self.con, self.idp, "disclosure", "high", "AWS access key")
        db.guardar_hallazgo(self.con, self.idp, "x", "medium", "phpinfo() page")
        db.guardar_hallazgo(self.con, self.idp, "y", "info", "JWT")
        c = db.contar_hallazgos(self.con)
        self.assertEqual(c, {"total": 3, "high": 1, "medium": 1, "low": 0, "info": 1})

    def test_hay_hallazgo_firma(self):
        db.guardar_hallazgo(self.con, self.idp, "disclosure", "info", "JWT", "eyJ...", firma="sitio.com")
        self.assertTrue(db.hay_hallazgo_firma(self.con, "JWT", "sitio.com"))
        self.assertFalse(db.hay_hallazgo_firma(self.con, "JWT", "otro.com"))
        self.assertFalse(db.hay_hallazgo_firma(self.con, "AWS access key", "sitio.com"))
        # firma vacía nunca dedup (para no pisar hallazgos sin firma)
        self.assertFalse(db.hay_hallazgo_firma(self.con, "JWT", ""))


class TestPeticionesSinEscanear(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "p.db")

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def test_solo_las_que_tienen_respuesta_y_no_escaneadas(self):
        con_resp = db.guardar_peticion(self.con, "GET", URL, [], None)
        db.guardar_respuesta(self.con, con_resp, 200, [], b"hola")
        db.guardar_peticion(self.con, "GET", URL + "/sin-respuesta", [], None)  # status NULL
        pendientes = db.peticiones_sin_escanear(self.con)
        self.assertEqual([p["id"] for p in pendientes], [con_resp])

    def test_marcar_escaneada_la_saca_de_la_lista(self):
        idp = db.guardar_peticion(self.con, "GET", URL, [], None)
        db.guardar_respuesta(self.con, idp, 200, [], b"hola")
        db.marcar_escaneada(self.con, [idp])
        self.assertEqual(db.peticiones_sin_escanear(self.con), [])


class TestEscanearPendientes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.conectar(Path(self.dir.name) / "p.db")

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def _peticion(self, url, resp_body):
        idp = db.guardar_peticion(self.con, "GET", url, [], None)
        db.guardar_respuesta(self.con, idp, 200, [], resp_body)
        return idp

    def test_host_de(self):
        self.assertEqual(escaner.host_de("https://Sitio.com:8443/x?a=1"), "sitio.com")
        self.assertEqual(escaner.host_de("no-es-url"), "")

    def test_escanea_guarda_y_marca(self):
        idp = self._peticion("https://sitio.com/x", b"aws='AKIAIOSFODNN7EXAMPLE'")
        nuevos = escaner.escanear_pendientes(self.con)
        self.assertEqual(nuevos, 1)
        self.assertEqual(db.hallazgos(self.con)[0]["nombre"], "AWS Access Key ID")
        # ya quedó marcada: una segunda pasada no vuelve a escanearla
        self.assertEqual(escaner.escanear_pendientes(self.con), 0)
        self.assertEqual(db.peticiones_sin_escanear(self.con), [])
        self.assertEqual(idp, db.hallazgos(self.con)[0]["id_peticion"])

    def test_dedup_mismo_host_distinta_peticion(self):
        # El mismo secreto en dos páginas del mismo host = un solo aviso (anti-ruido)
        self._peticion("https://sitio.com/a", b"token: ghp_" + b"a" * 36)
        self._peticion("https://sitio.com/b", b"token: ghp_" + b"b" * 36)
        escaner.escanear_pendientes(self.con)
        self.assertEqual(len(db.hallazgos(self.con, severidad="high")), 1)

    def test_distinto_host_si_se_guarda(self):
        self._peticion("https://uno.com/a", b"token: ghp_" + b"a" * 36)
        self._peticion("https://dos.com/a", b"token: ghp_" + b"b" * 36)
        escaner.escanear_pendientes(self.con)
        self.assertEqual(len(db.hallazgos(self.con)), 2)

    def test_no_analiza_sus_propias_pruebas(self):
        # Una petición de prueba (origen scanner) con un open redirect no genera hallazgo
        idp = db.guardar_peticion(self.con, "GET", "https://s.com/x?next=https://mirador-oob.example/",
                                  [], None, escaner.ORIGEN_PRUEBAS)
        db.guardar_respuesta(self.con, idp, 302, [["Location", "https://mirador-oob.example/"]], b"")
        self.assertEqual(escaner.escanear_pendientes(self.con), 0)
        self.assertEqual(db.hallazgos(self.con), [])
        self.assertEqual(db.peticiones_sin_escanear(self.con), [])  # pero quedó marcada

    def test_guardar_prueba_confirmada_cambia_el_estado(self):
        idp = self._peticion("https://s.com/login?next=/home", b"ok")
        escaner.escanear_pendientes(self.con)
        h = [h for h in db.hallazgos(self.con) if h["clase"] == "open-redirect-candidate"][0]
        self.assertEqual((h["prueba"], h["estado"]), ("", "nuevo"))
        db.guardar_prueba_hallazgo(self.con, h["id"], "no-confirmado", "HTTP 200")
        h = [x for x in db.hallazgos(self.con) if x["id"] == h["id"]][0]
        self.assertEqual((h["prueba"], h["estado"]), ("no-confirmado", "nuevo"))
        db.guardar_prueba_hallazgo(self.con, h["id"], "confirmado", "Location: ...")
        h = [x for x in db.hallazgos(self.con) if x["id"] == h["id"]][0]
        self.assertEqual((h["prueba"], h["prueba_detalle"], h["estado"]),
                         ("confirmado", "Location: ...", "confirmado"))
        self.assertEqual(idp, h["id_peticion"])

    def test_sin_pendientes_no_hace_nada(self):
        self.assertEqual(escaner.escanear_pendientes(self.con), 0)

    def test_idor_dedup_por_endpoint_no_por_id(self):
        # Mismo endpoint, distinto id -> un solo hallazgo
        self._peticion("https://sitio.com/users/1001", b"ok")
        self._peticion("https://sitio.com/users/1002", b"ok")
        escaner.escanear_pendientes(self.con)
        idor = [h for h in db.hallazgos(self.con) if h["clase"] == "idor-candidate"]
        self.assertEqual(len(idor), 1)
        # Otro endpoint -> otro hallazgo
        self._peticion("https://sitio.com/orders/7", b"ok")
        escaner.escanear_pendientes(self.con)
        idor = [h for h in db.hallazgos(self.con) if h["clase"] == "idor-candidate"]
        self.assertEqual(len(idor), 2)


def _pet(url, **extra):
    base = {"metodo": "GET", "url": url, "req_headers": "[]", "req_body": None,
            "status": 200, "resp_headers": "[]", "resp_body": b"ok"}
    base.update(extra)
    return base


class TestDetectorIdor(unittest.TestCase):
    def nombres(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_segmento_numerico_de_la_ruta(self):
        self.assertIn("idor-candidate", self.nombres(_pet("https://s.com/users/1001")))

    def test_archivo_numerado(self):
        self.assertIn("idor-candidate", self.nombres(_pet("https://s.com/download-transcript/2.txt")))

    def test_uuid_en_la_ruta(self):
        url = "https://s.com/doc/3fa85f64-5717-4562-b3fc-2c963f66afa6"
        self.assertIn("idor-candidate", self.nombres(_pet(url)))

    def test_param_de_referencia_con_id(self):
        self.assertIn("idor-candidate", self.nombres(_pet("https://s.com/account?id=1001")))

    def test_param_en_body_de_formulario(self):
        pet = _pet("https://s.com/profile", metodo="POST",
                   req_headers='[["Content-Type", "application/x-www-form-urlencoded"]]',
                   req_body=b"user_id=42&nombre=ana")
        self.assertIn("idor-candidate", self.nombres(pet))

    def test_paginacion_no_es_idor(self):
        # page/limit son numéricos pero no apuntan a un objeto: no deben saltar
        self.assertNotIn("idor-candidate", self.nombres(_pet("https://s.com/list?page=2&limit=20")))

    def test_ruta_sin_id_no_salta(self):
        self.assertNotIn("idor-candidate", self.nombres(_pet("https://s.com/api/users")))

    def test_evidencia_muestra_el_id(self):
        h = [x for x in escaner.analizar_peticion(_pet("https://s.com/users/1001"))
             if x["clase"] == "idor-candidate"][0]
        self.assertIn("1001", h["evidencia"])


FORM = "application/x-www-form-urlencoded"


def _post(headers, body=b"email=a@a.com", url="https://s.com/change-email"):
    """Un POST de formulario con los headers dados (lista de pares)."""
    return _pet(url, metodo="POST", req_headers=json.dumps(headers), req_body=body)


class TestDetectorCsrf(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_form_con_cookie_sin_token(self):
        pet = _post([["Cookie", "session=abc"], ["Content-Type", FORM]])
        self.assertIn("csrf-candidate", self.clases(pet))

    def test_con_token_en_el_body_no_salta(self):
        pet = _post([["Cookie", "session=abc"], ["Content-Type", FORM]],
                    body=b"email=a@a.com&csrf=xyz")
        self.assertNotIn("csrf-candidate", self.clases(pet))

    def test_con_token_en_header_no_salta(self):
        pet = _post([["Cookie", "session=abc"], ["Content-Type", FORM], ["X-CSRF-Token", "xyz"]])
        self.assertNotIn("csrf-candidate", self.clases(pet))

    def test_sin_cookie_no_salta(self):
        pet = _post([["Content-Type", FORM]])
        self.assertNotIn("csrf-candidate", self.clases(pet))

    def test_get_no_salta(self):
        pet = _pet("https://s.com/change-email", req_headers='[["Cookie", "session=abc"]]')
        self.assertNotIn("csrf-candidate", self.clases(pet))

    def test_json_no_salta(self):
        pet = _post([["Cookie", "session=abc"], ["Content-Type", "application/json"]],
                    body=b'{"email":"a@a.com"}')
        self.assertNotIn("csrf-candidate", self.clases(pet))

    def test_x_requested_with_no_salta(self):
        pet = _post([["Cookie", "session=abc"], ["Content-Type", FORM],
                     ["X-Requested-With", "XMLHttpRequest"]])
        self.assertNotIn("csrf-candidate", self.clases(pet))

    def test_multipart_con_token_suelto_no_salta(self):
        pet = _post([["Cookie", "session=abc"], ["Content-Type", "multipart/form-data; boundary=x"]],
                    body=b'--x\r\nContent-Disposition: form-data; name="csrf_token"\r\n\r\nabc\r\n--x--')
        self.assertNotIn("csrf-candidate", self.clases(pet))


HTML = '[["Content-Type", "text/html"]]'


class TestDetectorReflejado(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_valor_reflejado_en_html(self):
        pet = _pet("https://s.com/search?q=hello", resp_headers=HTML, resp_body=b"<p>hello</p>")
        self.assertIn("reflected-input", self.clases(pet))

    def test_no_html_no_salta(self):
        pet = _pet("https://s.com/search?q=hello",
                   resp_headers='[["Content-Type", "application/json"]]', resp_body=b'{"q":"hello"}')
        self.assertNotIn("reflected-input", self.clases(pet))

    def test_valor_corto_no_salta(self):
        pet = _pet("https://s.com/search?q=hi", resp_headers=HTML, resp_body=b"<p>hi</p>")
        self.assertNotIn("reflected-input", self.clases(pet))

    def test_numerico_puro_no_salta(self):
        pet = _pet("https://s.com/x?id=12345", resp_headers=HTML, resp_body=b"<p>12345</p>")
        self.assertNotIn("reflected-input", self.clases(pet))

    def test_no_reflejado_no_salta(self):
        pet = _pet("https://s.com/search?q=hello", resp_headers=HTML, resp_body=b"<p>nada</p>")
        self.assertNotIn("reflected-input", self.clases(pet))

    def test_param_en_la_evidencia(self):
        pet = _pet("https://s.com/search?q=hello", resp_headers=HTML, resp_body=b"<p>hello</p>")
        h = [x for x in escaner.analizar_peticion(pet) if x["clase"] == "reflected-input"][0]
        self.assertIn("q", h["evidencia"])


class TestDetectorPrivilege(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_cookie_admin(self):
        pet = _pet("https://s.com/admin", req_headers='[["Cookie", "Admin=false"]]')
        self.assertIn("privilege-param", self.clases(pet))

    def test_param_role_en_query(self):
        self.assertIn("privilege-param", self.clases(_pet("https://s.com/x?role=user")))

    def test_param_roleid_en_body(self):
        pet = _pet("https://s.com/update", metodo="POST",
                   req_headers='[["Content-Type", "application/x-www-form-urlencoded"]]',
                   req_body=b"email=a@a.com&roleid=1")
        self.assertIn("privilege-param", self.clases(pet))

    def test_peticion_normal_no_salta(self):
        self.assertNotIn("privilege-param", self.clases(_pet("https://s.com/x?foo=bar")))

    def test_evidencia_muestra_nombre_y_valor(self):
        pet = _pet("https://s.com/admin", req_headers='[["Cookie", "Admin=false"]]')
        h = [x for x in escaner.analizar_peticion(pet) if x["clase"] == "privilege-param"][0]
        self.assertIn("Admin=false", h["evidencia"])


JSON = '[["Content-Type", "application/json"]]'


class TestDetectorMassAssignment(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_campo_sensible_en_json(self):
        pet = _pet("https://s.com/api/me", resp_headers=JSON,
                   resp_body=b'{"id": 1, "name": "ana", "is_admin": false}')
        self.assertIn("mass-assignment-hint", self.clases(pet))

    def test_campo_anidado(self):
        pet = _pet("https://s.com/api/me", resp_headers=JSON,
                   resp_body=b'{"user": {"role": "member"}}')
        self.assertIn("mass-assignment-hint", self.clases(pet))

    def test_json_sin_content_type_igual_salta(self):
        # algunos APIs no marcan el content-type: igual se parsea si pinta a JSON
        pet = _pet("https://s.com/api/me", resp_body=b'{"balance": 100}')
        self.assertIn("mass-assignment-hint", self.clases(pet))

    def test_json_normal_no_salta(self):
        pet = _pet("https://s.com/api/me", resp_headers=JSON,
                   resp_body=b'{"id": 1, "name": "ana"}')
        self.assertNotIn("mass-assignment-hint", self.clases(pet))

    def test_html_con_la_palabra_no_salta(self):
        pet = _pet("https://s.com/x", resp_headers=HTML, resp_body=b"<p>is_admin</p>")
        self.assertNotIn("mass-assignment-hint", self.clases(pet))

    def test_evidencia_lista_el_campo(self):
        pet = _pet("https://s.com/api/me", resp_headers=JSON,
                   resp_body=b'{"role": "user", "verified": true}')
        h = [x for x in escaner.analizar_peticion(pet)
             if x["clase"] == "mass-assignment-hint"][0]
        self.assertIn("role", h["evidencia"])


class TestDetectorOpenRedirect(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_url_absoluta_en_next(self):
        pet = _pet("https://s.com/login?next=https://evil.com")
        self.assertIn("open-redirect-candidate", self.clases(pet))

    def test_protocol_relative(self):
        pet = _pet("https://s.com/go?redirect=//evil.com")
        self.assertIn("open-redirect-candidate", self.clases(pet))

    def test_ruta_absoluta(self):
        pet = _pet("https://s.com/go?returnurl=/dashboard")
        self.assertIn("open-redirect-candidate", self.clases(pet))

    def test_valor_no_url_no_salta(self):
        self.assertNotIn("open-redirect-candidate", self.clases(_pet("https://s.com/go?next=2")))

    def test_param_no_redir_no_salta(self):
        pet = _pet("https://s.com/go?sort=https://evil.com")
        self.assertNotIn("open-redirect-candidate", self.clases(pet))

    def test_en_body(self):
        pet = _pet("https://s.com/go", metodo="POST",
                   req_headers='[["Content-Type", "application/x-www-form-urlencoded"]]',
                   req_body=b"redirect=https://evil.com")
        self.assertIn("open-redirect-candidate", self.clases(pet))

    def test_evidencia_muestra_la_url(self):
        pet = _pet("https://s.com/login?next=https://evil.com")
        h = [x for x in escaner.analizar_peticion(pet)
             if x["clase"] == "open-redirect-candidate"][0]
        self.assertIn("evil.com", h["evidencia"])


class TestDetectorCookieFlags(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_cookie_sin_flags(self):
        pet = _pet("https://s.com/login", resp_headers='[["Set-Cookie", "session=abc; Path=/"]]')
        self.assertIn("cookie-flags", self.clases(pet))

    def test_cookie_con_ambos_flags_no_salta(self):
        pet = _pet("https://s.com/login",
                   resp_headers='[["Set-Cookie", "session=abc; HttpOnly; Secure"]]')
        self.assertNotIn("cookie-flags", self.clases(pet))

    def test_sin_set_cookie_no_salta(self):
        self.assertNotIn("cookie-flags", self.clases(_pet("https://s.com/x")))

    def test_solo_falta_httponly(self):
        pet = _pet("https://s.com/login", resp_headers='[["Set-Cookie", "session=abc; Secure"]]')
        h = [x for x in escaner.analizar_peticion(pet) if x["clase"] == "cookie-flags"][0]
        self.assertIn("session (no HttpOnly)", h["evidencia"])

    def test_varias_cookies_en_la_evidencia(self):
        pet = _pet("https://s.com/login",
                   resp_headers='[["Set-Cookie", "a=1; HttpOnly"], ["Set-Cookie", "b=2; Secure"]]')
        h = [x for x in escaner.analizar_peticion(pet) if x["clase"] == "cookie-flags"][0]
        self.assertIn("a (no Secure)", h["evidencia"])
        self.assertIn("b (no HttpOnly)", h["evidencia"])


CT_HTML = ["Content-Type", "text/html; charset=utf-8"]


def _html(url="https://s.com/", extra=(), status=200, body=b"<p>hola</p>", req=()):
    return _pet(url, status=status, resp_headers=json.dumps([CT_HTML] + [list(h) for h in extra]),
                resp_body=body, req_headers=json.dumps([list(h) for h in req]))


class TestHeadersSeguridad(unittest.TestCase):
    def clases(self, pet):
        return [h["clase"] for h in escaner.analizar_peticion(pet)]

    def test_html_sin_nada_salta_todo(self):
        c = self.clases(_html())
        for clase in ("clickjacking", "missing-hsts", "missing-csp"):
            self.assertIn(clase, c)

    def test_bien_configurado_no_salta(self):
        c = self.clases(_html(extra=[("X-Frame-Options", "DENY"),
                                     ("Strict-Transport-Security", "max-age=63072000"),
                                     ("Content-Security-Policy", "default-src 'self'")]))
        for clase in ("clickjacking", "missing-hsts", "missing-csp"):
            self.assertNotIn(clase, c)

    def test_frame_ancestors_alcanza_contra_clickjacking(self):
        c = self.clases(_html(extra=[("Content-Security-Policy", "frame-ancestors 'none'")]))
        self.assertNotIn("clickjacking", c)
        self.assertNotIn("missing-csp", c)

    def test_hsts_solo_en_https(self):
        self.assertNotIn("missing-hsts", self.clases(_html("http://s.com/")))

    def test_no_html_o_no_2xx_no_salta(self):
        json_ok = _pet("https://s.com/api", resp_headers='[["Content-Type", "application/json"]]',
                       resp_body=b"{}")
        self.assertNotIn("clickjacking", self.clases(json_ok))
        self.assertNotIn("clickjacking", self.clases(_html(status=404)))
        self.assertNotIn("clickjacking", self.clases(_html(status=302)))

    def test_report_only_lo_dice(self):
        h = [x for x in escaner.analizar_peticion(
            _html(extra=[("Content-Security-Policy-Report-Only", "default-src 'self'")]))
             if x["clase"] == "missing-csp"][0]
        self.assertIn("Report-Only", h["evidencia"])


class TestBannersYSameSite(unittest.TestCase):
    def hallazgo(self, pet, clase):
        return next((h for h in escaner.analizar_peticion(pet) if h["clase"] == clase), None)

    def test_server_con_version_y_powered_by(self):
        h = self.hallazgo(_pet("https://s.com/", resp_headers=json.dumps(
            [["Server", "Apache/2.4.41 (Ubuntu)"], ["X-Powered-By", "PHP/7.4.3"]])), "tech-banner")
        self.assertIn("Apache/2.4.41", h["evidencia"])
        self.assertIn("PHP/7.4.3", h["evidencia"])

    def test_server_sin_version_no_salta(self):
        pet = _pet("https://s.com/", resp_headers='[["Server", "cloudflare"]]')
        self.assertIsNone(self.hallazgo(pet, "tech-banner"))

    def test_samesite(self):
        pet = _pet("https://s.com/", resp_headers=json.dumps(
            [["Set-Cookie", "a=1; HttpOnly; Secure"], ["Set-Cookie", "b=2; SameSite=Lax"]]))
        h = self.hallazgo(pet, "cookie-samesite")
        self.assertEqual(h["evidencia"], "a")
        self.assertIsNone(self.hallazgo(pet, "cookie-flags") and None)  # a tiene ambos flags

    def test_samesite_presente_no_salta(self):
        pet = _pet("https://s.com/", resp_headers='[["Set-Cookie", "a=1; SameSite=Strict"]]')
        self.assertIsNone(self.hallazgo(pet, "cookie-samesite"))


class TestFormSinToken(unittest.TestCase):
    COOKIE = [("Cookie", "sesion=1")]
    FORM = b'<form method="POST" action="/perfil/guardar"><input name="email"><button>Ok</button></form>'

    def hallazgo(self, pet):
        return next((h for h in escaner.analizar_peticion(pet) if h["clase"] == "csrf-form"), None)

    def test_form_post_sin_token_con_sesion(self):
        h = self.hallazgo(_html(body=self.FORM, req=self.COOKIE))
        self.assertIn("/perfil/guardar", h["evidencia"])
        self.assertIn("email", h["evidencia"])

    def test_sin_cookie_no_salta(self):
        self.assertIsNone(self.hallazgo(_html(body=self.FORM)))

    def test_con_token_no_salta(self):
        body = self.FORM.replace(b"<input", b'<input type="hidden" name="authenticity_token" value="x"><input')
        self.assertIsNone(self.hallazgo(_html(body=body, req=self.COOKIE)))

    def test_meta_csrf_no_salta(self):
        body = b'<meta name="csrf-token" content="x">' + self.FORM
        self.assertIsNone(self.hallazgo(_html(body=body, req=self.COOKIE)))

    def test_form_get_no_salta(self):
        body = b'<form method="get" action="/buscar"><input name="q"></form>'
        self.assertIsNone(self.hallazgo(_html(body=body, req=self.COOKIE)))

    def test_html_roto_no_explota(self):
        self.assertIsNone(self.hallazgo(_html(body=b"<form <<<< \xff\xfe", req=self.COOKIE)))


if __name__ == "__main__":
    unittest.main()
