# Tests de la lógica de git_dump (Git Exposed).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_git_expuesto -v

import asyncio
import unittest
import zlib

import httpx
from dulwich.objects import Blob, Tree, Commit

from mirador.interfaz import git_dump


# ---------------------------------------------------------------------------
# Helpers para construir objetos dulwich y serializarlos como lo haría un
# servidor real (zlib comprimido, formato loose object).
# ---------------------------------------------------------------------------

def _blob_zlib(contenido: bytes):
    b = Blob.from_string(contenido)
    return b.id.decode(), b.as_legacy_object()


def _tree_zlib(entradas):
    """entradas: [(nombre_bytes, modo, sha_hex_bytes)]"""
    t = Tree()
    for nombre, modo, sha in entradas:
        t.add(nombre, modo, sha)
    return t.id.decode(), t.as_legacy_object()


def _commit_zlib(tree_sha, mensaje, padres=None, autor=b"Test <t@t.com>", ts=1700000000):
    c = Commit()
    c.tree = tree_sha if isinstance(tree_sha, bytes) else tree_sha.encode()
    c.author = autor
    c.committer = autor
    c.author_time = ts
    c.commit_time = ts
    c.author_timezone = 0
    c.commit_timezone = 0
    c.encoding = b"UTF-8"
    c.message = mensaje if isinstance(mensaje, bytes) else mensaje.encode()
    if padres:
        c.parents = [p.encode() if isinstance(p, str) else p for p in padres]
    return c.id.decode(), c.as_legacy_object()


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


# ---------------------------------------------------------------------------
# Tests unitarios de funciones puras
# ---------------------------------------------------------------------------

class TestUrlObjeto(unittest.TestCase):
    def test_formato(self):
        url = git_dump.url_objeto("https://lab.com", "abcdef1234" + "0" * 30)
        self.assertEqual(url, "https://lab.com/.git/objects/ab/cdef1234" + "0" * 30)

    def test_sin_slash_final(self):
        url = git_dump.url_objeto("https://lab.com/", "ab" + "0" * 38)
        self.assertIn("/.git/objects/", url)


class TestParsearObjeto(unittest.TestCase):
    def test_blob(self):
        sha, raw = _blob_zlib(b"hello world\n")
        result = git_dump.parsear_objeto(raw)
        self.assertEqual(result["tipo"], "blob")
        self.assertEqual(result["datos"], b"hello world\n")

    def test_tree(self):
        blob_sha, _ = _blob_zlib(b"data")
        tree_sha, raw = _tree_zlib([(b"readme.txt", 0o100644, blob_sha.encode())])
        result = git_dump.parsear_objeto(raw)
        self.assertEqual(result["tipo"], "tree")

    def test_commit(self):
        blob_sha, _ = _blob_zlib(b"data")
        tree_sha, raw_t = _tree_zlib([(b"f.txt", 0o100644, blob_sha.encode())])
        commit_sha, raw_c = _commit_zlib(tree_sha, b"Initial commit\n")
        result = git_dump.parsear_objeto(raw_c)
        self.assertEqual(result["tipo"], "commit")
        obj = result["obj"]
        t = obj.tree.decode() if isinstance(obj.tree, bytes) else obj.tree
        self.assertEqual(t, tree_sha)

    def test_zlib_roto_lanza_error(self):
        with self.assertRaises(ValueError):
            git_dump.parsear_objeto(b"esto no es zlib")


class TestEscanearSecretos(unittest.TestCase):
    def test_detecta_admin_password(self):
        dump = git_dump.DumpGit()
        dump.objetos["_blob_abc123"] = "ADMIN_PASSWORD=supersecret123\n"
        hallazgos = git_dump.escanear_secretos(dump)
        self.assertTrue(any(h["patron"] == "admin_pass" for h in hallazgos))
        self.assertTrue(any("supersecret123" in h["fragmento"] for h in hallazgos))

    def test_detecta_password(self):
        dump = git_dump.DumpGit()
        dump.objetos["_blob_def456"] = "password=hunter2\ndb_host=localhost\n"
        hallazgos = git_dump.escanear_secretos(dump)
        self.assertTrue(any(h["patron"] == "password" for h in hallazgos))

    def test_sin_secretos(self):
        dump = git_dump.DumpGit()
        dump.objetos["_blob_clean"] = "public function hello() { return 'hi'; }\n"
        hallazgos = git_dump.escanear_secretos(dump)
        self.assertEqual(hallazgos, [])

    def test_ignora_no_blobs(self):
        dump = git_dump.DumpGit()
        dump.objetos["abc123"] = b"zlib bytes"
        hallazgos = git_dump.escanear_secretos(dump)
        self.assertEqual(hallazgos, [])


# ---------------------------------------------------------------------------
# Test de integración: dump completo con MockTransport
# ---------------------------------------------------------------------------

class TestVolcarMinimo(unittest.IsolatedAsyncioTestCase):
    """Un repo sintético de 1 commit + 1 tree + 1 blob."""

    async def asyncSetUp(self):
        self.blob_sha, self.blob_raw = _blob_zlib(b"ADMIN_PASSWORD=abc123\n")
        self.tree_sha, self.tree_raw = _tree_zlib(
            [(b"config.php", 0o100644, self.blob_sha.encode())])
        self.commit_sha, self.commit_raw = _commit_zlib(
            self.tree_sha,
            b"Remove admin password\n",
            autor=b"Carlos Montoya <carlos@lab.com>",
            ts=1700000000,
        )
        self.base = "https://fake-lab.com"

        blob_sha = self.blob_sha
        tree_sha = self.tree_sha
        commit_sha = self.commit_sha
        blob_raw = self.blob_raw
        tree_raw = self.tree_raw
        commit_raw = self.commit_raw

        def _handler(req: httpx.Request):
            path = req.url.path
            obj_map = {
                f"/.git/objects/{blob_sha[:2]}/{blob_sha[2:]}": blob_raw,
                f"/.git/objects/{tree_sha[:2]}/{tree_sha[2:]}": tree_raw,
                f"/.git/objects/{commit_sha[:2]}/{commit_sha[2:]}": commit_raw,
            }
            if path == "/.git/HEAD":
                return httpx.Response(200, content=b"ref: refs/heads/main\n")
            if path == "/.git/refs/heads/main":
                return httpx.Response(200, content=commit_sha.encode() + b"\n")
            if path == "/.git/packed-refs":
                return httpx.Response(404)
            if path == "/.git/objects/info/packs":
                return httpx.Response(404)
            if path in obj_map:
                return httpx.Response(200, content=obj_map[path])
            return httpx.Response(404)

        # Guardamos la clase real ANTES de patchear para usarla en la lambda
        _RealClient = httpx.AsyncClient
        import unittest.mock as mock
        patcher = mock.patch(
            "mirador.interfaz.git_dump.httpx.AsyncClient",
            side_effect=lambda **kw: _RealClient(
                transport=httpx.MockTransport(_handler))
        )
        self.mock_client = patcher.start()
        self.addCleanup(patcher.stop)

    async def test_dump_encuentra_commit(self):
        dump = git_dump.DumpGit()
        await git_dump.volcar_git(self.base, dump)
        self.assertEqual(dump.estado, "listo")
        self.assertEqual(len(dump.commits), 1)
        c = dump.commits[0]
        self.assertEqual(c["hash"], self.commit_sha)
        self.assertIn("Carlos", c["autor"])
        self.assertIn("Remove", c["mensaje"])

    async def test_arbol_del_commit(self):
        dump = git_dump.DumpGit()
        await git_dump.volcar_git(self.base, dump)
        archivos = await git_dump.cargar_arbol_recursivo(self.base, self.tree_sha, dump=dump)
        self.assertIn("config.php", archivos)
        self.assertEqual(archivos["config.php"], self.blob_sha)

    async def test_blob_contiene_secreto(self):
        dump = git_dump.DumpGit()
        await git_dump.volcar_git(self.base, dump)
        contenido = await git_dump.cargar_blob(self.base, self.blob_sha, dump)
        self.assertIsNotNone(contenido)
        self.assertIn("ADMIN_PASSWORD", contenido)

    async def test_scan_detecta_secreto_tras_dump(self):
        dump = git_dump.DumpGit()
        await git_dump.volcar_git(self.base, dump)
        await git_dump.cargar_blob(self.base, self.blob_sha, dump)
        hallazgos = git_dump.escanear_secretos(dump)
        self.assertTrue(any("abc123" in h["fragmento"] for h in hallazgos))


class TestVolcarErrorHead(unittest.IsolatedAsyncioTestCase):
    """Si HEAD no está disponible, estado debe ser 'error'."""

    async def test_sin_head(self):
        import unittest.mock as mock
        def _handler(req):
            return httpx.Response(404)
        _RealClient = httpx.AsyncClient
        patcher = mock.patch(
            "mirador.interfaz.git_dump.httpx.AsyncClient",
            side_effect=lambda **kw: _RealClient(transport=httpx.MockTransport(_handler))
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        dump = git_dump.DumpGit()
        await git_dump.volcar_git("https://no-git.com", dump)
        self.assertEqual(dump.estado, "error")
        self.assertIn("HEAD", dump.error)


if __name__ == "__main__":
    unittest.main()
