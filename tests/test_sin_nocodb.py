# -*- coding: utf-8 -*-
"""Personas sin NocoDB y sin la lista vieja de «proyectos».

  N1  ningún módulo del programa ni guion de `tools/` que corre sobre Personas lee una variable `NOCODB_*`.
  N2  `nc()` no abre ninguna conexión por HTTP: lo que no atiende la puerta de Postgres levanta.
  N3  una unión cuyo plan guardado trae «proyectos» (hecha antes de este cambio) se deshace; a medias, se termina.
  N4  ni la pantalla ni las respuestas de revisar, unir y deshacer nombran proyectos.
"""
import json
import os
import re
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import base  # noqa: E402
import test_ficha_union_pg as fu  # noqa: E402  (la corrida de la unión y sus pedidos; sus pruebas no se repiten aquí)

# Los generadores corren la App de registro (otro programa) contra el doble: las variables que ponen son de la App.
DE_LA_APP = re.compile(r"generar_.*\.py\Z")


class SinVariables(unittest.TestCase):
    def test_N1_nadie_lee_variables_de_nocodb(self):
        leen = re.compile(r"(environ|getenv)[^\n]*NOCODB_")
        archivos = list(RAIZ.glob("*.py")) + [p for p in (RAIZ / "tools").glob("*.py") if not DE_LA_APP.match(p.name)]
        self.assertEqual([p.name for p in archivos if leen.search(p.read_text(encoding="utf-8"))], [])
        self.assertFalse(hasattr(base, "NOCODB_BASE") or hasattr(base, "NOCODB_TOKEN") or hasattr(base, "_nc_directo"))

    def test_N2_nc_no_abre_ninguna_conexion(self):
        def red(*a, **k):
            raise AssertionError("nc() abrió una conexión")
        with mock.patch.object(socket.socket, "connect", red), mock.patch.object(socket, "create_connection", red):
            for metodo, ruta in (("GET", "/api/v2/tables/%s/records" % base.T_SESIONES),
                                 ("GET", "/api/v2/tables/%s/links/x/records/1" % base.T_PERSONAS),
                                 ("POST", "/api/v2/tables/%s/records" % base.T_PERSONAS),
                                 ("PATCH", "/api/v2/tables/%s/records" % base.T_ASISTENCIAS),
                                 ("GET", "/api/v2/meta/tables/%s" % base.T_PERSONAS)):
                with self.subTest(metodo=metodo, ruta=ruta), self.assertRaises(base.ErrorDeNocodb) as e:
                    base.nc(metodo, ruta)
                self.assertEqual(e.exception.status, 400)


def _ponerle_proyectos():
    """La fila de la unión como la dejaba la versión anterior: con «proyectos» en el plan."""
    ruta = "/api/v2/tables/%s/records" % base.T_UNIONES_PERSONAS
    u = base.nc("GET", ruta)["list"][-1]
    plan = json.loads(u["plan"])
    plan["proyectos"] = [{"id": 7, "accion": "mover"}]
    base.nc("PATCH", ruta, body={"Id": u["Id"], "plan": json.dumps(plan)})
    return json.loads(base.nc("GET", ruta)["list"][-1]["plan"])


def _sin_firma(filas):
    """Las fichas sin `updated_by`: escribirlas deja quién escribió, y eso no es lo que deshacer devuelve."""
    return [{k: v for k, v in f.items() if k != "updated_by"} for f in filas]


class PlanViejo(unittest.TestCase):
    def test_N3_deshacer_una_union_con_plan_viejo(self):
        with fu.corrida():
            antes = fu.tabla_entera()
            for revisado in (fu.personas.revisar_union(fu.FICHA, fu.OTRA), fu.personas.revisar_borrado(fu.FICHA)):
                self.assertEqual(revisado[0], 200, revisado)
                self.assertNotIn("proyect", json.dumps(revisado[1]))
            codigo, datos = fu.unir()
            self.assertEqual(codigo, 200, datos)
            self.assertNotIn("proyect", json.dumps(datos))
            guardado = base.nc("GET", "/api/v2/tables/%s/records" % base.T_UNIONES_PERSONAS)["list"][-1]["plan"]
            self.assertNotIn("proyectos", json.loads(guardado))
            self.assertIn("proyectos", _ponerle_proyectos())
            codigo, datos = fu.deshacer()
            self.assertEqual((codigo, datos.get("estado")), (200, "deshecha"), datos)
            self.assertNotIn("proyect", json.dumps(datos))
            self.assertEqual(_sin_firma(fu.tabla_entera()), _sin_firma(antes))

    def test_N3_terminar_una_union_a_medias_con_plan_viejo(self):
        with fu.corrida():
            antes = fu.tabla_entera()
            fu.pg_prueba.caida_de_escrituras(True)
            try:
                fu.unir()
            finally:
                fu.pg_prueba.caida_de_escrituras(False)
            self.assertIn("proyectos", _ponerle_proyectos())
            codigo, datos = fu.continuar()
            self.assertEqual((codigo, datos.get("estado")), (200, "unida"), datos)
            codigo, datos = fu.deshacer()
            self.assertEqual((codigo, datos.get("estado")), (200, "deshecha"), datos)
            self.assertEqual(_sin_firma(fu.tabla_entera()), _sin_firma(antes))


class SinTextos(unittest.TestCase):
    def test_N4_la_pantalla_no_nombra_proyectos(self):
        for p in (RAIZ / "pagina").iterdir():
            self.assertNotIn(b"proyect", p.read_bytes().lower(), p.name)      # en bytes: en `pagina/` también está el logo


if __name__ == "__main__":
    unittest.main()
