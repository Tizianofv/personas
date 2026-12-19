# -*- coding: utf-8 -*-
"""La lectura de nombres por id para la página de Proyectos (`POST /api/servicio/personas/proyectos/nombres`) de `servidor.py`.

Llave PROPIA de Proyectos (`PERSONAS_PROYECTOS_LLAVE`, cabecera `X-Personas-Proyectos-Llave`). Todo con el doble de NocoDB de
`tests/doble_nocodb.py` (127.0.0.1); el servidor es un proceso aparte, como en `test_buscar_proyectos.py`.

  N1  con `PERSONAS_PROYECTOS_LLAVE` VACÍA: 503 con cualquier cabecera, y no se lee NocoDB.
  N2  con la variable llena: sin cabecera, vacía, mala, y las llaves de OTROS grupos en la cabecera de Proyectos: 401, y no se lee NocoDB.
  N3  con la llave de Proyectos: 200, y cada ficha trae la FICHA COMPLETA: `id` (no `Id`), `nombre`, `telefono`, `nombre_whatsapp`, y
      las demás columnas de la tabla (orden de Tiziano, 18-dic-2026, PRINCIPIOS 2: «Persona debe pasar todos los datos»).
  N4  UNA entrada por cada id pedido distinto, en el orden pedido: un id que no existe sale como `estado` «no_existe»; una ficha
      quitada, como `estado` «quitada»; una unida, como la ficha que quedó (`id`) con `unida_desde` = el id pedido; lista vacía da `[]`.
  N11 cadena de dos saltos (A unida a B, B unida a C): sale C, con `unida_desde` = A.
  N5  la pareja: la llave de Registro no abre la ruta de Proyectos, y la de Proyectos no abre `/buscar`, `credito`, `creditos-vivos`
      ni `proyectos/buscar` (401). La de Proyectos no abre la ruta de nombres con la cabecera de Registro.
  N6  la respuesta trae los datos que la ficha tiene: teléfono secundario, correo, instagram y notas salen (la ficha entera). Mutación:
      recortar los campos (una lista de campos en la lectura) debe dejar esto rojo.
  N10 una unida cuyo destino no existe sale como `estado` «unida» con `unida_a`, sin datos de la ficha.
  N9  el EQUIPO: la ficha con la marca de equipo también sale completa (orden de Tiziano, 18-dic-2026: la regla de `personas_equipo.py`
      queda superada en esta ruta). Su teléfono sale.
  N7  cuerpo malo (tipos, texto en vez de entero, cero, decimal, booleano, claves de más o de menos, no JSON, lista) y tope: 51 ids
      son 400, 50 son 200; en todos los 400 no se lee NocoDB.
  N8  UNA línea `[PROYECTOS-NOMBRES]` por pedido, también por los rechazados, y ninguna línea trae un nombre, un teléfono ni una nota.
"""
import copy
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba
import doble_nocodb as doble_mod  # noqa: E402

LLAVE_PROYECTOS = "llave-de-prueba-proyectos-personas"
LLAVE_REGISTRO = "llave-de-prueba-registro-personas"
RUTA_NOMBRES = "/api/servicio/personas/proyectos/nombres"
RUTA_PROYECTOS = "/api/servicio/personas/proyectos/buscar"
RUTA_BUSCAR = "/api/servicio/personas/buscar"
RUTA_CREDITO = "/api/servicio/personas/credito"
RUTA_CREDITOS_VIVOS = "/api/servicio/personas/creditos-vivos"
CABECERA_PROYECTOS = "X-Personas-Proyectos-Llave"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
ERROR_LLAVE = {"error": "llave de servicio inválida"}
SECRETOS = ("nota de prueba secreta", "18091112233", "p1@ejemplo.test", "@p1prueba")   # lo que NUNCA sale a Proyectos
TELEFONO_CLIENTE = "18097770001"          # el principal de la ficha 1 (cliente): sí sale desde el 18-dic-2026
WHATSAPP_CLIENTE = "MJ prueba"
TELEFONO_EQUIPO = "18097770002"           # la ficha 2 es del EQUIPO en esta prueba: su teléfono SÍ sale (ficha completa)
COL_EQUIPO = "equipo_miembro"             # base.EQUIPO_COLUMNAS["marca"]
TOPE = 50


def _puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _arrancar(llave_proyectos, salida):
    """Arranca `servidor.py` contra un doble nuevo. `llave_proyectos` es el valor de `PERSONAS_PROYECTOS_LLAVE` ("" = vacía)."""
    doble = doble_mod.Doble()
    url_doble = doble.arrancar()
    puerto = _puerto_libre()
    entorno = {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
        "HOST": "127.0.0.1", "PORT": str(puerto),
        "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
        "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
        "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
        "PERSONAS_PROYECTOS_LLAVE": llave_proyectos,
        "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
    }
    entorno = pg_prueba.con_url(entorno)
    proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                               stdout=salida, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if proceso.poll() is not None:
            break
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
            return proceso, puerto, doble
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("el servidor del repo no levantó")


def _parar(proceso, doble):
    if proceso.poll() is None:
        proceso.terminate()
        proceso.wait(timeout=10)
    doble.parar()


def _post(puerto, ruta, cuerpo_crudo, cabeceras):
    """POST con los bytes tal cual y estas cabeceras. Devuelve (código, cuerpo en texto)."""
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=cuerpo_crudo, method="POST",
                                 headers=dict({"Content-Type": "application/json"}, **cabeceras))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def _pedir(puerto, ids, cabeceras=None):
    cuerpo = json.dumps({"ids": ids}).encode("utf-8")
    codigo, texto = _post(puerto, RUTA_NOMBRES, cuerpo, cabeceras if cabeceras is not None else {})
    return codigo, json.loads(texto)


def _claves_de(v, acumulado=None):
    """Todas las claves de diccionario que aparecen en la respuesta, a cualquier profundidad (recorre listas y diccionarios)."""
    acumulado = set() if acumulado is None else acumulado
    if isinstance(v, dict):
        for k, x in v.items():
            acumulado.add(k)
            _claves_de(x, acumulado)
    elif isinstance(v, list):
        for x in v:
            _claves_de(x, acumulado)
    return acumulado


def _leer(salida):
    salida.seek(0)
    return salida.read().decode("utf-8")


class SinVariable(unittest.TestCase):
    """N1: con `PERSONAS_PROYECTOS_LLAVE` vacía, la ruta contesta 503 y no lee nada."""

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar("", cls.salida)

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()

    def test_N1_sin_variable_503_con_cualquier_cabecera_y_sin_leer(self):
        cabeceras = [{}, {CABECERA_PROYECTOS: ""}, {CABECERA_PROYECTOS: LLAVE_PROYECTOS}, {CABECERA_PROYECTOS: "x"},
                     {CABECERA_REGISTRO: LLAVE_REGISTRO}, {CABECERA_LECTURA: doble_mod.LLAVE_LECTURA}]
        for cabecera in cabeceras:
            antes = self.doble.lecturas
            codigo, cuerpo = _pedir(self.puerto, [1, 2], cabeceras=cabecera)
            self.assertEqual(codigo, 503, cabecera)
            self.assertIn("error", cuerpo)
            self.assertEqual(self.doble.lecturas, antes, "leyó NocoDB con la variable vacía: %r" % cabecera)


class ConVariable(unittest.TestCase):
    """N2 a N8, con la llave de Proyectos puesta. La ficha 1 lleva notas, teléfono secundario, instagram: solo para N6."""

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.guardado_tablas = copy.deepcopy(doble_mod.TABLAS)
        cls.guardado_meta = copy.deepcopy(doble_mod.COLUMNAS_META)
        filas = [dict(f) for f in doble_mod.PERSONAS]
        filas[0].update({"notas": SECRETOS[0], "telefono_2": "18091112233", "instagram": "@p1prueba",
                         "nombre_whatsapp": WHATSAPP_CLIENTE})
        filas[1].update({COL_EQUIPO: True})          # la ficha 2 es del equipo: sin teléfono ni WhatsApp hacia Proyectos
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = filas
        doble_mod.COLUMNAS_META[doble_mod.T_PERSONAS] = doble_mod.COLUMNAS_META[doble_mod.T_PERSONAS] + [
            {"title": "notas", "uidt": "LongText", "system": False}]
        cls.proceso, cls.puerto, cls.doble = _arrancar(LLAVE_PROYECTOS, cls.salida)

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()
        doble_mod.TABLAS.clear()
        doble_mod.TABLAS.update(cls.guardado_tablas)
        doble_mod.COLUMNAS_META.clear()
        doble_mod.COLUMNAS_META.update(cls.guardado_meta)

    def test_N2_llave_mala_o_ausente_401_y_sin_leer(self):
        cabeceras = [{}, {CABECERA_PROYECTOS: ""}, {CABECERA_PROYECTOS: "llave-equivocada"},
                     {CABECERA_REGISTRO: LLAVE_REGISTRO}, {CABECERA_LECTURA: doble_mod.LLAVE_LECTURA},
                     {CABECERA_REGISTRO: LLAVE_PROYECTOS},
                     # Las llaves de OTROS grupos puestas en la cabecera de Proyectos: si la ruta las aceptara, esto sale verde.
                     {CABECERA_PROYECTOS: LLAVE_REGISTRO}, {CABECERA_PROYECTOS: doble_mod.LLAVE_LECTURA}]
        for cabecera in cabeceras:
            antes = self.doble.lecturas
            codigo, cuerpo = _pedir(self.puerto, [1], cabeceras=cabecera)
            self.assertEqual(codigo, 401, cabecera)
            self.assertEqual(cuerpo, ERROR_LLAVE)
            self.assertEqual(self.doble.lecturas, antes, "leyó NocoDB sin la llave de Proyectos: %r" % cabecera)

    def test_N3_con_la_llave_200_y_ficha_completa_en_cada_persona(self):
        codigo, cuerpo = _pedir(self.puerto, [1, 2], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(codigo, 200)
        self.assertEqual(sorted(cuerpo), ["personas"])
        self.assertEqual(len(cuerpo["personas"]), 2)
        cliente, equipo = cuerpo["personas"]
        for fila in (cliente, equipo):
            self.assertIn("id", fila)
            self.assertNotIn("Id", fila)
            self.assertIn("telefono", fila)
            self.assertIn("nombre_whatsapp", fila)
        self.assertEqual(set(cliente) - {"id"}, (set(doble_mod.PERSONAS[0]) - {"Id"}) | {"notas", "estado"})
        self.assertEqual(cliente["estado"], "viva")
        self.assertEqual([f["nombre"] for f in cuerpo["personas"]], ["Persona de prueba 1", "Persona de prueba 2"])

    def test_N4_una_entrada_por_id_pedido_con_su_id_y_unida_desde(self):
        # Cada caso: los ids pedidos → lo que sale, UNA entrada por id pedido distinto, en orden: (id de la entrada, unida_desde, estado).
        casos = {
            (2, 1): [(2, None, "viva"), (1, None, "viva")],
            (1, 1, 2): [(1, None, "viva"), (2, None, "viva")],
            (1, 999, 2): [(1, None, "viva"), (999, None, "no_existe"), (2, None, "viva")],
            (1, 3, 2): [(1, None, "viva"), (3, None, "quitada"), (2, None, "viva")],
            (1, 4, 2): [(1, None, "viva"), (1, 4, "viva"), (2, None, "viva")],   # 4 unida a 1: sale 1 con unida_desde 4
            (4,): [(1, 4, "viva")],
            (3,): [(3, None, "quitada")],
            (999,): [(999, None, "no_existe")],
            (): [],
        }
        for ids, esperado in casos.items():
            codigo, cuerpo = _pedir(self.puerto, list(ids), cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
            self.assertEqual(codigo, 200, ids)
            obtenido = [(f["id"], f.get("unida_desde"), f["estado"]) for f in cuerpo["personas"]]
            self.assertEqual(obtenido, esperado, ids)
        _, con_quitada = _pedir(self.puerto, [3], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(con_quitada["personas"][0]["nombre"], doble_mod.PERSONAS[2]["nombre"])
        _, con_unida = _pedir(self.puerto, [4], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(con_unida["personas"][0]["nombre"], doble_mod.PERSONAS[0]["nombre"])
        self.assertEqual(con_unida["personas"][0]["unida_desde"], 4)

    def test_N4b_lista_vacia_no_lee_nocodb(self):
        antes = self.doble.lecturas
        codigo, cuerpo = _pedir(self.puerto, [], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual((codigo, cuerpo), (200, {"personas": []}))
        self.assertEqual(self.doble.lecturas, antes)

    def test_N5_la_pareja_no_se_abre_entre_grupos(self):
        antes = self.doble.lecturas
        codigo, _ = _pedir(self.puerto, [1], cabeceras={CABECERA_PROYECTOS: LLAVE_REGISTRO})
        self.assertEqual(codigo, 401, "la llave de Registro abrió la ruta de nombres")
        self.assertEqual(self.doble.lecturas, antes)
        codigo, _ = _pedir(self.puerto, [1], cabeceras={CABECERA_REGISTRO: LLAVE_PROYECTOS})
        self.assertEqual(codigo, 401, "la llave de Proyectos, en la cabecera de Registro, abrió la ruta de nombres")
        self.assertEqual(self.doble.lecturas, antes)
        for ruta, cuerpo in ((RUTA_BUSCAR, {"q": "Persona de prueba", "limite": 3}), (RUTA_CREDITO, {"telefono": "18097770001"}),
                             (RUTA_CREDITOS_VIVOS, {}), (RUTA_PROYECTOS, {"q": "Persona de prueba", "limite": 3})):
            antes = self.doble.lecturas
            codigo, _ = _post(self.puerto, ruta, json.dumps(cuerpo).encode("utf-8"), {CABECERA_REGISTRO: LLAVE_PROYECTOS})
            if ruta == RUTA_PROYECTOS:
                codigo, _ = _post(self.puerto, ruta, json.dumps(cuerpo).encode("utf-8"), {CABECERA_PROYECTOS: LLAVE_REGISTRO})
            self.assertEqual(codigo, 401, "la llave de Proyectos o la de Registro abrió " + ruta)
            self.assertEqual(self.doble.lecturas, antes, ruta)
        codigo, _ = _pedir(self.puerto, [1], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(codigo, 200)
        codigo, _ = _post(self.puerto, RUTA_BUSCAR, json.dumps({"q": "Persona de prueba", "limite": 3}).encode("utf-8"),
                          {CABECERA_REGISTRO: LLAVE_REGISTRO})
        self.assertEqual(codigo, 200, "la llave de Registro debe seguir abriendo /buscar")

    def test_N6_la_respuesta_no_trae_contacto_ni_notas(self):
        codigo, cuerpo = _pedir(self.puerto, [1], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(codigo, 200)
        texto = json.dumps(cuerpo, ensure_ascii=False)
        self.assertIn("Persona de prueba 1", texto)
        self.assertIn(TELEFONO_CLIENTE, texto, "el teléfono del cliente debe salir")
        self.assertIn(WHATSAPP_CLIENTE, texto, "el nombre de WhatsApp del cliente debe salir")
        for secreto in SECRETOS:
            self.assertIn(secreto, texto, "no salió un dato de la ficha completa: " + secreto)

    def test_N7_cuerpo_malo_y_tope(self):
        cuerpos = [b'{"ids": "1"}', b'{"ids": ["1"]}', b'{"ids": [0]}', b'{"ids": [-1]}', b'{"ids": [1.0]}', b'{"ids": [true]}',
                   b'{"ids": [null]}', b'{"ids": [1], "x": 1}', b'{}', b'{"ids": 1}', b"no es json", b"[]", b'{"id": [1]}']
        cuerpos.append(json.dumps({"ids": [1] * (TOPE + 1)}).encode("utf-8"))
        for crudo in cuerpos:
            antes = self.doble.lecturas
            codigo, _ = _post(self.puerto, RUTA_NOMBRES, crudo, {CABECERA_PROYECTOS: LLAVE_PROYECTOS})
            self.assertEqual(codigo, 400, crudo[:60])
            self.assertEqual(self.doble.lecturas, antes, "leyó NocoDB con un cuerpo malo: %r" % crudo[:60])
        codigo, cuerpo = _pedir(self.puerto, list(range(1, TOPE + 1)), cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(codigo, 200, "%d ids deben pasar" % TOPE)
        # De 1 a 50: una entrada por id pedido. 1 y 2 vivas; 3 quitada; 4 unida a 1 (entrada 1 con unida_desde 4); del 5 al 50 no existen.
        self.assertEqual(len(cuerpo["personas"]), TOPE)
        self.assertEqual([(f["id"], f["estado"]) for f in cuerpo["personas"][:4]],
                         [(1, "viva"), (2, "viva"), (3, "quitada"), (1, "viva")])
        self.assertTrue(all(f["estado"] == "no_existe" for f in cuerpo["personas"][4:]))

    def test_N8_una_linea_por_pedido_sin_datos(self):
        antes = _leer(self.salida).count("[PROYECTOS-NOMBRES]")
        _pedir(self.puerto, [1, 2], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        _pedir(self.puerto, [1, 2], cabeceras={CABECERA_PROYECTOS: "mala"})
        _post(self.puerto, RUTA_NOMBRES, b'{"ids": ["Persona de prueba 1"]}', {CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        lineas = [l for l in _leer(self.salida).splitlines() if "[PROYECTOS-NOMBRES]" in l]
        self.assertEqual(len(lineas) - antes, 3, "tres pedidos, tres líneas")
        for linea in lineas:
            for dato in ("Persona de prueba", "18097770001", "p1@ejemplo.test", "nota", "@p1prueba"):
                self.assertNotIn(dato, linea)
        self.assertIn("codigo=200", lineas[-3])
        self.assertIn("codigo=401", lineas[-2])
        self.assertIn("codigo=400", lineas[-1])

    def test_N10_unida_sin_destino_resuelto_sale_como_unida_sin_datos(self):
        original = copy.deepcopy(doble_mod.TABLAS[doble_mod.T_PERSONAS])
        try:
            filas = copy.deepcopy(original)
            for f in filas:
                if f["Id"] == 4:
                    f["unida_a"] = 999            # destino que no existe en la tabla
            doble_mod.TABLAS[doble_mod.T_PERSONAS] = filas
            codigo, cuerpo = _pedir(self.puerto, [4], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
            self.assertEqual((codigo, cuerpo), (200, {"personas": [{"id": 4, "estado": "unida", "unida_a": 999}]}))
        finally:
            doble_mod.TABLAS[doble_mod.T_PERSONAS] = original

    def test_N11_cadena_de_dos_saltos_devuelve_la_ultima_ficha(self):
        original = copy.deepcopy(doble_mod.TABLAS[doble_mod.T_PERSONAS])
        try:
            filas = copy.deepcopy(original)
            for f in filas:
                if f["Id"] == 4:
                    f["unida_a"] = 2              # A (4) se unió a B (2)
                if f["Id"] == 2:
                    f["unida_a"] = 1              # B (2) se unió a C (1)
            doble_mod.TABLAS[doble_mod.T_PERSONAS] = filas
            codigo, cuerpo = _pedir(self.puerto, [4], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
            self.assertEqual(codigo, 200)
            self.assertEqual(len(cuerpo["personas"]), 1)
            entrada = cuerpo["personas"][0]
            self.assertEqual(entrada["id"], 1, "debe salir C (la última), no B")
            self.assertEqual(entrada["unida_desde"], 4)
            self.assertEqual(entrada["estado"], "viva")
            self.assertEqual(entrada["nombre"], doble_mod.PERSONAS[0]["nombre"])
        finally:
            doble_mod.TABLAS[doble_mod.T_PERSONAS] = original

    def test_N9_la_ficha_del_equipo_sale_completa_con_su_telefono(self):
        codigo, cuerpo = _pedir(self.puerto, [1, 2], cabeceras={CABECERA_PROYECTOS: LLAVE_PROYECTOS})
        self.assertEqual(codigo, 200)
        cliente, equipo = cuerpo["personas"]
        self.assertEqual(cliente["telefono"], TELEFONO_CLIENTE)
        self.assertEqual(cliente["nombre_whatsapp"], WHATSAPP_CLIENTE)
        self.assertEqual(equipo["id"], 2)
        self.assertEqual(equipo["telefono"], TELEFONO_EQUIPO, "la ficha del equipo sale completa por esta ruta (orden del 18-dic-2026)")
        self.assertEqual(equipo[COL_EQUIPO], True)


if __name__ == "__main__":
    unittest.main()
