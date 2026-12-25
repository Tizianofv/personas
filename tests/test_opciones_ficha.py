# -*- coding: utf-8 -*-
"""`POST /api/servicio/personas/opciones`: las opciones de los campos de selección de la ficha, con la llave de lectura.

Arranca `servidor.py` TAL CUAL (no `tests/reloj.py`: ese cambia la estructura por la del doble), con NocoDB apuntando a un puerto local
que cuenta las conexiones y la base de Personas apuntando a un puerto cerrado. Lo esperado se lee de `esquema_personas.json`.

  O1  200 con TODOS los campos `SingleSelect` y `MultiSelect` del archivo, sus opciones en su orden y `varias` según el tipo.
  O2  con la base caída y 20 pedidos a la vez (se repite el que se corta al conectar): la misma respuesta completa, y ni una conexión a NocoDB.
  O3  sin llave, con otra (la de Registro incluida) o sin cabecera: 401 y ningún campo.
  O4  con la variable de la llave vacía: 401 aunque la cabecera venga vacía.
  O5  un cuerpo que no es `{}`: 400.
  O6  si no se puede dar completo (sin campos de selección, uno sin opciones, o el esquema falla): 502, nunca 200 con un vacío.

`POST /api/servicio/personas/columnas`, con el mismo servidor:
  C1  200 con TODAS las columnas del archivo, en su orden, con `nombre` = título y `tipo` = `uidt`, y nada más.
  C2  con la base caída y 20 a la vez: la misma respuesta completa, y ni una conexión a NocoDB.
  C3  sin la llave de lectura o con otra: 401 y ninguna columna; variable vacía: 401.
  C4  un cuerpo que no es `{}`: 400.
  C5  si no se puede dar completo (vacío, sin nombre, sin tipo, repetido, esquema ilegible): 502.
  C6  quien corta antes de leer la respuesta no deja el servidor tocado: el pedido siguiente sale completo.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import base  # noqa: E402
import personas_lectura  # noqa: E402

RUTA = "/api/servicio/personas/opciones"
LLAVE = "llave-de-prueba-lectura"
OTRA = "llave-de-prueba-registro"


def esperado():
    columnas = json.loads((RAIZ / "esquema_personas.json").read_text(encoding="utf-8"))
    return {c["title"]: {"varias": c["uidt"] == "MultiSelect", "opciones": c["options"]}
            for c in columnas if c["uidt"] in ("SingleSelect", "MultiSelect")}


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NocoDBQueCuenta:
    def __init__(self):
        self.conexiones = 0
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(50)
        self.url = "http://127.0.0.1:%d" % self.s.getsockname()[1]
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self.conexiones += 1
            c.close()


def arrancar(llave_lectura):
    nocodb = NocoDBQueCuenta()
    puerto = puerto_libre()
    entorno = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "HOST": "127.0.0.1",
               "PORT": str(puerto), "NOCODB_BASE": nocodb.url, "NOCODB_TOKEN": "token-de-prueba",
               "DATABASE_URL": "postgresql://nadie@127.0.0.1:%d/nada" % puerto_libre(),
               "PERSONAS_LECTURA_LLAVE": llave_lectura, "PERSONAS_REGISTRO_LLAVE": OTRA}
    proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
            return proceso, puerto, nocodb
        except OSError:
            if proceso.poll() is not None:
                break
            time.sleep(0.1)
    proceso.kill()
    raise RuntimeError("el servidor no levantó")


def parar(proceso, nocodb):
    proceso.terminate()
    proceso.wait(timeout=10)
    nocodb.s.close()


def pedir(puerto, cuerpo=b"{}", llave=LLAVE, cabecera="X-Personas-Lectura-Llave", ruta=RUTA):
    cabeceras = {"Content-Type": "application/json"}
    if llave is not None:
        cabeceras[cabecera] = llave
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=cuerpo, method="POST", headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


class LaRuta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proceso, cls.puerto, cls.nocodb = arrancar(LLAVE)

    @classmethod
    def tearDownClass(cls):
        parar(cls.proceso, cls.nocodb)

    def test_O1_todos_los_campos_de_seleccion(self):
        quiero = esperado()
        self.assertTrue(quiero)
        self.assertEqual({v["varias"] for v in quiero.values()}, {True, False})
        codigo, cuerpo = pedir(self.puerto)
        self.assertEqual((codigo, cuerpo), (200, {"campos": quiero}))

    def test_O2_base_caida_y_20_a_la_vez(self):
        def uno(_):
            for _intento in range(200):        # la cola de conexiones del servidor es corta y corta algunas: se repite esa
                try:
                    return pedir(self.puerto)
                except OSError:
                    time.sleep(0.02)
        with ThreadPoolExecutor(20) as hilos:
            salidas = list(hilos.map(uno, range(20)))
        self.assertEqual(salidas, [(200, {"campos": esperado()})] * 20)
        self.assertEqual(self.nocodb.conexiones, 0)

    def test_O3_sin_la_llave_de_lectura(self):
        for llave, cabecera in ((None, "X-Personas-Lectura-Llave"), ("mala", "X-Personas-Lectura-Llave"),
                                (OTRA, "X-Personas-Lectura-Llave"), (OTRA, "X-Personas-Registro-Llave"),
                                (LLAVE, "X-Personas-Registro-Llave")):
            codigo, cuerpo = pedir(self.puerto, llave=llave, cabecera=cabecera)
            self.assertEqual((codigo, "campos" in cuerpo), (401, False), (llave, cabecera))

    def test_O5_otro_cuerpo(self):
        for cuerpo in (b"", b"[]", b"null", b'{"campo": "genero"}', b"no es json"):
            codigo, salida = pedir(self.puerto, cuerpo=cuerpo)
            self.assertEqual((codigo, "campos" in salida), (400, False), cuerpo)


class SinVariable(unittest.TestCase):
    def test_O4_variable_vacia_no_abre(self):
        proceso, puerto, nocodb = arrancar("")
        try:
            for llave in (None, "", LLAVE):
                self.assertEqual(pedir(puerto, llave=llave)[0], 401, llave)
        finally:
            parar(proceso, nocodb)


RUTA_COLUMNAS = "/api/servicio/personas/columnas"


def esperadas():
    columnas = json.loads((RAIZ / "esquema_personas.json").read_text(encoding="utf-8"))
    return {"columnas": [{"nombre": c["title"], "tipo": c["uidt"]} for c in columnas]}


class Columnas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proceso, cls.puerto, cls.nocodb = arrancar(LLAVE)

    @classmethod
    def tearDownClass(cls):
        parar(cls.proceso, cls.nocodb)

    def pedir(self, **k):
        return pedir(self.puerto, ruta=RUTA_COLUMNAS, **k)

    def test_C1_todas_con_su_tipo(self):
        quiero = esperadas()
        self.assertGreater(len(quiero["columnas"]), len(esperado()))
        self.assertIn({"nombre": "telefono", "tipo": "PhoneNumber"}, quiero["columnas"])
        self.assertEqual(self.pedir(), (200, quiero))

    def test_C2_base_caida_y_20_a_la_vez(self):
        def uno(_):
            for _intento in range(200):
                try:
                    return self.pedir()
                except OSError:
                    time.sleep(0.02)
        with ThreadPoolExecutor(20) as hilos:
            salidas = list(hilos.map(uno, range(20)))
        self.assertEqual(salidas, [(200, esperadas())] * 20)
        self.assertEqual(self.nocodb.conexiones, 0)

    def test_C3_sin_la_llave_de_lectura(self):
        for llave, cabecera in ((None, "X-Personas-Lectura-Llave"), ("mala", "X-Personas-Lectura-Llave"),
                                (OTRA, "X-Personas-Lectura-Llave"), (OTRA, "X-Personas-Registro-Llave"),
                                (LLAVE, "X-Personas-Registro-Llave")):
            codigo, cuerpo = self.pedir(llave=llave, cabecera=cabecera)
            self.assertEqual((codigo, "columnas" in cuerpo), (401, False), (llave, cabecera))
        proceso, puerto, nocodb = arrancar("")
        try:
            for llave in (None, "", LLAVE):
                self.assertEqual(pedir(puerto, llave=llave, ruta=RUTA_COLUMNAS)[0], 401, llave)
        finally:
            parar(proceso, nocodb)

    def test_C4_otro_cuerpo(self):
        for cuerpo in (b"", b"[]", b"null", b'{"campo": "genero"}', b"no es json"):
            codigo, salida = self.pedir(cuerpo=cuerpo)
            self.assertEqual((codigo, "columnas" in salida), (400, False), cuerpo)

    def test_C6_cortada(self):
        for _ in range(5):
            with socket.create_connection(("127.0.0.1", self.puerto), timeout=10) as s:
                s.sendall(("POST %s HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: 2\r\n"
                           "X-Personas-Lectura-Llave: %s\r\n\r\n{}" % (RUTA_COLUMNAS, LLAVE)).encode())
        self.assertEqual(self.pedir(), (200, esperadas()))

    def test_C5_nunca_a_medias(self):
        buena = {"title": "a", "uidt": "LongText"}
        casos = {"sin columnas": [], "sin nombre": [buena, {"uidt": "LongText"}], "nombre vacío": [{"title": "", "uidt": "LongText"}],
                 "sin tipo": [buena, {"title": "b"}], "tipo vacío": [{"title": "b", "uidt": ""}],
                 "repetida": [buena, buena], "esquema ilegible": None}
        antes = base._ESQUEMA_PERSONAS
        try:
            for nombre, esquema in casos.items():
                base._ESQUEMA_PERSONAS = esquema
                self.assertEqual(personas_lectura.columnas(base, {}), (502, personas_lectura.ERROR_FIJO_LECTURA), nombre)
            base._ESQUEMA_PERSONAS = [buena]
            self.assertEqual(personas_lectura.columnas(base, {}), (200, {"columnas": [{"nombre": "a", "tipo": "LongText"}]}))
        finally:
            base._ESQUEMA_PERSONAS = antes


class Incompleto(unittest.TestCase):
    def _con_esquema(self, esquema):
        antes = base._ESQUEMA_PERSONAS
        base._ESQUEMA_PERSONAS = esquema
        try:
            return personas_lectura.opciones(base, {})
        finally:
            base._ESQUEMA_PERSONAS = antes

    def test_O6_nunca_un_vacio(self):
        def columna(uidt, **extra):
            return dict({"title": "c_" + uidt, "column_name": "c", "uidt": uidt}, **extra)
        buena = columna("SingleSelect", options=["a"])
        casos = {"sin columnas": [], "sin selección": [columna("LongText")],
                 "una sin opciones": [buena, columna("MultiSelect", options=[])],
                 "una sin la clave": [buena, columna("MultiSelect")],
                 "opción vacía": [columna("MultiSelect", options=[""])],
                 "esquema ilegible": None}
        for nombre, esquema in casos.items():
            codigo, cuerpo = self._con_esquema(esquema)
            self.assertEqual((codigo, cuerpo), (502, personas_lectura.ERROR_FIJO_LECTURA), nombre)
        self.assertEqual(self._con_esquema([buena]), (200, {"campos": {"c_SingleSelect": {"varias": False, "opciones": ["a"]}}}))


if __name__ == "__main__":
    unittest.main()
