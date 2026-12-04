# -*- coding: utf-8 -*-
"""La pieza 2 del equipo en Personas (`tools/equipo_copia.py`): la decisión de cada miembro de `tecnicos` y el modo que solo cuenta.

Datos inventados (teléfonos 809-555-xxxx, nombres de prueba). Sin red: el modo que cuenta se corre con `base.nc_list_all` y el GET
de metadatos sustituidos; cualquier escritura en el camino de contar falla la prueba.

  K1  teléfono que coincide con UNA ficha → «marcar» con el Id de esa ficha.
  K2  teléfono sin coincidencia y sin ficha de mismo nombre → «nueva».
  K3  teléfono que coincide con DOS fichas → «dudosa», sin Id.
  K4  teléfono sin coincidencia, pero hay una ficha con el mismo nombre exacto → «dudosa» (no se crea otra).
  K5  sin teléfono: nombre exacto de una sola ficha → «marcar»; con otra mayúscula → «nueva» (la comparación es exacta).
  K6  sin teléfono y dos fichas con ese nombre → «dudosa».
  K7  `rol` que no es admin ni tecnico, o vacío → «dudosa» (aunque el teléfono sea único).
  K8  dos miembros que caen en el mismo número (un formato con guiones y otro sin ellos) → los dos «dudosa», sin Id: no se juntan.
  K9  una ficha unida (`unida_a`) o guardada aparte (`quitada_el`) no cuenta como candidata.
  K10 `columnas_que_faltan`: las cuatro cuando no hay ninguna; ninguna cuando están las cuatro; solo la que falta.
  K11 el modo que cuenta no escribe: ni `base.nc` con método distinto de GET, ni `equipo_columnas._pedir` POST, ni `escribir`.
  K12 el .txt de conteo no trae nombres, teléfonos ni chats de prueba.
  K13 mapa de puestos: admin → administrativo, tecnico → tecnico (y las cuatro columnas de la marca salen de `base.EQUIPO_COLUMNAS`).
"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "tools"))

import base  # noqa: E402
import equipo_columnas  # noqa: E402
import equipo_copia as ec  # noqa: E402


def _ficha(id_, nombre, telefono=None, **extra):
    f = {"Id": id_, "nombre": nombre, "telefono": telefono, "telefono_2": None}
    f.update(extra)
    return f


def _tec(id_, nombre, rol="tecnico", telefono=None, activo=True, chat_id=None):
    return {"Id": id_, "nombre": nombre, "rol": rol, "telefono": telefono, "activo": activo, "chat_id": chat_id}


class TestDecision(unittest.TestCase):

    def test_K1_telefono_unico_marca_la_ficha(self):
        filas = ec.clasificar([_tec(1, "Ana Prueba", telefono="809-555-0101")], [_ficha(10, "Otro Nombre", "8095550101")])
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("marcar", 10))

    def test_K2_telefono_sin_coincidencia_es_nueva(self):
        filas = ec.clasificar([_tec(2, "Beto Prueba", telefono="8095550202")], [_ficha(11, "Carla", "8095550303")])
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("nueva", None))

    def test_K3_dos_fichas_con_el_mismo_telefono_es_dudosa(self):
        fichas = [_ficha(12, "Dani", "8095550404"), _ficha(13, "Dani dos", "8095550404")]
        filas = ec.clasificar([_tec(3, "Dani Prueba", telefono="8095550404")], fichas)
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("dudosa", None))

    def test_K4_telefono_sin_coincidencia_con_nombre_igual_es_dudosa(self):
        filas = ec.clasificar([_tec(4, "Elena Prueba", telefono="8095550505")], [_ficha(14, "Elena Prueba", "8095550606")])
        self.assertEqual(filas[0]["accion"], "dudosa")

    def test_K5_sin_telefono_nombre_exacto_marca_y_otra_mayuscula_es_nueva(self):
        fichas = [_ficha(15, "Fausto Prueba")]
        filas = ec.clasificar([_tec(5, "Fausto Prueba", telefono=None), _tec(6, "FAUSTO PRUEBA", telefono=None)], fichas)
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("marcar", 15))
        self.assertEqual(filas[1]["accion"], "nueva")

    def test_K6_sin_telefono_dos_fichas_con_ese_nombre_es_dudosa(self):
        fichas = [_ficha(16, "Gabi Prueba"), _ficha(17, "Gabi Prueba")]
        filas = ec.clasificar([_tec(7, "Gabi Prueba")], fichas)
        self.assertEqual(filas[0]["accion"], "dudosa")

    def test_K7_rol_raro_o_vacio_es_dudosa(self):
        filas = ec.clasificar([_tec(8, "Hugo", rol="jefe", telefono="8095550707"), _tec(9, "Ivo", rol="", telefono="8095550808")],
                              [_ficha(18, "Hugo", "8095550707"), _ficha(19, "Ivo", "8095550808")])
        self.assertEqual([f["accion"] for f in filas], ["dudosa", "dudosa"])
        self.assertIsNone(filas[0]["puesto"])

    def test_K8_dos_miembros_con_el_mismo_numero_no_se_juntan(self):
        tecnicos = [_tec(10, "Jota", telefono="809-555-0909"), _tec(11, "Karla", telefono="8095550909")]
        filas = ec.clasificar(tecnicos, [_ficha(20, "Jota", "8095550909")])
        self.assertEqual([f["accion"] for f in filas], ["dudosa", "dudosa"])
        self.assertEqual([f["ficha_id"] for f in filas], [None, None])

    def test_K9_ficha_unida_o_quitada_no_cuenta(self):
        fichas = [_ficha(21, "Lara", "8095551010", unida_a=99), _ficha(22, "Mario", "8095551111", quitada_el="2026-11-01")]
        filas = ec.clasificar([_tec(12, "Lara", telefono="8095551010"), _tec(13, "Mario", telefono="8095551111")], fichas)
        self.assertEqual([f["accion"] for f in filas], ["nueva", "nueva"])

    def test_K10_columnas_que_faltan(self):
        titulos = list(base.EQUIPO_COLUMNAS.values())
        self.assertEqual(ec.columnas_que_faltan(set()), titulos)
        self.assertEqual(ec.columnas_que_faltan(set(titulos)), [])
        self.assertEqual(ec.columnas_que_faltan(set(titulos[1:])), [titulos[0]])

    def test_K13_puestos(self):
        filas = ec.clasificar([_tec(14, "Nela", rol="admin", telefono="8095551212"), _tec(15, "Omar", rol="tecnico", telefono="8095551313")],
                              [])
        self.assertEqual([f["puesto"] for f in filas], ["administrativo", "tecnico"])
        self.assertEqual(sorted(base.EQUIPO_COLUMNAS), ["activo", "chat", "marca", "puesto"])


class TestModoQueCuenta(unittest.TestCase):

    def _correr(self, tecnicos, fichas, pedidos):
        def no_get(metodo, ruta, cuerpo=None):
            pedidos.append((metodo, ruta))
            raise AssertionError("el modo que cuenta escribió: %s %s" % (metodo, ruta))
        fd, salida = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        self.addCleanup(os.unlink, salida)
        with mock.patch.object(base, "nc_list_all", side_effect=lambda tabla, query=None: tecnicos if tabla == ec.TECNICOS_TABLA else fichas), \
                mock.patch.object(base, "nc", side_effect=no_get), \
                mock.patch.object(equipo_columnas, "_pedir", side_effect=no_get), \
                mock.patch.object(equipo_columnas, "_columnas_actuales", return_value={}), \
                mock.patch.object(ec, "escribir", side_effect=AssertionError("escribir sin --de-verdad")):
            with redirect_stdout(io.StringIO()):
                rc = ec.main(["--salida", salida])
        with open(salida, encoding="utf-8") as f:
            return rc, f.read()

    def test_K11_y_K12_no_escribe_y_el_txt_no_trae_datos(self):
        tecnicos = [_tec(31, "Nombre Prueba Uno", telefono="809-555-7001", chat_id="77001"),
                    _tec(32, "Nombre Prueba Dos", rol="admin", telefono="8095557002", activo=False)]
        fichas = [_ficha(41, "Nombre Prueba Uno", "8095557001")]
        pedidos = []
        rc, txt = self._correr(tecnicos, fichas, pedidos)
        self.assertEqual(rc, 0)
        self.assertEqual(pedidos, [])
        self.assertIn("marcar: 1", txt)
        self.assertIn("nueva: 1", txt)
        for dato in ("Nombre Prueba", "809-555", "8095557", "77001"):
            self.assertNotIn(dato, txt)


class TestEscribirNoTocaLasDudosas(unittest.TestCase):
    """K14: el modo de escribir (no se corre en esta pieza) no toca una fila «dudosa»: ni crea su ficha ni la marca."""

    def test_K14_dudosa_no_se_crea_ni_se_marca(self):
        tecnicos = [_tec(51, "Pedro Prueba", telefono="8095558001"), _tec(52, "Quique Prueba", rol="jefe", telefono="8095558002"),
                    _tec(53, "Rosa Prueba", telefono="8095558003")]
        fichas = [_ficha(61, "Pedro Prueba", "8095558001")]
        filas = ec.clasificar(tecnicos, fichas)
        self.assertEqual([f["accion"] for f in filas], ["marcar", "dudosa", "nueva"])
        nc_pedidos, recibidos = [], []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(equipo_columnas, "main", return_value=0), \
                mock.patch.object(ec.personas, "recibir",
                                  side_effect=lambda dato: recibidos.append(dato) or {"estado": "aplicado", "ficha_id": 70}), \
                mock.patch.object(base, "nc", side_effect=lambda m, r, body=None, query=None: nc_pedidos.append((m, body))):
            with redirect_stdout(io.StringIO()):
                rc = ec.escribir(filas, tecnicos, os.path.join(tmp, "eq.json"))
        self.assertEqual(rc, 0)
        self.assertEqual(len(recibidos), 1)                       # solo la «nueva» pasa por la puerta
        self.assertEqual(recibidos[0]["nombre"], "Rosa Prueba")
        self.assertEqual([b[0]["Id"] for m, b in nc_pedidos], [61, 70])   # la marcada y la nueva, nunca la dudosa (52)


if __name__ == "__main__":
    unittest.main()
