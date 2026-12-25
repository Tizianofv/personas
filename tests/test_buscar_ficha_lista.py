# -*- coding: utf-8 -*-
"""El número de ficha en la LISTA de Personas (`GET /api/portal-personas?q=`) y en el buscador de servicio
(`POST /api/servicio/personas/buscar`): los dos hermanos ponen PRIMERA la ficha cuyo `Id` es el número escrito.

Regla compartida: `personas.es_ficha_exacta`, que usan `buscar_en_fichas` y `portal_personas_pagina`.

  L1  la lista, `q` = «42», orden por nombre: la ficha 42 sale PRIMERA, antes que «Alfa» (que casa por su teléfono con 42)
      y que «Ana» (420, que también casa por su teléfono). Sin la regla, «Alfa» sale primera (orden por nombre).
  L2  la lista, `q` = «1042»: la 1042 sale primera, antes que «Alfa» (teléfono con 1042).
  L3  los dos hermanos dan la misma primera ficha para «42» y para «1042» (buscador de servicio y lista).
  L4  la lista sin número sigue igual: «Persona de prueba» da 1 y 2, en orden por nombre; la 3 (quitada) y la 4 (unida) quedan fuera.
  L5  un número que no existe («99999») no inventa nada: la lista da 0 personas.

Todo con el doble de NocoDB de `tests/doble_nocodb.py` (127.0.0.1). Las fichas extra son las de `test_buscar_ficha.EXTRA`.
"""
import os
import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba
import doble_nocodb as doble_mod  # noqa: E402
from test_buscar_proyectos import (LLAVE_REGISTRO, CABECERA_REGISTRO, RUTA_BUSCAR, _puerto_libre, _parar,  # noqa: E402
                                   _buscar)
from test_buscar_ficha import EXTRA  # noqa: E402

LLAVE_PORTAL = "llave-de-prueba-portal-lista-ficha"


def _arrancar_con_portal(salida):
    doble = doble_mod.Doble()
    url_doble = doble.arrancar()
    puerto = _puerto_libre()
    entorno = {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
        "HOST": "127.0.0.1", "PORT": str(puerto),
        "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
        "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
        "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
        "PERSONAS_PORTAL_LLAVE": LLAVE_PORTAL,
        "PERSONAS_PROYECTOS_LLAVE": "llave-de-prueba-proyectos-lista",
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


class ListaYBuscadorConFicha(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar_con_portal(cls.salida)
        # Después de `_arrancar` (que crea el doble y deja la tabla de Personas en sus filas de partida): las fichas extra van encima.
        cls.tabla = doble_mod.TABLAS[doble_mod.T_PERSONAS]
        cls.original = copy.deepcopy(cls.tabla)
        cls.tabla.extend(copy.deepcopy(EXTRA))

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()
        cls.tabla[:] = cls.original

    def _lista(self, q):
        consulta = urllib.parse.urlencode({"q": q, "orden": "asc", "col": "nombre", "desde": 0})
        req = urllib.request.Request("http://127.0.0.1:%d/api/portal-personas?%s" % (self.puerto, consulta),
                                     headers={"X-Personas-Portal-Llave": LLAVE_PORTAL, "X-Personas-Portal-Quien": "Prueba",
                                              "X-Personas-Portal-Tipo": "A"})
        with urllib.request.urlopen(req, timeout=60) as r:
            cuerpo = json.loads(r.read().decode("utf-8"))
        return [p["Id"] for p in cuerpo["filas"]]

    def _servicio(self, q):
        codigo, cuerpo = _buscar(self.puerto, RUTA_BUSCAR, q, 12, {CABECERA_REGISTRO: LLAVE_REGISTRO})
        self.assertEqual(codigo, 200, cuerpo)
        return [p["Id"] for p in cuerpo["personas"]]

    def test_L1_la_lista_pone_primera_la_ficha_del_numero(self):
        ids = self._lista("42")
        self.assertTrue(ids and ids[0] == 42, ids)

    def test_L2_la_lista_con_cuatro_cifras(self):
        ids = self._lista("1042")
        self.assertTrue(ids and ids[0] == 1042, ids)

    def test_L3_los_dos_hermanos_dan_la_misma_primera(self):
        for q in ("42", "1042"):
            with self.subTest(q=q):
                self.assertEqual(self._lista(q)[:1], self._servicio(q)[:1])

    def test_L4_sin_numero_la_lista_sigue_igual(self):
        self.assertEqual(self._lista("Persona de prueba"), [1, 2])

    def test_L5_numero_inexistente_no_inventa_nada(self):
        self.assertEqual(self._lista("99999"), [])


if __name__ == "__main__":
    unittest.main()
