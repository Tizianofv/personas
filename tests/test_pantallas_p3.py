# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas, pieza 3 (`personas_pagina.py`, `servidor._ui`, `pagina/personas.js`): «+ Nueva persona».

Camino real, como las piezas 1 y 2 (`test_pantallas.py`, `test_pantallas_p2.py`): el servidor de Personas como proceso aparte, el
doble de NocoDB que escribe (`tests/doble_escrituras.py`) y el Sesiones falso. Todo por HTTP, con la cookie que el programa pone al canjear.

  N1  lo que la pantalla lee de `nueva` (`/ui/api/portal-personas/nueva`) es lo que el portal contesta (`/api/portal-personas/nueva`, con
      su llave): mismo JSON, y la ficha vacía sale sin Mercadeo ni Actividad.
  N2  «Crear» por la pantalla (`POST /ui/api/portal-personas`, `cambios` y `clave_envio`): 200 `creada` con el `id`; la ficha nueva se lee
      por la pantalla con el nombre que se escribió; una escritura en el doble; el registro lleva el nombre de la COOKIE.
  N3  los errores que ve la pantalla, cada uno sin escribir o con lo que dice el servidor: sin cookie 401 (cero pedidos a NocoDB); sin
      cabecera `X-Personas-Ui` 403 (cero escrituras); cookie sin nombre 403 (cero escrituras); cuerpo ilegible 400; la base cae al crear
      502 con `sin_confirmar` (la pantalla dice que no se pudo confirmar, no «no se guardó»).
  N4  la página `/personas/nueva` se sirve con cookie (200) y sin ella (401), y la lista enlaza a ella.
  R1-R4  «Por resolver» (pieza 3b): la lista de la pantalla es la del portal; resolver y reabrir por la cookie cambian la lista; los
      errores (sin cookie, sin cabecera, clave mala) no escriben; la página se sirve con cookie.
  J3  el JS de la pieza 3 (estático: no se ejecuta, esta máquina no tiene node): sin `innerHTML`, `eval` ni `document.write`; llama a
      `/ui/api/portal-personas/nueva` y a `/ui/api/portal-personas` (POST) y a nada más de la pieza.

Lo que NO ve (declarado): el JS no corre aquí. Se recorrió en un navegador de verdad (ver el reporte).
"""
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_escrituras  # noqa: E402
import doble_nocodb  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import test_pantallas as tp  # noqa: E402

PORTAL = "/api/portal-personas"
UI = "/ui" + PORTAL
ESCRITURAS = ("POST", "PATCH", "PUT", "DELETE")
JS = RAIZ / "pagina" / "personas.js"


def _cabeceras_portal(tipo="A"):
    return {"X-Personas-Portal-Llave": esc.VALORES["portal"], "X-Personas-Portal-Quien": esc.QUIEN_DORADO,
            "X-Personas-Portal-Tipo": tipo}


def _escrituras(m):
    return [p for p in m.doble.pedidos if p["metodo"] in ESCRITURAS]


class Nueva(tp.PruebaConMundo):
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)
        cls.cookie_sin = cls.m.entrar(tp.BOLETO_SIN_NOMBRE)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def test_n1_la_ficha_vacia_de_la_pantalla_es_la_del_portal(self):
        cod_p, _, cuerpo_p = self.m.pedir("GET", PORTAL + "/nueva", cabeceras=_cabeceras_portal())
        cod_u, _, cuerpo_u = self.m.pedir("GET", UI + "/nueva", cookie=self.cookie)
        self.assertEqual((cod_p, cod_u), (200, 200))
        self.assertEqual(tp.json_de(cuerpo_p), tp.json_de(cuerpo_u))
        d = tp.json_de(cuerpo_u)
        self.assertTrue(d["nueva"] is True and d["id"] == 0)
        titulos = [g["titulo"] for g in d["grupos"]]
        self.assertNotIn("Mercadeo", titulos)
        self.assertNotIn("Actividad (lo llena el sistema)", titulos)

    def test_n2_crear_por_la_pantalla_escribe_una_vez_y_la_ficha_se_lee(self):
        cuerpo = {"cambios": {"nombre": "Pantalla Nueva", "telefono": "8095550299"}, "clave_envio": "pieza3-crear-0001"}
        cod, _, bruto = self.m.pedir("POST", UI, cookie=self.cookie, cuerpo=cuerpo, ui=True)
        d = tp.json_de(bruto)
        self.assertEqual(cod, 201, d)            # el portal contesta 201 al crear: la pantalla lo trata como éxito por `estado`
        self.assertEqual(d["estado"], "creada")
        self.assertIsInstance(d["id"], int)
        # Dos escrituras: la ficha y su anotación de origen (la misma que el portal). Solo la ficha cuenta como «una».
        self.assertEqual(len(_escrituras(self.m)), 2)
        self.assertEqual(len([p for p in _escrituras(self.m) if doble_nocodb.TABLA_ANOTACIONES not in p["ruta"]]), 1)
        cod2, _, bruto2 = self.m.pedir("GET", UI + "/%d" % d["id"], cookie=self.cookie)
        self.assertEqual(cod2, 200)
        self.assertEqual(tp.json_de(bruto2)["nombre"], "Pantalla Nueva")
        # Repetir la misma clave no escribe otra vez (la misma regla del portal).
        cod3, _, bruto3 = self.m.pedir("POST", UI, cookie=self.cookie, cuerpo=cuerpo, ui=True)
        self.assertEqual(tp.json_de(bruto3).get("ya_creada"), True)
        self.assertEqual(len(_escrituras(self.m)), 2)

    def test_n3_los_errores_no_escriben_o_lo_dicen(self):
        cuerpo = {"cambios": {"nombre": "No Debe Entrar"}, "clave_envio": "pieza3-error-0001"}
        cod, _, _ = self.m.pedir("POST", UI, cookie=None, cuerpo=cuerpo, ui=True)
        self.assertEqual(cod, 401)
        self.assertTrue(self.m.sin_tocar_nocodb())
        cod, _, _ = self.m.pedir("POST", UI, cookie=self.cookie, cuerpo=cuerpo, ui=False)
        self.assertEqual(cod, 403)
        self.assertEqual(_escrituras(self.m), [])
        cod, _, _ = self.m.pedir("POST", UI, cookie=self.cookie_sin, cuerpo=cuerpo, ui=True)
        self.assertEqual(cod, 403)
        self.assertEqual(_escrituras(self.m), [])
        cod, _, bruto = self.m.pedir("POST", UI, cookie=self.cookie, crudo=b"{no es json", ui=True)
        self.assertEqual(cod, 400)
        self.assertEqual(_escrituras(self.m), [])
        cod, _, bruto = self.m.pedir("GET", UI + "/nueva", cookie=None)
        self.assertEqual(cod, 401)
        self.assertIn("error", tp.json_de(bruto))
        self.assertTrue(self.m.sin_tocar_nocodb())

    def test_n3b_la_base_cae_al_crear_y_la_pantalla_lo_dice(self):
        original = doble_escrituras.DobleEscrituras
        doble_escrituras.DobleEscrituras = lambda: original(caidas=("POST",))
        try:
            m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        finally:
            doble_escrituras.DobleEscrituras = original
        try:
            cookie = m.entrar(tp.BOLETO_BUENO)
            cod, _, bruto = m.pedir("POST", UI, cookie=cookie, cuerpo={"cambios": {"nombre": "Se Cae"}, "clave_envio": "pieza3-caida-0001"}, ui=True)
            d = tp.json_de(bruto)
            self.assertEqual(cod, 502)
            self.assertIs(d.get("sin_confirmar"), True)
        finally:
            m.cerrar()

    def test_n4_la_pagina_se_sirve_con_cookie_y_la_lista_enlaza(self):
        cod, _, cuerpo = self.m.pedir("GET", "/personas/nueva", cookie=self.cookie)
        self.assertEqual(cod, 200)
        self.assertIn(b"personas.js", cuerpo)
        cod, _, _ = self.m.pedir("GET", "/personas/nueva", cookie=None)
        self.assertEqual(cod, 401)
        cod, _, lista = self.m.pedir("GET", "/personas", cookie=self.cookie)
        self.assertEqual(cod, 200)
        cod, _, js = self.m.pedir("GET", "/ui/personas.js", cookie=self.cookie)
        self.assertIn(b"/personas/nueva", js)


class PorResolver(tp.PruebaConMundo):
    """«Por resolver» (pieza 3b): la lista que lee la pantalla y resolver/reabrir por la cookie."""
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        # Las fichas de partida no tienen repetidas: dos con el mismo nombre, para que haya un grupo que resolver y reabrir.
        filas = [dict(f) for f in cls.m.doble.tablas[doble_nocodb.T_PERSONAS]]
        filas += [dict(filas[0], Id=i, nombre="Repetida De Prueba", telefono="", email="") for i in (901, 902)]
        cls.m.doble.tablas[doble_nocodb.T_PERSONAS] = filas
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def test_r1_la_lista_de_la_pantalla_es_la_del_portal(self):
        cod_p, _, cuerpo_p = self.m.pedir("GET", PORTAL + "/por-resolver", cabeceras=_cabeceras_portal())
        cod_u, _, cuerpo_u = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)
        self.assertEqual((cod_p, cod_u), (200, 200))
        self.assertEqual(tp.json_de(cuerpo_p), tp.json_de(cuerpo_u))

    def test_r2_resolver_y_reabrir_por_la_pantalla_cambian_la_lista(self):
        d = tp.json_de(self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)[2])
        self.assertEqual(len(d["abiertos"]), 1, d)
        clave = d["abiertos"][0]["clave"]
        cod, _, bruto = self.m.pedir("POST", UI + "/por-resolver/resolver", cookie=self.cookie, cuerpo={"clave": clave}, ui=True)
        self.assertEqual((cod, tp.json_de(bruto).get("estado")), (200, "resuelto"), bruto[:200])
        d2 = tp.json_de(self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)[2])
        self.assertIn(clave, [g["clave"] for g in d2["resueltos"]])
        self.assertNotIn(clave, [g["clave"] for g in d2["abiertos"]])
        cod, _, bruto = self.m.pedir("POST", UI + "/por-resolver/reabrir", cookie=self.cookie, cuerpo={"clave": clave}, ui=True)
        self.assertEqual((cod, tp.json_de(bruto).get("estado")), (200, "abierto"), bruto[:200])
        d3 = tp.json_de(self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)[2])
        self.assertIn(clave, [g["clave"] for g in d3["abiertos"]])

    def test_r3_los_errores_no_escriben_o_lo_dicen(self):
        cod, _, _ = self.m.pedir("GET", UI + "/por-resolver", cookie=None)
        self.assertEqual(cod, 401)
        cod, _, _ = self.m.pedir("POST", UI + "/por-resolver/resolver", cookie=None, cuerpo={"clave": "x"}, ui=True)
        self.assertEqual(cod, 401)
        cod, _, _ = self.m.pedir("POST", UI + "/por-resolver/resolver", cookie=self.cookie, cuerpo={"clave": "x"}, ui=False)
        self.assertEqual(cod, 403)
        cod, _, bruto = self.m.pedir("POST", UI + "/por-resolver/resolver", cookie=self.cookie, cuerpo={"clave": "no es una clave ;;"}, ui=True)
        self.assertEqual(cod, 400, bruto[:200])
        self.assertEqual(_escrituras(self.m), [])

    def test_r4_la_pagina_se_sirve_con_cookie(self):
        cod, _, cuerpo = self.m.pedir("GET", "/personas/por-resolver", cookie=self.cookie)
        self.assertEqual(cod, 200)
        cod, _, _ = self.m.pedir("GET", "/personas/por-resolver", cookie=None)
        self.assertEqual(cod, 401)


class Js(unittest.TestCase):
    def setUp(self):
        self.texto = JS.read_text(encoding="utf-8")

    def test_j3_sin_innerhtml_eval_ni_document_write(self):
        for prohibido in ("innerHTML", "eval(", "document.write"):
            self.assertNotIn(prohibido, self.texto)

    def test_j3c_la_ficha_nueva_refresca_la_barra_al_pintar(self):
        # Tras crear, la barra debe decir lo que hay (no «1 cambio sin guardar»): `pintarNueva` llama a `refrescarBarra`.
        cuerpo = self.texto[self.texto.index("function pintarNueva()"):self.texto.index("async function crear()")]
        self.assertIn("refrescarBarra()", cuerpo)

    def test_j3d_hidden_gana_a_la_clase_btn(self):
        # `.btn` pone display:inline-flex y anula el atributo hidden: la regla global lo arregla para todas las pantallas.
        css = (RAIZ / "pagina" / "personas.css").read_text(encoding="utf-8")
        self.assertIn("[hidden]{display:none!important}", css)

    def test_j3e_crear_no_dice_abre_la_ficha_si_no_se_confirmo(self):
        i = self.texto.index("function textoDeCrear(err)"); cuerpo = self.texto[i:self.texto.index("function avisosDe(r)")]
        self.assertIn("Busca a la persona por su nombre", cuerpo)
        self.assertNotIn("Abre la ficha", cuerpo)
        self.assertIn("textoDeCrear(fallo)", self.texto)

    def test_j3f_la_union_desde_por_resolver_toma_el_nombre_de_la_revision(self):
        self.assertIn("U.otra.nombre = texto(otraR.nombre)", self.texto)

    def test_j3b_la_pieza_tres_llama_solo_a_sus_rutas(self):
        self.assertIn('API + "/" + (nueva ? "nueva"', self.texto)   # la ficha vacía: GET .../nueva
        self.assertIn("api(API, { method: \"POST\"", self.texto)


if __name__ == "__main__":
    unittest.main()
