# -*- coding: utf-8 -*-
"""E25a de `disenos/correos-de-clientes-flujo/CONSTRUIR-PRECISO-2.md`: la lista de Personas lleva `es_cliente`, contra Postgres de verdad (`pg_prueba`).

`es_cliente` es «si», «no» o vacío (E1, `tools/columnas_correo.sql`). La lista (`PORTAL_LISTA_CAMPOS`) es la que leen la audiencia de
Mercadeo, su lista de Personas y la lectura con-actividad (la de Mercadeo para flujos y turnos). Estas pruebas miran lo que sale por cada una.

  E25a-1  la lista de Personas (`portal_personas_pagina`) trae `es_cliente` en cada fila, con «no», «si» y vacío tal como están.
  E25a-2  la audiencia (`personas_mercadeo_lista.audiencia`) trae `es_cliente` en cada fila.
  E25a-3  con-actividad (`personas_lectura.con_actividad`) trae `es_cliente` en cada fila.
  E25a-4  la lista entera (`portal_personas_todas`, la que usan bandeja, nombres y Por resolver) trae `es_cliente`.
  E25a-5  `es_cliente` está en la lista de campos que se piden (`PORTAL_LISTA_CAMPOS`); la lectura de abajo lo trae.
"""
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas  # noqa: E402
import personas_lectura  # noqa: E402
import personas_mercadeo_lista  # noqa: E402
import pg_prueba  # noqa: E402

FILAS = [
    dict(Id=1, nombre="Ana Prueba", telefono="8095550001", es_cliente="no", caras="", equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
    dict(Id=2, nombre="Beto Prueba", telefono="8095550002", es_cliente="si", caras="", equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
    dict(Id=3, nombre="Cata Prueba", telefono="8095550003", es_cliente="", caras="", equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
]


class _Base(unittest.TestCase):
    def setUp(self):
        self._viejo = os.environ.get("DATABASE_URL")
        url = pg_prueba.url()
        if url is None:
            self.fail("sin Postgres de prueba: " + pg_prueba.motivo())
        os.environ["DATABASE_URL"] = url
        base._pg_hilo.conn = None
        pg_prueba.STORE.reiniciar([dict(f) for f in FILAS])
        base.estrenar_la_cuenta_de_escrituras()
        personas.invalidate_portal_personas()

    def tearDown(self):
        personas.invalidate_portal_personas()
        base._pg_cortar_conexion()
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def _por_id(self, filas):
        return {f["Id"]: f for f in filas}

    def _comprobar_es_cliente(self, filas):
        porid = self._por_id(filas)
        self.assertEqual(set(porid), {1, 2, 3}, "salen las tres fichas")
        for pid, esperado in ((1, "no"), (2, "si"), (3, "")):
            self.assertIn("es_cliente", porid[pid], "la fila %s no trae es_cliente" % pid)
            self.assertEqual(porid[pid]["es_cliente"] or "", esperado)


class TestListaDePersonas(_Base):
    def test_E25a_1_pagina_trae_es_cliente_con_sus_tres_valores(self):
        pagina = personas.portal_personas_pagina("", "asc", 0, 50, None, personas.PORTAL_ORDEN_POR_OMISION)
        self._comprobar_es_cliente(pagina["filas"])

    def test_E25a_2_audiencia_trae_es_cliente(self):
        filas = personas_mercadeo_lista.audiencia("Prueba", "telefono")
        self._comprobar_es_cliente(filas)

    def test_E25a_3_con_actividad_trae_es_cliente(self):
        status, cuerpo = personas_lectura.con_actividad(None, {})
        self.assertEqual(status, 200)
        self._comprobar_es_cliente([f["publica"] for f in cuerpo["filas"]])

    def test_E25a_4_lista_entera_trae_es_cliente(self):
        filas = [p["publica"] for p in personas.portal_personas_todas()]
        self._comprobar_es_cliente(filas)

    def test_E25a_5_es_cliente_esta_en_la_lista_de_campos(self):
        self.assertIn("es_cliente", personas.PORTAL_LISTA_CAMPOS)


if __name__ == "__main__":
    unittest.main()
