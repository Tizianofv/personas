# -*- coding: utf-8 -*-
"""El reloj de contactos de Google en Personas, contra Postgres de verdad. Google va doblado (nada sale a la red).

  R1  Sin la columna `google_id` no se escribe nada (ni fichas ni Google), aunque el modo sea `escribir`.
  R2  Con `tools/columna_google_id.sql` aplicado: el contacto sin ficha nace como ficha, la ficha que Google no tiene se crea en
      Google y queda enlazada; una segunda corrida no hace nada más. Ninguna ficha se borra ni se marca.
  R3  Google caído, sin token, sin red o sin credencial: no se escribe nada, el hilo sigue y la corrida siguiente entra.
  R4  Otro proceso corriendo: la corrida no arranca y no toca Google.
  R5  Veinte corridas a la vez: el contacto nace una sola vez.
  R6  La base caída: no se llama a Google.
  R7  `python3 servidor.py` arranca el reloj (encendido corre, apagado lo dice) y el servidor contesta igual.
"""
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

RAIZ_TESTS = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(RAIZ_TESTS)
for ruta in (RAIZ, RAIZ_TESTS):
    if ruta not in sys.path:
        sys.path.insert(0, ruta)

import base  # noqa: E402
import doble_google  # noqa: E402
import google_contactos  # noqa: E402
import pg_prueba  # noqa: E402

DDL_BANDEJA = ("clave text, origen text, estado text, tipo_aviso text, ficha_id bigint, otra_ficha_id bigint, resultado text, "
               "id_whatsapp text, telefono_meta text, telefono_dicho text, nombre text, nombre_perfil text, correo text")
DDL_ANOTACIONES = "ficha_id bigint, clase text, valor text, dicho_el text, quien text, cuando text"
SQL_COLUMNA = os.path.join(RAIZ, "tools", "columna_google_id.sql")

FICHAS = [{"Id": 1, "nombre": "Persona Uno", "telefono": "8097770001"},
          {"Id": 2, "nombre": "Persona Dos", "telefono": "8097770002"}]
ENV = dict(doble_google.VARIABLES_DE_PRUEBA, CONTACTOS_GOOGLE_RELOJ="encendido", CONTACTOS_GOOGLE_MODO="escribir")


class Google:
    """La libreta de mentira: lee, da token y guarda lo que se le crea. `falla` = (dónde, código)."""

    def __init__(self):
        self.gente = [doble_google._contacto("people/c1", "Persona Uno", ["8097770001"]),
                      doble_google._contacto("people/c9", "Persona Nueva", ["8095550009"])]
        self.llamadas, self.altas, self.falla = 0, [], None

    def pedir(self, url, datos=None, cabeceras=None, timeout=30):
        self.llamadas += 1
        etapa = "token" if datos is not None else "contactos"
        if self.falla and self.falla[0] == etapa:
            raise google_contactos.ErrorGoogle("pedido" if self.falla[1] else "red", self.falla[1])
        if datos is not None:
            return {"access_token": "token-de-prueba"}
        return {"connections": list(self.gente)}

    def pedir_json(self, url, cuerpo, metodo, cabeceras=None, timeout=30):
        self.llamadas += 1
        assert metodo == "POST", metodo
        rn = "people/n%d" % (len(self.altas) + 1)
        self.altas.append(cuerpo)
        self.gente.append(doble_google._contacto(rn, cuerpo["names"][0]["givenName"],
                                                 [t["value"] for t in cuerpo.get("phoneNumbers", [])]))
        return {"resourceName": rn}


class _Base(unittest.TestCase):
    CON_COLUMNA = True

    def setUp(self):
        url = pg_prueba.url()
        if url is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        antes = os.environ.get("DATABASE_URL")
        self.addCleanup(lambda: os.environ.pop("DATABASE_URL", None) if antes is None else os.environ.__setitem__("DATABASE_URL", antes))
        os.environ["DATABASE_URL"] = url
        self.ficha = pg_prueba.FichasPG()
        self.ficha.reiniciar([dict(f) for f in FICHAS])
        for nombre, ddl in (("bandeja_personas", DDL_BANDEJA), ("personas_anotaciones", DDL_ANOTACIONES)):
            pg_prueba.TablaPropiaPG(nombre, ddl, {}).reiniciar([])
        pg_prueba.TablaPropiaPG("personas_quitadas", "clave text, estado text, ficha_id bigint", {}).reiniciar([])
        pg_prueba.TablaPropiaPG("uniones_personas", "clave text, estado text", {}).reiniciar([])
        if self.CON_COLUMNA:
            self.sql(open(SQL_COLUMNA, encoding="utf-8").read())
        self.google = Google()

    def sql(self, texto):
        import psycopg
        with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
            cur.execute(texto)
            filas = cur.fetchall() if cur.description else None
        base._pg_meta["columnas"] = None
        return filas

    def fichas(self):
        enlace = "google_id" if self.CON_COLUMNA else "NULL"
        return self.sql("SELECT id, nombre, telefono, %s, quitada_el, unida_a FROM pzp7kuwj8pmpxn5.personas ORDER BY id" % enlace)

    def correr(self, env=ENV):
        return google_contactos.correr_una_vez(env, pedir=self.google.pedir, pedir_json=self.google.pedir_json,
                                               esperar=lambda s: None)


class SinColumna(_Base):
    CON_COLUMNA = False

    def test_R1_sin_la_columna_no_se_escribe_nada(self):
        antes = self.fichas()
        self.assertEqual(self.correr(), "ok")
        self.assertEqual(self.fichas(), antes)
        self.assertEqual(self.google.altas, [])


class ConColumna(_Base):
    def test_R2_trae_crea_enlaza_y_repetir_no_hace_nada(self):
        self.assertEqual(self.correr(), "ok")
        despues = self.fichas()
        self.assertEqual([(f[1], f[2]) for f in despues],
                         [("Persona Uno", "8097770001"), ("Persona Dos", "8097770002"), ("Persona Nueva", "18095550009")])
        self.assertEqual({f[1]: f[3] for f in despues}, {"Persona Uno": None, "Persona Dos": "people/n1", "Persona Nueva": None})
        self.assertEqual(len(self.google.altas), 1)
        self.assertEqual(self.correr(), "ok")
        self.assertEqual(self.fichas(), despues)
        self.assertEqual(len(self.google.altas), 1)
        self.assertTrue(all(f[4] is None and f[5] is None for f in despues))

    def test_R3_google_falla_no_escribe_y_la_siguiente_entra(self):
        antes = self.fichas()
        for falla in (("token", 400), ("contactos", 503), ("contactos", 0)):
            self.google.falla = falla
            self.assertEqual(self.correr(), "error_google", falla)
            self.assertEqual(self.fichas(), antes, falla)
        self.assertEqual(self.correr(dict(ENV, GOOGLE_CONTACTOS_REFRESH_TOKEN="")), "sin_credencial")
        self.assertEqual(self.fichas(), antes)
        # El hilo: una corrida que falla no lo para.
        self.google.falla = ("token", 400)
        pausas = []
        def pausa(seg):
            pausas.append(seg)
            self.google.falla = None
        google_contactos.reloj(ENV, pausa=pausa, vueltas=2, pedir=self.google.pedir, pedir_json=self.google.pedir_json,
                               esperar=lambda s: None)
        self.assertEqual(pausas, [3600, 3600])
        self.assertEqual(len(self.fichas()), 3)

    def test_R4_otro_proceso_corriendo_no_arranca(self):
        codigo = ("import sys; sys.path.insert(0, %r); import base\n"
                  "with base.candado_entre_procesos(%r) as t:\n"
                  "    print(t, flush=True); sys.stdin.readline()\n") % (RAIZ, google_contactos.CANDADO_DE_BASE)
        otro = subprocess.Popen([sys.executable, "-B", "-c", codigo], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(otro.stdout.readline().strip(), "True")
            self.assertEqual(self.correr(), "ya_corriendo")
            self.assertEqual(self.google.llamadas, 0)
        finally:
            otro.communicate("\n", timeout=30)
        self.assertEqual(self.correr(), "ok")

    def test_R5_veinte_a_la_vez_nace_una_sola(self):
        estados = []
        hilos = [threading.Thread(target=lambda: estados.append(self.correr())) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(120)
        self.assertEqual(len(estados), 20)
        self.assertLessEqual(set(estados), {"ok", "ya_corriendo"})
        self.assertEqual([f[1] for f in self.fichas()].count("Persona Nueva"), 1)
        self.assertEqual(len(self.google.altas), 1)

    def test_R6_base_caida_no_llama_a_google(self):
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        self.assertEqual(self.correr(), "error")
        self.assertEqual(self.google.llamadas, 0)


def _puerto():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Arranque(unittest.TestCase):
    """R7: el proceso de producción (`Procfile`: `python3 servidor.py`). Sin credenciales: no llega a Google ni a la base."""

    def arrancar(self, extra):
        puerto = _puerto()
        env = {"PATH": os.environ["PATH"], "HOST": "127.0.0.1", "PORT": str(puerto), "PYTHONUNBUFFERED": "1",
               "PYTHONDONTWRITEBYTECODE": "1", "DATABASE_URL": pg_prueba.url() or pg_prueba.URL_CAIDA}
        env.update(extra)
        p = subprocess.Popen([sys.executable, "-B", "servidor.py"], cwd=RAIZ, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        try:
            for _ in range(200):
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/no-existe" % puerto, timeout=5)
                except urllib.error.HTTPError:
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail("el servidor no contestó")
            time.sleep(1)
        finally:
            p.terminate()
            salida = p.communicate(timeout=30)[0]
        return salida

    def test_R7_encendido_corre_una_vez_al_arrancar(self):
        salida = self.arrancar({"CONTACTOS_GOOGLE_RELOJ": "encendido"})
        self.assertIn("[CONTACTOS-RELOJ] encendido: corre cada 3600 segundos.", salida)
        if pg_prueba.url():
            self.assertIn("corrida=1 estado=sin_credencial", salida)

    def test_R7_apagado_lo_dice_y_no_corre(self):
        salida = self.arrancar({})
        self.assertIn("[CONTACTOS-RELOJ] apagado", salida)
        self.assertNotIn("corrida=", salida)


if __name__ == "__main__":
    unittest.main()
