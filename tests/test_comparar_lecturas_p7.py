# -*- coding: utf-8 -*-
"""El guion `tools/comparar_lecturas_p7.py` (P7): la comparación de NocoDB contra las rutas de los dueños.

  G1  filas iguales: IGUAL.           G2  una fila que falta de un lado: DIFERENCIA con su Id.
  G3  un campo distinto: DIFERENCIA con el nombre del campo, y el valor NO se imprime.
  G4  la ruta trae un campo que NocoDB no da: no cuenta como diferencia.   G5  vacío y None son lo mismo.
  G6  correr() con el doble de los dueños y NocoDB simulado: IGUAL (código 0); NocoDB distinta (código 1); la ruta con 503 (código 1, con ERROR).
  G7  sin variables: sale con 2 y dice solo los nombres.
  G8  la lista completa de asistencias (NocoDB entera contra GET /api/asistencias sin persona_id): IGUAL si coinciden.
  G9  una asistencia que NocoDB tiene y la ruta no (o al revés): DIFERENCIA; número de filas distinto: DIFERENCIA.
  G10 la ruta de TODAS con 503, cortada, lenta o con forma mala: ERROR y código 1; nunca una lista vacía que cuadre con NocoDB vacía.
"""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ / "tools"))
import base  # noqa: E402
import comparar_lecturas_p7 as guion  # noqa: E402
import lecturas_duenos  # noqa: E402
from doble_duenos import DobleDuenos, LLAVE_MERCADEO, LLAVE_SESIONES  # noqa: E402

SESION_1 = {"Id": 1, "telefono_cliente": "18095550001", "fecha": "2999-01-01", "estado": "Reservada"}
SESION_2 = {"Id": 2, "telefono_cliente": "18095550001", "fecha": "2999-02-01", "estado": "Reservada"}


class Comparacion(unittest.TestCase):
    def test_G1_iguales(self):
        igual, lineas = guion.comparar("x", [SESION_1], [dict(SESION_1)])
        self.assertTrue(igual)
        self.assertTrue(lineas[0].startswith("IGUAL"))

    def test_G2_falta_de_un_lado(self):
        igual, lineas = guion.comparar("x", [SESION_1, SESION_2], [SESION_1])
        self.assertFalse(igual)
        self.assertIn("Id 2", " ".join(lineas))

    def test_G3_campo_distinto_sin_valor(self):
        distinta = dict(SESION_1, estado="Cancelada")
        igual, lineas = guion.comparar("x", [SESION_1], [distinta])
        self.assertFalse(igual)
        texto = "\n".join(lineas)
        self.assertIn("«estado»", texto)
        self.assertNotIn("Cancelada", texto)
        self.assertNotIn("Reservada", texto)

    def test_G4_campo_extra_en_la_ruta_no_cuenta(self):
        igual, lineas = guion.comparar("x", [SESION_1], [dict(SESION_1, extra="a")])
        self.assertTrue(igual)
        self.assertTrue(any("no cuenta como diferencia" in l for l in lineas))

    def test_G5_vacio_y_none_son_lo_mismo(self):
        igual, _ = guion.comparar("x", [dict(SESION_1, nota=None)], [dict(SESION_1, nota="")])
        self.assertTrue(igual)

    def test_conteo(self):
        self.assertTrue(guion.comparar_conteo("c", 2, 2)[0])
        self.assertFalse(guion.comparar_conteo("c", 2, 0)[0])


class CorrerContraElDoble(unittest.TestCase):
    def setUp(self):
        self.doble = DobleDuenos([dict(SESION_1, telefono_cliente="18095550001")], [], asistencias=[]).start()
        self.addCleanup(self.doble.stop)
        self.nocodb = [dict(SESION_1)]
        self.asistencias_nocodb = []
        parches = [
            mock.patch.object(base, "SESIONES_BASE", self.doble.direccion),
            mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", LLAVE_SESIONES),
            mock.patch.object(base, "MERCADEO_URL", self.doble.direccion),
            mock.patch.object(base, "MERCADEO_ENVIOS_PERSONAS_LLAVE", LLAVE_MERCADEO),
            mock.patch.object(base, "nc_list_all", side_effect=self._nc_list_all),
            mock.patch.object(base, "nc", side_effect=lambda *a, **k: {"pageInfo": {"totalRows": len(self.nocodb)}, "list": []}),
            mock.patch.object(lecturas_duenos, "TOPE_SEG", 5),
        ]
        for p in parches:
            p.start()
            self.addCleanup(p.stop)

    def _nc_list_all(self, tabla, q=None):
        if tabla == base.T_SESIONES:
            return list(self.nocodb)
        if tabla == base.T_ASISTENCIAS:
            return list(self.asistencias_nocodb)
        return []

    def correr(self):
        return guion.correr(["8095550001"], [], [])

    def test_G6_igual(self):
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 0, "\n".join(lineas))
        self.assertIn("VEREDICTO: IGUAL", lineas)

    def test_G6_nocodb_distinta_da_uno(self):
        self.nocodb = []
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertIn("VEREDICTO: HAY DIFERENCIAS O ERRORES", lineas)

    def test_G6_ruta_con_503_da_uno_y_error(self):
        self.doble.modo_sesiones = "503"
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("ERROR  sesiones ruta") for l in lineas))


ASISTENCIA_1 = {"Id": 901, "titulo": "Clase", "checkin_at": "2026-12-01T14:00:00Z", "registrado_por": "x", "persona_id": 12, "sesion_id": 7}
ASISTENCIA_2 = {"Id": 902, "titulo": "Clase 2", "checkin_at": "2026-12-02T14:00:00Z", "registrado_por": "x", "persona_id": 11, "sesion_id": 7}


class TodasLasAsistencias(CorrerContraElDoble):
    """La lista completa de asistencias: NocoDB entera contra la ruta de Sesiones sin persona_id (P7)."""

    def setUp(self):
        super().setUp()
        self.asistencias_nocodb = [dict(ASISTENCIA_1), dict(ASISTENCIA_2)]
        self.doble.asistencias[:] = [dict(ASISTENCIA_1), dict(ASISTENCIA_2)]

    def test_G8_todas_iguales(self):
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 0, "\n".join(lineas))
        self.assertTrue(any(l.startswith("IGUAL  asistencias (todas): NocoDB 2 filas, ruta 2 filas") for l in lineas), lineas)

    def test_G9_falta_una_en_la_ruta_da_uno(self):
        self.doble.asistencias[:] = [dict(ASISTENCIA_1)]
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any("asistencias (todas)" in l and "902" in l for l in lineas), lineas)

    def test_G9_sobra_una_en_la_ruta_da_uno(self):
        self.asistencias_nocodb = [dict(ASISTENCIA_1)]
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any("asistencias (todas)" in l and "902" in l for l in lineas), lineas)

    def test_G10_503_da_error_y_uno(self):
        self.doble.modo_asistencias = "503"
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("ERROR  asistencias ruta (todas)") for l in lineas), lineas)

    def test_G10_cortada_da_error_y_uno(self):
        self.doble.modo_asistencias = "cortada"
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("ERROR  asistencias ruta (todas)") for l in lineas), lineas)

    def test_G10_forma_mala_da_error_y_uno(self):
        self.doble.modo_asistencias = "forma_mala"
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("ERROR  asistencias ruta (todas)") for l in lineas), lineas)

    def test_G10_503_con_nocodb_vacia_no_es_igual(self):
        # La trampa: la ruta caída no puede pasar por «0 filas» igual a NocoDB vacía.
        self.asistencias_nocodb = []
        self.doble.asistencias[:] = []
        self.doble.modo_asistencias = "503"
        codigo, lineas = self.correr()
        self.assertEqual(codigo, 1)
        self.assertTrue(any(l.startswith("ERROR  asistencias ruta (todas)") for l in lineas), lineas)


class Variables(unittest.TestCase):
    def test_G7_sin_variables_sale_con_dos_y_solo_nombres(self):
        salida = io.StringIO()
        with mock.patch.dict("os.environ", {}, clear=True), redirect_stdout(salida):
            codigo = guion.main(["--telefonos", "8095550001"])
        self.assertEqual(codigo, 2)
        self.assertIn("NOCODB_BASE", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
