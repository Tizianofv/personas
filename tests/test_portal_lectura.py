# -*- coding: utf-8 -*-
"""Las lecturas que contesta `servidor.py`: las del portal (tipo «A», paso 5c, partes 1, 2 y 5), las de sesión (tipo «C», parte 6: el
buscador `GET /api/personas` y `GET /api/persona-instrumentos`) y la de Google (tipo «D», parte 8: `GET /api/google/contactos/conteo`,
que la App contesta solo al PIN de administración; la llamada a Google es el doble de `tests/doble_google.py`). Pruebas de la llave, la
identidad y las respuestas.

La foto de referencia es `contrato/portal_lectura.json`, sacada de la App de registro en `594ec12` por
`tools/generar_portal_de_la_app.py`: `rutas_de_la_app` (las GET del portal, leídas con AST de `portal_personas_get`),
`rutas_de_sesion_de_la_app` (las GET de tipo C, comprobadas con AST bajo la puerta de `do_GET`) y `pedidos` (una respuesta de la App por
pedido, con su consulta). Casi todas son 200; los errores son 404 («no_existe»), 502 (caídas del portal) y 500 (caídas de las de sesión,
que la App contesta así en `do_GET`); cada caída va en su propio doble (`caidas`).

El TIPO de cada ruta sale de la tabla (`servidor.PORTAL_LECTURA`): «A» para las del portal y «C» para las de sesión. Las pruebas que mandan
una identidad usan el tipo de la ruta del pedido, no uno fijo; las que miran el tipo ajeno mandan los otros dos.

Pruebas (las de llave e identidad recorren TODA la tabla `servidor.PORTAL_LECTURA`, no una lista tecleada):
  CP1  los bytes de `contrato/portal_lectura.json` tienen el SHA256 de `contrato/SHA256_portal`.
  CP2  la tabla y la foto cubren lo mismo: cada entrada de la tabla tiene un pedido de la foto que casa con ella, y cada pedido
       casa con una entrada. C2: cada pedido de la foto da el código que fija `generador.RUTAS`; las caídas dan el de su tipo (502 en
       el portal, 500 en las de sesión, 503 en la de Google).
  C3   las rutas de sesión de la foto (`rutas_de_sesion_de_la_app`) están en la tabla con tipo «C»; las del portal, con tipo «A»; las de
       `rutas_de_tipo_d_de_la_app`, con tipo «D», y cada entrada de tipo «D» de la tabla sale de esa lista.
  CP5  la foto tiene un pedido por cada escenario de `tools/generar_portal_de_la_app.RUTAS` (el generador es la fuente): quitar uno
       de la foto da rojo aunque se recalcule el SHA (CP1 no lo ve).
  P4   los pedidos con caída corren en su propio servidor y doble (`caidas=GET`): el mismo código y cuerpo que la App, y el doble
       contó la caída.
  CP3  tabla + `PORTAL_FUERA_DEL_PROGRAMA` = las rutas que la App contesta (`rutas_de_la_app`). Ninguna en las dos listas. Cada
       salida tiene su motivo escrito. Si la App añade una ruta y no está en ninguna, esta prueba falla.
  P2   cada pedido de la foto, con la llave y la identidad bien, da el mismo código y el mismo cuerpo que la App; el doble no
       recibió más que GET ni una lectura que no conociera.
  K1   sin cabecera de llave: 401 en cada entrada de la tabla, y cero lecturas a NocoDB.
  K2   con la llave vacía: 401, cero lecturas.
  K4   cada llave de otro grupo (Mercadeo, Registro, escritura de Registro) en SU cabecera, sin la del portal: 401, cero lecturas.
  K4b  las llaves de otros grupos en la cabecera del portal: 401, cero lecturas.
  K5   llave casi igual (un carácter de más o de menos, o en mayúsculas): 401, cero lecturas.
  K6   la llave del portal en la cabecera de config (GET) y de una ruta de Registro (POST): 401, cero lecturas.
  I1   con la llave bien, sin identidad, quien en blanco, o tipo ajeno: 400, cero lecturas (en cada entrada).
  I2   la identidad que llega con la llave de OTRO grupo, o sin llave, no decide nada: 401, cero lecturas (en cada entrada).
  K3   (servidor aparte) con `PERSONAS_PORTAL_LLAVE` VACÍA: 401 en cada entrada con cabecera vacía, sin cabecera, con la llave de
       Mercadeo o con una cualquiera; cero lecturas.
  I3   (en proceso) la bandera «exige identidad» de la tabla es la que manda.

Lo que NO ve (declarado):
  - La puerta de sesión de la App (`portal_personas`: 401 sin sesión, 403 sin permiso). El programa no la tiene.
  - La puerta de administración de la ruta de Google (`veredicto().entra`: 401; `veredicto().es_admin`: 403). La App la mira antes de
    reenviar; el programa no la tiene, y la foto la da por buena en su driver (`DRIVER_D`).
  - Google real: el doble sustituye solo la llamada HTTP (`PEDIR_GOOGLE`). Las credenciales reales y la respuesta real de Google no se
    prueban aquí; la foto tampoco (ver `doble_google.py`, «Lo que NO imita»).
  - Que la App reenvíe la llave y la identidad: eso es de la App; aquí solo se prueba lo que el programa hace con lo que recibe.
  - La foto se verifica por su hash (CP1). Si alguien cambia un cuerpo y recalcula el SHA256, P2 sigue verde mientras servidor y foto
    coincidan. Quien rehace la foto lo hace desde la App (`tools/generar_portal_de_la_app.py`).
  - Los 400 de validación de la lista (orden, col, desde, limite, ver) y de unir (otra): el código está copiado de la App, pero
    ningún pedido de la foto es un 400 (C2), así que no hay prueba contra la App para esas ramas. Declarado.
  - La rama «resueltos» de por-resolver y la unión de fichas dentro de la ficha (`T_UNIONES_PERSONAS` no se configura en la foto):
    la foto no las ejercita.
  - Tipo de la identidad: solo se comprueba que sea igual al de la ruta (la tabla da «A» o «C»).
  - Las lecturas de sesión (tipo «C»): la foto NO ejercita `autorizado()` ni las guardas de antes del despacho de `do_GET` de la App
    (`frenado`, `fuera_de_alcance`, `falta_el_conteo`): se dan por buenas en su conductor. La puerta de sesión la mira la App antes de
    reenviar; este programa no la ve.
  - Espacios en los bordes de la llave: HTTP los quita antes de llegar; no son una llave distinta, y K5 no los prueba.
  - La foto es de un día: ningún campo de la foto depende de la fecha de hoy (grep de las claves), pero el código sí puede.
"""
import hashlib
import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb as doble_mod  # noqa: E402
import test_contrato_rutas as ctr  # noqa: E402  (su `_arrancar` y `_parar`: el mismo arranque que las pruebas de lectura)
sys.path.insert(0, str(RAIZ / "tools"))
import generar_portal_de_la_app as generador  # noqa: E402  (la fuente de los escenarios de la foto y de su entorno, `ENTORNO_FOTO`)
import doble_google  # noqa: E402  (el doble de la llamada a Google de la parte 8)
import google_contactos  # noqa: E402  (las variables y las claves del conteo, las del programa)

CARPETA = RAIZ / "contrato"
LLAVE_PORTAL = "llave-de-prueba-portal-personas"
LLAVE_ESCRITURA = "llave-de-prueba-escritura-personas"
QUIEN = "Persona de prueba quien"
ERROR_LLAVE = {"error": "llave de servicio inválida"}
ERROR_IDENTIDAD = {"error": "identidad de portal ausente o no corresponde a la ruta"}


def _foto():
    return json.loads((CARPETA / "portal_lectura.json").read_text(encoding="utf-8"))


def _cabeceras(llave=LLAVE_PORTAL, quien=QUIEN, tipo="A"):
    """Las cabeceras del portal. Un valor `None` no se manda; `""` sí."""
    cabeceras = {}
    if llave is not None:
        cabeceras["X-Personas-Portal-Llave"] = llave
    if quien is not None:
        cabeceras["X-Personas-Portal-Quien"] = quien
    if tipo is not None:
        cabeceras["X-Personas-Portal-Tipo"] = tipo
    return cabeceras


def _pedir(puerto, ruta, cabeceras, metodo="GET"):
    """Una petición. `ruta` puede llevar la consulta. GET sin cuerpo; POST con `{}` (las rutas de Registro miran la llave antes)."""
    datos = b"{}" if metodo == "POST" else None
    cabeceras = dict(cabeceras, **({"Content-Type": "application/json"} if datos is not None else {}))
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=datos, method=metodo, headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def _url(pedido):
    """La ruta de un pedido de la foto, con su consulta."""
    return pedido["ruta"] + ("?" + pedido["consulta"] if pedido["consulta"] else "")


def _entorno_comun():
    return dict({
        "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
        "PERSONAS_REGISTRO_LLAVE": ctr.LLAVE_REGISTRO,
        "PERSONAS_REGISTRO_ESCRITURA_LLAVE": LLAVE_ESCRITURA,
        "NOCODB_T_PERSONAS_QUITADAS": doble_mod.T_QUITADAS,
        "NOCODB_T_BANDEJA_PERSONAS": doble_mod.T_BANDEJA,
    }, **generador.ENTORNO_FOTO)     # las tablas de envíos y de uniones de «borrar/revisar»: las mismas que en la foto


def _tabla():
    """Las entradas de la tabla del programa (`servidor.PORTAL_LECTURA`), sacadas de su código, no tecleadas."""
    import servidor
    return servidor


def _ejemplos():
    """Por cada entrada de la tabla, el primer pedido de la foto que casa con su patrón: `{patrón: pedido}`. Si una entrada no tiene
    pedido, la prueba falla (CP2): así ninguna entrada se prueba sin una respuesta real de la App delante."""
    tabla = _tabla().PORTAL_LECTURA
    ejemplos = {}
    for patron in tabla:
        casan = [p for p in _foto()["pedidos"] if re.fullmatch(patron, p["ruta"])]
        ejemplos[patron] = casan[0] if casan else None
    return ejemplos


def _tipo_de_patron(patron):
    """El tipo que la tabla da a una entrada («A» o «C»): lo que la identidad debe traer para esa ruta."""
    return _tabla().PORTAL_LECTURA[patron][1]


def _patron_del_pedido(pedido):
    """La entrada de la tabla que casa con la ruta del pedido de la foto (la de su ejemplo)."""
    casan = [patron for patron in _tabla().PORTAL_LECTURA if re.fullmatch(patron, pedido["ruta"])]
    if len(casan) != 1:
        raise AssertionError("la ruta %s no casa con exactamente una entrada: %s" % (pedido["ruta"], casan))
    return casan[0]


def _tipo_del_pedido(pedido):
    return _tipo_de_patron(_patron_del_pedido(pedido))


def _sin_proyectos(x):
    """La foto de la App todavía trae la lista vieja de «proyectos» (la clave en las cifras y su nombre en `que`); Personas ya no la tiene
    (Tiziano, 22-dic-2026). Se quita del lado de la foto, y solo eso: del lado real, si sale, la comparación falla."""
    if isinstance(x, dict):
        return {k: _sin_proyectos(v) for k, v in x.items() if k != "proyectos"}
    if isinstance(x, list):
        return [_sin_proyectos(v) for v in x if v != "proyectos"]
    return x


class ElPortalDeLectura(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.foto = _foto()
        cls.ejemplos = _ejemplos()
        cls.proceso, cls.puerto, cls.doble = ctr._arrancar(dict(_entorno_comun(), PERSONAS_PORTAL_LLAVE=LLAVE_PORTAL))

    @classmethod
    def tearDownClass(cls):
        ctr._parar(cls.proceso, cls.doble)

    def _sin_leer_nocodb(self, fn):
        """Corre `fn` y comprueba que no hubo ninguna lectura a NocoDB."""
        antes = self.doble.lecturas
        resultado = fn()
        self.assertEqual(self.doble.lecturas, antes, "el servidor leyó NocoDB en un pedido que debía frenar")
        return resultado

    def _entradas(self):
        """Las entradas de la tabla, cada una con su pedido de ejemplo (de la foto)."""
        for patron in _tabla().PORTAL_LECTURA:
            self.assertIsNotNone(self.ejemplos[patron], "la tabla tiene una entrada sin pedido de la foto: %s" % patron)
            yield patron, self.ejemplos[patron]

    def test_CP1_la_foto_tiene_su_sha256(self):
        bytes_foto = (CARPETA / "portal_lectura.json").read_bytes()
        sha_guardado = (CARPETA / "SHA256_portal").read_text(encoding="utf-8").split()[0]
        self.assertEqual(hashlib.sha256(bytes_foto).hexdigest(), sha_guardado)

    def test_CP2_la_tabla_y_la_foto_cubren_lo_mismo_y_todo_es_200(self):
        tabla = _tabla().PORTAL_LECTURA
        for patron in tabla:
            self.assertIsNotNone(self.ejemplos[patron], "entrada de la tabla sin pedido de la foto: %s" % patron)
        for pedido in self.foto["pedidos"]:
            self.assertTrue(any(re.fullmatch(p, pedido["ruta"]) for p in tabla), "pedido de la foto sin entrada: %s" % pedido["ruta"])
        # C2: cada pedido da el código que fija el generador (`RUTAS`, el quinto campo). Además, una caída de NocoDB da el código de su
        # tipo (502 en el portal, 500 en las de sesión, como la App en `do_GET`, 503 en la de Google, como su `except Exception`), y la
        # ficha que no existe, 404. Cada caída va en su propio doble.
        esperados = {nombre: esperado for nombre, _ruta, _consulta, _caidas, esperado in generador.RUTAS}
        for pedido in self.foto["pedidos"]:
            with self.subTest(nombre=pedido["nombre"]):
                self.assertEqual(pedido["status"], esperados[pedido["nombre"]], "C2: la foto no da lo que fija el generador")
                if pedido["caidas"]:
                    esperado = {"C": 500, "D": 503}.get(_tipo_del_pedido(pedido), 502)
                    self.assertEqual(pedido["status"], esperado, "C2: una caída de NocoDB da %s en esta ruta" % esperado)
                elif pedido["nombre"].endswith("_no_existe"):
                    self.assertEqual(pedido["status"], 404, "C2: una ficha que no existe es un 404")

    def test_CP5_la_foto_tiene_un_pedido_por_cada_escenario_del_generador(self):
        """El generador (`generador.RUTAS`) es la fuente de los escenarios. Si la foto pierde uno, esto da rojo aunque se recalcule el
        SHA (CP1 no lo ve)."""
        esperados = sorted(nombre for nombre, *_resto in generador.RUTAS)
        self.assertEqual(sorted(p["nombre"] for p in self.foto["pedidos"]), esperados)

    def test_CP3_tabla_mas_fuera_son_las_rutas_que_la_app_contesta(self):
        tabla = set(_tabla().PORTAL_LECTURA)
        fuera = _tabla().PORTAL_FUERA_DEL_PROGRAMA
        self.assertEqual(tabla & set(fuera), set(), "una ruta está en la tabla y también fuera")
        for patron, motivo in fuera.items():
            self.assertTrue(motivo.strip(), "una salida sin motivo: %s" % patron)
        app = ({r["patron"] for r in self.foto["rutas_de_la_app"]} | {r["patron"] for r in self.foto["rutas_de_sesion_de_la_app"]}
               | {r["patron"] for r in self.foto["rutas_de_tipo_d_de_la_app"]})
        self.assertEqual(tabla | set(fuera), app)

    def test_C3_las_rutas_de_sesion_son_tipo_C_y_las_del_portal_tipo_A(self):
        """El tipo que la tabla da a cada ruta sale de la App: las de `do_GET` bajo `autorizado()` son «C»; las de `portal_personas_get`
        son «A»; la de `veredicto().es_admin` es «D». Si la tabla pone otro tipo, la identidad de la ruta queda mal: esta prueba lo ve."""
        tabla = _tabla().PORTAL_LECTURA
        for r in self.foto["rutas_de_sesion_de_la_app"]:
            with self.subTest(patron=r["patron"]):
                self.assertIn(r["patron"], tabla)
                self.assertEqual(_tipo_de_patron(r["patron"]), "C")
        fuera = _tabla().PORTAL_FUERA_DEL_PROGRAMA
        for r in self.foto["rutas_de_la_app"]:
            with self.subTest(patron=r["patron"]):
                if r["patron"] in tabla:
                    self.assertEqual(_tipo_de_patron(r["patron"]), "A")
                else:
                    self.assertIn(r["patron"], fuera, "ruta del portal de la App que no está ni en la tabla ni fuera")
        de_tipo_d = {r["patron"] for r in self.foto["rutas_de_tipo_d_de_la_app"]}
        for r in self.foto["rutas_de_tipo_d_de_la_app"]:
            with self.subTest(patron=r["patron"]):
                self.assertIn(r["patron"], tabla)
                self.assertEqual(_tipo_de_patron(r["patron"]), "D")
        for patron, valor in tabla.items():
            if valor[1] == "D":
                self.assertIn(patron, de_tipo_d, "entrada de tipo D en la tabla que la App no contesta con puerta de administración")

    def test_P2_cada_pedido_de_la_foto_es_igual_a_la_app(self):
        # Los pedidos con caída van en P4 (su propio doble). Aquí, todos los demás, contra este servidor, con el tipo de su ruta.
        # La columna `instrumento` del doble solo va en el pedido de instrumentos (la foto del portal se sacó sin ella: con ella, el
        # `edicion` de la ficha cambia). La bandera se apaga al terminar.
        try:
            for pedido in self.foto["pedidos"]:
                # Los de tipo D necesitan el doble de Google, que este servidor no tiene: van en `ElConteoDeGoogle`.
                if pedido["caidas"] or _tipo_del_pedido(pedido) == "D":
                    continue
                self.doble.instrumentos = pedido["ruta"] == "/api/persona-instrumentos"
                with self.subTest(ruta=_url(pedido)):
                    codigo, cuerpo = _pedir(self.puerto, _url(pedido), _cabeceras(tipo=_tipo_del_pedido(pedido)))
                    self.assertEqual(codigo, pedido["status"])
                    self.assertEqual(cuerpo, _sin_proyectos(pedido["respuesta"]))
        finally:
            self.doble.instrumentos = False
        self.assertEqual(self.doble.no_get, [], "el doble recibió algo que no es GET")
        self.assertEqual(self.doble.errores, [], "el doble recibió una lectura que no conoce")

    def test_P5_el_buscador_con_menos_de_dos_letras_no_lee_nocodb(self):
        """Igual que la App: `q` de menos de 2 caracteres (ya recortados), o sin `q`, contesta `[]` sin leer. Un `q` con dos letras sí lee."""
        for consulta in ("", "q=", "q=%20", "q=P", "q=%20P%20"):
            with self.subTest(consulta=consulta):
                codigo, cuerpo = self._sin_leer_nocodb(
                    lambda: _pedir(self.puerto, "/api/personas" + ("?" + consulta if consulta else ""), _cabeceras(tipo="C")))
                self.assertEqual((codigo, cuerpo), (200, {"personas": []}))
        # Con dos letras sí se busca. No se afirma que lea NocoDB: la caché de Personas (60 s) puede estar caliente por P2.
        codigo, cuerpo = _pedir(self.puerto, "/api/personas?q=Pe", _cabeceras(tipo="C"))
        self.assertEqual(codigo, 200)
        self.assertTrue(cuerpo["personas"], "con dos letras el buscador tiene que encontrar a alguien del doble")

    def test_P4_las_caidas_de_nocodb_dan_lo_que_dio_la_app(self):
        """Cada pedido con `caidas` corre en SU servidor y doble, con esas caídas (la base no contesta a GET): el mismo código y el mismo
        cuerpo que la App, el doble contó la caída, y no recibió una lectura que no conoce."""
        # Los de tipo D (la caída de Google) van en `ElConteoDeGoogle`: necesitan el doble de Google.
        con_caida = [p for p in self.foto["pedidos"] if p["caidas"] and _tipo_del_pedido(p) != "D"]
        self.assertTrue(con_caida, "la foto no tiene ningún pedido con caída")
        for pedido in con_caida:
            with self.subTest(nombre=pedido["nombre"]):
                proceso, puerto, doble = ctr._arrancar(dict(_entorno_comun(), PERSONAS_PORTAL_LLAVE=LLAVE_PORTAL),
                                                       caidas=tuple(pedido["caidas"]))
                try:
                    codigo, cuerpo = _pedir(puerto, _url(pedido), _cabeceras(tipo=_tipo_del_pedido(pedido)))
                finally:
                    ctr._parar(proceso, doble)
                if pedido["nombre"] == "sesion_instrumentos_caida":
                    # Lo único que leía de NocoDB era la estructura, que ahora vive en `esquema_personas.json`: con NocoDB caído la
                    # ruta contesta 200 con las opciones y no le pide nada.
                    self.assertEqual((codigo, list(cuerpo)), (200, ["instrumentos"]))
                    self.assertEqual(doble.caidas_servidas, 0)
                    continue
                texto_nuevo = str(cuerpo.get("error", "")) if isinstance(cuerpo, dict) else ""
                if (pedido["status"] == 500 and str(pedido["respuesta"].get("error", "")).startswith("NocoDB 500 en GET")
                        and texto_nuevo.startswith("no se pudo leer Personas en Postgres (")):
                    # Motivo: la foto (código viejo) dice «NocoDB 500 en GET /records», frase que sería falsa ahora que la lectura
                    # de Personas va por Postgres. Se exige el mismo 500 y la misma forma; solo el texto cambia a Postgres.
                    # Los demás pedidos se comparan completos.
                    self.assertEqual(codigo, 500)
                    self.assertEqual(set(cuerpo), {"error"})
                else:
                    self.assertEqual((codigo, cuerpo), (pedido["status"], _sin_proyectos(pedido["respuesta"])))
                self.assertGreater(doble.caidas_servidas, 0, "la caída no se usó: la App no leyó NocoDB")
                self.assertEqual(doble.errores, [], "el doble recibió una lectura que no conoce")

    def test_K1_sin_cabecera_de_llave_401_sin_leer(self):
        for patron, pedido in self._entradas():
            with self.subTest(patron=patron):
                codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), _cabeceras(llave=None)))
                self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))

    def test_K2_llave_vacia_401_sin_leer(self):
        for patron, pedido in self._entradas():
            with self.subTest(patron=patron):
                codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), _cabeceras(llave="")))
                self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))

    def test_K4_llaves_de_otros_grupos_en_su_propia_cabecera_401_sin_leer(self):
        # Cada llave ajena va en SU cabecera (la de su grupo), sin la del portal: el portal no la acepta.
        ajenas = [("X-Personas-Lectura-Llave", doble_mod.LLAVE_LECTURA),
                  ("X-Personas-Registro-Llave", ctr.LLAVE_REGISTRO),
                  ("X-Personas-Registro-Escritura-Llave", LLAVE_ESCRITURA)]
        for patron, pedido in self._entradas():
            for cabecera, valor in ajenas:
                with self.subTest(patron=patron, cabecera=cabecera):
                    cabeceras = {cabecera: valor, "X-Personas-Portal-Quien": QUIEN, "X-Personas-Portal-Tipo": _tipo_de_patron(patron)}
                    codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), cabeceras))
                    self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))

    def test_K4b_llaves_de_otros_grupos_en_la_cabecera_del_portal_401_sin_leer(self):
        otras = [doble_mod.LLAVE_LECTURA, ctr.LLAVE_REGISTRO, LLAVE_ESCRITURA]
        for patron, pedido in self._entradas():
            for otra in otras:
                with self.subTest(patron=patron, otra=otra[:6]):
                    codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), _cabeceras(llave=otra)))
                    self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))

    def test_K5_llaves_casi_iguales_401_sin_leer(self):
        # Los espacios de los bordes no van: HTTP los quita de la cabecera antes de llegar al programa (medido: `" llave"` llega
        # igual que `"llave"`), así que no son una llave distinta.
        casi = [LLAVE_PORTAL + "x", LLAVE_PORTAL[:-1], LLAVE_PORTAL.upper()]
        for patron, pedido in self._entradas():
            for llave in casi:
                with self.subTest(patron=patron, llave=llave[-3:]):
                    codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), _cabeceras(llave=llave)))
                    self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))

    def test_K6_la_llave_del_portal_en_las_cabeceras_de_otras_rutas_401_sin_leer(self):
        # La llave del portal, en la cabecera que esas rutas miran, no abre: ni config ni una de Registro.
        ajenas = [("GET", "/api/servicio/personas/config", "X-Personas-Lectura-Llave"),
                  ("POST", "/api/servicio/personas/credito", "X-Personas-Registro-Llave")]
        for metodo, ruta, cabecera in ajenas:
            with self.subTest(ruta=ruta, cabecera=cabecera):
                antes = self.doble.lecturas
                codigo, cuerpo = _pedir(self.puerto, ruta, {cabecera: LLAVE_PORTAL}, metodo)
                self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))
                self.assertEqual(self.doble.lecturas, antes, "el servidor leyó NocoDB en un pedido que debía frenar")

    def test_I1_sin_identidad_o_con_tipo_ajeno_400_sin_leer(self):
        # Por cada entrada, los casos salen de SU tipo: el tipo de las otras dos puertas («A», «B», «C») son las que no son el de la ruta.
        # Así una ruta de tipo C con «A» (y una de «A» con «C») da 400: la prueba lo ve si la tabla afloja la comparación.
        for patron, pedido in self._entradas():
            tipo = _tipo_de_patron(patron)
            casos = [
                ("sin quien", _cabeceras(quien=None, tipo=tipo)),
                ("quien en blanco", _cabeceras(quien="   ", tipo=tipo)),
                ("sin tipo", _cabeceras(tipo=None)),
            ] + [("tipo %s en ruta %s" % (ajeno, tipo), _cabeceras(tipo=ajeno))
                 for ajeno in ("A", "B", "C", "D") if ajeno != tipo]
            for nombre, cabeceras in casos:
                with self.subTest(patron=patron, caso=nombre):
                    codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), cabeceras))
                    self.assertEqual((codigo, cuerpo), (400, ERROR_IDENTIDAD))

    def test_I2_la_identidad_del_navegador_no_decide_sin_la_llave_del_portal(self):
        for patron, pedido in self._entradas():
            for llave in [doble_mod.LLAVE_LECTURA, None]:
                with self.subTest(patron=patron, llave=None if llave is None else "otra"):
                    cabeceras = _cabeceras(llave=llave, quien="Quien sea", tipo=_tipo_de_patron(patron))
                    codigo, cuerpo = self._sin_leer_nocodb(lambda: _pedir(self.puerto, _url(pedido), cabeceras))
                    self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))


class ElPortalSinLlaveEnLaVariable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ejemplos = _ejemplos()
        cls.proceso, cls.puerto, cls.doble = ctr._arrancar(dict(_entorno_comun(), PERSONAS_PORTAL_LLAVE=""))

    @classmethod
    def tearDownClass(cls):
        ctr._parar(cls.proceso, cls.doble)

    def test_K3_variable_vacia_no_acepta_ninguna_llave_y_no_lee(self):
        pruebas = [("cabecera vacia", ""), ("sin cabecera", None), ("llave de Mercadeo", doble_mod.LLAVE_LECTURA),
                   ("llave cualquiera", "llave-cualquiera")]
        for patron in _tabla().PORTAL_LECTURA:
            pedido = self.ejemplos[patron]
            self.assertIsNotNone(pedido)
            for nombre, llave in pruebas:
                with self.subTest(patron=patron, caso=nombre):
                    antes = self.doble.lecturas
                    codigo, cuerpo = _pedir(self.puerto, _url(pedido), _cabeceras(llave=llave))
                    self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))
                    self.assertEqual(self.doble.lecturas, antes)


class ElFlagDeIdentidadManda(unittest.TestCase):
    """En proceso: con la bandera de «exige identidad» en `False`, la ruta contesta sin identidad (la bandera de la tabla es la que manda)."""

    def test_I3_bandera_falsa_no_pide_identidad(self):
        import base
        import servidor
        doble = doble_mod.Doble()
        url = doble.arrancar()
        tabla = {"/api/portal-personas/nueva": ("nueva", servidor.PORTAL_TIPO_A, False)}
        servidor_http = ThreadingHTTPServer(("127.0.0.1", 0), servidor.Manejador)
        threading.Thread(target=servidor_http.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        try:
            with mock.patch.object(servidor, "PORTAL_LECTURA", tabla), \
                    mock.patch.object(servidor, "LLAVE_PERSONAS_PORTAL", LLAVE_PORTAL), \
                    \
                    mock.patch.object(base, "esquema_personas", lambda: list(doble_mod.COLUMNAS_META[doble_mod.T_PERSONAS])):
                codigo, cuerpo = _pedir(servidor_http.server_address[1], "/api/portal-personas/nueva", _cabeceras(quien=None, tipo=None))
                nueva = [p for p in _foto()["pedidos"] if p["ruta"] == "/api/portal-personas/nueva"][0]
                self.assertEqual((codigo, cuerpo), (nueva["status"], nueva["respuesta"]))
        finally:
            servidor_http.shutdown()
            servidor_http.server_close()
            doble.parar()


GANCHO_GOOGLE = RAIZ / "tests" / "servidor_con_google_falso.py"


def _arrancar_google(escenario, caidas=()):
    """Un servidor del repo con el doble de Google de `escenario` (sus variables, salvo en «sin credencial»). Devuelve (proceso, puerto,
    doble). Corre `tests/servidor_con_google_falso.py`, que es `servidor.py` con `PEDIR_GOOGLE` cambiado: el resto es el código real."""
    modo = "sin_token" if escenario == "sin_token" else "ok"
    extra = dict(_entorno_comun(), PERSONAS_PORTAL_LLAVE=LLAVE_PORTAL, **doble_google.entorno(escenario))
    return ctr._arrancar(extra, caidas=caidas, script=GANCHO_GOOGLE, argumentos=(modo,))


class ElDobleDeGoogle(unittest.TestCase):
    def test_G0_el_doble_usa_las_variables_de_la_app_y_sin_credencial_no_pone_ninguna(self):
        # El doble lleva los mismos nombres de variable que `google_contactos` (los de la App); sin credencial, no pone ninguna.
        self.assertEqual(set(doble_google.VARIABLES_DE_PRUEBA), set(google_contactos.VARIABLES))
        self.assertEqual(doble_google.entorno("sin_credencial"), {})
        self.assertEqual(set(doble_google.entorno("ok")), set(google_contactos.VARIABLES))


class ElConteoDeGoogle(unittest.TestCase):
    """La ruta de tipo D (parte 8) con el doble de Google. Cada escenario de la foto corre en su propio servidor (la variable de Google
    y el `PEDIR_GOOGLE` del lanzador cambian por escenario)."""

    @classmethod
    def setUpClass(cls):
        cls.foto = _foto()
        cls.pedidos_d = [p for p in cls.foto["pedidos"] if _tipo_del_pedido(p) == "D"]
        cls.pedido_ok = [p for p in cls.pedidos_d if p["nombre"] == "google_conteo"][0]
        cls.proceso, cls.puerto, cls.doble = _arrancar_google("ok")

    @classmethod
    def tearDownClass(cls):
        ctr._parar(cls.proceso, cls.doble)

    def test_G1_cada_pedido_de_google_de_la_foto_es_igual_a_la_app_y_lee_lo_mismo(self):
        """Mismo código, mismo cuerpo y MISMAS lecturas a NocoDB que la App (`lecturas_a_nocodb` de la foto). Cada escenario en su
        servidor: «sin token» y «sin credencial» no leen NocoDB; en la caída de NocoDB el doble cuenta una caída servida (no una lectura)."""
        self.assertTrue(self.pedidos_d, "la foto no tiene pedidos de tipo D")
        for pedido in self.pedidos_d:
            with self.subTest(nombre=pedido["nombre"]):
                escenario = generador.ESCENARIO_GOOGLE.get(pedido["nombre"], "ok")
                proceso, puerto, doble = _arrancar_google(escenario, caidas=tuple(pedido["caidas"]))
                try:
                    codigo, cuerpo = _pedir(puerto, _url(pedido), _cabeceras(tipo="D"))
                finally:
                    ctr._parar(proceso, doble)
                self.assertEqual((codigo, cuerpo), (pedido["status"], _sin_proyectos(pedido["respuesta"])))
                self.assertEqual(doble.lecturas, pedido["lecturas_a_nocodb"], "las lecturas a NocoDB no son las de la App")
                self.assertEqual(doble.no_get, [], "el doble recibió algo que no es GET")
                self.assertEqual(doble.errores, [], "el doble recibió una lectura que no conoce")
                if pedido["caidas"]:
                    self.assertGreater(doble.caidas_servidas, 0, "la caída no se usó: la App no leyó NocoDB")

    def test_G2_sin_llave_o_con_otra_401_y_no_se_lee(self):
        # Con el servidor de Google ya puesto, una llave ausente, vacía, de otro grupo o casi igual frena antes de Google y de NocoDB.
        casos = [("sin cabecera", None), ("vacía", ""), ("de Mercadeo", doble_mod.LLAVE_LECTURA), ("casi igual", LLAVE_PORTAL + "x")]
        for nombre, llave in casos:
            with self.subTest(caso=nombre):
                antes = self.doble.lecturas
                codigo, cuerpo = _pedir(self.puerto, _url(self.pedido_ok), _cabeceras(llave=llave, tipo="D"))
                self.assertEqual((codigo, cuerpo), (401, ERROR_LLAVE))
                self.assertEqual(self.doble.lecturas, antes, "el servidor leyó NocoDB en un pedido que debía frenar")

    def test_G3_identidad_que_no_es_de_tipo_D_o_no_tiene_quien_400_y_no_se_lee(self):
        # La ruta de administración solo entra con identidad de tipo «D». Otro tipo, sin tipo, o un `quien` vacío: 400, sin Google ni NocoDB.
        casos = [("sin tipo", _cabeceras(tipo=None)),
                 ("sin quien", _cabeceras(quien=None, tipo="D")),
                 ("quien en blanco", _cabeceras(quien="   ", tipo="D"))] + \
                [("tipo %s" % t, _cabeceras(tipo=t)) for t in ("A", "B", "C")]
        for nombre, cabeceras in casos:
            with self.subTest(caso=nombre):
                antes = self.doble.lecturas
                codigo, cuerpo = _pedir(self.puerto, _url(self.pedido_ok), cabeceras)
                self.assertEqual((codigo, cuerpo), (400, ERROR_IDENTIDAD))
                self.assertEqual(self.doble.lecturas, antes, "el servidor leyó NocoDB en un pedido que debía frenar")

    def test_G4_la_respuesta_es_solo_cifras_sin_nombres_ni_numeros_de_nadie(self):
        # La respuesta de éxito trae las claves del conteo y nada que identifique a una persona de la libreta ni de la base.
        codigo, cuerpo = _pedir(self.puerto, _url(self.pedido_ok), _cabeceras(tipo="D"))
        self.assertEqual(codigo, 200)
        self.assertEqual(set(cuerpo), set(google_contactos.CLAVES_CONTEO))
        texto = json.dumps(cuerpo, ensure_ascii=False)
        self.assertNotIn("@", texto)
        for nombre in ("Persona de prueba", "Nombre distinto", "Sin ficha", "Sin nada"):
            self.assertNotIn(nombre, texto)
        self.assertIsNone(re.search(r"\d{7,}", texto), "la respuesta trae un número largo (un teléfono)")


if __name__ == "__main__":
    unittest.main()
