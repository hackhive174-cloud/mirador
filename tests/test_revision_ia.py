# Tests de Review with AI: guía, validación y motor Claude simulado. No llaman a ninguna IA.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_revision_ia -v

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mirador.guardado import db
from mirador.interfaz import escaner, ia_claude, revision_ia
from mirador.interfaz.revision_ia import ErrorIA

RECETA = {"herramienta": "repeater", "nota": "mirá X", "cambios": [{"tipo": "header-quitar", "ubicacion": "header", "nombre": "X-CSRF", "valor": ""}],
          "payloads": [], "modo": "sniper"}
BUENA = {"veredicto": "dudoso", "motivo": "falta ver X", "impacto": "", "falta_verificar": "X",
         "pasos": ["uno"], "prueba_manual": RECETA}


class TestGuia(unittest.TestCase):
    def test_todas_las_clases_del_escaner_tienen_seccion(self):
        codigo = Path(escaner.__file__).read_text(encoding="utf-8")
        clases = set(re.findall(r'"clase": "([a-z-]+)"', codigo))
        self.assertGreater(len(clases), 10)
        for clase in clases:
            self.assertIn(f"Guía para la clase {clase}", revision_ia.guia(clase), clase)

    def test_solo_manda_la_seccion_de_su_clase(self):
        g = revision_ia.guia("idor-candidate")
        self.assertIn("dos cuentas propias", g)
        self.assertNotIn("X-Frame-Options", g)
        self.assertNotIn("Clases:", g)

    def test_clase_desconocida_o_archivo_perdido(self):
        self.assertNotIn("Guía para la clase", revision_ia.guia("nueva"))
        with self.assertRaises(ErrorIA):
            revision_ia.guia("x", "no-existe.md")

    def test_mensaje_con_marca_al_azar(self):
        a, b = revision_ia.mensaje("T"), revision_ia.mensaje("T")
        self.assertNotEqual(a, b)
        marca = re.search(r"TRAFICO-\w+", a)[0]
        self.assertTrue(a.endswith(f"{marca}\nT\n{marca}"))


class TestValidar(unittest.TestCase):
    def test_buena(self):
        self.assertEqual(revision_ia.validar(json.dumps(BUENA)), BUENA)

    def test_malas(self):
        for mala in ["no es json", "[]", {}, dict(BUENA, veredicto="confirmado"), dict(BUENA, motivo=" ")]:
            with self.assertRaises(ErrorIA):
                revision_ia.validar(mala)

    def test_limpia_campos_raros(self):
        r = revision_ia.validar(dict(BUENA, impacto=7, pasos=["a", 3, " "] + ["b"] * 20, estado="confirmado"))
        self.assertEqual(r["impacto"], "")
        self.assertEqual(len(r["pasos"]), revision_ia.MAX_PASOS)
        self.assertNotIn("estado", r)

    def test_prueba_manual_opcional(self):
        import json
        self.assertEqual(revision_ia.validar(json.dumps(BUENA))["prueba_manual"]["herramienta"], "repeater")
        sin = {k: v for k, v in BUENA.items() if k != "prueba_manual"}
        self.assertEqual(revision_ia.validar(sin)["prueba_manual"]["herramienta"], "ninguna")
        roto = dict(BUENA, prueba_manual="basura")
        self.assertEqual(revision_ia.validar(roto)["prueba_manual"]["herramienta"], "ninguna")

    def test_armar_prueba_para_repeater(self):
        r = revision_ia.armar_prueba("GET https://a.com/\n\n",
                                     lambda sis, usr, sch: {"prueba_manual": RECETA})
        self.assertEqual(r["herramienta"], "repeater")
        self.assertEqual(r["cambios"][0]["tipo"], "header-quitar")

    def test_detalle_roto(self):
        self.assertEqual(revision_ia.leer_detalle("{"), {})
        self.assertEqual(revision_ia.leer_detalle(""), {})


class TestClaude(unittest.TestCase):
    def setUp(self):
        self.auth = {"loggedIn": True, "authMethod": "claude.ai"}
        self.salida = json.dumps({"is_error": False, "structured_output": BUENA})
        self.llamadas = []
        parche = mock.patch.object(ia_claude, "ruta_claude", return_value="claude.exe")
        parche.start()
        self.addCleanup(parche.stop)

    def correr(self, comando, entrada, entorno, timeout):
        self.llamadas.append((comando, entrada, entorno))
        if "auth" in comando:
            return SimpleNamespace(stdout=json.dumps(self.auth), returncode=0)
        if isinstance(self.salida, Exception):
            raise self.salida
        return SimpleNamespace(stdout=self.salida, returncode=1)

    def preguntar(self):
        return revision_ia.revisar("csrf-candidate", "TEXTO-UNICO",
                                   lambda s, u, e: ia_claude.preguntar(s, u, e, self.correr))

    def test_ok_sin_herramientas_y_trafico_por_stdin(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "x", "Claude_Code_Use_Bedrock": "1"}):
            self.assertEqual(self.preguntar(), BUENA)
        comando, entrada, entorno = self.llamadas[-1]
        self.assertEqual(comando[comando.index("--tools") + 1], "")
        for flag in ("--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, comando)
        self.assertNotIn("TEXTO-UNICO", " ".join(comando))
        self.assertIn("TEXTO-UNICO", entrada)
        self.assertFalse({k.upper() for k in entorno} & set(ia_claude.VARIABLES_API))

    def test_sin_suscripcion_no_manda_nada(self):
        for auth in ({"loggedIn": False}, {"loggedIn": True, "authMethod": "api_key"}):
            self.auth, self.llamadas = auth, []
            with self.assertRaises(ErrorIA):
                self.preguntar()
            self.assertEqual(len(self.llamadas), 1)   # solo "auth status"

    def test_fallas(self):
        for salida in ("", "basura", "[]", json.dumps({"is_error": True, "result": "limit reached"}),
                       json.dumps({"is_error": False}), OSError(), subprocess.TimeoutExpired("c", 1)):
            self.salida = salida
            with self.assertRaises(ErrorIA):
                self.preguntar()

    def test_sin_claude(self):
        with mock.patch.object(ia_claude, "ruta_claude", return_value=None), self.assertRaises(ErrorIA):
            self.preguntar()
        self.assertEqual(self.llamadas, [])


class TestGuardado(unittest.TestCase):
    def test_no_cambia_el_estado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            con = db.conectar(Path(carpeta) / "p.db")
            try:
                p = db.guardar_peticion(con, "GET", "https://a.com/", [], None)
                h = db.guardar_hallazgo(con, p, "clickjacking", "low", "n")
                for veredicto in revision_ia.VEREDICTOS:
                    db.guardar_revision_ia(con, h, veredicto, json.dumps(BUENA), "Claude")
                    f = db.hallazgos(con)[0]
                    self.assertEqual((f["estado"], f["ia_veredicto"]), ("nuevo", veredicto))
                self.assertEqual(revision_ia.leer_detalle(f["ia_detalle"]), BUENA)
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main()
