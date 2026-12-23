# -*- coding: utf-8 -*-
"""«Qué habría hecho» (pieza 3c): el cuadro de la entrada que calcula `personas_cuadro.py`.

  C2  con las mismas filas, Personas lee la bandeja por su lectura real (`base._bandeja_pagina`, la misma que usa la ruta): los
      renglones, las cuentas y el `completo` salen de ahí. Los números de cada renglón están escritos a mano (ver `ESPERADO`).
  C3  la bandeja no confirma (una página vacía sin ser la última): 503 `CUADRO_SIN_CONFIRMAR`, sin conteo inventado.
  C4  la bandeja falla (cualquier excepción de la lectura): 502 `CUADRO_BANDEJA_CAIDA`.
  C5  sin bandeja configurada: 503 `CUADRO_SIN_BANDEJA` y cero lecturas.
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))

import base  # noqa: E402
import personas_cuadro  # noqa: E402
import escenarios_cuadro as ec  # noqa: E402

class _BandejaFalsa:
    """Pone las filas de `filas` como la lectura de la bandeja de Personas (`base._bandeja_pagina`), por páginas y por `Id`."""

    def __init__(self, filas, falla=None, pagina=None):
        self.filas, self.falla, self.pagina = filas, falla, pagina

    def __call__(self, estado, cursor, limite, campos):
        if self.falla is not None:
            raise self.falla
        if self.pagina is not None:
            return self.pagina
        cola = [f for f in self.filas if f["estado"] == estado and f["Id"] > cursor]
        return cola[:limite], len(cola) <= limite


class Cuadro(unittest.TestCase):
    def setUp(self):
        self.guardado = (base._bandeja_pagina, base.T_BANDEJA_PERSONAS)
        base.T_BANDEJA_PERSONAS = "tabla-de-prueba"

    def tearDown(self):
        base._bandeja_pagina, base.T_BANDEJA_PERSONAS = self.guardado

    def _personas(self, filas, **kw):
        base._bandeja_pagina = _BandejaFalsa(filas, **kw)
        return personas_cuadro.cuadro_de_la_entrada()

    def test_c2_renglones_cuentas_y_completo_a_mano(self):
        codigo, cuerpo = self._personas(ec.FILAS)
        self.assertEqual(codigo, 200)
        self.assertEqual(cuerpo["total"], ec.TOTAL)
        self.assertEqual(cuerpo["personas"], ec.PERSONAS)
        self.assertTrue(cuerpo["completo"])
        cuentas = {r["clave"]: (r["n"], r["personas"]) for r in cuerpo["renglones"]}
        self.assertEqual(cuentas, ec.ESPERADO_RENGLONES)
        motivos = {r["clave"]: (r["n"], r["personas"]) for r in cuerpo["por_resolver"]}
        self.assertEqual(motivos, ec.ESPERADO_MOTIVOS)

    def test_c2b_bandeja_vacia_da_cero(self):
        codigo, cuerpo = self._personas([])
        self.assertEqual((codigo, cuerpo["total"], cuerpo["personas"]), (200, 0, 0))

    def test_c3_bandeja_sin_confirmar_503_sin_conteo(self):
        codigo, cuerpo = self._personas(ec.FILAS, pagina=([], False))
        self.assertEqual(codigo, 503)
        self.assertEqual(cuerpo, {"ok": False, "error": personas_cuadro.CUADRO_SIN_CONFIRMAR})

    def test_c4_bandeja_caida_502(self):
        codigo, cuerpo = self._personas(ec.FILAS, falla=RuntimeError("caída de prueba"))
        self.assertEqual(codigo, 502)
        self.assertEqual(cuerpo, {"ok": False, "error": personas_cuadro.CUADRO_BANDEJA_CAIDA})

    def test_c5_sin_bandeja_503_sin_leer(self):
        base.T_BANDEJA_PERSONAS = ""
        lecturas = []
        base._bandeja_pagina = lambda *a: lecturas.append(a)
        codigo, cuerpo = personas_cuadro.cuadro_de_la_entrada()
        self.assertEqual((codigo, cuerpo), (503, {"ok": False, "error": personas_cuadro.CUADRO_SIN_BANDEJA}))
        self.assertEqual(lecturas, [])


if __name__ == "__main__":
    unittest.main()
