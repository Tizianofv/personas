# -*- coding: utf-8 -*-
"""El enlace persona↔sesión (`_nc_m2m_sesiones_personas`) es de Sesiones: Personas lo lee de Postgres y, al unir y al deshacer, le pide
ligar y desligar (`POST /api/asistencias/enlaces`). Aquí contra el doble de Sesiones, que corre siempre; contra la puerta de verdad,
`test_enlaces_puerta_real`.
  E1  unir mueve el enlace de la sesión: la que queda la tiene y la que sobra no, con UN pedido a Sesiones.
  E2  una sesión que ya estaba en la que queda no se duplica.
  E3  deshacer deja el enlace como estaba antes de unir.
  E4  Sesiones no guarda (503): la unión no se da por hecha y el enlace queda igual; «Terminar la unión» la termina.
  E5  la misma unión 20 veces a la vez: todas contestan unida y queda una sola fila.
  E6  sin la puerta (404 sin listas): no se da por hecha y no se repite en bucle.
  E7  una sesión que ya no existe no traba ni pierde su enlace, al unir y al deshacer, y la respuesta la dice.
  E8  una ficha que Sesiones dice que no existe: se para y se dice.
  E9  un 200 que no dice `ok` no es «quedó».
  E10 ningún SQL del programa escribe el enlace.
  E11 sin sesiones en el plan no se llama a la puerta.
"""
import json
import re
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asistencias_sesiones  # noqa: E402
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

    def _corrida(self, sesiones=(SESION,), **kw):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        return f.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): list(sesiones)},
                         tablas={base.T_ASISTENCIAS: []}, **kw)

    def _unir(self, clave="p5-union-0001"):
        return personas_portal_escritura.responder("unir", f.RUTA, (str(PERSONA_QUEDA),), _cuerpo(clave), f.QUIEN)

    def _pedidos_de_enlaces(self, c):
        return [r for r in c.doble.pedidos if r.get("origen") == "puente"]

    def test_E4_sesiones_no_guarda_no_se_da_por_hecha_y_se_termina_despues(self):
        with self._corrida() as c:
            c.sesiones.falla_enlaces = ["ligar", 1, 0]
            codigo, datos = self._unir()
            self.assertEqual((codigo, datos["ok"], datos["sin_confirmar"]), (502, False, True), datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])
            self.assertEqual([u["estado"] for u in c.doble.tablas[f.T_U]], ["en_curso"])
            codigo, datos = personas_portal_escritura.responder("continuar", f.RUTA + "/continuar", (str(PERSONA_QUEDA),), b"{}", f.QUIEN)
            self.assertEqual((codigo, datos.get("estado")), (200, "unida"), datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION)])

    def test_E5_veinte_a_la_vez_deja_una_fila(self):
        with self._corrida() as c:
            salidas = []
            hilos = [threading.Thread(target=lambda: salidas.append(self._unir())) for _ in range(20)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            self.assertEqual([(x, d.get("estado")) for x, d in salidas], [(200, "unida")] * 20)
            self.assertEqual(len(c.doble.tablas[f.T_U]), 1)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION)])

    def test_E6_sin_la_puerta_no_se_da_por_hecha(self):
        with self._corrida() as c:
            c.sesiones.sin_puerta_de_enlaces = True
            codigo, datos = self._unir()
            self.assertEqual((codigo, datos["sin_confirmar"]), (502, True), datos)
            self.assertEqual(c.sesiones.peticiones.count("POST"), 1)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])

    def test_E7_una_sesion_que_ya_no_existe_no_traba_ni_se_pierde(self):
        muerta = 999
        with self._corrida((SESION, muerta)) as c:
            c.sesiones.sesiones_muertas = {muerta}
            codigo, datos = self._unir()
            self.assertEqual((codigo, datos.get("estado"), datos.get("sesiones_que_no_existen")), (200, "unida", [muerta]), datos)
            self.assertEqual(datos["movido"]["sesiones"], 1)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION), (PERSONA_SOBRA, muerta)])
            codigo, datos = personas_portal_escritura.responder(
                "deshacer", f.RUTA + "/deshacer", (str(PERSONA_QUEDA),), b"{}", f.QUIEN)
            self.assertEqual((codigo, datos.get("estado"), datos.get("sesiones_que_no_existen")), (200, "deshecha", [muerta]), datos)
            self.assertEqual(datos["devuelto"]["sesiones"], 1)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION), (PERSONA_SOBRA, muerta)])

    def test_E8_una_ficha_que_no_existe_para_y_lo_dice(self):
        with self._corrida() as c:
            c.sesiones.personas_que_no_existen = {PERSONA_QUEDA}
            codigo, datos = self._unir()
            self.assertEqual((codigo, datos["motivo"], datos["puede_terminar"]), (409, "ficha_no_existe_en_sesiones", False), datos)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])

    def test_E9_un_200_sin_ok_no_es_quedo(self):
        with mock.patch.object(asistencias_sesiones, "_pedir", return_value=(200, {"ligados": 1})):
            with self.assertRaises(asistencias_sesiones.SesionesNoContesto):
                asistencias_sesiones.cambiar_enlaces([("ligar", PERSONA_QUEDA, SESION)])

    def test_E10_el_programa_no_escribe_el_enlace(self):
        import ast
        escribe = re.compile(r"\b(INSERT|UPDATE|DELETE|TRUNCATE)\b")
        archivos = sorted(RAIZ.glob("*.py")) + sorted((RAIZ / "tools").glob("*.py"))
        self.assertIn(RAIZ / "base.py", archivos)
        for archivo in archivos:
            arbol = ast.parse(archivo.read_text(encoding="utf-8"))
            for fn in ast.walk(arbol):
                if not isinstance(fn, (ast.FunctionDef, ast.Module)):
                    continue
                nodos = list(ast.walk(fn)) if isinstance(fn, ast.FunctionDef) else []
                nombra = any(getattr(n, "id", getattr(n, "attr", None)) in ("PUENTE_SESIONES", "_puente_sesiones_sql") for n in nodos) \
                    or any(isinstance(n, ast.Constant) and isinstance(n.value, str) and "FROM _nc_m2m_sesiones" in n.value for n in nodos)
                if nombra:
                    textos = [n.value for n in nodos if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                    cuerpo = [x for x in textos if x != ast.get_docstring(fn, clean=False)]
                    self.assertFalse([x for x in cuerpo if escribe.search(x)], "%s: %s escribe el enlace" % (archivo.name, fn.name))
            for n in ast.walk(arbol):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and "_nc_m2m_sesiones_personas" in n.value:
                    self.assertIsNone(re.search(r"\b(INSERT INTO|UPDATE|DELETE FROM|TRUNCATE)\s+\S*_nc_m2m_sesiones", n.value), archivo.name)

    def test_E11_sin_sesiones_no_se_llama_a_la_puerta(self):
        with self._corrida(()) as c:
            codigo, datos = self._unir()
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(c.sesiones.peticiones.count("POST"), 0)


if __name__ == "__main__":
    unittest.main()
