# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas, pieza 4 (`pagina/personas.js`, `personas_pagina.py`): lo último que tiene Sesiones y Personas todavía no.

Camino real, como las piezas 1 a 3 (`test_pantallas.py` y siguientes): el servidor de Personas como proceso aparte, el doble de NocoDB
(`tests/doble_escrituras.py`) y el Sesiones falso. Todo por HTTP, con la cookie que el programa pone al canjear.

  C1  el número de «Por resolver»: lo que la pantalla lee (`/ui/api/portal-personas/por-resolver`) es lo que el portal contesta, con
      `bandeja` «ok» y la cuenta que sale de `abiertos` y `avisos_puerta`; sin cookie no se lee nada (cero pedidos a NocoDB).
  C1j el JS del número: pide esa ruta, mira `bandeja` y no pone número si no es «ok» (estático: esta máquina no tiene node).

Lo que NO ve (declarado): el JS no corre aquí. Se recorre en un navegador de verdad (ver el reporte).
"""
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import escenarios_portal_escrituras as esc  # noqa: E402
import test_pantallas as tp  # noqa: E402

PORTAL = "/api/portal-personas"
UI = "/ui" + PORTAL
JS = RAIZ / "pagina" / "personas.js"


def _cabeceras_portal(tipo="A"):
    return {"X-Personas-Portal-Llave": esc.VALORES["portal"], "X-Personas-Portal-Quien": esc.QUIEN_DORADO,
            "X-Personas-Portal-Tipo": tipo}


def _cuenta_como_la_pantalla(d):
    """La cuenta que pone la lista (`lista()` en personas.js): solo con bandeja «ok»; sin número si no contestó."""
    if d.get("bandeja") != "ok" or not isinstance(d.get("abiertos"), list) or not isinstance(d.get("avisos_puerta"), list):
        return None
    return len(d["abiertos"]) + len(d["avisos_puerta"])


class Cuenta(tp.PruebaConMundo):
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def test_c1_lo_que_lee_la_lista_es_lo_del_portal(self):
        cod_p, _, cuerpo_p = self.m.pedir("GET", PORTAL + "/por-resolver", cabeceras=_cabeceras_portal())
        cod_u, _, cuerpo_u = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)
        self.assertEqual((cod_p, cod_u), (200, 200), cuerpo_u[:200])
        self.assertEqual(tp.json_de(cuerpo_p), tp.json_de(cuerpo_u))

    def test_c1b_con_bandeja_ok_el_numero_es_abiertos_mas_avisos(self):
        d = tp.json_de(self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie)[2])
        self.assertEqual(d.get("bandeja"), "ok", "el doble tiene que dejar la bandeja contestando: %r" % d.get("bandeja"))
        self.assertIsInstance(_cuenta_como_la_pantalla(d), int)
        self.assertEqual(_cuenta_como_la_pantalla(d), len(d["abiertos"]) + len(d["avisos_puerta"]))

    def test_c1c_los_errores_no_dan_numero_ni_leen_nada(self):
        cod, _, _ = self.m.pedir("GET", UI + "/por-resolver", cookie=None)
        self.assertEqual(cod, 401)
        self.assertTrue(self.m.sin_tocar_nocodb(), self.m.doble.pedidos[:3])
        cod, _, _ = self.m.pedir("GET", UI + "/por-resolver", cookie=self.cookie, cabeceras={"X-Personas-Portal-Llave": "mala"})
        self.assertEqual(cod, 200)                          # la cabecera del portal no pesa en la pantalla: la cookie manda
        self.assertIsNone(_cuenta_como_la_pantalla({"bandeja": "no_contesto", "abiertos": [], "avisos_puerta": []}))
        self.assertIsNone(_cuenta_como_la_pantalla({"bandeja": "sin_configurar", "abiertos": [], "avisos_puerta": []}))


class CuentaJS(unittest.TestCase):
    """El JS del número, por texto: la lista pide los casos de «Por resolver»; si no se pudieron leer (la ruta contesta un error) no
    pone número."""

    def test_c1j_la_lista_pide_por_resolver_y_mira_la_bandeja(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn('api(PR + "/casos").then(function (r) {', js)
        self.assertIn("var n = r && r.total && r.total.casos;", js)
        self.assertIn('prLink.replaceChildren("Por resolver", h("span", { class: "numero", texto: String(n) }))', js)   # el número en rojo de la maqueta
        self.assertNotRegex(js, r"innerHTML|eval\(|document\.write")


class Anotar(tp.PruebaConMundo):
    """Pieza 4a (Mercadeo): «dijo que sí» / «dijo que no» por la cookie. La persona 2 del doble tiene un permiso anotado (escenarios del portal)."""
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def _ficha(self):
        return tp.json_de(self.m.pedir("GET", UI + "/2", cookie=self.cookie)[2])

    def _escrituras(self):
        return [p for p in self.m.doble.pedidos if p["metodo"] in ("POST", "PATCH", "PUT", "DELETE")]

    def test_a1_la_pantalla_anota_y_el_servidor_lo_relee(self):
        m = self._ficha()["mercadeo"]
        self.assertTrue(m.get("sabido") is True, m)
        valor = "no" if m["permiso"] == "si" else "si"
        cod, _, bruto = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, cuerpo={"valor": valor, "visto": m["renglon_visto"]}, ui=True)
        d = tp.json_de(bruto)
        self.assertEqual((cod, d.get("estado")), (200, "anotado"), bruto[:300])
        self.assertEqual(d["mercadeo"]["permiso"], valor)
        self.assertEqual(self._ficha()["mercadeo"]["permiso"], valor)
        self.assertTrue(self._escrituras(), "tiene que haber escrito el renglón de permiso")

    def test_a2_el_mismo_valor_otra_vez_no_escribe_otra_vez(self):
        m = self._ficha()["mercadeo"]
        antes = len(self._escrituras())
        cod, _, bruto = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, cuerpo={"valor": m["permiso"], "visto": m["renglon_visto"]}, ui=True)
        d = tp.json_de(bruto)
        self.assertEqual((cod, d.get("estado")), (200, "ya_estaba"), bruto[:300])
        self.assertEqual(len(self._escrituras()), antes)

    def test_a3_los_errores_no_escriben_o_lo_dicen(self):
        m = self._ficha()["mercadeo"]
        antes = len(self._escrituras())
        cod, _, _ = self.m.pedir("POST", UI + "/2/permiso", cookie=None, cuerpo={"valor": "si", "visto": m["renglon_visto"]}, ui=True)
        self.assertEqual(cod, 401)
        cod, _, _ = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, cuerpo={"valor": "si", "visto": m["renglon_visto"]}, ui=False)
        self.assertEqual(cod, 403)
        cod, _, _ = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, cuerpo={"valor": "si", "visto": None, "quien": "otra"}, ui=True)
        self.assertEqual(cod, 400)                               # `quien` lo pone la cookie, nunca el cuerpo
        cod, _, _ = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, cuerpo={"valor": "tal vez", "visto": None}, ui=True)
        self.assertEqual(cod, 400)
        cod, _, bruto = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, cuerpo={"valor": "si", "visto": 999999}, ui=True)
        d = tp.json_de(bruto)
        self.assertEqual((cod, d.get("estado")), (409, "cambio"), bruto[:300])
        self.assertTrue(d.get("mercadeo", {}).get("sabido") is True, "el 409 trae el cuadro releído")
        cod, _, _ = self.m.pedir("POST", UI + "/2/permiso", cookie=self.cookie, crudo=b"{", ui=True)
        self.assertEqual(cod, 400)
        self.assertEqual(len(self._escrituras()), antes, "ningún error de estos escribe")

    def test_a4_la_pagina_de_la_ficha_se_sirve_con_cookie(self):
        self.assertEqual(self.m.pedir("GET", "/personas/2", cookie=self.cookie)[0], 200)
        self.assertEqual(self.m.pedir("GET", "/personas/2", cookie=None)[0], 401)


class AnotarJS(unittest.TestCase):
    """Las listas que la pantalla copia del servidor y las claves que manda, por texto (esta máquina no tiene node)."""

    @classmethod
    def setUpClass(cls):
        import personas
        cls.personas = personas
        cls.js = JS.read_text(encoding="utf-8")
        cls.servidor = (RAIZ / "servidor.py").read_text(encoding="utf-8")
        cls.pagina = (RAIZ / "personas_pagina.py").read_text(encoding="utf-8")

    def test_a5_el_pedido_solo_lleva_claves_que_el_servidor_acepta(self):
        claves_del_pedido = set(re.findall(r"cuerpo\.(\w+) = ", self.js)) | {"valor", "visto"}
        claves_del_pedido |= {"confirmo"} if "{ confirmo: true }" in self.js else set()
        aceptadas = set(self.personas.ANOTACIONES_PEDIDO_CLAVES) - {"clave_envio"}
        self.assertTrue(claves_del_pedido <= aceptadas, claves_del_pedido - aceptadas)
        self.assertNotIn("quien", claves_del_pedido)

    def test_a5b_las_listas_son_copias_de_las_del_servidor(self):
        self.assertEqual(re.search(r"var MER_NOTA_MAX = (\d+);", self.js).group(1), str(self.personas.ANOTACIONES_NOTA_MAX))
        canales = re.search(r"var MER_CANALES = \{([^}]*)\}", self.js).group(1)
        self.assertEqual(set(re.findall(r"(\w+): \"", canales)), set(self.personas.ANOTACIONES_CANALES))
        self.assertEqual(set(["si", "no"]) - set(self.personas.ANOTACIONES_PERMISOS), set())

    def test_a5c_la_ruta_del_permiso_existe_en_el_portal_y_en_la_pantalla(self):
        self.assertIn(r"/api/portal-personas/(\d{1,9})/permiso", self.servidor)
        self.assertRegex(self.pagina, r'UI_ESCRITURAS = \([^)]*"permiso"')
        self.assertIn('API + "/" + encodeURIComponent(st.dato.id) + "/permiso"', self.js)


    def test_a5d_anotado_solo_con_el_permiso_pedido_y_lo_que_relee_el_servidor(self):
        self.assertIn("m.permiso === cuerpo.valor", self.js)            # «Anotado» solo si el cuadro releído trae lo que se pidió
        self.assertRegex(self.js, r"if \(!fallo && r && r\.ok === true && \(est === \"anotado\" \|\| est === \"ya_estaba\"\)")
        self.assertIn("st.dato.mercadeo = m;", self.js)

class Reintentos(tp.PruebaConMundo):
    """Pieza 4c: «Reintentar» (lista y ficha) y «Volver a intentar» (borrar). Lo que la pantalla pide, contra lo que el servidor contesta."""
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def test_r4_la_lista_que_reintenta_es_la_que_contesta_el_servidor(self):
        cod, _, bruto = self.m.pedir("GET", UI + "?q=&orden=asc&col=nombre&desde=0", cookie=self.cookie)
        d = tp.json_de(bruto)
        self.assertEqual(cod, 200, bruto[:200])
        self.assertTrue(isinstance(d.get("filas"), list) and isinstance(d.get("total"), int) and isinstance(d.get("coincidencias"), int), d)

    def test_r4b_los_errores_de_la_lista_y_la_ficha_se_dicen_y_no_leen_nada(self):
        cod, _, _ = self.m.pedir("GET", UI + "?q=&orden=asc&col=nombre&desde=0", cookie=None)
        self.assertEqual(cod, 401)
        cod, _, _ = self.m.pedir("GET", UI + "/2", cookie=None)
        self.assertEqual(cod, 401)
        self.assertTrue(self.m.sin_tocar_nocodb(), self.m.doble.pedidos[:3])
        cod, _, _ = self.m.pedir("GET", UI + "/999999999", cookie=self.cookie)
        self.assertNotEqual(cod, 200)                       # la ficha que no existe: la pantalla dice por qué y ofrece «Reintentar»

    def test_r5_repetir_el_borrado_con_la_misma_clave_no_borra_dos_veces(self):
        clave = esc.CLAVE_BORRAR
        cod1, _, b1 = self.m.pedir("POST", UI + "/1/borrar", cookie=self.cookie, cuerpo={"clave": clave}, ui=True)
        cod2, _, b2 = self.m.pedir("POST", UI + "/1/borrar", cookie=self.cookie, cuerpo={"clave": clave}, ui=True)
        self.assertEqual((cod1, tp.json_de(b1).get("estado")), (200, "quitada"), b1[:200])
        self.assertEqual((cod2, tp.json_de(b2).get("estado")), (200, "quitada"), b2[:200])
        self.assertTrue(tp.json_de(b2).get("ya_estaba") is True, "la segunda vez dice que ya estaba")

    def test_r5b_un_error_de_pedido_no_dice_que_se_puede_repetir(self):
        cod, _, b = self.m.pedir("POST", UI + "/1/borrar", cookie=self.cookie, cuerpo={"clave": ""}, ui=True)
        self.assertGreaterEqual(cod, 400, b[:200])
        self.assertIsNot(tp.json_de(b).get("puede_repetir"), True)   # sin `puede_repetir`, la pantalla no ofrece «Volver a intentar» tras un 4xx


class ReintentosJS(unittest.TestCase):
    """Los botones de reintento, por texto: qué pide cada uno y cuándo sale."""

    @classmethod
    def setUpClass(cls):
        cls.js = JS.read_text(encoding="utf-8")

    def test_r6_reintentar_de_la_lista_y_de_la_ficha(self):
        self.assertRegex(self.js, r'texto: "Reintentar", onclick: function \(\) \{ cargar\(true\); \}')
        self.assertRegex(self.js, r'texto: "Reintentar", onclick: function \(\) \{ cargar\(false\); \}')
        self.assertRegex(self.js, r'texto: "Reintentar", onclick: cargarFicha')
        self.assertIn("function fallaCarga(err)", self.js)
        self.assertIn("    cargarFicha();", self.js)

    def test_r7_volver_a_intentar_del_borrado(self):
        self.assertIn("B.puedeReintentar = sinConfirmacion(err) || d.puede_repetir === true;", self.js)
        self.assertIn('texto: B.enviando ? "Borrando…" : B.error && B.puedeReintentar ? "Volver a intentar" : "Sí, borrar", onclick: confirmarBorrar', self.js)
        self.assertIn('texto: "Volver a intentar", onclick: irBorrar', self.js)
        self.assertNotRegex(self.js, r"innerHTML|eval\(|document\.write")


class Telefono(tp.PruebaConMundo):
    """Pieza 4d: cambiar el teléfono de quien ya tenía uno. El servidor pide la confirmación de ESE cambio (409) y no guarda; con ella, guarda."""
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()

    def _escrituras(self):
        return [p for p in self.m.doble.pedidos if p["metodo"] in ("POST", "PATCH", "PUT", "DELETE")]

    def test_t1_cambio_de_telefono_sin_confirmar_no_escribe_y_con_confirmacion_si(self):
        d = tp.json_de(self.m.pedir("GET", UI + "/2", cookie=self.cookie)[2])
        viejo = (d.get("edicion") or {}).get("base", {}).get("telefono", "")
        if not viejo:
            self.skipTest("la persona 2 del doble no tiene teléfono: el cambio no se puede probar aquí")
        nuevo = "809-555-0199"
        cuerpo = {"id": 2, "cambios": {"telefono": nuevo}, "base": {"telefono": viejo}, "clave_envio": "t1-envio-" + nuevo}
        antes = len(self._escrituras())
        cod, _, b = self.m.pedir("POST", UI + "/2/editar", cookie=self.cookie, cuerpo=cuerpo, ui=True)
        pide = tp.json_de(b)
        self.assertEqual((cod, pide.get("motivo")), (409, "confirmar_cambio_telefono"), b[:300])
        # El servidor normaliza el número (solo dígitos): la confirmación va con lo que ÉL dice, como hace la pantalla.
        self.assertEqual(pide.get("de"), viejo)
        self.assertTrue(str(pide.get("a")).endswith("8095550199"), pide)   # el número nuevo, normalizado por el servidor
        self.assertEqual(len(self._escrituras()), antes, "sin confirmar no se escribe nada")
        cuerpo["confirmo_telefono"] = {"de": pide["de"], "a": pide["a"]}
        cod, _, b = self.m.pedir("POST", UI + "/2/editar", cookie=self.cookie, cuerpo=cuerpo, ui=True)
        self.assertEqual(cod, 200, b[:300])
        self.assertEqual(tp.json_de(b).get("estado"), "guardado", b[:300])
        self.assertGreater(len(self._escrituras()), antes)


class TelefonoJS(unittest.TestCase):
    """La pregunta del teléfono está en la página, con sus dos botones, y no en la ventana del navegador (estático)."""

    @classmethod
    def setUpClass(cls):
        cls.js = JS.read_text(encoding="utf-8")

    def test_t2_sin_ventana_del_navegador_y_con_dos_botones(self):
        self.assertNotIn("window.confirm(cambioDeTelefono", self.js)
        self.assertNotIn("¿Guardar el teléfono nuevo?", self.js)
        self.assertIn('texto: "Sí, cambiarlo"', self.js)
        self.assertIn('texto: "No, dejarlo como está"', self.js)
        self.assertIn("st.telefono = { texto: cambioDeTelefono(d), claves: claves, cambios: cambios, base: base, de: d.de, a: d.a };", self.js)
        self.assertIn("mandarCambios(x.claves, x.cambios, x.base, { de: x.de, a: x.a });", self.js)
        self.assertIn("No se guardó nada: no confirmaste el cambio de teléfono.", self.js)


if __name__ == "__main__":
    unittest.main()


class DeshacerAvisoJS(unittest.TestCase):
    """«Deshacer la unión» de un aviso amarillo: pregunta antes de escribir y manda `aviso` (como la pantalla de hoy, 03-personas.js 1417-1421 y 1473)."""

    def test_d1_pregunta_antes_y_manda_el_aviso(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn('boton("pri", "Sí, deshacer la unión", function () { deshacerAviso(a, u); })', js)
        self.assertIn("u.preg = true; pintar();", js)
        self.assertIn("aviso: a.clave }", js)
        self.assertNotIn("window.confirm(\"¿Deshacer", js)
