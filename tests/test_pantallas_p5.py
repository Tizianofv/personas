# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas, pieza 4 (`pagina/personas.js`, `personas_pagina.py`): lo último que tiene Sesiones y Personas todavía no.

Camino real, como las piezas 1 a 3 (`test_pantallas.py` y siguientes): el servidor de Personas como proceso aparte, el doble de NocoDB
(`tests/doble_escrituras.py`) y el Sesiones falso. Todo por HTTP, con la cookie que el programa pone al canjear.

  C1  el número de «Por resolver»: lo que la pantalla lee (`/ui/api/portal-personas/por-resolver`) es lo que el portal contesta, con
      `bandeja` «ok» y la cuenta que sale de `abiertos` y `avisos_puerta`; sin cookie no se lee nada (cero pedidos a NocoDB).
  C1j el JS del número: pide esa ruta, mira `bandeja` y no pone número si no es «ok» (estático: esta máquina no tiene node).

Lo que NO ve (declarado): el JS no corre aquí. Se recorre en un navegador de verdad (ver el reporte).
"""
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import escenarios_portal_escrituras as esc  # noqa: E402
import test_pantallas as tp  # noqa: E402

PORTAL = "/api/portal-personas"
UI = "/ui" + PORTAL
JS = RAIZ / "pagina" / "personas.js"


def _cabeceras_portal(tipo="A"):
    return {"X-Personas-Portal-Llave": esc.VALORES["portal"], "X-Personas-Portal-Quien": esc.QUIEN_DORADO,
            "X-Personas-Portal-Tipo": tipo}


def _cuenta_como_la_pantalla(d):
    """La cuenta que pone la lista (`lista()` en personas.js): solo con bandeja «ok»; sin número si no contestó."""
    if d.get("bandeja") != "ok" or not isinstance(d.get("abiertos"), list) or not isinstance(d.get("avisos_puerta"), list):
        return None
    return len(d["abiertos"]) + len(d["avisos_puerta"])


class Cuenta(tp.PruebaConMundo):
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def test_c1_lo_que_lee_la_lista_es_lo_del_portal(self):
        cod_p, _, cuerpo_p = self.m.pedir("GET", PORTAL + "/por-resolver", cabeceras=_cabeceras_portal())
        cod_u, _, cuerpo_u = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)
        self.assertEqual((cod_p, cod_u), (200, 200), cuerpo_u[:200])
        self.assertEqual(tp.json_de(cuerpo_p), tp.json_de(cuerpo_u))

    def test_c1b_con_bandeja_ok_el_numero_es_abiertos_mas_avisos(self):
        d = tp.json_de(self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)[2])
        self.assertEqual(d.get("bandeja"), "ok", "el doble tiene que dejar la bandeja contestando: %r" % d.get("bandeja"))
        self.assertIsInstance(_cuenta_como_la_pantalla(d), int)
        self.assertEqual(_cuenta_como_la_pantalla(d), len(d["abiertos"]) + len(d["avisos_puerta"]))

    def test_c1c_los_errores_no_dan_numero_ni_leen_nada(self):
        cod, _, _ = self.m.pedir("GET", UI + "/por-resolver", cookie=None)
        self.assertEqual(cod, 401)
        self.assertTrue(self.m.sin_tocar_nocodb(), self.m.doble.pedidos[:3])
        cod, _, _ = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie, cabeceras={"X-Personas-Portal-Llave": "mala"})
        self.assertEqual(cod, 200)                          # la cabecera del portal no pesa en la pantalla: la cookie manda
        self.assertIsNone(_cuenta_como_la_pantalla({"bandeja": "no_contesto", "abiertos": [], "avisos_puerta": []}))
        self.assertIsNone(_cuenta_como_la_pantalla({"bandeja": "sin_configurar", "abiertos": [], "avisos_puerta": []}))


class CuentaJS(unittest.TestCase):
    """El JS del número, por texto: la lista pide la ruta de «Por resolver» y no pone número si la bandeja no es «ok»."""

    def test_c1j_la_lista_pide_por_resolver_y_mira_la_bandeja(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn('api(API + "/por-resolver")', js)
        self.assertRegex(js, r'r\.bandeja !== "ok"')
        self.assertRegex(js, r'prLink\.textContent = "Por resolver \(" \+ n \+ "\)"')
        self.assertNotRegex(js, r"innerHTML|eval\(|document\.write")


if __name__ == "__main__":
    unittest.main()
