# Tests de los modos del Fuzzer (Fase 5), sin red ni pantalla.
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_intruder -v

import unittest
from urllib.parse import quote

from mirador.interfaz import intruder


def peticiones(plantilla, modo, listas, codificar=None):
    """Devuelve la lista de textos de petición (incluye la original en la posición 0)."""
    trozos, tandas, total = intruder.generar(plantilla, modo, listas, codificar)
    textos = [intruder.texto_de(trozos, valores) for _, valores in tandas]
    return textos, total


PLANTILLA_1 = "GET /x?q=§hola§ HTTP"
PLANTILLA_2 = "POST /login\n\nusuario=§admin§&clave=§1234§"


class TestPartir(unittest.TestCase):
    def test_una_posicion(self):
        trozos, orig = intruder.partir_plantilla(PLANTILLA_1)
        self.assertEqual(orig, ["hola"])
        self.assertEqual(intruder.texto_de(trozos, ["X"]), "GET /x?q=X HTTP")

    def test_dos_posiciones(self):
        trozos, orig = intruder.partir_plantilla(PLANTILLA_2)
        self.assertEqual(orig, ["admin", "1234"])
        self.assertEqual(intruder.texto_de(trozos, ["a", "b"]), "POST /login\n\nusuario=a&clave=b")

    def test_marcas_impares_o_cero(self):
        with self.assertRaises(ValueError):
            intruder.partir_plantilla("sin marcas")
        with self.assertRaises(ValueError):
            intruder.partir_plantilla("una §sola marca")


class TestModos(unittest.TestCase):
    def test_sniper_una_posicion(self):
        textos, total = peticiones(PLANTILLA_1, "sniper", [["a", "b", "c"]])
        self.assertEqual(total, 3)
        self.assertEqual(textos[0], "GET /x?q=hola HTTP")  # original
        self.assertEqual(textos[1:], ["GET /x?q=a HTTP", "GET /x?q=b HTTP", "GET /x?q=c HTTP"])

    def test_sniper_dos_posiciones_una_por_vez(self):
        textos, total = peticiones(PLANTILLA_2, "sniper", [["X", "Y"]])
        self.assertEqual(total, 4)  # 2 posiciones x 2 valores
        cuerpos = [t.split("\n\n")[1] for t in textos[1:]]
        self.assertEqual(cuerpos, [
            "usuario=X&clave=1234", "usuario=Y&clave=1234",   # pos 1, la otra con su original
            "usuario=admin&clave=X", "usuario=admin&clave=Y",  # pos 2
        ])

    def test_battering_ram_mismo_valor_en_todas(self):
        textos, total = peticiones(PLANTILLA_2, "battering", [["X", "Y"]])
        self.assertEqual(total, 2)
        cuerpos = [t.split("\n\n")[1] for t in textos[1:]]
        self.assertEqual(cuerpos, ["usuario=X&clave=X", "usuario=Y&clave=Y"])

    def test_pitchfork_en_paralelo(self):
        textos, total = peticiones(PLANTILLA_2, "pitchfork", [["a1", "a2", "a3"], ["b1", "b2"]])
        self.assertEqual(total, 2)  # la lista más corta
        cuerpos = [t.split("\n\n")[1] for t in textos[1:]]
        self.assertEqual(cuerpos, ["usuario=a1&clave=b1", "usuario=a2&clave=b2"])

    def test_cluster_bomb_todas_las_combinaciones(self):
        textos, total = peticiones(PLANTILLA_2, "cluster", [["a1", "a2"], ["b1", "b2", "b3"]])
        self.assertEqual(total, 6)  # 2 x 3
        cuerpos = [t.split("\n\n")[1] for t in textos[1:]]
        self.assertEqual(cuerpos[0], "usuario=a1&clave=b1")
        self.assertEqual(cuerpos[-1], "usuario=a2&clave=b3")
        self.assertEqual(len(set(cuerpos)), 6)

    def test_codificar_no_toca_la_original(self):
        textos, _ = peticiones(PLANTILLA_1, "sniper", [["a b"]], codificar=lambda v: quote(v, safe=""))
        self.assertEqual(textos[0], "GET /x?q=hola HTTP")   # original tal cual
        self.assertEqual(textos[1], "GET /x?q=a%20b HTTP")  # el valor nuevo, codificado


class TestErrores(unittest.TestCase):
    def test_lista_vacia(self):
        with self.assertRaises(ValueError):
            intruder.generar(PLANTILLA_1, "sniper", [[]])

    def test_pitchfork_necesita_una_lista_por_posicion(self):
        with self.assertRaises(ValueError):
            intruder.generar(PLANTILLA_2, "pitchfork", [["a"]])  # faltan listas (hay 2 posiciones)

    def test_cluster_tope_de_envios(self):
        grande = [[str(i) for i in range(200)], [str(i) for i in range(200)]]  # 40.000 > máx
        with self.assertRaises(ValueError) as caso:
            intruder.generar(PLANTILLA_2, "cluster", grande)
        self.assertIn("max.", str(caso.exception))


class TestGenerarNumeros(unittest.TestCase):
    def test_rango_entero_simple(self):
        self.assertEqual(intruder.generar_numeros(1, 5, 1), ["1", "2", "3", "4", "5"])

    def test_con_paso(self):
        self.assertEqual(intruder.generar_numeros(0, 10, 5), ["0", "5", "10"])

    def test_descendente(self):
        self.assertEqual(intruder.generar_numeros(3, 1, -1), ["3", "2", "1"])

    def test_paso_cero_vacio(self):
        self.assertEqual(intruder.generar_numeros(1, 5, 0), [])

    def test_paso_en_sentido_contrario_vacio(self):
        self.assertEqual(intruder.generar_numeros(1, 5, -1), [])

    def test_decimales(self):
        self.assertEqual(intruder.generar_numeros(1, 2, 0.5), ["1", "1.5", "2"])

    def test_se_corta_en_el_maximo(self):
        # un rango enorme no genera más que el tope
        vals = intruder.generar_numeros(1, 10**9, 1)
        self.assertEqual(len(vals), intruder.MAXIMO_ENVIOS)


class TestEstimarPeticiones(unittest.TestCase):
    def test_sniper_es_posiciones_por_payloads(self):
        self.assertEqual(intruder.estimar_peticiones("sniper", 2, [["a", "b", "c"]]), 6)

    def test_battering_es_la_cantidad_de_payloads(self):
        self.assertEqual(intruder.estimar_peticiones("battering", 3, [["a", "b"]]), 2)

    def test_pitchfork_es_la_lista_mas_corta(self):
        self.assertEqual(intruder.estimar_peticiones("pitchfork", 2, [["a", "b", "c"], ["x", "y"]]), 2)

    def test_cluster_es_el_producto(self):
        self.assertEqual(intruder.estimar_peticiones("cluster", 2, [["a", "b"], ["x", "y", "z"]]), 6)

    def test_sin_payloads_es_cero(self):
        self.assertEqual(intruder.estimar_peticiones("sniper", 1, [[]]), 0)
        self.assertEqual(intruder.estimar_peticiones("sniper", 0, [["a"]]), 0)

    def test_pitchfork_sin_lista_para_cada_posicion_es_cero(self):
        self.assertEqual(intruder.estimar_peticiones("pitchfork", 2, [["a", "b"]]), 0)


class TestGrepMatch(unittest.TestCase):
    def test_marca_los_que_contienen_el_termino(self):
        r = intruder.grep_match("HTTP 200\n\nWelcome admin", ["Welcome", "error"])
        self.assertEqual(r, {"Welcome": True, "error": False})

    def test_por_defecto_ignora_mayusculas(self):
        self.assertTrue(intruder.grep_match("WELCOME", ["welcome"])["welcome"])

    def test_sensible_a_mayusculas(self):
        self.assertFalse(intruder.grep_match("WELCOME", ["welcome"], sensible=True)["welcome"])

    def test_ignora_terminos_vacios(self):
        self.assertEqual(intruder.grep_match("hola", ["", "  x"]), {"  x": False})


class TestGrepExtract(unittest.TestCase):
    def test_primer_grupo_capturado(self):
        r = intruder.grep_extract('{"csrf": "a1b2c3"}', [r'"csrf":\s*"([^"]+)"'])
        self.assertEqual(r[r'"csrf":\s*"([^"]+)"'], "a1b2c3")

    def test_match_entero_si_no_hay_grupo(self):
        self.assertEqual(intruder.grep_extract("id=42 end", [r"id=\d+"])[r"id=\d+"], "id=42")

    def test_sin_match_vacio(self):
        self.assertEqual(intruder.grep_extract("nada", [r"id=(\d+)"])[r"id=(\d+)"], "")

    def test_regex_invalida_avisa(self):
        self.assertEqual(intruder.grep_extract("x", ["("])["("], "(bad regex)")


class TestListasIncluidas(unittest.TestCase):
    """El menú "Load bundled list" del Intruder ofrece las wordlists del repo."""

    def test_listas_existen_y_cargan(self):
        from mirador.interfaz import descubrir, fuzzer
        nombres = [n for _, n in fuzzer.LISTAS_INCLUIDAS]
        self.assertIn("hidden-files.txt", nombres)
        for ruta, nombre in fuzzer.LISTAS_INCLUIDAS:
            palabras = descubrir.cargar_lista_incluida(ruta)
            self.assertTrue(palabras, nombre)
        ocultos = descubrir.cargar_lista_incluida(descubrir.LISTA_OCULTOS)
        self.assertIn(".env", ocultos)


if __name__ == "__main__":
    unittest.main()
