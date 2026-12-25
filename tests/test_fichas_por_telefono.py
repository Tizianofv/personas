# -*- coding: utf-8 -*-
"""La ruta de Proyectos que dice de quién es un teléfono: `POST /api/servicio/personas/proyectos/fichas-por-telefono` de `servidor.py`.

Llave PROPIA de Proyectos (`PERSONAS_PROYECTOS_LLAVE`, cabecera `X-Personas-Proyectos-Llave`). Lee directo de Postgres de prueba (`pg_prueba`).
Todo con el doble de NocoDB de `tests/doble_nocodb.py`, que deja las filas en la tabla de Postgres de prueba. El servidor es un proceso aparte.

  F1  con `PERSONAS_PROYECTOS_LLAVE` VACÍA: 503 con cualquier cabecera.
  F2  con la variable llena: sin cabecera, vacía, mala, y las llaves de OTROS grupos en la cabecera de Proyectos: 401.
  F3  el teléfono principal (`telefono`) de una ficha viva: `[{id, «viva»}]`.
  F4  el teléfono secundario (`telefono_2`) de una ficha viva: sale esa misma ficha.
  F5  dos fichas vivas distintas con el mismo teléfono: salen las DOS (Proyectos decide no adivinar).
  F6  una ficha unida a una viva: sale la que quedó (`viva`), no la unida.
  F7  una ficha quitada sola: `[{id, «quitada»}]`.
  F8  una ficha quitada y una viva con el mismo teléfono: salen las dos, con su estado.
  F9  una ficha unida a una quitada: sale la quitada (el destino).
  F10 una ficha unida cuyo destino no existe: `estado` «unida».
  F11 el teléfono con símbolos y espacios («+1 (809) 777-0011») calza igual que «18097770011».
  F12 un teléfono que no calza con ninguna ficha: `{"fichas": []}`.
  F13 cuerpo malo (sin clave, número en vez de texto, claves de más, lista, no JSON): 400.
  F14 base caída (el doble pone la base de Postgres a un puerto cerrado): 502 con el texto fijo, NUNCA `{"fichas": []}`.
  F15 la respuesta trae solo `fichas` con `id` y `estado`: ni teléfono, ni nombre.
  F16 la línea `[PROYECTOS-FICHAS-TELEFONO]` sale una por pedido y no trae el teléfono ni el nombre de la ficha.
  F17 la pareja: la llave de Registro no abre esta ruta, y la de Proyectos no abre `proyectos/nombres` con la cabecera de Registro.
"""
import os
import copy
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import doble_nocodb as doble_mod  # noqa: E402

LLAVE_PROYECTOS = "llave-de-prueba-proyectos-personas"
LLAVE_REGISTRO = "llave-de-prueba-registro-personas"
RUTA = "/api/servicio/personas/proyectos/fichas-por-telefono"
RUTA_NOMBRES = "/api/servicio/personas/proyectos/nombres"
CABECERA_PROYECTOS = "X-Personas-Proyectos-Llave"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
ERROR_LLAVE = {"error": "llave de servicio inválida"}
ERROR_FIJO = {"ok": False, "error": "No se pudo leer Personas. Inténtalo en un momento."}
REGISTRO_LINEA = "[PROYECTOS-FICHAS-TELEFONO]"

# Cada escenario usa teléfonos propios, para que ninguno se pise con otro.
FILAS = [
    {"Id": 11, "nombre": "viva once", "telefono": "18097770011", "telefono_2": "", "unida_a": None, "quitada_el": None},
    {"Id": 12, "nombre": "viva doce", "telefono": "18097770012", "telefono_2": "18097770013", "unida_a": None, "quitada_el": None},
    {"Id": 21, "nombre": "viva veintiuno", "telefono": "18097770021", "telefono_2": "", "unida_a": None, "quitada_el": None},
    {"Id": 22, "nombre": "viva veintidos", "telefono": "18097770021", "telefono_2": "", "unida_a": None, "quitada_el": None},
    {"Id": 31, "nombre": "quitada treinta y uno", "telefono": "18097770031", "telefono_2": "", "unida_a": None,
     "quitada_el": "2026-10-05T00:00:00Z"},
    {"Id": 41, "nombre": "unida cuarenta y uno", "telefono": "18097770041", "telefono_2": "", "unida_a": 42, "quitada_el": None},
    {"Id": 42, "nombre": "viva cuarenta y dos", "telefono": "18097770042", "telefono_2": "", "unida_a": None, "quitada_el": None},
    {"Id": 51, "nombre": "unida cincuenta y uno", "telefono": "18097770051", "telefono_2": "", "unida_a": 52, "quitada_el": None},
    {"Id": 52, "nombre": "quitada cincuenta y dos", "telefono": "18097770052", "telefono_2": "", "unida_a": None,
     "quitada_el": "2026-10-06T00:00:00Z"},
    {"Id": 61, "nombre": "unida sin destino", "telefono": "18097770061", "telefono_2": "", "unida_a": 62, "quitada_el": None},
    {"Id": 71, "nombre": "viva setenta y uno", "telefono": "18097770071", "telefono_2": "", "unida_a": None, "quitada_el": None},
    {"Id": 72, "nombre": "quitada setenta y dos", "telefono": "18097770071", "telefono_2": "", "unida_a": None,
     "quitada_el": "2026-10-07T00:00:00Z"},
]


def _puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _arrancar(llave_proyectos, salida, caidas=()):
    """Arranca `servidor.py` contra un doble nuevo. `caidas=("GET",)` pone la base de lectura en un puerto cerrado."""
    doble = doble_mod.Doble(caidas=caidas)
    url_doble = doble.arrancar()
    puerto = _puerto_libre()
    entorno = {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
        "HOST": "127.0.0.1", "PORT": str(puerto),
        "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
        "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
        "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
        "PERSONAS_PROYECTOS_LLAVE": llave_proyectos,
        "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
    }
    entorno = pg_prueba.con_url(entorno)
    proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                               stdout=salida, stderr=subprocess.DEVNULL)
    for _ in range(1000):
        if proceso.poll() is not None:
            break
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
            return proceso, puerto, doble
        except OSError:
            time.sleep(0.02)
    raise RuntimeError("el servidor del repo no levantó")


def _parar(proceso, doble):
    if proceso.poll() is None:
        proceso.terminate()
        proceso.wait(timeout=10)
    doble.parar()


def _post(puerto, ruta, cuerpo_crudo, cabeceras):
    """POST con los bytes tal cual. Devuelve (código, cuerpo en texto)."""
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=cuerpo_crudo, method="POST",
                                 headers=dict({"Content-Type": "application/json"}, **cabeceras))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def _pedir(puerto, telefono, cabeceras=None):
    cuerpo = json.dumps({"telefono": telefono}).encode("utf-8")
    codigo, texto = _post(puerto, RUTA, cuerpo, cabeceras if cabeceras is not None else {CABECERA_PROYECTOS: LLAVE_PROYECTOS})
    return codigo, json.loads(texto)


def _leer(salida):
    salida.seek(0)
    return salida.read().decode("utf-8")


def _sembrar():
    """Las filas de FILAS, con las demás columnas de una ficha de prueba (las mismas que el doble)."""
    plantilla = copy.deepcopy(doble_mod.PERSONAS[0])
    return [dict(plantilla, **f) for f in FILAS]


class SinVariable(unittest.TestCase):
    """F1: con `PERSONAS_PROYECTOS_LLAVE` vacía, la ruta contesta 503."""

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar("", cls.salida)

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()

    def test_F1_sin_variable_503_con_cualquier_cabecera(self):
        cabeceras = [{}, {CABECERA_PROYECTOS: ""}, {CABECERA_PROYECTOS: LLAVE_PROYECTOS}, {CABECERA_PROYECTOS: "x"},
                     {CABECERA_REGISTRO: LLAVE_REGISTRO}, {CABECERA_LECTURA: doble_mod.LLAVE_LECTURA}]
        for cabecera in cabeceras:
            codigo, cuerpo = _pedir(self.puerto, "18097770011", cabeceras=cabecera)
            self.assertEqual(codigo, 503, cabecera)
            self.assertIn("error", cuerpo)


class ConVariable(unittest.TestCase):
    """F2 a F17, con la llave de Proyectos puesta y las fichas de FILAS en la tabla de prueba."""

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.guardado_tablas = copy.deepcopy(doble_mod.TABLAS)
        cls.guardado_meta = copy.deepcopy(doble_mod.COLUMNAS_META)
        cls.proceso, cls.puerto, cls.doble = _arrancar(LLAVE_PROYECTOS, cls.salida)
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = _sembrar()

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()
        doble_mod.TABLAS.clear()
        doble_mod.TABLAS.update(cls.guardado_tablas)
        doble_mod.COLUMNAS_META.clear()
        doble_mod.COLUMNAS_META.update(cls.guardado_meta)

    def _fichas(self, telefono):
        codigo, cuerpo = _pedir(self.puerto, telefono)
        self.assertEqual(codigo, 200, telefono)
        return cuerpo["fichas"]

    def test_F2_llave_mala_o_ausente_401(self):
        cabeceras = [{}, {CABECERA_PROYECTOS: ""}, {CABECERA_PROYECTOS: "llave-equivocada"},
                     {CABECERA_REGISTRO: LLAVE_REGISTRO}, {CABECERA_LECTURA: doble_mod.LLAVE_LECTURA},
                     {CABECERA_REGISTRO: LLAVE_PROYECTOS},
                     {CABECERA_PROYECTOS: LLAVE_REGISTRO}, {CABECERA_PROYECTOS: doble_mod.LLAVE_LECTURA}]
        for cabecera in cabeceras:
            codigo, cuerpo = _pedir(self.puerto, "18097770011", cabeceras=cabecera)
            self.assertEqual(codigo, 401, cabecera)
            self.assertEqual(cuerpo, ERROR_LLAVE)

    def test_F3_telefono_principal_de_ficha_viva(self):
        self.assertEqual(self._fichas("18097770011"), [{"id": 11, "estado": "viva"}])

    def test_F4_telefono_secundario_de_ficha_viva(self):
        self.assertEqual(self._fichas("18097770013"), [{"id": 12, "estado": "viva"}])

    def test_F5_dos_vivas_con_el_mismo_telefono_salen_las_dos(self):
        self.assertEqual(self._fichas("18097770021"), [{"id": 21, "estado": "viva"}, {"id": 22, "estado": "viva"}])

    def test_F6_ficha_unida_sale_la_que_quedo(self):
        self.assertEqual(self._fichas("18097770041"), [{"id": 42, "estado": "viva"}])

    def test_F7_ficha_quitada_sola(self):
        self.assertEqual(self._fichas("18097770031"), [{"id": 31, "estado": "quitada"}])

    def test_F8_quitada_y_viva_con_el_mismo_telefono(self):
        self.assertEqual(self._fichas("18097770071"), [{"id": 71, "estado": "viva"}, {"id": 72, "estado": "quitada"}])

    def test_F9_unida_a_quitada_sale_la_quitada(self):
        self.assertEqual(self._fichas("18097770051"), [{"id": 52, "estado": "quitada"}])

    def test_F10_unida_sin_destino_sale_unida(self):
        self.assertEqual(self._fichas("18097770061"), [{"id": 61, "estado": "unida"}])

    def test_F11_telefono_con_simbolos_calza(self):
        self.assertEqual(self._fichas("+1 (809) 777-0011"), [{"id": 11, "estado": "viva"}])
        self.assertEqual(self._fichas("809-777-0011"), [{"id": 11, "estado": "viva"}])

    def test_F12_telefono_que_no_calza_da_lista_vacia(self):
        self.assertEqual(self._fichas("18090000000"), [])
        self.assertEqual(self._fichas("no es un teléfono"), [])

    def test_F13_cuerpo_malo_400(self):
        malos = [b"{}", b'{"telefono": 18097770011}', b'{"telefono": "18097770011", "otro": 1}', b"[]", b'"18097770011"',
                 b'{"telefono": null}', b"no es json"]
        for crudo in malos:
            codigo, _ = _post(self.puerto, RUTA, crudo, {CABECERA_PROYECTOS: LLAVE_PROYECTOS})
            self.assertEqual(codigo, 400, crudo)

    def test_F15_respuesta_solo_id_y_estado(self):
        codigo, cuerpo = _pedir(self.puerto, "18097770071")
        self.assertEqual(codigo, 200)
        self.assertEqual(set(cuerpo), {"fichas"})
        for f in cuerpo["fichas"]:
            self.assertEqual(set(f), {"id", "estado"})

    def test_F16_registro_sin_telefono_ni_nombre(self):
        antes = _leer(self.salida).count(REGISTRO_LINEA)
        _pedir(self.puerto, "18097770011")
        _pedir(self.puerto, "18097770013")
        nuevo = "".join(_leer(self.salida).split(REGISTRO_LINEA)[antes + 1:])
        self.assertEqual(nuevo.count("codigo=200"), 2)
        for texto in ("18097770011", "18097770013", "viva once", "viva doce"):
            self.assertNotIn(texto, nuevo, texto)

    def test_F17_la_pareja_de_llaves(self):
        codigo, _ = _post(self.puerto, RUTA, json.dumps({"telefono": "18097770011"}).encode("utf-8"),
                          {CABECERA_REGISTRO: LLAVE_REGISTRO})
        self.assertEqual(codigo, 401)
        codigo, _ = _post(self.puerto, RUTA_NOMBRES, json.dumps({"ids": [11]}).encode("utf-8"),
                          {CABECERA_REGISTRO: LLAVE_REGISTRO})
        self.assertEqual(codigo, 401)


class BaseCaida(unittest.TestCase):
    """F14: la lectura de Personas no contesta. Nunca una lista vacía."""

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar(LLAVE_PROYECTOS, cls.salida, caidas=("GET",))

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()

    def test_F14_base_caida_502_con_texto_fijo(self):
        for telefono in ("18097770011", "18090000000"):
            codigo, cuerpo = _pedir(self.puerto, telefono)
            self.assertEqual(codigo, 502, telefono)
            self.assertEqual(cuerpo, ERROR_FIJO)
            self.assertNotIn("fichas", cuerpo)


if __name__ == "__main__":
    unittest.main()
