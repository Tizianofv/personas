# -*- coding: utf-8 -*-
"""La puerta de Lucy a Personas (`POST /api/servicio/personas/lucy/buscar` y `POST .../lucy/fichas-por-id`) de `servidor.py`.

Llave PROPIA de Lucy (`PERSONAS_LUCY_LLAVE`, cabecera `X-Personas-Lucy-Llave`), la misma de `por-resolver`. Todo con el doble de NocoDB
de `tests/doble_nocodb.py` (127.0.0.1); el servidor es un proceso aparte.

  L1  con `PERSONAS_LUCY_LLAVE` VACÍA: 503 con cualquier cabecera, en las dos rutas, y no se lee NocoDB.
  L2  con la variable llena: sin cabecera, vacía, mala, y las llaves de OTROS grupos (Registro, Lectura, Proyectos, Portal) en la
      cabecera de Lucy: 401, y no se lee NocoDB.
  L3  `lucy/buscar` con la llave de Lucy: 200 y, para cada texto, los mismos ids y el mismo orden que `/buscar` (con la de Registro),
      con tope de 20: `limite` 20 se acepta, 21 es 400 (y `/buscar` sigue con 12).
  L4  la ficha ENTERA en la búsqueda: `Id`, `telefono`, `email`, `notas`... salen (PRINCIPIOS 2); las fichas unidas y quitadas no salen.
  L5  `lucy/fichas-por-id`: viva con su ficha entera; quitada con `estado` «quitada»; unida con la ficha que quedó y `unida_desde`;
      un id que no existe, `estado` «no_existe» (200); lectura caída, 502 (no es «no existe»).
  L6  cuerpo malo (tipos, claves de más o de menos, texto, cero, más de 50 ids) → 400 y no se lee NocoDB.
  L7  la pareja: la llave de Lucy no abre `/buscar`, `/credito`, `/creditos-vivos`, `proyectos/buscar` ni `proyectos/nombres` (401); la
      de Registro, Proyectos y Portal no abren las de Lucy (401). Ninguna lee NocoDB con la llave equivocada.
  L8  UNA línea `[LUCY-SERVICIO]` por pedido, también por los rechazados, y ninguna línea trae un nombre, un teléfono ni un id.
"""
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

import doble_nocodb as doble_mod  # noqa: E402

LLAVE_LUCY = "llave-de-prueba-lucy-personas"
LLAVE_REGISTRO = "llave-de-prueba-registro-personas"
LLAVE_PROYECTOS = "llave-de-prueba-proyectos-personas"
LLAVE_PORTAL = "llave-de-prueba-portal-personas"
RUTA_LUCY_BUSCAR = "/api/servicio/personas/lucy/buscar"
RUTA_LUCY_FICHAS = "/api/servicio/personas/lucy/fichas-por-id"
RUTA_BUSCAR = "/api/servicio/personas/buscar"
RUTA_CREDITO = "/api/servicio/personas/credito"
RUTA_CREDITOS_VIVOS = "/api/servicio/personas/creditos-vivos"
RUTA_PROYECTOS_BUSCAR = "/api/servicio/personas/proyectos/buscar"
RUTA_PROYECTOS_NOMBRES = "/api/servicio/personas/proyectos/nombres"
CABECERA_LUCY = "X-Personas-Lucy-Llave"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
CABECERA_PROYECTOS = "X-Personas-Proyectos-Llave"
CABECERA_PORTAL = "X-Personas-Portal-Llave"
ERROR_LLAVE = {"error": "llave de servicio inválida"}
TOPE_LUCY = 20
VARIAS_CABECERAS_AJENAS = (
    {}, {CABECERA_LUCY: ""}, {CABECERA_LUCY: "mala"}, {CABECERA_LUCY: LLAVE_LUCY + "x"},
    {CABECERA_REGISTRO: LLAVE_REGISTRO}, {CABECERA_LECTURA: doble_mod.LLAVE_LECTURA},
    {CABECERA_PROYECTOS: LLAVE_PROYECTOS}, {CABECERA_PORTAL: LLAVE_PORTAL},
)


def _puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _arrancar(llave_lucy, salida, caidas=()):
    """Arranca `servidor.py` contra un doble nuevo. `llave_lucy` es `PERSONAS_LUCY_LLAVE` ("" = vacía); `caidas`, métodos que el doble
    contesta 500 siempre (la base no contesta)."""
    doble = doble_mod.Doble(caidas=caidas)
    url_doble = doble.arrancar()
    puerto = _puerto_libre()
    entorno = {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
        "HOST": "127.0.0.1", "PORT": str(puerto),
        "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
        "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
        "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
        "PERSONAS_PROYECTOS_LLAVE": LLAVE_PROYECTOS,
        "PERSONAS_PORTAL_LLAVE": LLAVE_PORTAL,
        "PERSONAS_LUCY_LLAVE": llave_lucy,
        "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
    }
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


def _json(puerto, ruta, cuerpo, cabeceras):
    codigo, texto = _post(puerto, ruta, json.dumps(cuerpo).encode("utf-8"), cabeceras)
    return codigo, json.loads(texto)


def _leer(salida):
    salida.seek(0)
    return salida.read().decode("utf-8")


class Puerta(unittest.TestCase):
    """Base: un servidor con `PERSONAS_LUCY_LLAVE` llena, para las pruebas de la llave y de los cuerpos."""
    llave = LLAVE_LUCY
    caidas = ()

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar(cls.llave, cls.salida, cls.caidas)

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()


class SinVariable(unittest.TestCase):
    """L1: con `PERSONAS_LUCY_LLAVE` vacía, las dos rutas contestan 503 con cualquier cabecera, y no se lee NocoDB."""

    @classmethod
    def setUpClass(cls):
        cls.salida = tempfile.TemporaryFile()
        cls.proceso, cls.puerto, cls.doble = _arrancar("", cls.salida)

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()

    def test_L1_sin_variable_503_y_sin_leer(self):
        for ruta, cuerpo in ((RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 5}), (RUTA_LUCY_FICHAS, {"ids": [1]})):
            for cabecera in ({}, {CABECERA_LUCY: ""}, {CABECERA_LUCY: LLAVE_LUCY}, {CABECERA_REGISTRO: LLAVE_REGISTRO}):
                antes = self.doble.lecturas
                codigo, _ = _json(self.puerto, ruta, cuerpo, cabecera)
                self.assertEqual(codigo, 503, "%s con %r" % (ruta, sorted(cabecera)))
                self.assertEqual(self.doble.lecturas, antes, "leyó NocoDB con la variable vacía en %s" % ruta)


class ConLlave(Puerta):
    """L2 a L8 con la llave de Lucy puesta."""

    def test_L2_llave_mala_o_ajena_401_y_sin_leer(self):
        for ruta, cuerpo in ((RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 5}), (RUTA_LUCY_FICHAS, {"ids": [1]})):
            for cabecera in VARIAS_CABECERAS_AJENAS:
                antes = self.doble.lecturas
                codigo, cuerpo_r = _json(self.puerto, ruta, cuerpo, cabecera)
                self.assertEqual(codigo, 401, "%s con %r" % (ruta, sorted(cabecera)))
                self.assertEqual(cuerpo_r, ERROR_LLAVE)
                self.assertEqual(self.doble.lecturas, antes, "leyó NocoDB sin la llave de Lucy en %s: %r" % (ruta, sorted(cabecera)))

    def test_L3_buscar_mismos_ids_y_orden_que_buscar(self):
        for texto in ("Persona", "prueba 1", "18097770001", "1809", "zzz", "p"):
            for limite in (1, 2, 12):
                _, de_registro = _json(self.puerto, RUTA_BUSCAR, {"q": texto, "limite": limite}, {CABECERA_REGISTRO: LLAVE_REGISTRO})
                codigo, de_lucy = _json(self.puerto, RUTA_LUCY_BUSCAR, {"q": texto, "limite": limite}, {CABECERA_LUCY: LLAVE_LUCY})
                self.assertEqual(codigo, 200)
                self.assertEqual([f["Id"] for f in de_lucy["personas"]], [f["Id"] for f in de_registro["personas"]],
                                 "texto %r limite %d" % (texto, limite))

    def test_L3b_tope_de_20_y_no_mas(self):
        for limite, esperado in ((20, 200), (21, 400), (0, 400), (True, 400), ("5", 400)):
            codigo, _ = _json(self.puerto, RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": limite}, {CABECERA_LUCY: LLAVE_LUCY})
            self.assertEqual(codigo, esperado, "limite %r" % (limite,))
        codigo, _ = _json(self.puerto, RUTA_BUSCAR, {"q": "Persona", "limite": 13}, {CABECERA_REGISTRO: LLAVE_REGISTRO})
        self.assertEqual(codigo, 400, "/buscar debe seguir con tope 12")

    def test_L4_ficha_entera_y_sin_unidas_ni_quitadas(self):
        codigo, cuerpo = _json(self.puerto, RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 20}, {CABECERA_LUCY: LLAVE_LUCY})
        self.assertEqual(codigo, 200)
        ids = [f["Id"] for f in cuerpo["personas"]]
        self.assertEqual(ids, [1, 2], "la quitada (3) y la unida (4) no salen")
        f1 = cuerpo["personas"][0]
        for campo in ("telefono", "email", "instagram", "Cumpleanos"):
            self.assertIn(campo, f1, "la búsqueda de Lucy debe traer %s (ficha entera)" % campo)
        self.assertEqual(f1["email"], "p1@ejemplo.test")
        self.assertEqual(f1["telefono"], "18097770001")

    def test_L5_ficha_por_id_viva_quitada_unida_no_existe_y_no_pude(self):
        codigo, cuerpo = _json(self.puerto, RUTA_LUCY_FICHAS, {"ids": [1, 3, 4, 999]}, {CABECERA_LUCY: LLAVE_LUCY})
        self.assertEqual(codigo, 200)
        viva, quitada, unida, no_existe = cuerpo["personas"]
        self.assertEqual((viva["id"], viva["estado"], viva["email"]), (1, "viva", "p1@ejemplo.test"))
        self.assertEqual((quitada["id"], quitada["estado"]), (3, "quitada"))
        self.assertEqual((unida["id"], unida["estado"], unida["unida_desde"]), (1, "viva", 4))
        self.assertEqual((no_existe["id"], no_existe["estado"]), (999, "no_existe"))

    def test_L6_cuerpo_malo_400_y_sin_leer(self):
        malos = ({"ids": "1"}, {"ids": [0]}, {"ids": [True]}, {"ids": [1.5]}, {"ids": [1], "x": 1}, {}, [1],
                 {"ids": list(range(1, 52))})
        for cuerpo in malos:
            antes = self.doble.lecturas
            codigo, _ = _json(self.puerto, RUTA_LUCY_FICHAS, cuerpo, {CABECERA_LUCY: LLAVE_LUCY})
            self.assertEqual(codigo, 400, repr(cuerpo)[:60])
            self.assertEqual(self.doble.lecturas, antes, "leyó NocoDB con un cuerpo malo")
        for crudo in (b"no es json", b"{\"q\": 3, \"limite\": 2}", b"{\"q\": \"a\", \"limite\": 2, \"extra\": 1}"):
            antes = self.doble.lecturas
            codigo, _ = _post(self.puerto, RUTA_LUCY_BUSCAR, crudo, {CABECERA_LUCY: LLAVE_LUCY})
            self.assertEqual(codigo, 400, repr(crudo))
            self.assertEqual(self.doble.lecturas, antes)

    def test_L7_la_pareja_no_se_abre_entre_grupos(self):
        for ruta, cuerpo in ((RUTA_BUSCAR, {"q": "Persona", "limite": 2}), (RUTA_CREDITO, {"telefono": "18097770001"}),
                             (RUTA_CREDITOS_VIVOS, {}), (RUTA_PROYECTOS_BUSCAR, {"q": "Persona", "limite": 2}),
                             (RUTA_PROYECTOS_NOMBRES, {"ids": [1]})):
            antes = self.doble.lecturas
            codigo, _ = _json(self.puerto, ruta, cuerpo, {CABECERA_LUCY: LLAVE_LUCY})
            self.assertEqual(codigo, 401, "la llave de Lucy abrió %s" % ruta)
            self.assertEqual(self.doble.lecturas, antes)
        for ruta, cuerpo in ((RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 2}), (RUTA_LUCY_FICHAS, {"ids": [1]})):
            for cabecera in ({CABECERA_REGISTRO: LLAVE_REGISTRO}, {CABECERA_PROYECTOS: LLAVE_PROYECTOS}, {CABECERA_PORTAL: LLAVE_PORTAL}):
                codigo, _ = _json(self.puerto, ruta, cuerpo, cabecera)
                self.assertEqual(codigo, 401, "%s abierta con otra llave %r" % (ruta, sorted(cabecera)))
        for ruta, cuerpo in ((RUTA_BUSCAR, {"q": "Persona", "limite": 2}), (RUTA_CREDITO, {"telefono": "18097770001"}),
                             (RUTA_CREDITOS_VIVOS, {}), (RUTA_PROYECTOS_BUSCAR, {"q": "Persona", "limite": 2}),
                             (RUTA_PROYECTOS_NOMBRES, {"ids": [1]})):
            antes = self.doble.lecturas
            cabecera = {CABECERA_REGISTRO: LLAVE_LUCY} if ruta in (RUTA_BUSCAR, RUTA_CREDITO, RUTA_CREDITOS_VIVOS) else {CABECERA_PROYECTOS: LLAVE_LUCY}
            codigo, _ = _json(self.puerto, ruta, cuerpo, cabecera)
            self.assertEqual(codigo, 401, "la llave de Lucy, puesta en la cabecera de otro grupo, abrió %s" % ruta)
            self.assertEqual(self.doble.lecturas, antes)

    def test_L8_una_linea_por_pedido_sin_datos(self):
        self.proceso.poll()
        _json(self.puerto, RUTA_LUCY_FICHAS, {"ids": [1]}, {CABECERA_LUCY: LLAVE_LUCY})
        _json(self.puerto, RUTA_LUCY_BUSCAR, {"q": "Persona prueba", "limite": 3}, {CABECERA_LUCY: "mala"})
        time.sleep(0.2)
        lineas = [l for l in _leer(self.salida).splitlines() if l.startswith("[LUCY-SERVICIO]")]
        self.assertGreaterEqual(len(lineas), 2)
        for l in lineas:
            for dato in ("Persona", "18097770001", "p1@ejemplo", "prueba"):
                self.assertNotIn(dato, l)
        self.assertTrue(any("codigo=401" in l for l in lineas))
        self.assertTrue(any("codigo=200" in l for l in lineas))


class LeerFalla(Puerta):
    """L5 (parte): NocoDB no contesta. `fichas-por-id` y `buscar` dan 502, no «no existe» ni lista vacía."""
    caidas = ("GET",)

    def test_L5b_lectura_caida_502_no_no_existe(self):
        codigo, cuerpo = _json(self.puerto, RUTA_LUCY_FICHAS, {"ids": [1]}, {CABECERA_LUCY: LLAVE_LUCY})
        self.assertEqual(codigo, 502)
        self.assertNotIn("personas", cuerpo)
        codigo, cuerpo = _json(self.puerto, RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 3}, {CABECERA_LUCY: LLAVE_LUCY})
        self.assertEqual(codigo, 502)
        self.assertNotIn("personas", cuerpo)


if __name__ == "__main__":
    unittest.main()
