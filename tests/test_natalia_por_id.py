# -*- coding: utf-8 -*-
"""Lectura de fichas por Id para Natalia (`POST /api/servicio/personas/fichas` con {"ids": [...]}), contra Postgres de prueba
(`pg_prueba`). Datos inventados.

  F1  fichas con `{}`: igual que antes (todas las filas).
  F2  fichas con `{"ids": [...]}`: solo esas, con las filas crudas; las unidas y las quitadas salen con sus marcas.
  F3  un id que no existe no sale; los repetidos cuentan una vez.
  F4  tope de 100 ids distintos: 101 → 400; 100 → 200.
  F5  forma mala de `ids` o de cuerpo → 400.
  H4  HTTP fichas con `ids`: sin llave de lectura 401; con ella 200 con las filas pedidas.
"""
import os
import sys
import types
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import personas_lectura  # noqa: E402
import personas_natalia as pn  # noqa: E402
import test_natalia_escritura as tne  # noqa: E402  (la base de pruebas, `_Base`, y `_arrancar`)

TABLAS = types.SimpleNamespace(T_PERSONAS=pn._base.T_PERSONAS)
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
LLAVE_LECTURA = "lectura-de-prueba"


class _Base(tne._Base):
    """La base de `test_natalia_escritura` (Postgres de prueba, tabla `personas` con las fichas BASE de partida)."""


class FichasPorIdTest(_Base):
    def test_F1_sin_ids_igual_que_antes(self):
        c, filas = personas_lectura.fichas(TABLAS, {})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), list(range(1, 9)))

    def test_F2_ids_trae_solo_esas_con_unidas_y_quitadas(self):
        c, filas = personas_lectura.fichas(TABLAS, {"ids": [4, 5, 1]})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), [1, 4, 5])
        por_id = {f["Id"]: f for f in filas}
        self.assertEqual(por_id[4]["unida_a"], 1)
        self.assertTrue(por_id[5]["quitada_el"])

    def test_F3_id_inexistente_no_sale_y_repetidos_cuentan_una_vez(self):
        c, filas = personas_lectura.fichas(TABLAS, {"ids": [1, 1, 999]})
        self.assertEqual(c, 200)
        self.assertEqual([f["Id"] for f in filas], [1])
        c, filas = personas_lectura.fichas(TABLAS, {"ids": [999]})
        self.assertEqual((c, filas), (200, []))
        self.assertEqual(personas_lectura.fichas(TABLAS, {"ids": []}), (200, []))   # una lista vacía nunca trae la tabla entera

    def test_F4_tope_de_100(self):
        c, r = personas_lectura.fichas(TABLAS, {"ids": list(range(1, 102))})
        self.assertEqual(c, 400)
        self.assertIn("100", r["error"])
        c, filas = personas_lectura.fichas(TABLAS, {"ids": list(range(1, 101))})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), list(range(1, 9)))

    def test_F5_forma_mala_da_400(self):
        malos = ["x", ["ids"], None, {"ids": "1"}, {"ids": [0]}, {"ids": [-3]}, {"ids": [True]}, {"ids": [1.0]},
                 {"ids": [1], "otra": 1}, {"otra": [1]}]
        for cuerpo in malos:
            c, _r = personas_lectura.fichas(TABLAS, cuerpo)
            self.assertEqual(c, 400, cuerpo)


class LlavesFichasHTTPTest(unittest.TestCase):
    """El servidor del repo como proceso aparte. La llave de lectura se mira ANTES del cuerpo y de la base."""
    RUTA_FICHAS = "/api/servicio/personas/fichas"

    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.antes_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = pg_prueba.url()
        cls.ficha = pg_prueba.FichasPG()
        cls.ficha.reiniciar([dict(f) for f in tne.BASE])
        cls.procesos = []
        cls.puerto = tne._arrancar(cls, "llave-de-prueba-natalia-por-id", "llave-memoria-de-prueba")

    @classmethod
    def tearDownClass(cls):
        for p in cls.procesos:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=10)
        if cls.antes_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = cls.antes_url

    def _post(self, cuerpo, cab):
        import json
        import urllib.error
        import urllib.request
        cab = dict(cab, **{"Content-Type": "application/json"})
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, self.RUTA_FICHAS),
                                     data=json.dumps(cuerpo).encode("utf-8"), method="POST", headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_H4_fichas_con_ids_pide_la_llave_de_lectura(self):
        c, _r = self._post({"ids": [1]}, {})
        self.assertEqual(c, 401)
        c, filas = self._post({"ids": [1, 4]}, {CABECERA_LECTURA: LLAVE_LECTURA})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), [1, 4])


if __name__ == "__main__":
    unittest.main()
