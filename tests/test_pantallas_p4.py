# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas, pieza 3c: «Qué habría hecho» (`personas_cuadro.py`) y «Deshacer la unión» desde un aviso amarillo de
«Por resolver» (`personas.py`, `_por_resolver_union_del_aviso`; `pagina/personas.js`, `deshacerAviso`).

Camino real, como las piezas anteriores: el servidor de Personas como proceso aparte (`tp.Mundo`), el doble de NocoDB que escribe
(con uniones, `doble_kwargs={"union": True}`) y el Sesiones falso. Todo por HTTP, con la cookie que el programa pone al canjear.

  Q1  lo que la pantalla lee de `entrada/cuadro` (`/ui/api/portal-personas/entrada/cuadro`) es lo que contesta el portal con su llave
      (`/api/portal-personas/entrada/cuadro`): mismo JSON, y con las filas de `escenarios_cuadro` dan 16 datos y 7 personas.
  Q2  los errores que ve la pantalla: sin cookie 401 y cero pedidos a NocoDB; la bandeja cae 502 con el texto del cuadro.
  Q3  sin bandeja configurada: 503 y cero lecturas.
  Q4  la página `/personas/que-habria-hecho` se sirve con cookie (200) y sin ella (401).
  J4  el JS de la página: el enlace, la página y la llamada al cuadro, y sin `innerHTML`, `eval` ni `document.write`.
  (El deshacer del aviso amarillo, «Deshacer la unión», está en `test_pantallas_p4_deshacer.py`.)

Lo que NO ve (declarado): el JS se recorre en un navegador (ver el reporte); aquí se lee como texto.
"""
import copy
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb  # noqa: E402
import escenarios_cuadro as ec  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import personas_cuadro  # noqa: E402
import test_pantallas as tp  # noqa: E402

PORTAL = "/api/portal-personas"
UI = "/ui" + PORTAL
JS = RAIZ / "pagina" / "personas.js"
ENTORNO_UNIONES = {"NOCODB_T_UNIONES_PERSONAS": doble_nocodb.T_UNIONES}


def _cabeceras_portal():
    return {"X-Personas-Portal-Llave": esc.VALORES["portal"], "X-Personas-Portal-Quien": esc.QUIEN_DORADO, "X-Personas-Portal-Tipo": "A"}


def _sembrar_bandeja(m, filas):
    m.doble.tablas[doble_nocodb.T_BANDEJA] = copy.deepcopy(filas)


class Cuadro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(ENTORNO_UNIONES), doble_kwargs={"union": True})
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()
        self.m.doble.caidas.clear()
        _sembrar_bandeja(self.m, ec.FILAS)

    def test_q1_la_pantalla_lee_lo_que_contesta_el_portal(self):
        cod_p, _, bruto_p = self.m.pedir("GET", PORTAL + "/entrada/cuadro", cabeceras=_cabeceras_portal())
        cod_u, _, bruto_u = self.m.pedir("GET", UI + "/entrada/cuadro", cookie=self.cookie)
        self.assertEqual((cod_p, cod_u), (200, 200))
        self.assertEqual(tp.json_de(bruto_p), tp.json_de(bruto_u))
        d = tp.json_de(bruto_u)
        self.assertEqual((d["total"], d["personas"], d["completo"]), (ec.TOTAL, ec.PERSONAS, True))
        self.assertEqual({r["clave"]: (r["n"], r["personas"]) for r in d["renglones"]}, ec.ESPERADO_RENGLONES)
        self.assertEqual({r["clave"]: (r["n"], r["personas"]) for r in d["por_resolver"]}, ec.ESPERADO_MOTIVOS)
        self.assertEqual(self.m.doble.errores, [])
        self.assertTrue(all(p["metodo"] == "GET" for p in self.m.doble.pedidos))      # leer el cuadro no escribe nada

    def test_q2_errores_que_ve_la_pantalla(self):
        cod, _, bruto = self.m.pedir("GET", UI + "/entrada/cuadro")
        self.assertEqual(cod, 401)
        self.assertEqual(self.m.doble.pedidos, [])                                  # sin cookie, NocoDB ni se toca
        self.m.doble.caidas.add("GET")
        try:
            cod, _, bruto = self.m.pedir("GET", UI + "/entrada/cuadro", cookie=self.cookie)
        finally:
            self.m.doble.caidas.clear()
        self.assertEqual((cod, tp.json_de(bruto)), (502, {"ok": False, "error": personas_cuadro.CUADRO_BANDEJA_CAIDA}))
        self.assertNotIn("total", tp.json_de(bruto))                                # ningún conteo parcial se pinta

    def test_q4_la_pagina_se_sirve_con_cookie_y_sin_ella_no(self):
        cod, _, _ = self.m.pedir("GET", "/personas/que-habria-hecho", cookie=self.cookie)
        self.assertEqual(cod, 200)
        cod2, _, _ = self.m.pedir("GET", "/personas/que-habria-hecho")
        self.assertEqual(cod2, 401)


class SinBandeja(unittest.TestCase):
    def test_q3_sin_bandeja_503_y_cero_lecturas(self):
        m = tp.Mundo(entorno_extra={"NOCODB_T_BANDEJA_PERSONAS": ""})
        try:
            cookie = m.entrar(tp.BOLETO_BUENO)
            cod, _, bruto = m.pedir("GET", UI + "/entrada/cuadro", cookie=cookie)
            self.assertEqual((cod, tp.json_de(bruto)), (503, {"ok": False, "error": personas_cuadro.CUADRO_SIN_BANDEJA}))
            self.assertTrue(m.sin_tocar_nocodb())
        finally:
            m.cerrar()


class Javascript(unittest.TestCase):
    """J4: la página del cuadro y su enlace, leídos como texto (no se ejecuta aquí; ver el reporte para el navegador)."""

    def setUp(self):
        self.js = JS.read_text(encoding="utf-8")

    def test_j4_pagina_enlace_y_llamadas(self):
        self.assertIn('href: "/personas/que-habria-hecho"', self.js)
        self.assertIn('location.pathname === "/personas/que-habria-hecho"', self.js)
        self.assertIn('API + "/entrada/cuadro"', self.js)

    def test_j4_sin_html_crudo(self):
        for prohibido in ("innerHTML", "eval(", "document.write"):
            self.assertNotIn(prohibido, self.js, prohibido)


if __name__ == "__main__":
    unittest.main()
