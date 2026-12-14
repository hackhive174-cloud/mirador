# Tests de la Fase 7: Discovery (wordlist + recursión), sin red ni pantalla.
# El "servidor" es un httpx.MockTransport: responde según la ruta.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_descubrir -v

import asyncio
import json
import tempfile
from pathlib import Path
import unittest

import httpx

from mirador.interfaz import descubrir


class TestLista(unittest.TestCase):
    def test_leer_lista(self):
        texto = "admin\n\n# comentario\n/login\nadmin\n  api  \n"
        self.assertEqual(descubrir.leer_lista(texto), ["admin", "login", "api"])

    def test_lista_incluida(self):
        palabras = descubrir.cargar_lista_incluida()
        self.assertGreater(len(palabras), 4000)
        self.assertIn("admin", palabras)

    def test_lista_ocultos(self):
        palabras = descubrir.cargar_lista_incluida(descubrir.LISTA_OCULTOS)
        self.assertTrue(40 < len(palabras) < 200, len(palabras))  # chica a propósito
        for esperada in (".env", ".git/HEAD", "backup.sql", ".DS_Store"):
            self.assertIn(esperada, palabras)
        self.assertFalse(any(p.startswith("#") for p in palabras))  # comentarios fuera


class TestSecLists(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.carpeta = Path(self.dir.name)
        self.pedidas = []

    def tearDown(self):
        self.dir.cleanup()

    def bajar(self, nombre):
        def github(peticion):
            self.pedidas.append(str(peticion.url))
            if peticion.url.path.endswith("/raft-small-words.txt"):
                return httpx.Response(200, content=b"# comentario\nadmin\nlogin\nadmin\n")
            if peticion.url.path.endswith("/api/objects.txt"):
                return httpx.Response(200, content=b"users\norders\n")
            return httpx.Response(404)

        async def principal():
            async with httpx.AsyncClient(transport=httpx.MockTransport(github)) as cliente:
                return await descubrir.obtener_lista_seclists(nombre, cliente, self.carpeta)
        return asyncio.run(principal())

    def test_baja_y_despues_usa_la_cache(self):
        self.assertEqual(self.bajar("raft-small-words.txt"), ["admin", "login"])
        self.assertEqual(self.pedidas, [descubrir.URL_SECLISTS + "raft-small-words.txt"])
        self.assertTrue((self.carpeta / "raft-small-words.txt").exists())
        self.assertEqual(self.bajar("raft-small-words.txt"), ["admin", "login"])
        self.assertEqual(len(self.pedidas), 1)  # la 2ª vez no va a GitHub

    def test_subcarpeta(self):
        self.assertEqual(self.bajar("api/objects.txt"), ["users", "orders"])
        self.assertTrue((self.carpeta / "api__objects.txt").exists())

    def test_no_existe(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.bajar("no-hay.txt")
        self.assertEqual(list(self.carpeta.iterdir()), [])  # no guarda nada

    def test_nombres_peligrosos(self):
        for malo in ("../../secreto.txt", "C:/x.txt", "a b.txt", "lista.sh", "", "a//b.txt"):
            self.assertEqual(descubrir.nombre_seclists_valido(malo), "", malo)
            with self.assertRaisesRegex(ValueError, "Invalid list name"):
                self.bajar(malo)
        self.assertEqual(self.pedidas, [])
        self.assertEqual(descubrir.nombre_seclists_valido(" /api/objects.txt "), "api/objects.txt")

    def test_catalogo_valido(self):
        for nombre, _ in descubrir.CATALOGO:
            self.assertEqual(descubrir.nombre_seclists_valido(nombre), nombre)


class TestUrls(unittest.TestCase):
    def test_normalizar_base(self):
        self.assertEqual(descubrir.normalizar_base("sitio.com"), "https://sitio.com/")
        self.assertEqual(descubrir.normalizar_base("http://sitio.com/app?x=1#a"), "http://sitio.com/app/")
        self.assertEqual(descubrir.normalizar_base("https://sitio.com/api/"), "https://sitio.com/api/")
        with self.assertRaises(ValueError):
            descubrir.normalizar_base("")
        with self.assertRaises(ValueError):
            descubrir.normalizar_base("ftp://sitio.com")

    def test_armar_url(self):
        base = "https://s.com/"
        self.assertEqual(descubrir.armar_url(base, "admin"), "https://s.com/admin")
        self.assertEqual(descubrir.armar_url(base, "Program Files"), "https://s.com/Program%20Files")
        # Las palabras con query propia se dejan como vienen
        self.assertEqual(descubrir.armar_url(base, "render?url=https://g.com"), "https://s.com/render?url=https://g.com")

    def test_parsear_codigos(self):
        self.assertEqual(descubrir.parsear_codigos("200, 403,301-303"), {200, 403, 301, 302, 303})
        with self.assertRaises(ValueError):
            descubrir.parsear_codigos("200,abc")
        with self.assertRaises(ValueError):
            descubrir.parsear_codigos(" , ")

    def test_leer_headers(self):
        self.assertEqual(descubrir.leer_headers("Cookie: a=1\nbasura\nX-Y:  z "), [("Cookie", "a=1"), ("X-Y", "z")])

    def test_es_directorio(self):
        self.assertTrue(descubrir.es_directorio("https://s.com/admin", 301, "/admin/"))
        self.assertTrue(descubrir.es_directorio("https://s.com/admin", 308, "https://s.com/admin/"))
        self.assertTrue(descubrir.es_directorio("https://s.com/admin/", 200))
        self.assertFalse(descubrir.es_directorio("https://s.com/admin", 302, "/login"))
        self.assertFalse(descubrir.es_directorio("https://s.com/admin", 200))


def _h(content_type):
    return json.dumps([["Content-Type", content_type]]) if content_type else "[]"


class TestVistaPrevia(unittest.TestCase):
    def test_json_formateado(self):
        v = descubrir.vista_previa(_h("application/json"), b'{"debug":true,"n":"\xc3\xb1"}')
        self.assertEqual(v["tipo"], "json")
        self.assertIn('\n  "debug": true', v["texto"])
        self.assertIn("ñ", v["texto"])

    def test_json_sin_content_type(self):
        self.assertEqual(descubrir.vista_previa(_h("text/plain"), b'[1, 2]')["tipo"], "json")

    def test_dice_json_pero_no_es(self):
        v = descubrir.vista_previa(_h("application/json"), b"{roto")
        self.assertEqual((v["tipo"], v["texto"]), ("texto", "{roto"))

    def test_html(self):
        self.assertEqual(descubrir.vista_previa(_h("text/html; charset=utf-8"), b"<h1>hola</h1>")["tipo"], "html")
        self.assertEqual(descubrir.vista_previa("[]", b"  <!DOCTYPE html><p>x")["tipo"], "html")

    def test_imagen(self):
        v = descubrir.vista_previa(_h("image/png"), b"\x89PNG\r\n")
        self.assertEqual(v["tipo"], "imagen")
        self.assertTrue(v["texto"].startswith("data:image/png;base64,"))

    def test_texto_y_vacio(self):
        self.assertEqual(descubrir.vista_previa(_h("text/plain"), b"User-agent: *")["tipo"], "texto")
        self.assertEqual(descubrir.vista_previa(_h("text/html"), b"")["tipo"], "vacio")
        self.assertEqual(descubrir.vista_previa(None, None)["tipo"], "vacio")


class TestCola(unittest.TestCase):
    def test_profundidad_y_repetidas(self):
        cola = descubrir.Cola(max_profundidad=1)
        self.assertTrue(cola.agregar("https://s.com/", 0))
        self.assertFalse(cola.agregar("https://s.com/", 0))       # repetida
        self.assertTrue(cola.agregar("https://s.com/a/", 1))
        self.assertFalse(cola.agregar("https://s.com/a/b/", 2))   # pasa la profundidad

    def test_sin_recursion(self):
        cola = descubrir.Cola(max_profundidad=0)
        self.assertTrue(cola.agregar("https://s.com/", 0))
        self.assertFalse(cola.agregar("https://s.com/a/", 1))


# Sitio de mentira: / tiene admin (directorio), login y secreto (403);
# /admin/ tiene panel (directorio) y /admin/panel/ tiene config.
RUTAS = {
    "/admin": (301, {"Location": "/admin/"}),
    "/login": (200, {}),
    "/secreto": (403, {}),
    "/admin/panel": (301, {"Location": "https://s.com/admin/panel/"}),
    "/admin/panel/config": (200, {}),
    "/afuera": (301, {"Location": "/afuera/"}),
    "/afuera/login": (200, {}),
}
PALABRAS = ["admin", "login", "secreto", "panel", "config", "afuera", "nada", ".git/HEAD"]


def manejar(peticion):
    status, headers = RUTAS.get(peticion.url.path, (404, {}))
    return httpx.Response(status, headers=headers, content=b"x" * status)


def correr(manejador=None, **opciones):
    hallazgos = []

    async def principal():
        transporte = httpx.MockTransport(manejador or manejar)
        async with httpx.AsyncClient(transport=transporte, follow_redirects=False) as cliente:
            return await descubrir.explorar(
                cliente, "https://s.com/", PALABRAS,
                al_hallazgo=lambda h, r: hallazgos.append(h), **opciones)

    estado = asyncio.run(principal())
    return estado, {h["url"]: h for h in hallazgos}


class TestExplorar(unittest.TestCase):
    def test_recursion(self):
        estado, h = correr(max_profundidad=2, concurrencia=4)
        self.assertEqual(set(h), {
            "https://s.com/admin", "https://s.com/login", "https://s.com/secreto", "https://s.com/afuera",
            "https://s.com/admin/panel", "https://s.com/afuera/login", "https://s.com/admin/panel/config",
        })
        self.assertEqual(h["https://s.com/admin"]["tipo"], "dir")
        self.assertEqual(h["https://s.com/login"]["tipo"], "archivo")
        self.assertEqual(h["https://s.com/admin/panel/config"]["profundidad"], 2)
        # base + admin/ + afuera/ + admin/panel/ = 4 bases x (7 palabras + 2 inventadas)
        self.assertEqual(estado["total"], 4 * (len(PALABRAS) + descubrir.VECES_CALIBRAR))
        self.assertEqual(estado["hechas"], estado["total"])
        self.assertEqual(estado["hallazgos"], 7)

    def test_sin_recursion(self):
        estado, h = correr(max_profundidad=0)
        self.assertEqual(set(h), {"https://s.com/admin", "https://s.com/login",
                                  "https://s.com/secreto", "https://s.com/afuera"})
        self.assertEqual(estado["total"], len(PALABRAS) + descubrir.VECES_CALIBRAR)

    def test_codigos_filtran(self):
        _, h = correr(max_profundidad=0, codigos={200})
        self.assertEqual(set(h), {"https://s.com/login"})

    def test_permitir_corta_la_recursion(self):
        # Como el scope: /afuera/ no se explora
        _, h = correr(max_profundidad=1, permitir=lambda url: "/afuera/" not in url)
        self.assertIn("https://s.com/afuera", h)          # el hallazgo se muestra igual
        self.assertNotIn("https://s.com/afuera/login", h)  # pero no se entra
        self.assertIn("https://s.com/admin/panel", h)

    def test_detener(self):
        estado, h = correr(concurrencia=1, detener=lambda: True)
        self.assertEqual((estado["hechas"], h), (0, {}))

    def test_sitio_que_responde_200_a_todo(self):
        # Página "no encontrada" con status 200 que repite la ruta pedida (soft-404)
        def comodin(peticion):
            return httpx.Response(200, content=f"<h1>No existe {peticion.url.path}</h1>".encode())
        estado, h = correr(comodin, max_profundidad=2)
        self.assertEqual(h, {})
        self.assertEqual(estado["comodines"], len(PALABRAS))
        self.assertEqual(estado["hallazgos"], 0)

    def test_comodin_no_tapa_lo_distinto(self):
        # Todo da 200 igual, salvo /.git/HEAD que tiene otro contenido: ese sí es hallazgo
        def comodin_con_git(peticion):
            if peticion.url.path == "/.git/HEAD":
                return httpx.Response(200, content=b"ref: refs/heads/main\n")
            return httpx.Response(200, content=b"<html>" + b"pagina generica " * 40 + b"</html>")
        estado, h = correr(comodin_con_git, max_profundidad=0)
        self.assertEqual(set(h), {"https://s.com/.git/HEAD"})
        self.assertEqual(h["https://s.com/.git/HEAD"]["revision"][0]["severidad"], "high")

    def test_hallazgo_normal_trae_revision(self):
        _, h = correr(max_profundidad=0)
        self.assertEqual(h["https://s.com/login"]["revision"], [])

    def test_error_en_callback_no_cuelga(self):
        async def principal():
            transporte = httpx.MockTransport(manejar)
            async with httpx.AsyncClient(transport=transporte) as cliente:
                def explota(h, r):
                    raise RuntimeError("boom")
                return await asyncio.wait_for(descubrir.explorar(
                    cliente, "https://s.com/", PALABRAS, al_hallazgo=explota, concurrencia=2), 5)
        estado = asyncio.run(principal())
        self.assertGreater(estado["errores"], 0)


if __name__ == "__main__":
    unittest.main()
