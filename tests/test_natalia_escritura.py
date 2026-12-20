# -*- coding: utf-8 -*-
"""Las escrituras de Natalia sobre la ficha y la bandeja (`personas_natalia.py`), contra Postgres de verdad (`pg_prueba`).

Datos inventados. Cada caso corre el código de producción (`personas_natalia`) sobre la tabla `personas` del esquema de producción.

  N1  asegurar: una ficha viva por teléfono (`telefono` y `telefono_2`) la devuelve (existia); dos vivas dan duplicada y no crean.
  N2  asegurar: sin ficha, crea una SOLO con `{telefono}` (o `{bsuid}`); dos llamadas seguidas dan UNA ficha (creada, luego existia).
  N3  asegurar: una ficha unida (`unida_a`) no cuenta: si es la única con el número, se crea la nueva.
  N4  asegurar: identidad que no es teléfono ni BSUID da `error` y no escribe nada.
  N5  asegurar: dos hilos a la vez con el mismo número dejan UNA ficha (el candado de la base).
  C1  completar: escribe solo lo vacío; el teléfono que ya tiene otro valor no se pisa (`distinto`).
  C2  completar: un correo con forma de correo se escribe si la ficha no tiene uno válido; el viejo queda en `notas` (C2b).
  C3  completar sobre una ficha unida o quitada no escribe: 409 con la ficha viva si la hay.
  C4  completar con un id que no existe: 404; con un campo que no es de los cuatro: 400.
  K1  contacto con id: pisa `telefono` y `bsuid`; `nombre` y `email` solo si faltan.
  K2  contacto con id null: crea la ficha con los datos; si ya hay una viva con el número, devuelve esa.
  B1  bandeja: buscar da null hasta que se crea; crear da el Id; crear de nuevo con la misma clave da el mismo Id.
  L1  lectura de identidades: lote con teléfono (en `telefono_2` también), BSUID e igsid; las unidas no salen.
  L2  lectura por correo: exacto sin mayúsculas ni espacios; las unidas no salen.
  L3  la forma de siempre de `/identidad` (`{"identidad": ...}`) no cambia.
  T1  la regla del teléfono da lo mismo que `natalia/natalia/telefono.py:normalizar` en la tabla de números inventados (las
      filas salen de la comparación hecha a mano con esa función; cambiar la regla de Natalia exige volver a comparar).
"""
import os
import threading
import unittest
from pathlib import Path
import sys

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import personas_natalia as pn  # noqa: E402
import personas_lectura  # noqa: E402

BASE = [
    {"Id": 1, "nombre": "Ana Prueba", "telefono": "18097770001", "telefono_2": "", "bsuid": "DO.0000000000000001", "igsid": "",
     "email": "ana@ejemplo.test", "notas": "", "unida_a": None, "quitada_el": None},
    {"Id": 2, "nombre": "Bruno Prueba", "telefono": "18097770002", "telefono_2": "18297770009", "bsuid": None, "igsid": "",
     "email": "", "notas": "", "unida_a": None, "quitada_el": None},
    {"Id": 3, "nombre": "Carla Prueba", "telefono": "18097770003", "telefono_2": "", "bsuid": "DO.0000000000000003", "igsid": "17841400000000003",
     "email": "", "notas": "", "unida_a": None, "quitada_el": None},
    {"Id": 4, "nombre": "Dani Prueba", "telefono": "18097770004", "telefono_2": "", "bsuid": None, "igsid": "",
     "email": "", "notas": "", "unida_a": 1, "quitada_el": None},
    {"Id": 5, "nombre": "Eva Prueba", "telefono": "18097770005", "telefono_2": "", "bsuid": None, "igsid": "",
     "email": "", "notas": "", "unida_a": None, "quitada_el": "2026-10-05T00:00:00Z"},
    {"Id": 6, "nombre": "Fito Prueba", "telefono": "18097770006", "telefono_2": "", "bsuid": None, "igsid": "",
     "email": "fito@ejemplo.test", "notas": "", "unida_a": None, "quitada_el": None},
    {"Id": 7, "nombre": "Gabi Prueba", "telefono": "", "telefono_2": "", "bsuid": None, "igsid": "", "email": "gabi@ejemplo.test",
     "notas": "", "unida_a": None, "quitada_el": None},
    {"Id": 8, "nombre": "Hugo Prueba", "telefono": "18097770008", "telefono_2": "", "bsuid": None, "igsid": "", "email": "n/a",
     "notas": "nota previa", "unida_a": None, "quitada_el": None},
]


DDL_BANDEJA = ("clave text, origen text, estado text, id_whatsapp text, telefono_meta text, telefono_dicho text, nombre text, "
               "nombre_perfil text, correo text, acepta text, confirmada_cuando text")


class _Base(unittest.TestCase):
    def setUp(self):
        url = pg_prueba.url()
        if url is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        self._antes = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = url
        self.ficha = pg_prueba.FichasPG()
        self.ficha.reiniciar([dict(f) for f in BASE])
        # La bandeja (tabla propia de Personas): se crea después de la ficha, porque reiniciar la ficha borra el esquema.
        self.bandeja = pg_prueba.TablaPropiaPG("bandeja_personas", DDL_BANDEJA, {})
        self.bandeja.reiniciar([])

    def tearDown(self):
        if self._antes is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._antes


class AsegurarTest(_Base):
    def test_N1_existia_y_duplicada(self):
        c, r = pn.asegurar({"identidad": "18097770001"})
        self.assertEqual((c, r["accion"]), (200, "existia"))
        self.assertEqual(r["ficha"]["Id"], 1)
        c, r = pn.asegurar({"identidad": "18297770009"})               # el número está en telefono_2 de la 2
        self.assertEqual((r["accion"], r["ficha"]["Id"]), ("existia", 2))

    def test_N2_crea_una_y_la_segunda_llamada_existe(self):
        c, r = pn.asegurar({"identidad": "8095550101"})                # 10 dígitos RD: se normaliza a 1 + 10
        self.assertEqual(r["accion"], "creada")
        self.assertEqual(r["ficha"]["telefono"], "18095550101")
        c, r2 = pn.asegurar({"identidad": "18095550101"})
        self.assertEqual((r2["accion"], r2["ficha"]["Id"]), ("existia", r["ficha"]["Id"]))

    def test_N2b_bsuid_crea_con_bsuid(self):
        c, r = pn.asegurar({"identidad": "US.1349120865530274"})
        self.assertEqual(r["accion"], "creada")
        self.assertEqual(r["ficha"]["bsuid"], "US.1349120865530274")
        self.assertIsNone(r["ficha"]["telefono"])                 # como NocoDB: vacío = null

    def test_N3_unida_no_cuenta(self):
        # La ficha 4 (con 18097770004) está unida a la 1; si fuera la única, se crea una nueva. Aquí nadie más tiene ese número.
        c, r = pn.asegurar({"identidad": "18097770004"})
        self.assertEqual(r["accion"], "creada")
        self.assertNotEqual(r["ficha"]["Id"], 4)

    def test_N4_identidad_mala(self):
        c, r = pn.asegurar({"identidad": "12345"})
        self.assertEqual((c, r["accion"], r["ficha"]), (200, "error", None))

    def test_N5_dos_hilos_una_ficha(self):
        resultados = []
        def llamar():
            resultados.append(pn.asegurar({"identidad": "8095559999"})[1])
        hilos = [threading.Thread(target=llamar) for _ in range(4)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        creadas = [r for r in resultados if r["accion"] == "creada"]
        self.assertEqual(len(creadas), 1)
        self.assertEqual({r["ficha"]["Id"] for r in resultados if r["ficha"]}, {creadas[0]["ficha"]["Id"]})


class CompletarTest(_Base):
    def test_C1_escribe_solo_lo_vacio(self):
        c, r = pn.completar({"id": 7, "campos": {"telefono": "8095550007", "nombre": "Gabriel", "bsuid": ""}})
        self.assertEqual(c, 200)
        self.assertEqual(r["escrito"], ["telefono"])
        self.assertEqual(r["distinto"], ["nombre"])                        # la ficha 7 ya tenía nombre: no se pisa
        self.assertEqual(r["ficha"]["nombre"], "Gabi Prueba")
        c, r = pn.completar({"id": 1, "campos": {"telefono": "8095550001", "nombre": "Otra"}})
        self.assertEqual(c, 200)
        self.assertEqual(r["distinto"], ["telefono", "nombre"])
        self.assertEqual(r["escrito"], [])
        self.assertEqual(r["ficha"]["telefono"], "18097770001")           # no se pisó
        self.assertEqual(r["ficha"]["nombre"], "Ana Prueba")

    def test_C2_correo_nuevo_viejo_a_notas(self):
        c, r = pn.completar({"id": 1, "campos": {"email": "nuevo@ejemplo.test"}})
        self.assertEqual(r["distinto"], ["email"])                         # la ficha ya tiene uno válido: no se toca
        c, r = pn.completar({"id": 2, "campos": {"email": "Bruno@Ejemplo.TEST"}})
        self.assertEqual(r["escrito"], ["email"])
        self.assertEqual(r["ficha"]["email"], "bruno@ejemplo.test")
        c, r = pn.completar({"id": 3, "campos": {"email": "no-es-correo"}})
        self.assertEqual(r["rechazado"], ["email"])

    def test_C2b_correo_viejo_no_valido_queda_en_notas(self):
        c, r = pn.completar({"id": 8, "campos": {"email": "hugo@ejemplo.test"}})
        self.assertEqual(r["escrito"], ["email"])
        self.assertEqual(r["ficha"]["email"], "hugo@ejemplo.test")
        self.assertIn("correo anterior (no válido): n/a", r["ficha"]["notas"])
        self.assertIn("nota previa", r["ficha"]["notas"])                  # lo que ya había se conserva

    def test_C3_unida_y_quitada_no_escriben(self):
        c, r = pn.completar({"id": 4, "campos": {"nombre": "X"}})
        self.assertEqual((c, r["estado"]), (409, "no_viva"))
        self.assertEqual(r["viva"]["Id"], 1)
        c, r = pn.completar({"id": 5, "campos": {"nombre": "X"}})
        self.assertEqual((c, r["estado"], r["viva"]), (409, "no_viva", None))

    def test_C4_id_inexistente_y_campo_extra(self):
        c, r = pn.completar({"id": 999, "campos": {"nombre": "X"}})
        self.assertEqual(c, 404)
        c, r = pn.completar({"id": 1, "campos": {"credito": 5}})
        self.assertEqual(c, 400)


class ContactoTest(_Base):
    def test_K1_pisa_telefono_y_bsuid_completa_lo_vacio(self):
        c, r = pn.contacto({"id": 1, "identidad": "US.1349120865530274", "telefono": "8095550001",
                            "bsuid": "US.1349120865530274", "nombre": "Otro", "email": "x@ejemplo.test"})
        self.assertEqual((c, r["accion"]), (200, "actualizada"))
        self.assertEqual(r["ficha"]["bsuid"], "US.1349120865530274")       # pisado
        self.assertEqual(r["ficha"]["telefono"], "18095550001")            # pisado
        self.assertEqual(r["ficha"]["nombre"], "Ana Prueba")               # no se pisa el nombre
        self.assertEqual(r["ficha"]["email"], "ana@ejemplo.test")          # ya tenía correo válido

    def test_K2_sin_id_crea_o_devuelve_la_viva(self):
        c, r = pn.contacto({"id": None, "identidad": "8095550222", "telefono": "8095550222", "bsuid": "",
                            "nombre": "Nueva", "email": "nueva@ejemplo.test"})
        self.assertEqual(r["accion"], "creada")
        self.assertEqual(r["ficha"]["telefono"], "18095550222")
        c, r = pn.contacto({"id": None, "identidad": "18097770001", "telefono": "18097770001", "bsuid": "",
                            "nombre": "", "email": ""})
        self.assertEqual((r["accion"], r["ficha"]["Id"]), ("existia", 1))

    def test_K3_quitada_no_escribe(self):
        c, r = pn.contacto({"id": 5, "identidad": "18097770005", "telefono": "8095550005", "bsuid": "", "nombre": "", "email": ""})
        self.assertEqual((c, r["estado"]), (409, "no_viva"))


class BandejaTest(_Base):
    def test_B1_buscar_crear_repetir(self):
        c, r = pn.bandeja_buscar({"clave": "wa:abc"})
        self.assertEqual((c, r["Id"]), (200, None))
        c, r = pn.bandeja_crear({"clave": "wa:abc", "origen": "whatsapp", "estado": "pendiente", "nombre": "Pepe"})
        self.assertEqual((c, r["creada"]), (200, True))
        primero = r["Id"]
        c, r = pn.bandeja_crear({"clave": "wa:abc", "origen": "whatsapp", "estado": "pendiente"})
        self.assertEqual((r["Id"], r["creada"]), (primero, False))
        c, r = pn.bandeja_buscar({"clave": "wa:abc"})
        self.assertEqual(r["Id"], primero)


class LecturaTest(_Base):
    def test_L1_lote(self):
        c, r = personas_lectura.identidad(None, {"identidades": ["18297770009", "DO.0000000000000001", "ig:17841400000000003",
                                                                 "18097770004", "12"]})
        self.assertEqual(c, 200)
        res = r["resultados"]
        self.assertEqual([f["Id"] for f in res["18297770009"]], [2])          # telefono_2 cuenta
        self.assertEqual([f["Id"] for f in res["DO.0000000000000001"]], [1])
        self.assertEqual([f["Id"] for f in res["ig:17841400000000003"]], [3])
        self.assertEqual(res["18097770004"], [])                             # unida: no sale
        self.assertEqual(res["12"], [])

    def test_L2_correo_exacto(self):
        c, r = personas_lectura.identidad(None, {"correo": "  ANA@ejemplo.test "})
        self.assertEqual([f["Id"] for f in r["fichas"]], [1])
        c, r = personas_lectura.identidad(None, {"correo": "ana"})
        self.assertEqual(r["fichas"], [])


class TelefonoTest(unittest.TestCase):
    """Salidas de `natalia/natalia/telefono.py:normalizar` (6c6820d), calculadas con esa función; cada par es (entrada, salida)."""
    CASOS = [
        ("809-916-3449", "18099163449"), ("8099163449", "18099163449"), ("18099163449", "18099163449"),
        ("+1 809 916 3449", "18099163449"), ("(829) 555-1234", "18295551234"), ("849.555.1234", "18495551234"),
        ("786-597-2718", "17865972718"), ("7865972718", "17865972718"), ("3501234567", "3501234567"),
        ("+57 350 123 4567", "573501234567"), ("12345", "12345"), ("", ""), (None, ""),
        ("DO.4596590323916838", ""), ("ig:17841400000000003", ""), ("fb:123", ""), ("+1 (809) 555-0000", "18095550000"),
        ("8005550000", "18005550000"), ("0992223333", "0992223333"),
    ]

    def test_T1(self):
        for entrada, esperado in self.CASOS:
            self.assertEqual(pn.normalizar_tel(entrada), esperado, entrada)


class LlavesHTTPTest(unittest.TestCase):
    """Las rutas de Natalia por HTTP (el servidor del repo como proceso aparte). La llave se mira ANTES del cuerpo y de la base.

      H1  sin cabecera, con llave mala o con la llave de `/memoria` (PERSONAS_NATALIA_LLAVE): 401, y la ficha no se crea.
      H2  con la llave bien: 200 y la ficha se crea.
      H3  con la variable vacía la ruta nace cerrada: 401 aunque la cabecera venga vacía.
    """
    LLAVE_BUENA = "llave-de-prueba-natalia-escritura"
    LLAVE_MEMORIA = "llave-de-prueba-memoria-natalia"
    RUTA = "/api/servicio/personas/natalia/asegurar"

    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.antes_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = pg_prueba.url()
        cls.ficha = pg_prueba.FichasPG()
        cls.ficha.reiniciar([dict(f) for f in BASE])
        cls.bandeja = pg_prueba.TablaPropiaPG("bandeja_personas", DDL_BANDEJA, {})
        cls.bandeja.reiniciar([])
        cls.procesos = []
        cls.puerto = _arrancar(cls, cls.LLAVE_BUENA, cls.LLAVE_MEMORIA)

    @classmethod
    def tearDownClass(cls):
        for p in cls.procesos:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=10)
        if cls.antes_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = cls.antes_url

    def _pedir(self, cuerpo, llave=None, puerto=None, ruta=None):
        import json
        import urllib.error
        import urllib.request
        cab = {"Content-Type": "application/json"}
        if llave is not None:
            cab[pn.CABECERA_LLAVE] = llave
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto or self.puerto, ruta or self.RUTA),
                                     data=json.dumps(cuerpo).encode("utf-8"), method="POST", headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def _cuenta_con(self, numero):
        import psycopg
        with psycopg.connect(pg_prueba.url(), connect_timeout=10) as c, c.cursor() as cur:
            cur.execute('SELECT count(*) FROM "%s"."personas" WHERE telefono = %%s' % pn._base.PG_ESQUEMA, (numero,))
            return cur.fetchone()[0]

    def test_H1_sin_llave_o_mala_o_la_de_memoria_da_401_y_no_escribe(self):
        numero = "8095558801"
        for llave in (None, "otra-llave", self.LLAVE_MEMORIA):
            c, r = self._pedir({"identidad": numero}, llave=llave)
            self.assertEqual(c, 401, llave)
        self.assertEqual(self._cuenta_con("18095558801"), 0)

    def test_H2_con_la_llave_buena_crea(self):
        c, r = self._pedir({"identidad": "8095558802"}, llave=self.LLAVE_BUENA)
        self.assertEqual((c, r["accion"]), (200, "creada"))
        self.assertEqual(self._cuenta_con("18095558802"), 1)

    def test_H3_variable_vacia_nace_cerrada(self):
        c, r = self._pedir({"identidad": "8095558803"}, llave="", puerto=self.puerto_vacio)
        self.assertEqual(c, 401)
        self.assertEqual(self._cuenta_con("18095558803"), 0)


def _arrancar(cls, llave_natalia, llave_memoria):
    """Arranca el servidor del repo con la llave de escritura de Natalia (`llave_natalia`) y otra con variable vacía (puerto en
    `cls.puerto_vacio`). Devuelve el puerto del primero."""
    import json  # noqa: F401
    import socket
    import subprocess
    import time
    import urllib.request

    def libre():
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def levantar(llave):
        puerto = libre()
        entorno = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                   "HOST": "127.0.0.1", "PORT": str(puerto), "NOCODB_BASE": "http://127.0.0.1:1", "NOCODB_TOKEN": "x",
                   "PERSONAS_NATALIA_ESCRITURA_LLAVE": llave, "PERSONAS_NATALIA_LLAVE": llave_memoria,
                   "PERSONAS_LECTURA_LLAVE": "lectura-de-prueba", "PERSONAS_REGISTRO_LLAVE": "registro-de-prueba"}
        entorno = pg_prueba.con_url(entorno)
        proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.procesos.append(proceso)
        for _ in range(100):
            if proceso.poll() is not None:
                break
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
                return puerto
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("el servidor del repo no levantó")

    cls.puerto_vacio = levantar("")
    return levantar(llave_natalia)


if __name__ == "__main__":
    unittest.main()
