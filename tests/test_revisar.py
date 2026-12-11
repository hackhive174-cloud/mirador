# Tests de la revisión de respuestas de Discovery (posibles filtraciones y 200 falsos).
#   .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_revisar -v

import unittest

from mirador.interfaz import revisar

URL = "https://s.com/x"


def nombres(body, url=URL):
    return [r["nombre"] for r in revisar.analizar(url, body)]


# (body que SÍ tiene que saltar, nombre esperado, body parecido que NO)
CASOS = [
    (b"ref: refs/heads/main\n", "Git repository exposed",
     b"<p>Use git checkout; ref: refs/heads/main is the default</p>"),
    (b"[core]\n\trepositoryformatversion = 0\n\tbare = false\n", "Git config exposed",
     b"repositoryformatversion = 0 (docs)"),
    (b"APP_NAME=Laravel\nAPP_ENV=production\nDB_PASSWORD=hunter2\n", ".env file exposed",
     b"Set DB_PASSWORD=yourpass in your env file"),
    (b"-----BEGIN RSA PRIVATE KEY-----\nMIIE...", "Private key (PEM)",
     b"-----BEGIN PUBLIC KEY-----\nMIIB..."),
    (b"aws_key = 'AKIAIOSFODNN7EXAMPLE'", "AWS Access Key ID", b"AKIA is a prefix"),
    (b"token: ghp_" + b"a" * 36, "GitHub token", b"ghp_short"),
    (b"sk_live_" + b"4" * 24, "Stripe secret key", b"sk_test_" + b"4" * 24),
    (b"-- MySQL dump 10.13  Distrib 8.0\nCREATE TABLE users", "SQL dump", b"a MySQL dump is a file"),
    (b"CREATE TABLE users (id int);\nINSERT INTO users VALUES (1);", "SQL dump", b"CREATE TABLE docs only"),
    (b"admin:$apr1$abc$xyz123\n", ".htpasswd exposed", b"admin: user\n"),
    (b'{"activeProfiles":["prod"],"propertySources":[]}', "Spring Boot actuator env", b'{"propertySources":[]}'),
    (b"<title>phpinfo()</title><h1>PHP Version 8.1.2</h1>", "phpinfo() page", b"PHP Version 8.1.2 released"),
    (b"<html><title>Index of /backup</title>", "Directory listing", b"<p>Index of /backup is a guide</p>"),
    (b"Traceback (most recent call last):\n  File \"app.py\"", "Python stack trace", b"Traceback is a word"),
    (b"<h1>Whitelabel Error Page</h1>", "Spring error page", b"Error Page"),
    (b"<b>Fatal error</b>:  Uncaught Error in /var/www/a.php on line <b>12</b>", "PHP error",
     b"Fatal error happens"),
    (b'{"openapi": "3.0.1", "paths": {}}', "Swagger / OpenAPI spec", b'{"openapi": true}'),
    (b"db host 192.168.1.20", "Private IP address", b"version 192.300.1.2"),
    (b"PK\x03\x04\x14\x00rest", "ZIP archive served (backup?)", b"PKZIP is a tool"),
    (b"\x00\x00\x00\x01Bud1\x00\x00", ".DS_Store exposed (lists files)", b"Bud1"),
]


class TestAnalizar(unittest.TestCase):
    def test_cada_regla_salta_y_no_salta(self):
        for positivo, nombre, negativo in CASOS:
            with self.subTest(nombre=nombre):
                self.assertIn(nombre, nombres(positivo))
                self.assertNotIn(nombre, nombres(negativo))

    def test_html_normal_no_salta(self):
        self.assertEqual(nombres(b"<!doctype html><html><title>Welcome</title><p>Hola mundo</p></html>"), [])

    def test_vacio(self):
        self.assertEqual(revisar.analizar(URL, b""), [])
        self.assertEqual(revisar.analizar(URL, None), [])

    def test_svn_por_la_ruta(self):
        self.assertIn("Subversion metadata exposed", nombres(b"12\n", "https://s.com/.svn/entries"))

    def test_mas_grave_primero_y_evidencia_corta(self):
        body = b"host 10.0.0.5\n" + b"x" * 500 + b"\n-----BEGIN PRIVATE KEY-----" + b"y" * 500
        r = revisar.analizar(URL, body)
        self.assertEqual([x["severidad"] for x in r], ["high", "info"])
        self.assertIn("BEGIN PRIVATE KEY", r[0]["evidencia"])
        self.assertLessEqual(len(r[0]["evidencia"]), 125)
        self.assertEqual(revisar.peor(r), "high")
        self.assertEqual(revisar.peor([]), "")


class TestComodin(unittest.TestCase):
    def test_misma_pagina_con_la_ruta_repetida(self):
        base = [revisar.huella(200, b"<h1>No existe /abc123</h1>", "abc123")]
        hallazgo = revisar.huella(200, b"<h1>No existe /admin</h1>", "admin")
        self.assertTrue(revisar.parece_comodin(hallazgo, base))

    def test_largo_casi_igual(self):
        base = [revisar.huella(200, b"a" * 5000, "zz")]
        self.assertTrue(revisar.parece_comodin(revisar.huella(200, b"b" * 5050, "x"), base))
        self.assertFalse(revisar.parece_comodin(revisar.huella(200, b"b" * 6000, "x"), base))

    def test_otro_status_no_es_comodin(self):
        base = [revisar.huella(404, b"not found", "zz")]
        self.assertFalse(revisar.parece_comodin(revisar.huella(200, b"not found", "x"), base))

    def test_sin_calibracion_no_se_descarta(self):
        self.assertFalse(revisar.parece_comodin(revisar.huella(200, b"x", "a"), []))


if __name__ == "__main__":
    unittest.main()
