# -*- coding: utf-8 -*-
"""Las fichas se leen de una sola consulta, y por número o teléfono se traen enteras solo las pedidas.

Postgres de prueba, sin dobles de la lectura: se cuentan las sentencias que el programa le manda a la tabla. Datos inventados.

  U1  la lista entera (más de 200 fichas) sale con UNA sentencia, sin contar aparte, en orden de `Id`, por los tres recorridos.
  U2  por número: una sentencia que trae solo esas filas; un número que no es de nadie (o no cabe en la columna) no sale.
  U3  la ficha unida se sigue hasta donde quedó, igual que leyendo la tabla entera.
  U4  por teléfono, escrito de varias formas: solo esas fichas se leen enteras.
  U5  una ficha que cambia entre ver de quién es el teléfono y leerla entera: manda lo último leído.
  U6  con la base caída: 502, nunca una lista vacía.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas  # noqa: E402
import personas_lectura  # noqa: E402
import personas_servicio_rutas as rutas  # noqa: E402
import pg_prueba  # noqa: E402

CUANTAS = 450
# (Id, casillas). Lo que no se dice queda como ficha corriente, sin teléfono.
ESPECIALES = {
    3: {"telefono": "8095550001"},
    4: {"telefono": "+1 (809) 555-0001"},
    5: {"telefono": "1-809-555-0001"},
    6: {"telefono": "809.555.0001"},                      # con puntos no es un teléfono para Personas
    7: {"telefono": "8095550001", "quitada_el": "2026-12-01"},
    8: {"telefono_2": "8095550001"},                      # `identidad` mira solo la primera casilla
    9: {"telefono": "8095550001", "unida_a": 3},
    20: {"unida_a": 21}, 21: {"unida_a": 22}, 22: {"nombre": "Queda"},
    30: {"unida_a": 31}, 31: {"quitada_el": "2026-12-01"},
    40: {"unida_a": 41}, 41: {"unida_a": 40},             # vuelta sin salida
    50: {"unida_a": 99999},                               # apunta a ninguna
    60: {"quitada_el": "2026-12-01", "unida_a": 22},
}
ESPECIALES.update({i: {"unida_a": i + 1} for i in range(100, 112)})     # cadena de 12 saltos
TELEFONOS = ("8095550001", "18095550001", "+1 809 555 0001", "(809) 555-0001", "1-809-555-0001")


def _filas():
    return [dict({"Id": i, "nombre": "Prueba %d" % i}, **ESPECIALES.get(i, {})) for i in range(1, CUANTAS + 1)]


class UnaConsulta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = pg_prueba.url()
        if not url:
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.url = url
        pg_prueba.STORE.reiniciar(_filas())

    @classmethod
    def tearDownClass(cls):
        pg_prueba.STORE.olvidar()

    def setUp(self):
        self._entorno = mock.patch.dict(os.environ, {"DATABASE_URL": self.url})
        self._entorno.start()
        self.addCleanup(self._entorno.stop)
        base._pg_cortar_conexion()
        base._pg_meta["columnas"] = None
        self.addCleanup(base._pg_cortar_conexion)
        base._pg_columnas()                                    # la forma de la tabla se lee antes de contar
        self.sentencias = []                                   # (texto, filas) de cada sentencia sobre la tabla de fichas
        import psycopg
        original, anotadas = psycopg.Cursor.execute, self.sentencias

        def execute(cur, consulta, *a, **k):
            salida = original(cur, consulta, *a, **k)
            texto = consulta if isinstance(consulta, str) else consulta.as_string(cur)
            if '."personas"' in texto:
                anotadas.append((texto, cur.rowcount))
            return salida
        parche = mock.patch.object(psycopg.Cursor, "execute", execute)
        parche.start()
        self.addCleanup(parche.stop)

    def _de(self, funcion, cuerpo):
        del self.sentencias[:]
        codigo, salida = funcion(base, cuerpo)
        self.assertEqual(codigo, 200, salida)
        return salida

    def test_U1_la_lista_entera_es_una_sola_sentencia(self):
        fichas = self._de(personas_lectura.fichas, {})
        self.assertEqual([f["Id"] for f in fichas], list(range(1, CUANTAS + 1)))
        self.assertEqual([n for _, n in self.sentencias], [CUANTAS])
        self.assertNotIn("count(*)", self.sentencias[0][0])
        for recorrido in (personas._portal_leer_todas, lambda: base.nc_list_all(base.T_PERSONAS, {"fields": "Id,credito"})):
            del self.sentencias[:]
            self.assertGreater(len(recorrido()), 200)
            self.assertEqual(len(self.sentencias), 1, self.sentencias)

    def test_U1_las_demas_tablas_siguen_por_paginas(self):
        self.assertEqual(base.limite_de_pagina(base.T_BANDEJA_PERSONAS), 200)
        self.assertGreater(base.limite_de_pagina(base.T_PERSONAS), 10 ** 6)

    def test_U2_por_numero_solo_esas_filas(self):
        fichas = self._de(personas_lectura.fichas, {"ids": [300, 7, 9, 5000, 10 ** 30]})
        self.assertEqual([f["Id"] for f in fichas], [7, 9, 300])
        self.assertEqual([n for _, n in self.sentencias], [3])
        textos = self._de(rutas.texto_por_id, {"ids": [300, 7, 9, 2]})["personas"]
        self.assertEqual([p["id"] for p in textos], [300, 2])
        self.assertEqual([n for _, n in self.sentencias], [4])
        self.assertEqual(self._de(personas_lectura.fichas, {"ids": []}), [])
        self.assertEqual([n for _, n in self.sentencias], [0])
        self.assertEqual(self._de(personas_lectura.fichas, {"ids": [10 ** 30]}), [])

    def test_U3_la_unida_se_sigue_como_leyendo_todo(self):
        todo = {f["Id"]: f for f in personas._anotaciones_leer_tabla(base.T_PERSONAS)}
        for pedidos in [[i] for i in (1, 7, 9, 20, 21, 30, 40, 41, 50, 60, 100, 101, 102, 112, 5000)] + [[20, 100, 40, 3, 101]]:
            esperado = [rutas._dato_para_pedido(i, todo) for i in pedidos]
            self.assertEqual(self._de(rutas.nombres_por_id, {"ids": pedidos})["personas"], esperado, pedidos)
            self.assertTrue(all(n <= len(pedidos) for _, n in self.sentencias), self.sentencias)
        self._de(rutas.nombres_por_id, {"ids": [1, 2, 3]})
        self.assertEqual([n for _, n in self.sentencias], [3])

    def test_U3_reconocimiento_trae_las_unidas(self):
        salida = self._de(lambda s, c: rutas.nombres_por_id(s, c, con_unidas=True), {"ids": [22, 3, 7, 1]})["personas"]
        self.assertEqual([p.get("unidas") for p in salida], [[20, 21], [9], None, []])

    def test_U4_el_telefono_escrito_de_varias_formas(self):
        for telefono in TELEFONOS:
            salida = self._de(personas_lectura.identidad, {"identidad": telefono})
            self.assertEqual([f["Id"] for f in salida["fichas"]], [3, 4, 5, 9], telefono)
            self.assertEqual([n for _, n in self.sentencias], [CUANTAS, 4])
            self.assertNotIn("credito", self.sentencias[0][0])
        self.assertEqual(self._de(personas_lectura.identidad, {"identidad": "8095550999"})["fichas"], [])
        self.assertEqual(len(self.sentencias), 1)

    def test_U5_la_ficha_que_cambia_entre_las_dos_lecturas(self):
        original = personas.fichas_por_numero

        def cambia_y_lee(ids, campos=None):
            pg_prueba.STORE._escribir_campo(4, "telefono", "8095550002")
            pg_prueba.STORE._escribir_campo(5, "quitada_el", "2026-12-25")
            return original(ids, campos)
        try:
            with mock.patch.object(personas, "fichas_por_numero", cambia_y_lee):
                salida = self._de(personas_lectura.identidad, {"identidad": "8095550001"})
            self.assertEqual([f["Id"] for f in salida["fichas"]], [3, 9])
        finally:
            pg_prueba.STORE._escribir_campo(4, "telefono", ESPECIALES[4]["telefono"])
            pg_prueba.STORE._escribir_campo(5, "quitada_el", None)

    def test_U6_base_caida(self):
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        base._pg_cortar_conexion()
        for funcion, cuerpo in ((personas_lectura.fichas, {}), (personas_lectura.fichas, {"ids": [1]}),
                                (personas_lectura.fichas, {"ids": []}), (personas_lectura.identidad, {"identidad": "8095550001"}),
                                (rutas.texto_por_id, {"ids": [1]}), (rutas.nombres_por_id, {"ids": [1]})):
            self.assertEqual(funcion(base, cuerpo)[0], 502, (funcion.__name__, cuerpo))


if __name__ == "__main__":
    unittest.main()
