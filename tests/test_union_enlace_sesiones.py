# -*- coding: utf-8 -*-
"""P5 (`disenos/cerrar-nocodb`): el enlace persona↔sesión (`_nc_m2m_sesiones_personas`, `L_MUSICOS` en NocoDB) se lee y se escribe en
Postgres, no por la API de NocoDB. Al unir, el enlace de cada sesión pasa de la ficha que sobra a la que queda; al deshacer, vuelve.
  E1  unir mueve el enlace de la sesión al puente de Postgres: la que queda la tiene y la que sobra no.
  E2  una sesión que ya estaba en la que queda no se duplica (un solo par por persona y sesión).
  E3  deshacer deja el puente como estaba antes de unir.
  E4  base caída: la unión no escribe nada en el puente (502, y el puente queda igual).
  E5  dos a la vez: el mismo enlace 20 veces a la vez deja una sola fila.
  E6  ningún enlace de sesiones sale por NocoDB: el estado del doble de sus enlaces no cambia al unir.
Mutación (a mano, ver las notas): ligar sin escribir la fila del puente pone E1 en rojo.
"""
import json
import sys
import threading
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import base  # noqa: E402
import personas_portal_escritura  # noqa: E402
import pg_prueba  # noqa: E402
import test_calcular_grupo_f as f  # noqa: E402

PERSONA_QUEDA, PERSONA_SOBRA, SESION = 11, 12, 3


def _cuerpo(clave):
    return json.dumps({"otra": PERSONA_SOBRA, "clave": clave, "resoluciones": {}}).encode()


class UnionEnlaceSesiones(unittest.TestCase):
    def test_E1_unir_mueve_el_enlace_al_puente(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        with f.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}) as c:
            codigo, datos = personas_portal_escritura.responder("unir", f.RUTA, (str(PERSONA_QUEDA),), _cuerpo("p5-e1-0001"), f.QUIEN)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION)])

    def test_E2_una_sesion_que_ya_estaba_no_se_duplica(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        enlaces = {(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_QUEDA): [SESION],
                   (base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}
        with f.Corrida(enlaces=enlaces) as c:
            codigo, datos = personas_portal_escritura.responder("unir", f.RUTA, (str(PERSONA_QUEDA),), _cuerpo("p5-e2-0001"), f.QUIEN)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION)])

    def test_E3_deshacer_deja_el_puente_como_estaba(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        enlaces = {(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}
        with f.Corrida(enlaces=enlaces) as c:
            codigo, datos = personas_portal_escritura.responder("unir", f.RUTA, (str(PERSONA_QUEDA),), _cuerpo("p5-e3-0001"), f.QUIEN)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION)])
            codigo, datos = personas_portal_escritura.responder(
                "deshacer", f.RUTA + "/deshacer", (str(PERSONA_QUEDA),),
                json.dumps({"union": datos["union_id"], "sobra": PERSONA_SOBRA}).encode(), f.QUIEN)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])

    def test_E4_base_caida_no_escribe_el_puente(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        with f.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}, caidas=("GET",)) as c:
            codigo, datos = personas_portal_escritura.responder("unir", f.RUTA, (str(PERSONA_QUEDA),), _cuerpo("p5-e4-0001"), f.QUIEN)
            self.assertNotEqual(codigo, 200, datos)
        self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])

    def test_E5_dos_a_la_vez_deja_una_fila(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        with f.Corrida():
            errores = []

            def ligar():
                try:
                    base.escribir_enlace_sesion(True, PERSONA_QUEDA, SESION)
                except Exception as e:  # noqa: BLE001
                    errores.append(e)

            hilos = [threading.Thread(target=ligar) for _ in range(20)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            self.assertEqual(errores, [])
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION)])

    def test_E6_los_enlaces_de_sesiones_no_pasan_por_nocodb(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        enlaces = {(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}
        with f.Corrida(enlaces=enlaces) as c:
            personas_portal_escritura.responder("unir", f.RUTA, (str(PERSONA_QUEDA),), _cuerpo("p5-e6-0001"), f.QUIEN)
            self.assertEqual(c.doble.enlaces.get((base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA)), {SESION})
            self.assertFalse(c.doble.enlaces.get((base.T_SESIONES, base.L_MUSICOS, SESION)))


if __name__ == "__main__":
    unittest.main()
