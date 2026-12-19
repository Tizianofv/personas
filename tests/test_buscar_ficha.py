# -*- coding: utf-8 -*-
"""El buscador de Personas por número de ficha (`POST /api/servicio/personas/buscar`, llave de Registro).

Regla: si el texto es SOLO un número igual al `Id` (el número de ficha) de una ficha, esa ficha sale PRIMERA. Lo demás sigue
igual: el nombre, el teléfono (con cuatro dígitos o más), y las fichas unidas o quitadas quedan fuera.

  F1  `q` = «42» (ficha 42 y, además, una ficha 420 que NO casa): sale SOLO la 42. La 420 no entra (ni primero ni después).
  F2  `q` = «1042»: la ficha 1042 sale primera, antes que «Alfa», que casa por su teléfono que contiene 1042.
  F3  `q` = «0042» (con ceros a la izquierda): la ficha 42 sale primera, igual que con «42».
  F4  un número que no existe («99999») no inventa nada: 200 y `personas: []`.
  F5  el nombre sigue funcionando: «Persona de prueba» da las fichas 1 y 2; la 3 (quitada) y la 4 (unida) quedan fuera.
  F6  el teléfono completo sigue funcionando: «18097770001» da la ficha 1 y no la 4 (unida a la 1).

Todo con el doble de NocoDB de `tests/doble_nocodb.py` (127.0.0.1), por el mismo arranque que `test_buscar_proyectos.py`.
Las fichas extra se agregan a la tabla del doble solo en esta clase y se quitan al terminar.
"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import doble_nocodb as doble_mod  # noqa: E402
from test_buscar_proyectos import (LLAVE_REGISTRO, CABECERA_REGISTRO, RUTA_BUSCAR, _arrancar, _buscar,  # noqa: E402
                                   _parar)


def _ficha(id_, nombre, telefono, **extra):
    base = {"Id": id_, "nombre": nombre, "nombre_whatsapp": "", "telefono": telefono, "telefono_2": "", "bsuid": None,
            "email": "", "email_2": "", "instagram": "", "Cumpleanos": None, "credito": 0, "quitada_el": None,
            "unida_a": None, "CreatedAt": "2026-10-06T10:00:00Z"}
    base.update(extra)
    return base


# Fichas extra (solo estas pruebas): el número de ficha exacto, un número que contiene a otro, y un teléfono que contiene el número.
EXTRA = [
    _ficha(42, "Zeta Ficha Cuarenta y Dos", "18094200099"),
    _ficha(420, "Ana Cuatrocientos Veinte", "18097770420"),
    _ficha(1042, "Zeta Ficha Mil Cuarenta y Dos", "18094200098"),
    _ficha(60, "Alfa Telefono", "18101042000"),
]
CABECERA = {CABECERA_REGISTRO: LLAVE_REGISTRO}


class BuscarPorFicha(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar("", cls.salida)
        # Después de `_arrancar` (que crea el doble y deja la tabla de Personas en sus filas de partida): las fichas extra van encima.
        cls.tabla = doble_mod.TABLAS[doble_mod.T_PERSONAS]
        cls.original = copy.deepcopy(cls.tabla)
        cls.tabla.extend(copy.deepcopy(EXTRA))

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()
        cls.tabla[:] = cls.original

    def _ids(self, q, limite=12):
        codigo, cuerpo = _buscar(self.puerto, RUTA_BUSCAR, q, limite, CABECERA)
        self.assertEqual(codigo, 200, cuerpo)
        return [p["Id"] for p in cuerpo["personas"]]

    def test_F1_numero_exacto_solo_la_ficha_y_no_la_que_lo_contiene(self):
        self.assertEqual(self._ids("42"), [42])

    def test_F2_ficha_exacta_primero_antes_que_un_telefono_que_la_contiene(self):
        ids = self._ids("1042")
        self.assertEqual(ids[:2], [1042, 60], ids)

    def test_F3_con_ceros_a_la_izquierda_tambien_es_la_ficha(self):
        ids = self._ids("0042")
        self.assertTrue(ids and ids[0] == 42, ids)

    def test_F4_numero_inexistente_no_inventa_nada(self):
        self.assertEqual(self._ids("99999"), [])

    def test_F5_el_nombre_sigue_igual(self):
        self.assertEqual(self._ids("Persona de prueba"), [1, 2])

    def test_F6_el_telefono_completo_sigue_igual_y_la_unida_queda_fuera(self):
        self.assertEqual(self._ids("18097770001"), [1])


if __name__ == "__main__":
    unittest.main()
