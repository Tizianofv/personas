# -*- coding: utf-8 -*-
"""Los datos de «antes del sistema» (la lista vieja `Maestro Clientes`) en la ficha.

  J  cómo se juntan dos historias (`antes_del_sistema.juntar`), con las rarezas que hay de verdad (una fila escrita a mano).
  F  la ficha: la pantalla las enseña y no las escribe; las lecturas de los otros programas las entregan; unir suma y deshacer devuelve.
"""
import sys
import unittest
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import antes_del_sistema as A  # noqa: E402
import base  # noqa: E402
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import personas_lectura  # noqa: E402
import personas_servicio_rutas  # noqa: E402
import test_ficha_union_pg as tu  # noqa: E402

MANO = "2025: 01-ene, 02-feb(a); 2026: 03-mar"       # inventada, con la forma de la fila escrita a mano de la lista


class J_Juntar(unittest.TestCase):
    def test_J1_el_total_se_suma(self):
        self.assertEqual(A.juntar(A.TOTAL, ["1800", 2400, None, ""]), 4200)
        self.assertEqual(A.juntar(A.TOTAL, ["99999.0"]), 99999)
        self.assertIsNone(A.juntar(A.TOTAL, [None, ""]))
        with self.assertRaises(ValueError):
            A.juntar(A.TOTAL, ["mucho"])

    def test_J2_las_fechas_se_juntan_sin_repetir_y_lo_escrito_a_mano_se_conserva(self):
        r = A.juntar(A.FECHAS, ["2025-03-02, 2025-01-05", "2025-01-05, 2026-08-30", MANO])
        self.assertEqual(r, "2025-01-05, 2025-03-02, 2026-08-30 | " + MANO)
        self.assertEqual(A.juntar(A.FECHAS, [r]), r, "juntar lo ya juntado no cambia nada")
        self.assertEqual(A.juntar(A.FECHAS, [r, "2025-03-02"]), r)
        self.assertEqual(A.juntar(A.FECHAS, ["2025-13-40"]), "2025-13-40")

    def test_J3_los_servicios_se_juntan_sin_repetir_en_cualquier_orden(self):
        a, b = "Grabacion", "Ensayo + Grabacion"
        self.assertEqual(A.juntar(A.SERVICIOS, [a, b, a]), A.juntar(A.SERVICIOS, [b, a]))
        self.assertEqual(A.juntar(A.SERVICIOS, [a, b]), "Ensayo + Grabacion | Grabacion")
        self.assertIsNone(A.juntar(A.SERVICIOS, ["", None]))

    def test_J5_las_hojas_se_suman_y_los_renglones_se_juntan_sin_repetir(self):
        self.assertEqual(A.juntar(A.HOJAS, ["100", 250, None]), 350)
        self.assertTrue(A.dice_lo_mismo(A.HOJAS, "350.0", 350))
        r = A.juntar(A.OTROS, ["Banco: Uno\nTipo: Banda", "Tipo: Banda", None, ""])
        self.assertEqual(r, "Banco: Uno\nTipo: Banda")
        self.assertEqual(A.juntar(A.OTROS, [r, r]), r)
        self.assertIsNone(A.juntar(A.OTROS, [None]))


def poner(c, pid, total, fechas, servicios):
    fila = next(x for x in c.doble.tablas[doble_nocodb.T_PERSONAS] if x["Id"] == pid)
    fila["antes_total_rd"], fila["antes_fechas_visita"], fila["antes_servicios"] = total, fechas, servicios


def poner_lo_demas(pid, c, hojas, otros):
    fila = next(x for x in c.doble.tablas[doble_nocodb.T_PERSONAS] if x["Id"] == pid)
    fila[A.HOJAS], fila[A.OTROS] = hojas, otros


def tres(pid):
    f = tu.fila(pid)
    return tuple(f.get(k) for k in (A.TOTAL, A.FECHAS, A.SERVICIOS))


class F_Ficha(unittest.TestCase):
    def test_F1_la_pantalla_las_ensena_en_actividad_y_no_las_escribe(self):
        with tu.corrida() as c:
            poner(c, tu.FICHA, 4200, "2025-01-05", "Ensayo")
            personas.invalidate_portal_personas()
            ficha = personas.portal_persona_ficha(tu.FICHA)
            grupo = next(g for g in ficha["grupos"] if g["titulo"] == "Actividad (lo llena el sistema)")
            campos = {x["llave"]: x for x in grupo["campos"]}
            self.assertEqual([campos[k]["valor"] for k in (A.TOTAL, A.FECHAS, A.SERVICIOS)], [4200, "2025-01-05", "Ensayo"])
            self.assertIn("antes del sistema", campos[A.TOTAL]["etiqueta"].lower())
            self.assertIn("estimado", campos[A.TOTAL]["etiqueta"].lower())
            self.assertIn("hojas", campos[A.HOJAS]["etiqueta"].lower())
            self.assertNotIn("estimado", campos[A.HOJAS]["etiqueta"].lower())
            for k in A.COLUMNAS:
                self.assertNotIn("forma", campos[k])
                self.assertNotIn(k, personas.PORTAL_EDITABLES)
            self.assertNotIn(A.TOTAL, ficha["edicion"]["campos"])
            self.assertFalse(set(A.COLUMNAS) & set(personas.portal_columnas_sin_clasificar(base.esquema_personas())))
            codigo, _ = personas.editar_persona_portal(
                tu.FICHA, {"id": tu.FICHA, "cambios": {A.TOTAL: "1"}, "base": {A.TOTAL: "4200"}}, tu.QUIEN)
            self.assertNotEqual(codigo, 200)
            self.assertEqual(tres(tu.FICHA)[0], 4200)

    def test_F2_las_lecturas_de_los_otros_programas_las_entregan(self):
        class S:
            T_PERSONAS = base.T_PERSONAS
        with tu.corrida() as c:
            poner(c, tu.FICHA, 4200, "2025-01-05", "Ensayo")
            _, todas = personas_lectura.fichas(S, {})
            _, una = personas_lectura.fichas(S, {"ids": [tu.FICHA]})
            _, por_id = personas_servicio_rutas.nombres_por_id(S, {"ids": [tu.FICHA]})
            _, lucy = personas_servicio_rutas.nombres_para_lucy(S, {"ids": [tu.FICHA]})
            for f in (next(x for x in todas if x["Id"] == tu.FICHA), una[0], por_id["personas"][0], lucy["personas"][0]):
                self.assertEqual((float(f[A.TOTAL]), f[A.FECHAS], f[A.SERVICIOS]), (4200.0, "2025-01-05", "Ensayo"))

    def test_F3_unir_suma_y_junta_y_deshacer_devuelve_cada_una(self):
        with tu.corrida() as c:
            poner(c, tu.FICHA, 1800, "2025-01-05", "Ensayo")
            poner(c, tu.OTRA, 2400, "2025-01-05, 2025-02-06", "Grabacion")
            codigo, rev = personas.revisar_union(tu.FICHA, tu.OTRA)
            self.assertEqual(codigo, 200, rev)
            de = {x["casilla"]: x for x in rev["casillas"]}
            for k in (A.TOTAL, A.FECHAS, A.SERVICIOS):
                self.assertEqual(de[k]["estado"], "suma", de[k])
                self.assertNotIn(k, rev["choques"])
            r = tu.unir()
            self.assertEqual(r[0], 200, r)
            queda = r[1]["queda"]
            self.assertEqual(tres(queda), (4200, "2025-01-05, 2025-02-06", "Ensayo | Grabacion"))
            self.assertEqual(tu.deshacer()[0], 200)
            self.assertEqual(tres(tu.FICHA), (1800, "2025-01-05", "Ensayo"))
            self.assertEqual(tres(tu.OTRA), (2400, "2025-01-05, 2025-02-06", "Grabacion"))

    def test_F6_unir_suma_las_hojas_y_junta_los_renglones_y_deshacer_devuelve(self):
        with tu.corrida() as c:
            poner_lo_demas(tu.FICHA, c, 100, "Tipo: Banda")
            poner_lo_demas(tu.OTRA, c, 200, "Banco: Uno\nTipo: Banda")
            r = tu.unir()
            self.assertEqual(r[0], 200, r)
            f = tu.fila(r[1]["queda"])
            self.assertEqual((f[A.HOJAS], f[A.OTROS]), (300, "Banco: Uno\nTipo: Banda"))
            self.assertEqual(tu.deshacer()[0], 200)
            self.assertEqual((tu.fila(tu.FICHA)[A.HOJAS], tu.fila(tu.FICHA)[A.OTROS]), (100, "Tipo: Banda"))
            self.assertEqual((tu.fila(tu.OTRA)[A.HOJAS], tu.fila(tu.OTRA)[A.OTROS]), (200, "Banco: Uno\nTipo: Banda"))

    def test_F4_solo_la_que_sobra_tiene_historia_y_no_se_pierde(self):
        with tu.corrida() as c:
            poner(c, tu.FICHA, None, None, None)
            poner(c, tu.OTRA, 2400, MANO, "Grabacion")
            r = tu.unir()
            self.assertEqual(r[0], 200, r)
            self.assertEqual(tres(r[1]["queda"]), (2400, MANO, "Grabacion"))

    def test_F5_sin_historia_en_ninguna_no_se_escribe_nada_de_eso(self):
        with tu.corrida() as c:
            codigo, rev = personas.revisar_union(tu.FICHA, tu.OTRA)
            for x in rev["casillas"]:
                if x["casilla"] in A.COLUMNAS:
                    self.assertEqual((x["resultado"], x["por_que"]), (None, "vacias"))
            antes = tres(tu.FICHA)
            r = tu.unir()
            self.assertEqual(tres(r[1]["queda"]), antes)
            self.assertFalse(any(antes))


if __name__ == "__main__":
    unittest.main()
