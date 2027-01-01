# -*- coding: utf-8 -*-
"""LO QUE MERCADEO Y COMPRAS LE PIDEN A PERSONAS: las mismas filas, el mismo pedido, la respuesta fijada en la foto.

Arranca `servidor.py` contra Postgres de prueba. Datos inventados. La foto (`foto_lo_de_mercadeo.json`, código y JSON de cada pedido de
`datos_lo_de_mercadeo`) es lo que contestaba Personas cuando la App de registro dejó de servir estas rutas; contra la App de antes de
quitarlas (`72a002b8^`) daban igual los rechazos y todos los pedidos buenos menos proveedores, que la App ya no contestaba.

  A1  reglas, permisos, con-actividad, mercadeo/personas (lista y audiencia), buscar y proveedores: código 200 y el JSON de la foto.
  A2  los rechazos (forma mala, sin cuerpo, llave mala, identidad mala): 400, 401 o 403 y el JSON de la foto.
"""
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import datos_lo_de_mercadeo as datos  # noqa: E402
from sin_antes import sin_antes  # noqa: E402

FOTO = json.loads((Path(__file__).resolve().parent / "foto_lo_de_mercadeo.json").read_text(encoding="utf-8"))


class Respuestas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = datos.Servidor()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.parar()

    def _pedir(self, metodo, ruta, cuerpo, cabeceras):
        return datos.pedir(self.servidor.url, metodo, ruta, cuerpo, cabeceras)

    def test_A1_las_mismas_respuestas(self):
        hubo = {}
        buenos = list(datos.pedidos_buenos())
        self.assertEqual(len(buenos), len(FOTO["buenos"]), "la lista de pedidos y la foto no tienen el mismo largo")
        for (metodo, ruta, cuerpo, cabeceras), foto in zip(buenos, FOTO["buenos"]):
            codigo, respuesta = self._pedir(metodo, ruta, cuerpo, cabeceras())
            self.assertEqual(codigo, 200, (ruta, cuerpo, respuesta))
            # La foto es de antes de las columnas de correo (E25a: `es_cliente` sale en la lista). `sin_antes` las quita de la
            # respuesta, como en las otras fotos de la App, y solo esas.
            self.assertEqual([codigo, sin_antes(respuesta)], foto, (ruta, cuerpo))
            hubo.setdefault(ruta, []).append(respuesta)
        # Que la foto no sea de vacíos.
        self.assertEqual(sorted(hubo), sorted(datos.RUTAS))
        self.assertTrue(hubo["/api/personas/proveedores"][0]["filas"])
        self.assertTrue(hubo["/api/servicio/personas/con-actividad"][0]["filas"])
        self.assertFalse(hubo["/api/servicio/personas/con-actividad"][0]["vieja"])
        self.assertEqual(set(hubo["/api/servicio/personas/permisos"][0]["permisos"].values()),
                         {"sin_preguntar", "si", "baja", "no_se_supo"})
        self.assertTrue(hubo["/api/servicio/personas/buscar"][0]["personas"])

    def test_A2_los_mismos_rechazos(self):
        malos = list(datos.pedidos_malos())
        self.assertEqual(len(malos), len(FOTO["malos"]), "la lista de pedidos y la foto no tienen el mismo largo")
        for (metodo, ruta, cuerpo, cabeceras), foto in zip(malos, FOTO["malos"]):
            codigo, respuesta = self._pedir(metodo, ruta, cuerpo, cabeceras())
            self.assertIn(codigo, (400, 401, 403), (ruta, cuerpo))
            self.assertEqual([codigo, respuesta], foto, (ruta, cuerpo))


if __name__ == "__main__":
    unittest.main()
