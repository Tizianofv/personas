# -*- coding: utf-8 -*-
"""«Solo ver» en Personas (`disenos/solo-ver/CONTRATO.md`, §3.1): quien llega con `personas_ver` entra, lee lo mismo y no cambia nada.

Camino real, como las pruebas de las pantallas: el servidor como proceso aparte (`tp.Mundo`), Postgres de prueba, los dobles de los otros
programas y la cookie que sale del canje. «La base queda igual» se mide volcando TODAS las tablas del Postgres de prueba y las listas de los
dobles (lo de Sesiones, Mercadeo y Caja) antes y después, y contando los pedidos de escritura que recibieron.

  V1  el boleto `personas_ver` entra; la cookie no lleva nada más, aunque el canje mandara también `personas` y `borrar_fichas`.
  V2  cada escritura de la pantalla (`UI_ESCRITURAS`, entera) con un cuerpo BUENO: con solo ver, 403 y nada cambia; el MISMO pedido con
      el permiso completo sí cambia algo (así el 403 no es por un cuerpo malo).
  V3  todo verbo que no es GET, en todas las rutas que `servidor` tiene en sus tablas y en rutas que no existen: 403 con solo ver, antes
      de escoger ruta. Sin cookie contesta lo de siempre (las llaves de servicio no cambian).
  V4  las lecturas de la pantalla (`UI_LECTURAS`, entera) dan lo mismo que con el permiso completo sin borrar, y no escriben nada.
  V5  las páginas abren; solo la de solo ver lleva el aviso; la del permiso completo es `app.html` sin nada de más.
  V6  el JS: cada botón y casilla de cambiar está detrás de `SOLO_VER` (por texto; en el navegador se mira aparte).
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
import personas_equipo  # noqa: E402
import personas_pagina  # noqa: E402
import personas_reconocimiento  # noqa: E402
import pg_prueba  # noqa: E402
import servidor  # noqa: E402
import test_pantallas as tp  # noqa: E402

UI = "/ui/api/portal-personas"
ESCRITURAS = ("POST", "PATCH", "PUT", "DELETE")
BOLETOS = {"ver": ["personas_ver"], "mezclado": ["personas", "personas_ver", "borrar_fichas"],
           "ver-borrar": ["personas_ver", "borrar_fichas"], "completo": ["personas", "borrar_fichas"], "sin-borrar": ["personas"]}


def _mundo(union):
    if union:
        original = doble_escrituras.DobleEscrituras
        doble_escrituras.DobleEscrituras = lambda: original(union=True)
        try:
            m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR, **esc.ENTORNO_UNION))
        finally:
            doble_escrituras.DobleEscrituras = original
    else:
        m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
    m.cookies = {}
    for i, (nombre, permisos) in enumerate(BOLETOS.items()):
        m.sesiones.boletos["boleto-" + nombre] = {"tecnico_id": 20 + i, "nombre": "Persona de Prueba", "permisos": permisos}
        m.cookies[nombre] = m.entrar("boleto-" + nombre)
    return m


def _foto(m):
    """Todo lo guardado: cada tabla del Postgres de prueba (cualquier esquema) y las listas de los dobles."""
    c = pg_prueba._conexion(pg_prueba.url())
    try:
        with c.cursor() as cur:
            cur.execute("SELECT table_schema, table_name FROM information_schema.tables WHERE table_type = 'BASE TABLE' "
                        "AND table_schema NOT IN ('pg_catalog', 'information_schema') ORDER BY 1, 2")
            tablas = cur.fetchall()
            foto = {}
            for esquema, tabla in tablas:
                cur.execute('SELECT t::text FROM "%s"."%s" t ORDER BY 1' % (esquema, tabla))
                foto["pg:%s.%s" % (esquema, tabla)] = [f[0] for f in cur.fetchall()]
    finally:
        c.close()
    for nombre, filas in m.doble.tablas.items():
        foto["doble:%s" % nombre] = repr(list(filas))
    foto["pedidos_de_escritura"] = sum(p["metodo"] in ESCRITURAS for p in m.doble.pedidos)
    return foto


class SoloVer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hechas = set()

    def _json(self, m, metodo, ruta, quien, cuerpo=None, ui=True):
        codigo, _, bruto = m.pedir(metodo, ruta, cookie=m.cookies.get(quien), cuerpo=cuerpo, ui=ui)
        return codigo, tp.json_de(bruto)

    def _negada_y_hecha(self, m, accion, ruta, cuerpo):
        """V2: con solo ver (las tres formas) 403 y todo igual; con el completo, el mismo pedido cambia algo."""
        antes = _foto(m)
        for quien in ("ver", "mezclado", "ver-borrar"):
            self.assertEqual(self._json(m, "POST", ruta, quien, cuerpo), (403, servidor.ERROR_UI_SOLO_VER), accion)
        self.assertEqual(_foto(m), antes, accion + ": solo ver cambió algo")
        codigo, datos = self._json(m, "POST", ruta, "completo", cuerpo)
        self.assertLess(codigo, 300, (accion, datos))
        self.assertNotEqual(_foto(m), antes, accion + ": con el completo no cambió nada, el 403 no prueba nada")
        self.hechas.add(accion)
        return datos

    def test_v1_entra_y_la_cookie_no_lleva_con_que_cambiar(self):
        m = _mundo(False)
        try:
            for quien in ("ver", "mezclado", "ver-borrar"):
                self.assertIsNotNone(m.cookies[quien], quien)
                self.assertEqual(self._json(m, "GET", "/ui/api/yo", quien), (200, {"permisos": ["personas_ver"]}), quien)
            self.assertEqual(self._json(m, "GET", "/ui/api/yo", "completo"), (200, {"permisos": ["personas", "borrar_fichas"]}))
        finally:
            m.cerrar()

    def test_v1b_entre_los_dos_permisos_manda_solo_ver_aunque_la_cookie_los_trajera(self):
        for permisos in (["personas", "personas_ver"], ["personas_ver", "borrar_fichas"], ["borrar_fichas"], [], ["otro"]):
            yo = {"permisos": permisos}
            self.assertFalse(personas_pagina.puede_cambiar(yo), permisos)
            self.assertFalse(personas_pagina.puede_borrar(yo), permisos)
        self.assertTrue(personas_pagina.puede_borrar({"permisos": ["personas", "borrar_fichas"]}))

    def test_v2_cada_escritura_de_la_pantalla(self):
        hechas = self.hechas
        hechas.clear()
        m = _mundo(False)
        try:
            self._negada_y_hecha(m, "crear", UI, {"cambios": {"nombre": "Fulana Inventada"}, "clave_envio": "solo-ver-crear-1"})
            _, ficha = self._json(m, "GET", UI + "/1", "completo")
            self._negada_y_hecha(m, "editar", UI + "/1/editar",
                                 {"id": 1, "cambios": {"notas": "nota de prueba"}, "base": {"notas": ficha["edicion"]["base"]["notas"]},
                                  "clave_envio": "solo-ver-editar-1"})
            _, ficha = self._json(m, "GET", UI + "/2", "completo")
            mer = ficha["mercadeo"]
            self._negada_y_hecha(m, "permiso", UI + "/2/permiso",
                                 {"valor": "no" if mer["permiso"] == "si" else "si", "visto": mer["renglon_visto"]})
            # Dos fichas con el mismo nombre: el grupo que «Por resolver» deja marcar y reabrir.
            for i in (1, 2):
                codigo, datos = self._json(m, "POST", UI, "completo", {"cambios": {"nombre": "Zutano Repetido"}, "clave_envio": "solo-ver-rep-%d" % i})
                self.assertEqual(codigo, 201, datos)
            _, bandeja = self._json(m, "GET", UI + "/por-resolver", "completo")
            clave = bandeja["abiertos"][0]["clave"]
            self._negada_y_hecha(m, "resolver", UI + "/por-resolver/resolver", {"clave": clave})
            self._negada_y_hecha(m, "reabrir", UI + "/por-resolver/reabrir", {"clave": clave})
            self._negada_y_hecha(m, "borrar", UI + "/1/borrar", {"clave": "solo-ver-borrar-0001"})
            self._negada_y_hecha(m, "devolver", UI + "/1/devolver", {})
        finally:
            m.cerrar()
        m = _mundo(True)
        try:
            _, rev = self._json(m, "GET", UI + "/11/unir/revisar?otra=12", "completo")
            queda = rev["queda"]["id"]
            self._negada_y_hecha(m, "unir", UI + "/11/unir",
                                 {"otra": 12, "queda": queda, "resoluciones": {}, "clave": "union-solo-ver-0001"})
            # «Terminar» pide una unión a medias: la de arriba se deja así en la base, como la deja una caída.
            self._a_medias(m)
            self._negada_y_hecha(m, "continuar", UI + "/%d/unir/continuar" % queda, {})
            _, ficha = self._json(m, "GET", UI + "/%d" % queda, "completo")
            u = ficha["union"]
            self._negada_y_hecha(m, "deshacer", UI + "/%d/unir/deshacer" % queda, {"union": u["id"], "sobra": u["sobra"]})
        finally:
            m.cerrar()
        self.assertEqual(hechas, set(personas_pagina.UI_ESCRITURAS), "una escritura de la pantalla quedó sin probar")

    def _a_medias(self, m):
        filas = m.doble.tablas[doble_nocodb.T_UNIONES]
        fila = dict(filas[0])
        fila["estado"] = "en_curso"
        filas[:] = [fila] + list(filas)[1:]

    def test_v3_todo_lo_que_no_es_get_antes_de_escoger_ruta(self):
        rutas = set()
        for nombre, valor in vars(servidor).items():
            if nombre.startswith("_"):
                continue
            textos = valor if isinstance(valor, (dict, tuple, list)) else [valor]
            for t in textos:
                if isinstance(t, str) and t.startswith(("/api/", "/ui/", "/healthz", "/personas")):
                    rutas.add(t)
        rutas |= {personas_equipo.EQUIPO_MIEMBROS_RUTA, personas_equipo.EQUIPO_CHAT_RUTA, personas_equipo.EQUIPO_BUSCAR_RUTA,
                  personas_equipo.EQUIPO_ACCESO_RUTA, servidor.personas_proveedores.RUTA_PRECIO}
        rutas |= set(personas_reconocimiento.RUTAS)
        self.assertGreater(len(rutas), 40, sorted(rutas))
        rutas = {re.sub(r"\([^)]*\)", "1", r) for r in rutas}
        rutas |= {"/ui/api/portal-personas" + s for s in ("/1/editar", "/1/unir", "/1/borrar", "/1/devolver", "/1/permiso")}
        rutas |= {"/ui/api/una-ruta-nueva", "/api/una-ruta-nueva", "/", "/ui/api/yo"}      # lo que todavía no existe
        m = _mundo(False)
        try:
            antes = _foto(m)
            for ruta in sorted(rutas):
                for metodo in ESCRITURAS:
                    codigo, datos = self._json(m, metodo, ruta, "ver", {})
                    self.assertEqual((codigo, datos), (403, servidor.ERROR_UI_SOLO_VER), (metodo, ruta))
            # El rechazo es de la cookie: sin ella no sale (una vez por verbo; la puerta está antes de escoger ruta).
            for metodo in ESCRITURAS:
                _, sin = self._json(m, metodo, "/ui/api/portal-personas/1/editar", None, {}, ui=False)
                self.assertNotEqual(sin, servidor.ERROR_UI_SOLO_VER, metodo)
            self.assertEqual(_foto(m), antes)
            # La llave del portal sin cookie sigue escribiendo como siempre.
            codigo, _, bruto = m.pedir("POST", "/api/portal-personas", cuerpo={"cambios": {"nombre": "Por La Llave"}},
                                       cabeceras={"X-Personas-Portal-Llave": esc.VALORES["portal"],
                                                  "X-Personas-Portal-Quien": "Prueba", "X-Personas-Portal-Tipo": "A"})
            self.assertEqual(codigo, 201, bruto[:200])
        finally:
            m.cerrar()

    def test_v4_las_lecturas_dan_lo_mismo_y_no_escriben(self):
        leidas = set()
        for union in (False, True):
            m = _mundo(union)
            try:
                rutas = [UI, UI + "?q=a&orden=desc&col=visitas", UI + "/1", UI + "/2", UI + "/nueva", UI + "/borradas",
                         UI + "/por-resolver", UI + "/entrada/cuadro", UI + "/1/borrar/revisar",
                         UI + ("/11/unir/revisar?otra=12" if union else "/1/unir/revisar?otra=2")]
                antes = _foto(m)
                for ruta in rutas:
                    interna = ruta.split("?")[0][len("/ui"):]
                    nombre = servidor._portal_entrada(interna)[1][0]
                    leidas.add(nombre)
                    esperado = self._json(m, "GET", ruta, "sin-borrar")
                    self.assertEqual(self._json(m, "GET", ruta, "ver"), esperado, ruta)
                    if nombre in personas_pagina.UI_PIDEN_BORRAR:
                        self.assertEqual(esperado[0], 403, ruta)
                    else:
                        self.assertEqual(self._json(m, "GET", ruta, "completo"), esperado, ruta)
                    self.assertEqual(_foto(m), antes, ruta + " escribió algo")
            finally:
                m.cerrar()
        self.assertEqual(leidas, set(personas_pagina.UI_LECTURAS), "una lectura de la pantalla quedó sin probar")

    def test_v5_las_paginas_y_el_aviso(self):
        m = _mundo(False)
        try:
            for patron in personas_pagina.RUTAS_DE_PAGINA:
                ruta = re.sub(r"\([^)]*\)", "1", patron)
                c_ver, _, ver = m.pedir("GET", ruta, cookie=m.cookies["ver"])
                c_todo, _, todo = m.pedir("GET", ruta, cookie=m.cookies["completo"])
                self.assertEqual((c_ver, c_todo), (200, 200), ruta)
                self.assertIn(personas_pagina.AVISO_SOLO_VER.encode(), ver, ruta)
                self.assertNotIn(b"solo-ver", todo, ruta)
                self.assertNotIn(b"{{", todo + ver, ruta)
        finally:
            m.cerrar()

    def test_v6_el_js_no_pinta_los_botones_de_cambiar(self):
        js = (RAIZ / "pagina" / "personas.js").read_text(encoding="utf-8")
        self.assertIn('var SOLO_VER = !!document.getElementById("solo-ver");', js)
        for trozo in ('SOLO_VER ? null : h("a", { class: "btn prim", href: "/personas/nueva"',
                      "if (nueva && SOLO_VER)", "if (SOLO_VER || !e ||", 'if (!SOLO_VER) botones.push(soloLimpia(h("button"',
                      "merSabido(m) && !SOLO_VER", "if (SOLO_VER) return cajaUnida(", '!nueva && !SOLO_VER && qp.has("unir")',
                      "if (!SOLO_VER) {\n        var puede", "if (SOLO_VER || !st.casos.natalia"):
            self.assertIn(trozo, js)
        # «Por resolver» para quien solo ve se prueba ejecutándola: `test_por_resolver_pantalla.Js`.

if __name__ == "__main__":
    unittest.main()
