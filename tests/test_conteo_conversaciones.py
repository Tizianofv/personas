# -*- coding: utf-8 -*-
"""El conteo de conversaciones de Personas lo pide a Natalia (pieza 7 de cerrar NocoDB; diseño aprobado el 18-dic-2026).

Camino real: `personas._contar_conversaciones` hace la llamada HTTP de verdad (urllib) a un doble de Natalia que corre en
127.0.0.1 (`tests/doble_natalia.py`). Se miran las cuatro fallas (caída, cortada, dos a la vez, lenta) y la llave; y los dos sitios
que cuentan (`medir_atado_al_telefono`, `_borrar_mensajes`). Lo que NO se prueba aquí: que Natalia de verdad cuente lo mismo que NocoDB
(eso lo mide `tools/comparar_conteo_conversaciones.py` con las llaves, solo leyendo), ni la ruta de Natalia en producción.
"""
import concurrent.futures
import io
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import base as _base  # noqa: E402
import personas  # noqa: E402
import doble_natalia as dn  # noqa: E402

TELEFONO = "18097770001"
BSUID = "DO.0000000000000001"
FILA = {"credito": 0, "telefono": TELEFONO, "bsuid": BSUID}
TABLA_CONVERSACIONES = "mtfpik394m8r7ih"   # la de NocoDB que ya no se consulta para contar


class ConteoConNatalia(unittest.TestCase):
    """Base: un doble de Natalia por prueba, con la llave y la dirección puestas en la base de Personas."""

    def setUp(self):
        self.natalia = dn.DobleNatalia(totales={TELEFONO: 3, BSUID: 2})
        self.url = self.natalia.arrancar()
        self.parches = [mock.patch.object(_base, "NATALIA_BASE", self.url),
                        mock.patch.object(_base, "PERSONAS_CONVERSACIONES_LLAVE", dn.LLAVE)]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        self.natalia.parar()


class Ruta(ConteoConNatalia):
    def test_contesta_el_total_de_natalia(self):
        self.assertEqual(personas._contar_conversaciones(TELEFONO), 3)
        self.assertEqual(personas._contar_conversaciones(BSUID), 2)

    def test_identidad_sin_filas_es_cero_no_none(self):
        self.assertEqual(personas._contar_conversaciones("18090000000"), 0)

    def test_el_pedido_va_a_la_ruta_con_llave_y_el_telefono_en_cabecera(self):
        personas._contar_conversaciones(TELEFONO)
        self.assertEqual(len(self.natalia.pedidos), 1)
        p = self.natalia.pedidos[0]
        self.assertEqual(p["ruta"], dn.RUTA)
        self.assertFalse(p["con_query"])
        self.assertFalse(p["identidad_en_url"])
        self.assertTrue(p["llave_ok"])
        self.assertEqual(p["identidad"], TELEFONO)

    def test_sin_llave_no_llama_y_no_cuenta(self):
        with mock.patch.object(_base, "PERSONAS_CONVERSACIONES_LLAVE", ""):
            self.assertIsNone(personas._contar_conversaciones(TELEFONO))
        self.assertEqual(self.natalia.pedidos, [])

    def test_llave_que_no_cuadra_es_none(self):
        with mock.patch.object(_base, "PERSONAS_CONVERSACIONES_LLAVE", "llave-equivocada"):
            self.assertIsNone(personas._contar_conversaciones(TELEFONO))
        self.assertEqual(len(self.natalia.pedidos), 1)
        self.assertFalse(self.natalia.pedidos[0]["llave_ok"])

    def test_el_log_no_trae_la_llave_ni_el_telefono(self):
        self.natalia.fallas = "caida"
        salida = io.StringIO()
        with redirect_stdout(salida):
            personas._contar_conversaciones(TELEFONO)
        texto = salida.getvalue()
        self.assertTrue(texto)
        self.assertNotIn(dn.LLAVE, texto)
        self.assertNotIn(TELEFONO, texto)


class Fallas(ConteoConNatalia):
    """Las cuatro fallas del encargo: la respuesta es None («no se pudo medir»), nunca 0."""

    def test_caida_503_es_none(self):
        self.natalia.fallas = "caida"
        self.assertIsNone(personas._contar_conversaciones(TELEFONO))

    def test_natalia_apagada_puerto_cerrado_es_none(self):
        with mock.patch.object(_base, "NATALIA_BASE", dn.puerto_cerrado()):
            self.assertIsNone(personas._contar_conversaciones(TELEFONO))

    def test_direccion_vacia_es_none(self):
        with mock.patch.object(_base, "NATALIA_BASE", ""):
            self.assertIsNone(personas._contar_conversaciones(TELEFONO))

    def test_conexion_cortada_a_mitad_es_none(self):
        self.natalia.fallas = "cortada"
        self.assertIsNone(personas._contar_conversaciones(TELEFONO))

    def test_lenta_pasa_del_plazo_y_no_cuelga(self):
        """Natalia tarda 7 s (valor fijo, no el plazo de Personas): con un plazo de 4 s corta a los 4 s y dice «no se pudo medir»."""
        self.assertLessEqual(personas.CONVERSACIONES_PLAZO, 4.0)
        self.natalia.fallas = "lenta"
        self.natalia.retardo = 7.0
        t0 = time.monotonic()
        self.assertIsNone(personas._contar_conversaciones(TELEFONO))
        self.assertLess(time.monotonic() - t0, 6.0)

    def test_dos_a_la_vez_20_pedidos_todos_con_su_total(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
            resultados = list(ex.map(lambda _: personas._contar_conversaciones(TELEFONO), range(20)))
        self.assertEqual(resultados, [3] * 20)

    def test_repetido_despues_de_una_respuesta_cortada_da_el_mismo_total(self):
        self.natalia.fallas = "cortada"
        self.assertIsNone(personas._contar_conversaciones(TELEFONO))
        self.natalia.fallas = ""
        self.assertEqual(personas._contar_conversaciones(TELEFONO), 3)
        self.assertEqual(personas._contar_conversaciones(TELEFONO), 3)


class DosSitios(ConteoConNatalia):
    """Los dos lugares que contaban conversaciones en NocoDB, ahora por Natalia."""

    def test_medir_atado_al_telefono_cuenta_por_natalia(self):
        atado = personas.medir_atado_al_telefono(TELEFONO, FILA)
        self.assertEqual(atado["mensajes"], 3)

    def test_medir_atado_al_telefono_con_natalia_caida_no_es_cero(self):
        self.natalia.fallas = "caida"
        atado = personas.medir_atado_al_telefono(TELEFONO, FILA)
        self.assertIsNone(atado["mensajes"])

    def test_la_identidad_enviada_es_la_que_da_la_puerta_de_numero(self):
        """Lo que sale a Natalia es `numero_de_identidad(viejo)`: el mismo texto que el filtro de NocoDB usaba antes."""
        viejo = "8097770001"
        esperado = personas.numero_de_identidad(viejo)
        personas.medir_atado_al_telefono(viejo, FILA)
        if esperado:
            self.assertEqual(self.natalia.pedidos[-1]["identidad"], esperado)
        else:
            self.assertEqual(self.natalia.pedidos, [])

    def test_celda_con_espacios_se_cuenta_como_su_numero(self):
        """La celda « 18097770001 » (con espacios) se cuenta como su número, igual que antes: sin espacios va a Natalia."""
        self.assertEqual(personas.medir_atado_al_telefono(" 18097770001 ", FILA)["mensajes"], 3)
        self.assertEqual(self.natalia.pedidos[-1]["identidad"], TELEFONO)

    def test_borrar_mensajes_suma_telefono_y_bsuid_sin_contar_dos_veces(self):
        fila = {"telefono": TELEFONO, "bsuid": BSUID}
        # El teléfono tiene número; el BSUID no (la puerta no le da uno), así que se cuenta por su propio ID.
        sin_numero_para_el_bsuid = lambda ident: TELEFONO if ident == TELEFONO else None  # noqa: E731
        with mock.patch.object(personas, "numero_de_identidad", side_effect=sin_numero_para_el_bsuid):
            self.assertEqual(personas._borrar_mensajes(fila, [TELEFONO]), 3 + 2)

    def test_borrar_mensajes_con_natalia_caida_es_none(self):
        self.natalia.fallas = "caida"
        self.assertIsNone(personas._borrar_mensajes({"telefono": TELEFONO, "bsuid": ""}, [TELEFONO]))

    def test_borrar_mensajes_bsuid_caido_es_none(self):
        self.natalia.fallas = "caida"
        with mock.patch.object(personas, "numero_de_identidad", return_value=None):
            self.assertIsNone(personas._borrar_mensajes({"telefono": "", "bsuid": BSUID}, []))

    def test_no_vuelve_a_nocodb_para_contar_conversaciones(self):
        """Ni con Natalia bien ni con Natalia caída, las conversaciones no se piden a NocoDB (`base.nc`)."""
        with mock.patch.object(_base, "nc") as nc:
            personas.medir_atado_al_telefono(TELEFONO, FILA)
            personas._borrar_mensajes({"telefono": "", "bsuid": BSUID}, [])
            self.natalia.fallas = "caida"
            personas.medir_atado_al_telefono(TELEFONO, FILA)
            personas._borrar_mensajes({"telefono": "", "bsuid": BSUID}, [])
        for llamada in nc.call_args_list:
            self.assertNotIn(TABLA_CONVERSACIONES, str(llamada))
            self.assertNotIn("conversaciones", str(llamada))


if __name__ == "__main__":
    unittest.main()
