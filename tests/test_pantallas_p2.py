# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas, pieza 2 (`personas_pagina.py`, `servidor._ui`, `pagina/personas.js`): unir, borrar, devolver y Borradas.

Camino real, como la pieza 1 (`test_pantallas.py`): el servidor de Personas corre como proceso aparte contra el doble de NocoDB que
escribe (`tests/doble_escrituras.py`) y contra el Sesiones falso (el canje del boleto). Todo por HTTP, con la cookie que el programa pone
al canjear. Las escrituras se miran en el DOBLE (`doble.pedidos`, `doble.tablas`), no en lo que contesta el servidor.

  B1  lectura por la pantalla == lectura del portal (con su llave): borrar/revisar, borradas y unir/revisar dan el mismo JSON.
  B2  `borrar_fichas` en la cookie: `/ui/api/yo` lo dice. Con él, borrar y devolver van por la pantalla; el registro (`creada_por`,
      `devuelta_por`) lleva el nombre de la COOKIE, no el `quien` que venga en el cuerpo.
  B3  sin `borrar_fichas` en la cookie: revisar, borrar y devolver dan 403 ANTES de leer el cuerpo y de tocar NocoDB; la ficha no se toca.
  B4  las razones que frenan el borrado llegan a la pantalla (409 con `paradas`) y cero escrituras.
  B5  la clave del borrado es obligatoria y con formato (400, cero escrituras); sin cabecera `X-Personas-Ui` (403), cero escrituras.
  U1  unir por la pantalla une (200 `unida`, una fila en el registro de uniones); deshacer con lo que dice la ficha lo deshace.
  U2  continuar y deshacer, sin unión en curso, contestan lo del programa (404/400 propios), NO «ruta no existe».
  U3  sin cookie: 401 en lectura y en escritura, cero pedidos a NocoDB. Sin cabecera de pantalla: 403 y cero escrituras.
  R1  table-driven: cada ruta del portal (lectura, escritura, PATCH) SALVO las de la pieza 2 da 404 bajo `/ui/api` (cero pedidos);
      las de la pieza 2 están en las tablas del portal y no dan 404 por ruta.
  R2  la página de Borradas se sirve con cookie (200) y sin ella (401), y `/yo` responde sin NocoDB.
  J1  el JS de la pieza 2 (estático, no se ejecuta: esta máquina no tiene node): no usa `innerHTML`, `eval` ni `document.write`, y
      solo llama a `/ui/api/portal-personas` y `/ui/api/yo`. La sintaxis se comprobó aparte con JavaScriptCore (ver el guion del reporte).

Lo que NO ve (declarado): el JS no corre aquí; el botón «Sí, borrar» y la revisión de unir se miran a mano en un navegador. Que
Sesiones emita de verdad el boleto con `borrar_fichas` no se prueba: es de Sesiones.
"""
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_escrituras  # noqa: E402
import doble_nocodb  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import personas_pagina  # noqa: E402
import servidor  # noqa: E402
import test_pantallas as tp  # noqa: E402

BOLETO_SIN_BORRAR = "boleto-sin-borrar-0004"
PORTAL = "/api/portal-personas"
UI = "/ui" + PORTAL
CLAVE = "borrado-pieza2-0001"          # formato válido (`[A-Za-z0-9_-]{8,64}`)
CLAVE_UNION = "union-pieza2-0001"
ESCRITURAS = ("POST", "PATCH", "PUT", "DELETE")
QUIEN_COOKIE = "Ana Pérez"             # el nombre de la cookie de test_pantallas (`Ana · Pérez`), con la firma limpia


def _cabeceras_portal():
    return {"X-Personas-Portal-Llave": esc.VALORES["portal"], "X-Personas-Portal-Quien": esc.QUIEN_DORADO,
            "X-Personas-Portal-Tipo": "A"}


def _escrituras(m):
    return [p for p in m.doble.pedidos if p["metodo"] in ESCRITURAS]


def _mundo(union):
    """Un `tp.Mundo` con el sin-borrar y, si `union`, el doble del modo de unión (las fichas 11 y 12 que se pueden unir)."""
    if not union:
        m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
    else:
        original = doble_escrituras.DobleEscrituras
        doble_escrituras.DobleEscrituras = lambda: original(union=True)
        try:
            m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_UNION))
        finally:
            doble_escrituras.DobleEscrituras = original
    m.sesiones.boletos[BOLETO_SIN_BORRAR] = {"nivel": "total", "chat": 1, "tecnico_id": 10, "nombre": "Luis Gómez", "permisos": ["personas"]}
    return m


class Borrar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _mundo(union=False)
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)
        cls.cookie_sin = cls.m.entrar(BOLETO_SIN_BORRAR)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def pedir(self, metodo, ruta, cookie=None, cuerpo=None, ui=True):
        # Las rutas se dan como las del portal (`/api/portal-personas…`) y van por la pantalla (`/ui/api/…`).
        if ruta.startswith(PORTAL):
            ruta = "/ui" + ruta
        return self.m.pedir(metodo, ruta, cookie=cookie or self.cookie, cuerpo=cuerpo, ui=ui)

    def test_b2_yo_dice_los_permisos_y_no_toca_nocodb(self):
        codigo, _, bruto = self.pedir("GET", personas_pagina.UI_YO)
        self.assertEqual((codigo, tp.json_de(bruto)), (200, {"permisos": ["personas", "borrar_fichas"]}))
        codigo, _, bruto = self.pedir("GET", personas_pagina.UI_YO, cookie=self.cookie_sin)
        self.assertEqual((codigo, tp.json_de(bruto)), (200, {"permisos": ["personas"]}))
        codigo, _, _ = self.m.pedir("GET", personas_pagina.UI_YO)
        self.assertEqual(codigo, 401)
        self.assertEqual(self.m.doble.pedidos, [])

    def test_b1_lectura_por_la_pantalla_igual_que_el_portal(self):
        for ruta in (PORTAL + "/1/borrar/revisar", PORTAL + "/borradas", PORTAL + "/11/unir/revisar?otra=12"):
            portal = tp.pedir(self.m.puerto, "GET", ruta, None, _cabeceras_portal() | {"X-Personas-Portal-Llave": esc.VALORES["portal"]})
            interna = ruta.replace(PORTAL, UI, 1)
            por_ui = self.pedir("GET", interna)
            self.assertEqual(por_ui[0], portal[0], ruta)
            self.assertEqual(tp.json_de(por_ui[2]), tp.json_de(portal[2]), ruta)

    def test_b2_borrar_y_devolver_por_la_pantalla_con_el_nombre_de_la_cookie(self):
        codigo, _, bruto = self.pedir("GET", PORTAL + "/1/borrar/revisar")
        self.assertEqual(codigo, 200)
        self.assertTrue(tp.json_de(bruto)["puede"], "la ficha 1 del doble no tiene paradas")
        antes = {f.get("Id") for f in self.m.doble.tablas[doble_nocodb.T_QUITADAS]}
        codigo, _, bruto = self.pedir("POST", PORTAL + "/1/borrar", cuerpo={"clave": CLAVE, "quien": "Mallory"})
        self.assertEqual((codigo, tp.json_de(bruto)["estado"]), (200, "quitada"), bruto[:200])
        ids = [f.get("Id") for f in self.m.doble.tablas[doble_nocodb.T_QUITADAS] if f.get("Id") not in antes]
        self.assertTrue(ids, "el borrado no dejó ningún registro nuevo")
        quitadas = self.m.doble.tablas[doble_nocodb.T_QUITADAS]
        self.assertEqual([f.get("creada_por") for f in quitadas if f.get("Id") in ids], [QUIEN_COOKIE] * len(ids))
        codigo, _, bruto = self.pedir("GET", UI + "/borradas")
        self.assertIn(1, [f["ficha"] for f in tp.json_de(bruto)["filas"]])
        codigo, _, bruto = self.pedir("POST", PORTAL + "/1/devolver", cuerpo={"quien": "Mallory"})
        self.assertEqual((codigo, tp.json_de(bruto)["estado"]), (200, "devuelta"), bruto[:200])
        quitadas = self.m.doble.tablas[doble_nocodb.T_QUITADAS]
        self.assertEqual([f.get("devuelta_por") for f in quitadas if f.get("Id") in ids], [QUIEN_COOKIE] * len(ids))
        self.assertFalse([f for f in quitadas if "Mallory" in (f.get("creada_por"), f.get("devuelta_por"))])
        codigo, _, bruto = self.pedir("GET", UI + "/borradas")
        self.assertNotIn(1, [f["ficha"] for f in tp.json_de(bruto)["filas"]])

    def test_b3_sin_borrar_en_la_cookie_403_antes_de_nocodb(self):
        for metodo, ruta, cuerpo in (("GET", PORTAL + "/1/borrar/revisar", None), ("POST", PORTAL + "/1/borrar", {"clave": CLAVE}),
                                     ("POST", PORTAL + "/1/devolver", {})):
            self.m.doble.pedidos.clear()
            codigo, _, bruto = self.pedir(metodo, ruta, cookie=self.cookie_sin, cuerpo=cuerpo)
            self.assertEqual(codigo, 403, ruta)
            self.assertEqual(self.m.doble.pedidos, [], ruta + " tocó NocoDB sin el permiso")
        self.assertTrue(self.m.sin_tocar_nocodb())

    def test_b4_las_paradas_llegan_a_la_pantalla_sin_escribir(self):
        codigo, _, bruto = self.pedir("GET", PORTAL + "/2/borrar/revisar")
        self.assertEqual(codigo, 200)
        self.assertFalse(tp.json_de(bruto)["puede"])
        self.assertIn(1, [p["numero"] for p in tp.json_de(bruto)["paradas"]])
        self.m.doble.pedidos.clear()
        # Otra clave: la de la ficha 1 ya se usó (el servidor la guarda por intento; reusarla da `clave_repetida`, sin borrar).
        codigo, _, bruto = self.pedir("POST", PORTAL + "/2/borrar", cuerpo={"clave": CLAVE + "-2"})
        self.assertEqual(codigo, 409, bruto[:200])
        self.assertIn(1, [p["numero"] for p in (tp.json_de(bruto) or {}).get("paradas", [])], bruto[:400])
        self.assertEqual(_escrituras(self.m), [])

    def test_b5_clave_y_cabecera_antes_de_escribir(self):
        self.m.doble.pedidos.clear()
        for cuerpo in ({}, {"clave": "x"}, {"clave": 7}):
            codigo, _, _ = self.pedir("POST", PORTAL + "/1/borrar", cuerpo=cuerpo)
            self.assertEqual(codigo, 400, cuerpo)
        codigo, _, _ = self.pedir("POST", PORTAL + "/1/borrar", cuerpo={"clave": CLAVE}, ui=False)
        self.assertEqual(codigo, 403)
        self.assertEqual(_escrituras(self.m), [])

    def test_b6_la_pagina_de_borradas_y_la_ficha_siguen_detras_de_la_cookie(self):
        self.assertEqual(self.m.pedir("GET", "/personas/borradas")[0], 401)
        self.assertEqual(self.pedir("GET", "/personas/borradas")[0], 200)
        self.assertEqual(self.m.pedir("GET", "/personas/1")[0], 401)
        self.assertEqual(self.m.doble.pedidos, [])


class Unir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _mundo(union=True)
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def pedir(self, metodo, ruta, cookie=None, cuerpo=None, ui=True):
        # Las rutas se dan como las del portal (`/api/portal-personas…`) y van por la pantalla (`/ui/api/…`).
        if ruta.startswith(PORTAL):
            ruta = "/ui" + ruta
        return self.m.pedir(metodo, ruta, cookie=cookie or self.cookie, cuerpo=cuerpo, ui=ui)

    def test_u1_revisar_unir_y_deshacer_por_la_pantalla(self):
        codigo, _, bruto = self.pedir("GET", UI + "/11/unir/revisar?otra=12")
        self.assertEqual(codigo, 200, bruto[:200])
        rev = tp.json_de(bruto)
        self.assertTrue(rev["unible"], rev)
        self.m.doble.pedidos.clear()
        codigo, _, bruto = self.pedir("POST", UI + "/11/unir", cuerpo={"otra": 12, "queda": rev["queda"]["id"], "resoluciones": {}, "clave": CLAVE_UNION})
        self.assertEqual((codigo, tp.json_de(bruto).get("estado")), (200, "unida"), bruto[:200])
        filas = self.m.doble.tablas[doble_nocodb.T_UNIONES]
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["estado"], "unida")
        codigo, _, bruto = self.pedir("GET", UI + "/11")
        u = tp.json_de(bruto)["union"]
        self.assertEqual(u["estado"], "unida")
        codigo, _, bruto = self.pedir("POST", UI + "/%d/unir/deshacer" % rev["queda"]["id"], cuerpo={"union": u["id"], "sobra": u["sobra"]})
        self.assertEqual(codigo, 200, bruto[:200])
        self.assertNotEqual(tp.json_de(bruto).get("error"), "ruta no existe")

    def test_u2_continuar_y_deshacer_sin_union_no_dan_ruta_inexistente(self):
        for ruta, cuerpo in ((UI + "/11/unir/continuar", {}), (UI + "/11/unir/deshacer", {})):
            codigo, _, bruto = self.pedir("POST", ruta, cuerpo=cuerpo)
            self.assertNotEqual(tp.json_de(bruto).get("error"), "ruta no existe", ruta)
            self.assertGreaterEqual(codigo, 400, ruta)

    def test_u3_sin_cookie_o_sin_cabecera_nada_se_escribe(self):
        self.m.doble.pedidos.clear()
        filas_antes = len(self.m.doble.tablas[doble_nocodb.T_UNIONES])
        self.assertEqual(self.m.pedir("GET", UI + "/11/unir/revisar?otra=12")[0], 401)
        self.assertEqual(self.m.pedir("POST", UI + "/11/unir", cuerpo={"otra": 12, "clave": CLAVE_UNION})[0], 401)
        self.assertEqual(self.m.doble.pedidos, [])
        codigo, _, _ = self.pedir("POST", UI + "/11/unir", cuerpo={"otra": 12, "clave": CLAVE_UNION}, ui=False)
        self.assertEqual(codigo, 403)
        codigo, _, _ = self.pedir("POST", UI + "/11/unir", cuerpo={"otra": "x", "clave": CLAVE_UNION})
        self.assertEqual(codigo, 400)
        self.assertEqual(_escrituras(self.m), [])
        self.assertEqual(len(self.m.doble.tablas[doble_nocodb.T_UNIONES]), filas_antes)


class Paradas(unittest.TestCase):
    """Lo que la pantalla dice al no poder borrar, contra lo que el servidor contesta de verdad (doble de unión)."""
    @classmethod
    def setUpClass(cls):
        cls.m = _mundo(union=True)
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def pedir(self, metodo, ruta, cuerpo=None, ui=True):
        return self.m.pedir(metodo, ruta, cookie=self.cookie, cuerpo=cuerpo, ui=ui)

    def test_p1_unir_no_vuelve_borrable_una_ficha_con_credito(self):
        # La ficha 11 tiene crédito a favor (parada 1). Unirla con la 12 no la deja borrable: la que queda conserva el crédito
        # y la que sobra queda unida (parada 5). Por eso la pantalla no ofrece «Unir con otra…» en «no se puede borrar».
        fila = [f for f in self.m.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == 11][0]
        fila["credito"] = 50
        codigo, _, bruto = self.pedir("GET", UI + "/11/borrar/revisar")
        self.assertEqual(codigo, 200)
        self.assertIn(1, [p["numero"] for p in tp.json_de(bruto)["paradas"]])
        codigo, _, bruto = self.pedir("GET", UI + "/11/unir/revisar?otra=12")
        rev = tp.json_de(bruto)
        self.assertTrue(rev["unible"], rev)
        codigo, _, bruto = self.pedir("POST", UI + "/11/unir", cuerpo={"otra": 12, "queda": rev["queda"]["id"], "resoluciones": {}, "clave": CLAVE_UNION})
        self.assertEqual((codigo, tp.json_de(bruto).get("estado")), (200, "unida"), bruto[:200])
        for fid in (11, 12):
            codigo, _, bruto = self.pedir("GET", UI + "/%d/borrar/revisar" % fid)
            self.assertFalse(tp.json_de(bruto)["puede"], "la ficha %d quedó borrable tras unir" % fid)

    def test_p2_unir_revisar_sin_casillas_cuando_hay_motivos(self):
        # Con una columna sin clasificar, el servidor contesta 200 con `unible: false` y `motivos`, y SIN `casillas`. La pantalla
        # tiene que mostrar esos motivos (no «no se entendió»): esta prueba fija la forma real que debe aceptar.
        self.m.doble.meta[doble_nocodb.T_PERSONAS].append({"title": "columna_sin_regla", "uidt": "SingleLineText", "system": False})
        self.m.doble.tablas[doble_nocodb.T_PERSONAS] = [dict(f, columna_sin_regla=None) for f in self.m.doble.tablas[doble_nocodb.T_PERSONAS]]
        codigo, _, bruto = self.pedir("GET", UI + "/11/unir/revisar?otra=12")
        cuerpo = tp.json_de(bruto)
        self.assertEqual(codigo, 200, bruto[:200])
        self.assertIs(cuerpo["unible"], False)
        self.assertNotIn("casillas", cuerpo)
        self.assertEqual(cuerpo["motivos"][0]["motivo"], "casilla_sin_clasificar")


class Rutas(unittest.TestCase):
    """Table-driven (como `L2`): lo que la pantalla puede pedir es la pieza 2 y nada más, sacado de las tablas del portal."""
    @classmethod
    def setUpClass(cls):
        cls.m = _mundo(union=False)
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def test_r1_cada_ruta_del_portal_fuera_de_la_pieza_da_404_bajo_ui(self):
        # El alcance de la pieza 1 y la 2, escrito A MANO: si el módulo cambia su lista, esta prueba se entera (no se compara consigo misma).
        permitidas = {"lista", "ficha", "editar", "unir_revisar", "borradas", "borrar_revisar", "unir", "continuar", "deshacer", "borrar",
                      "devolver", "nueva", "crear", "por_resolver", "resolver", "reabrir", "cuadro", "permiso"}      # pieza 3 suma `nueva`, `crear`, `por_resolver`, `resolver` y `reabrir`; pieza 3c suma `cuadro`; pieza 4a suma `permiso` (Mercadeo)
        self.assertEqual(set(personas_pagina.UI_LECTURAS) | set(personas_pagina.UI_ESCRITURAS), permitidas)
        todas = [("GET", p, v) for p, v in servidor.PORTAL_LECTURA.items()]
        todas += [("POST", p, v) for p, v in servidor.PORTAL_ESCRITURA.items()]
        todas += [("PATCH", p, v) for p, v in servidor.PORTAL_ESCRITURA_PATCH.items()]
        visitadas = set()
        for metodo, patron, (nombre, _tipo, _id) in todas:
            # Cada patrón de la tabla se vuelve una ruta concreta: `(\d{1,9})` y `(\d+)` pasan a `1`. Los patrones no llevan otra cosa.
            ruta = re.sub(r"\(\\d\{1,9\}\)", "1", re.sub(r"\(\\d\+\)", "1", patron))
            assert not re.search(r"[()\\]", ruta), "patrón que no se sabe volver ruta: " + patron
            visitadas.add(nombre)
            if nombre in permitidas:
                continue
            self.m.doble.pedidos.clear()
            if metodo == "GET":
                codigo, _, bruto = self.m.pedir("GET", "/ui" + ruta, cookie=self.cookie)
            else:
                codigo, _, bruto = self.m.pedir(metodo, "/ui" + ruta, cookie=self.cookie, cuerpo={}, ui=True)
            self.assertEqual(codigo, 404, "%s %s (%s) no debería estar bajo /ui" % (metodo, ruta, nombre))
            self.assertEqual(self.m.doble.pedidos, [], nombre)
        self.assertTrue(permitidas <= visitadas, "las de la pieza que no están en las tablas: %s" % sorted(permitidas - visitadas))

    def test_r1b_las_de_la_pieza_2_estan_en_las_tablas_del_portal(self):
        nombres = {v[0] for v in list(servidor.PORTAL_LECTURA.values()) + list(servidor.PORTAL_ESCRITURA.values())
                   + list(servidor.PORTAL_ESCRITURA_PATCH.values())}
        for n in set(personas_pagina.UI_LECTURAS) | set(personas_pagina.UI_ESCRITURAS):
            self.assertIn(n, nombres, n)
        self.assertIn("borradas", personas_pagina.UI_LECTURAS)


class Js(unittest.TestCase):
    """Estático: el archivo de la pantalla no hace lo que no debe. No se ejecuta (no hay node aquí)."""
    @classmethod
    def setUpClass(cls):
        cls.js = (RAIZ / "pagina" / "personas.js").read_text(encoding="utf-8")

    def test_j1_sin_innerhtml_ni_eval(self):
        for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write"):
            self.assertNotIn(prohibido, self.js, prohibido)

    def test_j1b_solo_llama_a_rutas_de_ui(self):
        rutas = set(re.findall(r'"(/ui/api/[^"]*)"', self.js))
        self.assertEqual(rutas, {"/ui/api/yo", "/ui/api/portal-personas", "/ui/api/por-resolver"}, rutas)
        self.assertIn("borrar_fichas", self.js)
        self.assertIn("/borrar/revisar", self.js)
        self.assertIn("Sí, borrar", self.js)
    def test_j2_lo_que_corrige_la_revision_de_la_pantalla(self):
        self.assertNotIn("PARADAS_QUE_SE_ARREGLAN_UNIENDO", self.js)
        self.assertNotIn('texto: "Unir con otra…", onclick: irUnir })]', self.js)     # ni «Unir con otra…» en «no se puede borrar»
        self.assertNotIn("!Array.isArray(r.casillas)", self.js)                       # con motivos no llega `casillas`
        self.assertIn("err.data.sin_confirmar === true", self.js)                     # el 502 sin `error` se dice aparte


if __name__ == "__main__":
    unittest.main()
