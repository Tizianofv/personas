# -*- coding: utf-8 -*-
"""La unión SOLA de la puerta (`personas.recibir_y_unir`, la que usa la entrada de Natalia): junta dos fichas sin que nadie la pida.

Contra los dobles de la unión (`corrida_union.Corrida`) y el Postgres de prueba: las fichas y el registro de uniones se escriben de
verdad. El dato trae el número de WhatsApp de una ficha y el correo de otra: la puerta dice que son la misma persona.

  S1  contando dice que las puede unir y no escribe nada.
  S2  escribiendo las une (queda la del que escribe), firma la unión como de la puerta y deja el aviso `unidas_solas`.
  S3  deshecha esa unión, queda apuntado «no son la misma» y el mismo dato no las vuelve a unir ni le pasa a una lo de la otra.
  S4  la unión que se corta a medias se termina cuando vuelve a llegar el mismo dato, sin una segunda unión.
  S5  la ficha que quedaría tiene crédito y no tiene teléfono, y la prueba no es de WhatsApp: no se une.
  S6  unir desde un aviso rojo marca ese aviso y devuelve a la cola el dato que esperaba por esas fichas; una unión de otras fichas
      no marca nada.
  S7  deshacer desde el aviso `unidas_solas` lo marca.
  S8  dos fichas con más teléfonos de los que caben: sin elegir no se une; con una elección que no se ofreció tampoco; con la
      elección de la persona queda exactamente esa, en ese orden.
"""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import corrida_union as cu  # noqa: E402
import personas  # noqa: E402

A, B = 11, 12
TEL_A, TEL_B, CORREO_B = "18090001101", "18090001102", "sola.b@ejemplo.test"
DATO = {"origen": "mensaje", "telefono_meta": TEL_A, "correo": CORREO_B, "clave": "dato-sola-0001"}


def _callado(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class UnionSola(unittest.TestCase):
    def setUp(self):
        self.c = cu.Corrida(tablas={base.T_ASISTENCIAS: []})
        self.c.__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        self.cambiar(B, email=CORREO_B)

    def cambiar(self, ficha, **campos):
        next(f for f in self.c.doble.tablas[base.T_PERSONAS] if f["Id"] == ficha).update(campos)

    def ficha(self, ficha):
        return next(f for f in self.c.doble.tablas[base.T_PERSONAS] if f["Id"] == ficha)

    def uniones(self):
        return [(u["estado"], u["queda_id"], u["sobra_id"], u["creada_por"]) for u in self.c.doble.tablas[cu.T_U]]

    def bandeja(self, estado=None):
        filas = base.nc("GET", "/api/v2/tables/%s/records" % base.T_BANDEJA_PERSONAS)["list"]
        return [f for f in filas if estado is None or f.get("estado") == estado]

    def test_S1_contar_no_escribe(self):
        antes = (len(self.c.escrituras()), self.uniones(), len(self.bandeja()))
        r = _callado(personas.recibir_y_unir, dict(DATO), solo_contar=True)
        self.assertEqual(r["union"]["estado"], "sin_choques", r)
        self.assertEqual((len(self.c.escrituras()), self.uniones(), len(self.bandeja())), antes)
        self.assertIsNone(self.ficha(B).get("unida_a"))

    def test_S2_las_une_y_lo_deja_dicho(self):
        r = _callado(personas.recibir_y_unir, dict(DATO))
        self.assertEqual((r["union"]["estado"], r["union"]["queda"], r["union"]["sobra"]), ("unida", A, B), r)
        self.assertEqual(self.ficha(B).get("unida_a"), A)
        self.assertEqual(self.ficha(A).get("email"), CORREO_B)
        self.assertEqual(self.uniones(), [("unida", A, B, "puerta (correo)")])
        self.assertIn("unidas_solas", [a["tipo"] for a in r["avisos"]])
        self.assertTrue(any("unidas_solas" in str(f) for f in self.bandeja()), self.bandeja())

    def test_S3_deshecha_no_se_vuelve_a_unir(self):
        _callado(personas.recibir_y_unir, dict(DATO))
        codigo, datos = _callado(personas.deshacer_union, A, "Prueba")
        self.assertEqual((codigo, datos.get("estado"), datos.get("no_son_la_misma")), (200, "deshecha", True), datos)
        self.assertEqual([(f["ficha_id"], f["otra_ficha_id"]) for f in self.bandeja("no_son_la_misma")], [(A, B)])
        r = _callado(personas.recibir_y_unir, dict(DATO, clave="dato-sola-0002"))
        self.assertEqual(r["union"]["estado"], "no_son_la_misma", r)
        self.assertIsNone(self.ficha(B).get("unida_a"))
        self.assertNotIn(self.ficha(A).get("email"), (CORREO_B,))
        self.assertEqual(self.ficha(B).get("email"), CORREO_B)
        self.assertEqual(r["valores"]["correo"]["motivo"], "de_otra_ficha", r["valores"])
        self.assertEqual([u[0] for u in self.uniones()], ["deshecha"])

    def test_S4_cortada_se_termina_con_el_mismo_dato(self):
        # Se corta al final, con las fichas ya juntadas: el dato que vuelve ya no señala dos fichas, y aun así la unión se termina.
        with mock.patch.object(personas, "_union_cerrar", side_effect=RuntimeError("corte")):
            r = _callado(personas.recibir_y_unir, dict(DATO))
        self.assertEqual((r["estado"], r["union"]["estado"]), ("sin_confirmar", "sin_confirmar"), r)
        self.assertEqual([u[0] for u in self.uniones()], ["en_curso"])
        self.assertEqual(self.ficha(B).get("unida_a"), A)
        r = _callado(personas.recibir_y_unir, dict(DATO))
        self.assertEqual(r["union"]["estado"], "unida", r)
        self.assertEqual([u[0] for u in self.uniones()], ["unida"])
        self.assertIn("unidas_solas", [x["tipo"] for x in r["avisos"]])

    def test_S5_con_credito_y_sin_telefono_no_se_une(self):
        self.cambiar(A, telefono="", bsuid="DO.1111111111111111", credito=500)
        r = _callado(personas.recibir_y_unir, {"origen": "mensaje", "id_whatsapp": "DO.1111111111111111", "correo": CORREO_B,
                                               "clave": "dato-sola-0005"})
        self.assertEqual(r["union"]["estado"], "credito", r)
        self.assertIsNone(self.ficha(B).get("unida_a"))
        self.assertIsNone(self.ficha(A).get("unida_a"))
        self.assertEqual(self.uniones(), [])

    def aviso(self, tipo):
        return next(f for f in self.bandeja() if f.get("tipo_aviso") == tipo)

    def test_S6_unir_desde_el_aviso_lo_marca_y_el_dato_vuelve_a_la_cola(self):
        self.cambiar(A, telefono="", bsuid="DO.1111111111111111", credito=500)
        _callado(personas.recibir_y_unir, {"origen": "mensaje", "id_whatsapp": "DO.1111111111111111", "correo": CORREO_B,
                                           "clave": "dato-sola-0006"})
        clave = self.aviso("misma_persona")["clave"]
        base.nc("POST", "/api/v2/tables/%s/records" % base.T_BANDEJA_PERSONAS,
                body={"clave": "dato-que-espera", "origen": "mensaje", "estado": "por_resolver", "ficha_id": A})
        dato = lambda: next(f for f in self.bandeja() if f["clave"] == "dato-que-espera")
        ajena = _callado(personas.marcar_aviso_de_la_union, clave, "unir", {"queda": A, "sobra": 99}, "Prueba")
        self.assertEqual((ajena["marcado"], ajena["motivo"]), (False, "no_es_de_esta_union"), ajena)
        self.assertEqual((self.aviso("misma_persona")["estado"], dato()["estado"]), ("por_resolver", "por_resolver"))
        r = _callado(personas.marcar_aviso_de_la_union, clave, "unir", {"queda": A, "sobra": B}, "Prueba")
        self.assertEqual((r["marcado"], r["ya_estaba"], r["filas_de_dato"]), (True, False, 1), r)
        marcado = self.aviso("misma_persona")
        self.assertEqual((marcado["estado"], marcado["resuelto_por"]), ("resuelto", "Prueba"))
        self.assertEqual(dato()["estado"], "pendiente")

    def test_S7_deshacer_desde_el_aviso_lo_marca(self):
        _callado(personas.recibir_y_unir, dict(DATO))
        clave = self.aviso("unidas_solas")["clave"]
        r = _callado(personas.marcar_aviso_de_la_union, clave, "deshacer", {"queda": A, "sobra": B}, "Prueba")
        self.assertEqual((r["marcado"], self.aviso("unidas_solas")["estado"]), (True, "resuelto"), r)

    def test_S8_telefonos_que_no_caben_quedan_los_que_la_persona_elige(self):
        otro = "18090001103"
        self.cambiar(A, telefono=TEL_A, telefono_2=TEL_B)
        self.cambiar(B, telefono=otro, telefono_2="")

        def unir(resoluciones, clave):
            return _callado(personas.unir_fichas, A, B, resoluciones, clave, "Prueba")

        for resoluciones, motivo in (({}, "sin elegir"), ({"telefonos": ["18090009999"]}, "uno que no se ofreció")):
            with self.subTest(motivo):
                codigo, datos = unir(resoluciones, "union-sola-0008a")
                self.assertNotEqual(codigo, 200, datos)
                self.assertEqual((self.uniones(), self.ficha(A).get("telefono"), self.ficha(B).get("unida_a")), ([], TEL_A, None))
        codigo, datos = unir({"telefonos": [otro, TEL_A]}, "union-sola-0008b")
        self.assertEqual((codigo, datos.get("estado")), (200, "unida"), datos)
        queda = self.ficha(datos["queda"])
        self.assertEqual((queda.get("telefono"), queda.get("telefono_2")), (otro, TEL_A))


if __name__ == "__main__":
    unittest.main()
