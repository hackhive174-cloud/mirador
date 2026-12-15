# Tests del Discover por lotes desde el Scope (lógica pura, sin red).
import json
import unittest

from mirador.interfaz import descubrir, discover_lote as dl, scope

HTML = json.dumps([["Content-Type", "text/html; charset=utf-8"]])
JSON = json.dumps([["Content-Type", "application/json"]])


def preparar(incluir, excluir=()):
    reglas = [{"activa": 1, "tipo": "incluir", "patron": p} for p in incluir]
    reglas += [{"activa": 1, "tipo": "excluir", "patron": p} for p in excluir]
    return scope.preparar(reglas)


class TestPerfil(unittest.TestCase):
    def test_nombre_de_host(self):
        self.assertEqual(dl.detectar_perfil("api.site.com")[0], dl.API)
        self.assertEqual(dl.detectar_perfil("site-api.com")[0], dl.API)
        self.assertEqual(dl.detectar_perfil("gql.site.com")[0], dl.API)
        # "apidocs" o "rapid" no cuentan: tiene que ser una etiqueta entera
        self.assertEqual(dl.detectar_perfil("rapid.site.com")[0], dl.WEB)

    def test_ruta_de_regla(self):
        self.assertEqual(dl.detectar_perfil("site.com", "/api")[0], dl.API)
        self.assertEqual(dl.detectar_perfil("site.com", "/v2/x")[0], dl.API)
        self.assertEqual(dl.detectar_perfil("site.com", "/blog")[0], dl.WEB)

    def test_historial_json(self):
        est = {"total": 4, "json": 3}
        perfil, motivo = dl.detectar_perfil("back.site.com", "", est)
        self.assertEqual(perfil, dl.API)
        self.assertIn("75%", motivo)
        # Pocas respuestas: no alcanza para decidir
        self.assertEqual(dl.detectar_perfil("back.site.com", "", {"total": 2, "json": 2})[0], dl.WEB)

    def test_sin_trafico(self):
        perfil, motivo = dl.detectar_perfil("www.site.com")
        self.assertEqual(perfil, dl.WEB)
        self.assertIn("no traffic", motivo)


class TestObjetivos(unittest.TestCase):
    def test_host_exacto_y_ruta(self):
        obj, salt = dl.objetivos_desde_scope(preparar(["app.site.com", "https://api.site.com/v1"]))
        bases = {o.base: o for o in obj}
        self.assertIn("https://app.site.com/", bases)
        self.assertIn("https://api.site.com/v1/", bases)
        self.assertEqual(bases["https://api.site.com/v1/"].perfil, dl.API)
        self.assertEqual(salt, [])

    def test_comodin_usa_raiz_y_subdominios_vistos(self):
        hist = [("https://shop.site.com/", HTML), ("https://back.site.com/a", JSON),
                ("https://back.site.com/b", JSON), ("https://back.site.com/c", JSON),
                ("https://otro.com/", HTML)]
        obj, _ = dl.objetivos_desde_scope(preparar(["*.site.com"]), hist)
        bases = {o.base: o for o in obj}
        self.assertEqual(set(bases), {"https://site.com/", "https://shop.site.com/",
                                      "https://back.site.com/"})
        self.assertEqual(bases["https://back.site.com/"].perfil, dl.API)
        self.assertEqual(bases["https://back.site.com/"].vistas, 3)
        self.assertEqual(bases["https://shop.site.com/"].perfil, dl.WEB)

    def test_comodin_sin_subdominios_avisa(self):
        obj, salt = dl.objetivos_desde_scope(preparar(["*.site.com"]))
        self.assertEqual([o.base for o in obj], ["https://site.com/"])
        self.assertIn("no subdomains seen", salt[0][1])

    def test_excluidos_quedan_afuera(self):
        hist = [("https://admin.site.com/", HTML), ("https://www.site.com/", HTML)]
        obj, salt = dl.objetivos_desde_scope(preparar(["*.site.com"], ["admin.site.com"]), hist)
        self.assertNotIn("https://admin.site.com/", [o.base for o in obj])
        self.assertTrue(any("excluded" in motivo for _, motivo in salt))

    def test_esquema_y_puerto_del_historial(self):
        hist = [("http://dev.site.com:8080/", HTML)]
        obj, _ = dl.objetivos_desde_scope(preparar(["dev.site.com"]), hist)
        self.assertEqual(obj[0].base, "http://dev.site.com:8080/")

    def test_solo_ruta_y_duplicados(self):
        obj, salt = dl.objetivos_desde_scope(preparar(["/api", "app.site.com", "https://app.site.com"]))
        self.assertEqual([o.base for o in obj], ["https://app.site.com/"])
        self.assertIn("path-only", salt[0][1])

    def test_bounty(self):
        obj, _ = dl.objetivos_desde_scope(preparar(["a.com", "b.com"]), (), {"a.com": 1, "b.com": 0})
        self.assertEqual({o.host: o.bounty for o in obj}, {"a.com": 1, "b.com": 0})

    def test_sin_reglas(self):
        self.assertEqual(dl.objetivos_desde_scope(preparar([])), ([], []))


class TestEstados(unittest.TestCase):
    def _e(self, estado, hechas=0, total=0, hits=0, errores=0):
        return {"estado": estado, "hechas": hechas, "total": total, "hits": hits, "errores": errores}

    def test_avance(self):
        self.assertEqual(dl.avance(dl.nuevo_estado()), 0.0)
        self.assertEqual(dl.avance(self._e(dl.CORRIENDO, 25, 100)), 0.25)
        self.assertEqual(dl.avance(self._e(dl.HECHO, 3, 100)), 1.0)
        self.assertEqual(dl.avance(self._e(dl.FALLIDO)), 1.0)
        # Nunca pasa de 1 aunque el total se quede atrás un instante
        self.assertEqual(dl.avance(self._e(dl.CORRIENDO, 120, 100)), 1.0)

    def test_etiquetas(self):
        self.assertEqual(dl.etiqueta_estado(dl.nuevo_estado()), "pending")
        self.assertEqual(dl.etiqueta_estado(self._e(dl.CORRIENDO, 50, 200, hits=1)), "running 25% · 1 hit")
        self.assertEqual(dl.etiqueta_estado(self._e(dl.HECHO, hits=4, errores=2)), "done · 4 hits · 2 err")
        self.assertEqual(dl.etiqueta_estado(self._e(dl.DETENIDO, hits=0)), "stopped · 0 hits")
        self.assertEqual(dl.etiqueta_estado(self._e(dl.FALLIDO)), "failed")
        self.assertEqual(dl.etiqueta_estado(self._e(dl.SIN_CORRER)), "not run")
        for estado in (dl.PENDIENTE, dl.CORRIENDO, dl.HECHO, dl.FALLIDO, dl.DETENIDO, dl.SIN_CORRER):
            self.assertIn(estado, dl.COLORES_ESTADO)

    def test_fraccion_lote(self):
        self.assertEqual(dl.fraccion_lote([]), 0.0)
        estados = [self._e(dl.HECHO), self._e(dl.CORRIENDO, 50, 100), dl.nuevo_estado(),
                   dl.nuevo_estado()]
        self.assertEqual(dl.fraccion_lote(estados), 1.5 / 4)


class TestRetomar(unittest.TestCase):
    def _f(self, base, estado, hits=0):
        return {"base": base, "estado": estado, "hechas": 3, "total": 9, "hits": hits, "errores": 0}

    def test_a_reanudar(self):
        filas = [self._f("a", dl.HECHO), self._f("b", dl.FALLIDO), self._f("c", dl.CORRIENDO),
                 self._f("d", dl.DETENIDO), self._f("e", dl.SIN_CORRER), self._f("f", dl.PENDIENTE)]
        self.assertEqual(dl.a_reanudar(filas), ["c", "d", "e", "f"])

    def test_estado_guardado(self):
        self.assertEqual(dl.estado_guardado(self._f("x", dl.CORRIENDO))["estado"], dl.DETENIDO)
        self.assertEqual(dl.estado_guardado(self._f("x", dl.HECHO))["estado"], dl.HECHO)

    def test_resumen(self):
        filas = [self._f("a", dl.HECHO, 2), self._f("b", dl.PENDIENTE), self._f("c", dl.FALLIDO, 1)]
        self.assertEqual(dl.resumen_guardado(filas), "2/3 targets finished, 3 hits saved")


class TestLoteEnBase(unittest.TestCase):
    def test_guardar_leer_actualizar_borrar(self):
        import tempfile
        from pathlib import Path
        from mirador.guardado import db
        with tempfile.TemporaryDirectory() as d:
            con = db.conectar(Path(d) / "p.db")
            try:
                self.assertEqual(db.leer_lote(con), (None, []))
                obj = [{"base": "https://a.com/", "host": "a.com", "perfil": "api", "motivo": "m",
                        "regla": "a.com", "vistas": 3, "bounty": 1}]
                db.guardar_lote(con, obj, {"rps": 5})
                config, filas = db.leer_lote(con)
                self.assertEqual(config, {"rps": 5})
                self.assertEqual((filas[0]["perfil"], filas[0]["estado"]), ("api", "pending"))
                db.actualizar_estado_lote(con, "https://a.com/", {"estado": "done", "hechas": 9,
                                                                  "total": 9, "hits": 2, "errores": 0})
                self.assertEqual(db.leer_lote(con)[1][0]["hits"], 2)
                db.agregar_fila_discover(con, 1, {"n": 1, "url": "u"})
                self.assertEqual(db.filas_discover(con), [{"n": 1, "url": "u"}])
                db.borrar_lote(con)
                db.borrar_filas_discover(con)
                self.assertEqual((db.leer_lote(con), db.filas_discover(con)), ((None, []), []))
            finally:
                con.close()


class TestUrlsVistas(unittest.TestCase):
    def test_trae_url_y_headers_sin_websocket_ni_pendientes(self):
        import tempfile
        from pathlib import Path
        from mirador.guardado import db
        with tempfile.TemporaryDirectory() as d:
            con = db.conectar(Path(d) / "p.db")
            try:
                a = db.guardar_peticion(con, "GET", "https://a.com/x", [], None)
                db.guardar_respuesta(con, a, 200, [["Content-Type", "application/json"]], b"{}")
                db.guardar_peticion(con, "GET", "https://b.com/sin-respuesta", [], None)
                filas = [(f["url"], f["resp_headers"]) for f in db.urls_vistas(con)]
            finally:
                con.close()
        self.assertEqual(len(filas), 1)
        self.assertEqual(dl.estadisticas_hosts(filas)["a.com"]["json"], 1)


class TestListas(unittest.TestCase):
    def test_unir_sin_repetir(self):
        self.assertEqual(dl.unir_listas(["a", "b"], ["b", "c"], None), ["a", "b", "c"])

    def test_lista_api_incluida(self):
        palabras = descubrir.cargar_lista_incluida(descubrir.LISTA_API)
        self.assertIn("swagger.json", palabras)
        self.assertIn("graphql", palabras)
        self.assertFalse(any(p.startswith("#") for p in palabras))


# ---------- Punta a punta: correr_lote contra servidores locales ----------

import asyncio  # noqa: E402
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from unittest import mock  # noqa: E402

from mirador.interfaz import discovery  # noqa: E402


def _servidor(rutas):
    """Levanta un servidor local que contesta 200 en 'rutas' y 404 en todo lo demás."""
    class Manejador(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            ok = self.path.lstrip("/") in rutas
            cuerpo = (b'{"ok": true}' if ok else b"no")
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *_):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class TestCorrerLote(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from mirador.guardado import db
        self.db = db
        self.api = _servidor({"swagger.json"})
        self.web = _servidor({"admin"})
        b = discovery.BUSQUEDA
        b.corriendo, b.detener, b.filas = True, False, []
        # correr_lote guarda su estado en la base: que sea una temporal, nunca la real
        self.dir = tempfile.TemporaryDirectory()
        ruta = Path(self.dir.name) / "p.db"
        conectar_real = db.conectar
        self.conectar = lambda: conectar_real(ruta)
        self.parche = mock.patch.object(db, "conectar", lambda *a: conectar_real(ruta))
        self.parche.start()

    def tearDown(self):
        self.parche.stop()
        self.dir.cleanup()
        for s in (self.api, self.web):
            s.shutdown()
            s.server_close()

    def _guardar_lote(self, bases):
        con = self.conectar()
        try:
            self.db.guardar_lote(con, [{"base": b, "host": "h", "perfil": "web", "motivo": "",
                                        "regla": "r", "vistas": 0, "bounty": None} for b in bases], {})
        finally:
            con.close()

    def _lote_en_base(self):
        con = self.conectar()
        try:
            return {f["base"]: f for f in self.db.leer_lote(con)[1]}, self.db.filas_discover(con)
        finally:
            con.close()

    def test_guarda_estado_y_filas_en_la_base(self):
        ids = iter(range(1, 100))
        api = f"http://127.0.0.1:{self.api.server_port}/"
        web = f"http://127.0.0.1:{self.web.server_port}/"
        self._guardar_lote([api, web])
        with mock.patch.object(discovery.http_crudo, "guardar_resultado", lambda *a: next(ids)):
            asyncio.run(discovery.correr_lote(
                [(api, ["swagger.json"]), (web, ["admin"])], "GET", [],
                descubrir.parsear_codigos("200"), max_profundidad=0, concurrencia=1, rps=0,
                permitir=lambda url: True))
        lote, filas = self._lote_en_base()
        self.assertEqual({b: (f["estado"], f["hits"]) for b, f in lote.items()},
                         {api: (dl.HECHO, 1), web: (dl.HECHO, 1)})
        self.assertEqual(sorted(f["objetivo"] for f in filas), sorted([api, web]))

    def test_retomar_saltea_terminados_y_no_duplica(self):
        """Simula un corte: el 1º terminó, el 2º quedó "running" (la app se cerró)."""
        ids = iter(range(1, 100))
        api = f"http://127.0.0.1:{self.api.server_port}/"
        web = f"http://127.0.0.1:{self.web.server_port}/"
        self._guardar_lote([api, web])
        guardar = mock.patch.object(discovery.http_crudo, "guardar_resultado", lambda *a: next(ids))
        with guardar:
            asyncio.run(discovery.correr_lote(
                [(api, ["swagger.json"]), (web, ["admin"])], "GET", [],
                descubrir.parsear_codigos("200"), max_profundidad=0, concurrencia=1, rps=0,
                permitir=lambda url: True))
        con = self.conectar()
        try:
            self.db.actualizar_estado_lote(con, web, {"estado": dl.CORRIENDO, "hechas": 1,
                                                      "total": 9, "hits": 1, "errores": 0})
        finally:
            con.close()
        # "Reinicio": la memoria se pierde y se restaura de la base
        b = discovery.BUSQUEDA
        b.filas, b.estados, b.restaurada, b.corriendo = [], {}, False, False
        discovery.restaurar_busqueda()
        self.assertEqual(len(b.filas), 2)
        self.assertEqual(b.estados[web]["estado"], dl.DETENIDO)   # running -> stopped al volver
        lote, _ = self._lote_en_base()
        faltan = dl.a_reanudar(list(lote.values()))
        self.assertEqual(faltan, [web])
        b.corriendo = True
        with guardar:
            asyncio.run(discovery.correr_lote(
                [(web, ["admin"])], "GET", [], descubrir.parsear_codigos("200"), max_profundidad=0,
                concurrencia=1, rps=0, permitir=lambda url: True,
                estados_previos={f["base"]: dl.estado_guardado(f) for f in lote.values()}))
        lote, filas = self._lote_en_base()
        self.assertEqual({bs: f["estado"] for bs, f in lote.items()}, {api: dl.HECHO, web: dl.HECHO})
        # El hit del 2º no quedó repetido en la tabla, el del 1º sigue
        self.assertEqual(sorted(f["objetivo"] for f in b.filas), sorted([api, web]))
        self.assertEqual(sorted(f["objetivo"] for f in filas), sorted([api, web]))
        self.assertEqual(b.fraccion, 1.0)

    def test_recorre_todos_y_sigue_si_uno_falla(self):
        ids = iter(range(1, 100))
        trabajos = [
            (f"http://127.0.0.1:{self.api.server_port}/", ["swagger.json", "nada"]),
            ("http://host-que-no-existe.invalid/", ["x"]),
            (f"http://127.0.0.1:{self.web.server_port}/", ["admin", "nada"]),
        ]
        with mock.patch.object(discovery.http_crudo, "guardar_resultado", lambda *a: next(ids)):
            asyncio.run(discovery.correr_lote(
                trabajos, "GET", [], descubrir.parsear_codigos("200"), max_profundidad=0,
                concurrencia=2, rps=0, permitir=lambda url: True))
        b = discovery.BUSQUEDA
        urls = sorted(f["url"] for f in b.filas)
        self.assertEqual(urls, sorted([f"http://127.0.0.1:{self.api.server_port}/swagger.json",
                                       f"http://127.0.0.1:{self.web.server_port}/admin"]))
        self.assertFalse(b.corriendo)
        self.assertIn("finished", b.progreso)
        self.assertIn("targets", b.progreso)
        # Estado por objetivo: los dos que responden "done" con 1 hit; el host roto no queda colgado
        api, roto, web = (t[0] for t in trabajos)
        self.assertEqual((b.estados[api]["estado"], b.estados[api]["hits"]), (dl.HECHO, 1))
        self.assertEqual((b.estados[web]["estado"], b.estados[web]["hits"]), (dl.HECHO, 1))
        self.assertIn(b.estados[roto]["estado"], (dl.HECHO, dl.FALLIDO))
        self.assertEqual(b.fraccion, 1.0)

    def test_stop_corta_el_lote(self):
        discovery.BUSQUEDA.detener = True
        asyncio.run(discovery.correr_lote(
            [(f"http://127.0.0.1:{self.web.server_port}/", ["admin"])], "GET", [],
            descubrir.parsear_codigos("200"), max_profundidad=0, concurrencia=1, rps=0,
            permitir=lambda url: True))
        self.assertEqual(discovery.BUSQUEDA.filas, [])
        self.assertIn("stopped", discovery.BUSQUEDA.progreso)
        self.assertIn("0/1 targets", discovery.BUSQUEDA.progreso)
        estado = next(iter(discovery.BUSQUEDA.estados.values()))["estado"]
        self.assertEqual(estado, dl.SIN_CORRER)


if __name__ == "__main__":
    unittest.main()
