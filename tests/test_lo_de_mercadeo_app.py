# -*- coding: utf-8 -*-
"""PARIDAD CON LA APP de lo que Mercadeo y Compras le pedían: las mismas filas, el mismo pedido, la misma respuesta.

Arranca `servidor.py` (lee `personas` y las anotaciones de Postgres de prueba) y `server.py` de la App (`PERSONAS_APP_RAMA`, solo
lectura) contra el doble de NocoDB, que sirve ESAS MISMAS filas. La App corre con la red cerrada salvo 127.0.0.1. Sin
`PERSONAS_APP_RAMA` se SALTA. Datos inventados.

  A1  reglas, permisos, con-actividad, mercadeo/personas (lista y audiencia), buscar y proveedores: mismo código y mismo JSON.
  A2  los rechazos (forma mala, sin cuerpo, llave mala, identidad mala): mismo código y mismo JSON.
"""
import json
import os
import subprocess
import sys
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
import identidad_firmada  # noqa: E402
import datos_lo_de_mercadeo as datos  # noqa: E402

APP = os.environ.get("PERSONAS_APP_RAMA", "").strip()

# La App, sin salida a la red: cualquier conexión que no sea a 127.0.0.1 levanta.
LANZADOR_APP = r'''
import socket, sys
_real = socket.socket.connect
def connect(self, addr):
    if self.family != socket.AF_UNIX and addr[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError("la prueba no sale a la red")
    return _real(self, addr)
socket.socket.connect = connect
sys.path.insert(0, sys.argv[1])
import server
# La App lee las asistencias (tabla de Sesiones) directo de su Postgres. Aquí las lee del doble, las mismas filas que reciben los dobles
# de Sesiones: cambia de dónde salen, no lo que la App calcula con ellas.
server.es_lectura_directa = lambda method, path: False
server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2])), server.Handler).serve_forever()
'''


@unittest.skipUnless(APP and os.path.exists(os.path.join(APP, "server.py")), "sin PERSONAS_APP_RAMA: no hay App con que comparar")
class Paridad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._sirve = doble_mod.SIRVE_PERSONAS
        doble_mod.SIRVE_PERSONAS = True                 # la App lee personas y anotaciones por el doble, de las mismas filas
        cls.servidor = datos.Servidor()
        puerto = datos.puerto_libre()
        entorno = dict(datos.LLAVES, NOCODB_BASE=cls.servidor.url_doble, NOCODB_TOKEN="token-de-prueba", APP_PIN="0000",
                       NOCODB_T_PERSONAS_ANOTACIONES=doble_mod.TABLA_ANOTACIONES, PYTHONDONTWRITEBYTECODE="1",
                       PATH="/usr/bin:/bin", LANG="C.UTF-8")
        cls.app = subprocess.Popen([sys.executable, "-B", "-c", LANZADOR_APP, APP, str(puerto)], cwd=APP, env=entorno,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.url_app = "http://127.0.0.1:%d" % puerto
        for _ in range(150):
            try:
                urllib.request.urlopen(cls.url_app + "/", timeout=2).close()
                return
            except urllib.error.HTTPError:
                return
            except OSError:
                if cls.app.poll() is not None:
                    break
                time.sleep(0.2)
        cls.tearDownClass()
        raise RuntimeError("la App no levantó")

    @classmethod
    def tearDownClass(cls):
        doble_mod.SIRVE_PERSONAS = cls._sirve
        cls.app.terminate()
        cls.app.wait(timeout=10)
        cls.servidor.parar()

    def _iguales(self, metodo, ruta, cuerpo, cabeceras):
        app = datos.pedir(self.url_app, metodo, ruta, cuerpo, cabeceras)
        nuevo = datos.pedir(self.servidor.url, metodo, ruta, cuerpo, cabeceras)
        self.assertEqual(app, nuevo, "%s %s %s" % (metodo, ruta, json.dumps(cuerpo, ensure_ascii=False)[:200]))
        return nuevo

    def test_A1_las_mismas_respuestas(self):
        hubo = {}
        for metodo, ruta, cuerpo, cabeceras in datos.pedidos_buenos():
            codigo, respuesta = self._iguales(metodo, ruta, cuerpo, cabeceras())
            self.assertEqual(codigo, 200, (ruta, cuerpo, respuesta))
            hubo.setdefault(ruta, []).append(respuesta)
        # Que la comparación no sea de vacíos contra vacíos.
        self.assertEqual(sorted(hubo), sorted(datos.RUTAS))
        self.assertTrue(hubo["/api/personas/proveedores"][0]["filas"])
        self.assertTrue(hubo["/api/servicio/personas/con-actividad"][0]["filas"])
        self.assertFalse(hubo["/api/servicio/personas/con-actividad"][0]["vieja"])
        self.assertEqual(set(hubo["/api/servicio/personas/permisos"][0]["permisos"].values()),
                         {"sin_preguntar", "si", "baja", "no_se_supo"})
        self.assertTrue(hubo["/api/servicio/personas/buscar"][0]["personas"])

    def test_A2_los_mismos_rechazos(self):
        for metodo, ruta, cuerpo, cabeceras in datos.pedidos_malos():
            codigo, _ = self._iguales(metodo, ruta, cuerpo, cabeceras())
            self.assertIn(codigo, (400, 401, 403), (ruta, cuerpo))

    def test_A3_el_guion_de_comparacion(self):
        """El guion que corre la sala sobre datos reales: aquí da todo igual y no imprime ningún dato de ficha."""
        entorno = dict(datos.LLAVES, COMPARAR_APP_URL=self.url_app, COMPARAR_PERSONAS_URL=self.servidor.url, COMPARAR_TECNICO_ID="1",
                       PATH="/usr/bin:/bin", LANG="C.UTF-8", PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-B", str(RAIZ / "tools" / "comparar_lo_de_mercadeo.py")], env=entorno,
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("distintos=0 no_comparados=0", r.stdout)
        self.assertIn("proveedores", r.stdout)
        for f in datos.FICHAS:
            for campo in ("nombre", "telefono", "email", "instagram"):
                if f[campo] and len(f[campo]) > 3:
                    self.assertNotIn(f[campo], r.stdout)
        # Y ve una diferencia cuando la hay: con otra llave en un lado no hay nada que comparar.
        entorno["PERSONAS_LECTURA_LLAVE"] = "otra"
        r = subprocess.run([sys.executable, "-B", str(RAIZ / "tools" / "comparar_lo_de_mercadeo.py")], env=entorno,
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 1, r.stdout)


if __name__ == "__main__":
    unittest.main()
