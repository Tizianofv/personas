# -*- coding: utf-8 -*-
"""Unir dos fichas con `es_cliente` («no» con «sí» o con vacía), E28a. Antes, «no» con vacía salía «suma» y la que quedaba
recibía el «no»; «no» con «sí» chocaba. Ahora: si exactamente una de las dos dice «no», lo que queda es «sí» (suma, sin opciones,
así la pantalla no deja escoger «no»).

Por el camino real: `revisar_union` (la pantalla), `responder("unir")` (la escritura a la ficha que queda), `deshacer_union`,
`recibir_y_unir` (la unión sola de la puerta). Contra los dobles de la unión (`corrida_union`) y el Postgres de prueba.

  E1  queda vacía, sobra «no»: la casilla suma con «si», sin opciones; la unión deja «si» en la que queda.
  E2  queda «no», sobra vacía: lo mismo, «si».
  E3  «no» con «sí», en los dos órdenes: «si», sin choque; la unión deja «si».
  E4  «no» con «no»: «no», suma como hoy.
  E5  vacía con vacía, y «sí» con vacía: como hoy (vacías, y una vacía con «sí»).
  E6  deshacer la unión: la que quedó vuelve a lo suyo (vacía) y la otra queda con lo suyo («no»).
  E7  la unión sola (`recibir_y_unir`) con «no» y «sí» no se frena por choque y deja «sí».

Roturas que cada una nota (`tests/` no se toca para eso: el guion de mutaciones las corre sobre una copia): ver `mutaciones.txt`.
"""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import corrida_union as cu  # noqa: E402
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import personas_portal_escritura  # noqa: E402

A, B = 11, 12
TEL_A, CORREO_B = "18090001101", "es.cliente.b@ejemplo.test"
DATO = {"origen": "mensaje", "telefono_meta": TEL_A, "correo": CORREO_B, "clave": "dato-es-cliente-0001"}


def _callado(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def poner(c, ficha, valor):
    next(f for f in c.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == ficha)["es_cliente"] = valor


def leer(c, ficha):
    return next(f for f in c.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == ficha).get("es_cliente") or ""


def casilla(datos):
    return next(x for x in datos["casillas"] if x["casilla"] == "es_cliente")


def unir(clave):
    cuerpo = {"otra": B, "clave": clave, "resoluciones": {}}
    return personas_portal_escritura.responder("unir", cu.RUTA, (str(A),), json.dumps(cuerpo).encode(), cu.QUIEN)


class UnionEsCliente(unittest.TestCase):
    def test_E1_queda_vacia_y_sobra_no_queda_si_sin_opciones(self):
        with cu.Corrida() as c:
            poner(c, B, "no")
            codigo, datos = personas.revisar_union(A, B)
            cas = casilla(datos)
            self.assertEqual((codigo, cas["estado"], cas["por_que"], cas["resultado"]), (200, "suma", "gana_cliente", "si"), datos)
            self.assertNotIn("opciones", cas)                      # la pantalla no deja escoger «no»
            self.assertNotIn("es_cliente", datos["choques"])
            codigo, r = unir("es-cliente-e1-0001")
            self.assertEqual((codigo, r.get("estado")), (200, "unida"), r)
            self.assertEqual((leer(c, A), leer(c, B)), ("si", "no"))

    def test_E2_queda_no_y_sobra_vacia_queda_si(self):
        with cu.Corrida() as c:
            poner(c, A, "no")
            codigo, datos = personas.revisar_union(A, B)
            cas = casilla(datos)
            self.assertEqual((cas["estado"], cas["por_que"], cas["resultado"]), ("suma", "gana_cliente", "si"), datos)
            self.assertNotIn("opciones", cas)
            codigo, r = unir("es-cliente-e2-0001")
            self.assertEqual((codigo, r.get("estado")), (200, "unida"), r)
            self.assertEqual(leer(c, A), "si")

    def test_E3_no_con_si_en_los_dos_ordenes_no_choca_y_queda_si(self):
        for que, va, vb in (("no_en_la_que_queda", "no", "si"), ("si_en_la_que_queda", "si", "no")):
            with self.subTest(que), cu.Corrida() as c:
                poner(c, A, va)
                poner(c, B, vb)
                codigo, datos = personas.revisar_union(A, B)
                cas = casilla(datos)
                self.assertEqual((cas["estado"], cas["resultado"]), ("suma", "si"), datos)
                self.assertNotIn("es_cliente", datos["choques"])
                codigo, r = unir("es-cliente-e3-" + que[:4] + "1")
                self.assertEqual((codigo, r.get("estado")), (200, "unida"), r)
                self.assertEqual(leer(c, A), "si")

    def test_E4_no_con_no_queda_no(self):
        with cu.Corrida() as c:
            poner(c, A, "no")
            poner(c, B, "no")
            codigo, datos = personas.revisar_union(A, B)
            cas = casilla(datos)
            self.assertEqual((cas["estado"], cas["por_que"], cas["resultado"]), ("suma", "iguales", "no"), datos)
            codigo, r = unir("es-cliente-e4-0001")
            self.assertEqual((codigo, r.get("estado")), (200, "unida"), r)
            self.assertEqual(leer(c, A), "no")

    def test_E5_vacias_y_si_con_vacia_como_hoy(self):
        with cu.Corrida() as c:
            codigo, datos = personas.revisar_union(A, B)
            self.assertEqual((casilla(datos)["estado"], casilla(datos)["por_que"]), ("suma", "vacias"), datos)
        with cu.Corrida() as c:
            poner(c, A, "si")
            codigo, datos = personas.revisar_union(A, B)
            cas = casilla(datos)
            self.assertEqual((cas["estado"], cas["por_que"], cas["resultado"]), ("suma", "una_vacia", "si"), datos)
            codigo, r = unir("es-cliente-e5-0001")
            self.assertEqual((codigo, r.get("estado")), (200, "unida"), r)
            self.assertEqual(leer(c, A), "si")

    def test_E6_deshacer_devuelve_cada_ficha_lo_suyo(self):
        with cu.CorridaDeshacer() as c:
            poner(c, B, "no")
            codigo, r = unir("es-cliente-e6-0001")
            self.assertEqual((codigo, r.get("estado")), (200, "unida"), r)
            self.assertEqual(leer(c, A), "si")
            codigo, datos = _callado(personas.deshacer_union, A, cu.QUIEN)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual((leer(c, A), leer(c, B)), ("", "no"))

    def test_E7_la_union_sola_no_se_frena_por_no_y_si(self):
        with cu.Corrida(tablas={base.T_ASISTENCIAS: []}) as c:
            poner(c, A, "no")
            poner(c, B, "si")
            next(f for f in c.doble.tablas[base.T_PERSONAS] if f["Id"] == B).update(email=CORREO_B)
            r = _callado(personas.recibir_y_unir, dict(DATO))
            self.assertEqual((r["union"]["estado"], r["union"]["queda"], r["union"]["sobra"]), ("unida", A, B), r)
            self.assertEqual(leer(c, A), "si")


if __name__ == "__main__":
    unittest.main()
