# -*- coding: utf-8 -*-
"""«Deshacer la unión» desde un aviso amarillo de «Por resolver» (pieza 3c): `personas.py`, `_por_resolver_union_del_aviso` (el botón
viaja en el renglón como `deshacer_union`), y `pagina/personas.js`, `deshacerAviso`.

Camino real, como las piezas anteriores: el servidor de Personas como proceso aparte (`tp.Mundo`), el doble de NocoDB que escribe con
uniones (`doble_kwargs={"union": True}`) y el Sesiones falso. La unión se hace por la ruta de unir de la pantalla; el aviso amarillo se
siembra en la bandeja con los campos que deja la puerta al unir sola (`unidas_solas`): la unión automática de la entrada no se provoca
con un dato sencillo, y lo que se prueba aquí es el deshacer del aviso.

  D1  la unión (`POST …/11/unir`) deja el aviso amarillo con `deshacer` = la que quedó y `deshacer_union` = {unión, sobrante}; una
      sobrante que no es la del aviso da 409 `no_es_la_union_del_aviso` y no escribe nada; sin cookie 401 y sin la cabecera 403, sin
      escribir; con lo bueno, 200 `deshecha`, y el aviso ya no ofrece deshacer.
  J5  el JS: el botón solo en los amarillos, con su unión, y la llamada a `unir/deshacer` con `{union, sobra}`; sin `innerHTML`,
      `eval` ni `document.write`.

Lo que NO ve (declarado): el JS se recorre en un navegador (ver el reporte); aquí se lee como texto.
"""
import copy
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb  # noqa: E402
import escenarios_cuadro as ec  # noqa: E402
import escenarios_entrada as ee  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import test_pantallas as tp  # noqa: E402

UI = "/ui/api/portal-personas"
JS = RAIZ / "pagina" / "personas.js"
ESCRITURAS = ("POST", "PATCH", "PUT", "DELETE")
ENTORNO_UNIONES = {"NOCODB_T_UNIONES_PERSONAS": doble_nocodb.T_UNIONES, "PERSONAS_ENTRADA_LLAVE": ee.VALOR_LLAVE,
                   "FICHAS_ENTRADA_MODO": "escribir"}


def _escrituras(m):
    return [p for p in m.doble.pedidos if p["metodo"] in ESCRITURAS]


def _sembrar_bandeja(m, filas):
    m.doble.tablas[doble_nocodb.T_BANDEJA] = copy.deepcopy(filas)


class DeshacerAviso(unittest.TestCase):
    """El aviso amarillo «Lo hizo sola» (la entrada unió dos fichas) y su «Deshacer la unión»."""

    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(ENTORNO_UNIONES), doble_kwargs={"union": True})
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def _aviso_amarillo(self):
        cod, _, bruto = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)
        self.assertEqual(cod, 200)
        return [a for a in tp.json_de(bruto)["avisos_puerta"] if a["color"] == "amarillo"]

    def test_d1_deshacer_la_union_del_aviso(self):
        m = self.m
        # La unión se hace por la misma ruta de la pantalla (`unir`, con la cookie). El aviso amarillo se siembra en la bandeja con
        # los campos que deja la puerta al unir sola (`unidas_solas`, `ficha_id` = la que quedó, `otra_ficha_id` = la que sobró):
        # la unión automática de la entrada no se provoca con un dato sencillo, y aquí lo que se prueba es el deshacer del aviso.
        aviso = ee.fila(300, estado="informativo", origen="mensaje", clave="aviso-" + "d" * 40, tipo_aviso="unidas_solas",
                        ficha_id=11, otra_ficha_id=12)
        _sembrar_bandeja(m, ec.FILAS + [aviso])
        cod, _, bruto = m.pedir("POST", UI + "/11/unir", cookie=self.cookie, cuerpo={"otra": 12, "clave": "union-prueba-d1-0001"}, ui=True)
        self.assertEqual(cod, 200, bruto)
        unidas = [u for u in m.doble.tablas[doble_nocodb.T_UNIONES] if u.get("estado") == "unida"]
        self.assertEqual(len(unidas), 1, m.doble.tablas[doble_nocodb.T_UNIONES])
        union = unidas[0]
        self.assertEqual((union["queda_id"], union["sobra_id"]), (11, 12))

        amarillos = self._aviso_amarillo()
        self.assertEqual(len(amarillos), 1)
        a = amarillos[0]
        self.assertEqual(a["deshacer"], union["queda_id"])
        self.assertEqual(a["deshacer_union"], {"union": union["Id"], "sobra": union["sobra_id"]})

        # Una sobrante que no es la del aviso: no escribe nada y lo dice.
        m.doble.pedidos.clear()
        cuerpo_malo = {"union": union["Id"], "sobra": union["sobra_id"] + 999}
        cod, _, bruto = m.pedir("POST", UI + "/%d/unir/deshacer" % a["deshacer"], cookie=self.cookie, cuerpo=cuerpo_malo, ui=True)
        self.assertEqual((cod, tp.json_de(bruto).get("motivo")), (409, "no_es_la_union_del_aviso"))
        self.assertEqual(_escrituras(m), [])
        self.assertEqual([u for u in m.doble.tablas[doble_nocodb.T_UNIONES] if u["Id"] == union["Id"]][0]["estado"], "unida")

        # Sin cookie o sin la cabecera de la pantalla: no se llega a escribir.
        cod, _, _ = m.pedir("POST", UI + "/%d/unir/deshacer" % a["deshacer"], cuerpo=cuerpo_malo, ui=True)
        self.assertEqual(cod, 401)
        cod, _, _ = m.pedir("POST", UI + "/%d/unir/deshacer" % a["deshacer"], cookie=self.cookie, cuerpo=cuerpo_malo)
        self.assertEqual(cod, 403)
        self.assertEqual(_escrituras(m), [])

        # Lo bueno: la unión se deshace, y el aviso ya no ofrece deshacer.
        cuerpo = {"union": union["Id"], "sobra": union["sobra_id"]}
        cod, _, bruto = m.pedir("POST", UI + "/%d/unir/deshacer" % a["deshacer"], cookie=self.cookie, cuerpo=cuerpo, ui=True)
        self.assertEqual((cod, tp.json_de(bruto).get("estado")), (200, "deshecha"))
        self.assertEqual([u for u in m.doble.tablas[doble_nocodb.T_UNIONES] if u["Id"] == union["Id"]][0]["estado"], "deshecha")
        despues = self._aviso_amarillo()
        self.assertEqual(len(despues), 1)
        self.assertIsNone(despues[0]["deshacer_union"])


    def test_d2_un_aviso_rojo_no_ofrece_deshacer(self):
        # Un aviso que espera por Tiziano (rojo, `llave_repetida`) no es de una unión: no trae `deshacer` ni `deshacer_union`, aunque
        # haya una unión con la misma ficha. Con uniones en el registro, la ficha 11 está unida a la 12.
        m = self.m
        m.doble.tablas[doble_nocodb.T_UNIONES] = [{"Id": 1, "queda_id": 11, "sobra_id": 12, "estado": "unida"}]
        rojo = ee.fila(301, estado="por_resolver", origen="mensaje", clave="aviso-" + "e" * 40, tipo_aviso="llave_repetida",
                       ficha_id=11, otra_ficha_id=12)
        _sembrar_bandeja(m, [rojo])
        try:
            avisos = self._todos_los_avisos()
        finally:
            m.doble.tablas[doble_nocodb.T_UNIONES] = []
        self.assertEqual(len(avisos), 1)
        self.assertEqual(avisos[0]["color"], "rojo")
        self.assertIsNone(avisos[0]["deshacer"])
        self.assertIsNone(avisos[0]["deshacer_union"])

    def _todos_los_avisos(self):
        cod, _, bruto = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)
        self.assertEqual(cod, 200)
        return tp.json_de(bruto)["avisos_puerta"]

class JavascriptDeshacer(unittest.TestCase):
    """J5: el JS del deshacer del aviso, leído como texto (no se ejecuta aquí; ver el reporte para el navegador)."""

    def setUp(self):
        self.js = JS.read_text(encoding="utf-8")

    def test_j5_llamada_al_deshacer(self):
        self.assertIn('API + "/" + encodeURIComponent(a.deshacer) + "/unir/deshacer"', self.js)

    def test_j5_boton_solo_en_los_amarillos(self):
        self.assertIn('if (amarillo && Number.isInteger(a.deshacer) && a.deshacer_union && Number.isInteger(a.deshacer_union.union))', self.js)

    def test_j5_sin_html_crudo(self):
        for prohibido in ("innerHTML", "eval(", "document.write"):
            self.assertNotIn(prohibido, self.js, prohibido)


if __name__ == "__main__":
    unittest.main()
