# -*- coding: utf-8 -*-
"""La puerta de Lucy a Personas (`POST /api/servicio/personas/lucy/buscar` y `POST .../lucy/fichas-por-id`) de `servidor.py`.

Llave PROPIA de Lucy (`PERSONAS_LUCY_LLAVE`, cabecera `X-Personas-Lucy-Llave`), la misma de `por-resolver`. Todo con el doble de NocoDB
de `tests/doble_nocodb.py` (127.0.0.1); el servidor es un proceso aparte.

  L1  con `PERSONAS_LUCY_LLAVE` VACÍA: 503 con cualquier cabecera, en las dos rutas, y no se lee NocoDB.
  L2  con la variable llena: sin cabecera, vacía, mala, y las llaves de OTROS grupos (Registro, Lectura, Proyectos, Portal) en la
      cabecera de Lucy: 401, y no se lee NocoDB.
  L3  `lucy/buscar` con la llave de Lucy: 200 y, para cada texto, los mismos ids y el mismo orden que `/buscar` (con la de Registro),
      con tope de 20: `limite` 20 se acepta, 21 es 400 (y `/buscar` sigue con 12).
  L4  la ficha ENTERA en la búsqueda: sale EXACTAMENTE el conjunto de columnas que devuelve la lectura de la tabla (las reales del
      doble, con columnas extra inyectadas en la prueba: Visitas, Ultima_visita, Forma_pago). Compara contra esas columnas, no contra
      una lista escrita. Las fichas unidas y quitadas no salen.
  L4b la misma exigencia para la ficha por id (viva, quitada y unida): todas las columnas reales MENOS las de la marca de equipo.
  L10 toda ruta que devuelve una ficha entera (lucy/buscar, lucy/fichas-por-id, personas/fichas, personas/identidad) trae exactamente
      las columnas reales menos `base.EQUIPO_COLUMNAS`: ni un campo de menos ni de más. `proyectos/nombres` NO entra (fuera de este encargo).
  L9  Registro y Proyectos NO cambian: `/buscar` no trae las columnas extra (sigue con PERSONA_FIELDS).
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

import base  # noqa: E402  (las columnas de la marca de equipo: `base.EQUIPO_COLUMNAS`)
import pg_prueba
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
# Columnas que la tabla tiene y que NO están en PERSONA_FIELDS. Se inyectan en las filas del doble SOLO en el proceso de prueba (el doble
# corre en el mismo proceso) y se quitan al terminar. Así la prueba compara lo que devuelve la lectura, no una lista escrita.
COLUMNAS_EXTRA = {"Visitas": 3, "Ultima_visita": "2026-11-02", "Forma_pago": "efectivo",
                  # las de la marca de equipo (`base.EQUIPO_COLUMNAS`): ninguna ficha entera de Lucy las trae
                  "equipo_miembro": True, "equipo_perfiles": "", "equipo_chat": "", "equipo_activo": False}


def _tabla_personas():
    """La lista que el doble SIRVE para `personas`. Otras pruebas (p. ej. `test_buscar_proyectos`) la reemplazan en `TABLAS`: se mira la que
    está en `TABLAS` al momento de la prueba, no `doble_mod.PERSONAS`."""
    return doble_mod.TABLAS[doble_mod.T_PERSONAS]


def _columnas_reales():
    """Las columnas que la lectura de la tabla devuelve: las que NocoDB muestra (las del meta del doble, que son las de producción)."""
    return set(doble_mod._columnas_de(doble_mod.T_PERSONAS))


def _columnas_de_ficha_esperadas():
    """Lo que debe salir de una ficha ENTERA: las columnas reales MENOS las de la marca de equipo (`base.EQUIPO_COLUMNAS`)."""
    return _columnas_reales() - set(base.EQUIPO_COLUMNAS.values())


def _columnas_de_una_ficha(f):
    """Las claves de una ficha que devuelve una ruta, con `id` vuelto a `Id` y sin los campos de estado (`estado`, `unida_desde`)."""
    return {("Id" if k == "id" else k) for k in f} - {"estado", "unida_desde"}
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
    entorno = pg_prueba.con_url(entorno)
    proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                               stdout=salida, stderr=subprocess.DEVNULL)
    for _ in range(1000):
        if proceso.poll() is not None:
            break
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
            return proceso, puerto, doble
        except OSError:
            time.sleep(0.02)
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
        # Después de `_arrancar`: el doble nuevo reinicia la tabla de Postgres a sus filas de partida.
        for f in _tabla_personas():
            f.update(COLUMNAS_EXTRA)

    @classmethod
    def tearDownClass(cls):
        _parar(cls.proceso, cls.doble)
        cls.salida.close()
        for f in _tabla_personas():
            for k in COLUMNAS_EXTRA:
                f.pop(k, None)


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

    def test_L4_ficha_entera_todas_las_columnas_reales(self):
        reales = _columnas_de_ficha_esperadas()
        self.assertTrue({"Visitas", "Ultima_visita", "Forma_pago"} <= _columnas_reales(), "la prueba no inyectó las columnas extra")
        codigo, cuerpo = _json(self.puerto, RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 20}, {CABECERA_LUCY: LLAVE_LUCY})
        self.assertEqual(codigo, 200)
        ids = [f["Id"] for f in cuerpo["personas"]]
        self.assertEqual(ids, [1, 2], "la quitada (3) y la unida (4) no salen")
        for f in cuerpo["personas"]:
            self.assertEqual(set(f), reales, "la búsqueda de Lucy no trae las columnas reales de la tabla")
        self.assertEqual(cuerpo["personas"][0]["email"], "p1@ejemplo.test")
        self.assertEqual(cuerpo["personas"][0]["Visitas"], 3)

    def test_L4b_ficha_por_id_todas_las_columnas_reales(self):
        reales = _columnas_de_ficha_esperadas()
        codigo, cuerpo = _json(self.puerto, RUTA_LUCY_FICHAS, {"ids": [1, 3, 4]}, {CABECERA_LUCY: LLAVE_LUCY})
        self.assertEqual(codigo, 200)
        self.assertEqual([e["estado"] for e in cuerpo["personas"]], ["viva", "quitada", "viva"])
        for entrada in cuerpo["personas"]:
            self.assertEqual(set(entrada), (reales - {"Id"}) | {"id", "estado"} | ({"unida_desde"} if "unida_desde" in entrada else set()),
                             "la ficha por id no trae todas las columnas reales (%s)" % entrada.get("id"))

    def test_L10_toda_ficha_entera_sin_columnas_de_equipo(self):
        """Las rutas que devuelven una ficha ENTERA: deben traer las columnas reales menos las de `base.EQUIPO_COLUMNAS`, ni una de
        menos (recorte) ni una de más (pasarse). Las comparo con lo que sirve el doble, no con una lista escrita. `proyectos/nombres`
        no entra aquí: su respuesta no la cambia este encargo (ver el mapa, hallazgo)."""
        reales = _columnas_de_ficha_esperadas()
        equipo = set(base.EQUIPO_COLUMNAS.values())
        cabecera_lectura = {CABECERA_LECTURA: doble_mod.LLAVE_LECTURA}
        casos = [
            ("lucy/buscar", *_json(self.puerto, RUTA_LUCY_BUSCAR, {"q": "Persona", "limite": 20}, {CABECERA_LUCY: LLAVE_LUCY}), "personas"),
            ("lucy/fichas-por-id", *_json(self.puerto, RUTA_LUCY_FICHAS, {"ids": [1, 3, 4]}, {CABECERA_LUCY: LLAVE_LUCY}), "personas"),
            ("personas/fichas", *_json(self.puerto, "/api/servicio/personas/fichas", {}, cabecera_lectura), None),
            ("personas/identidad", *_json(self.puerto, "/api/servicio/personas/identidad", {"identidad": "18097770001"}, cabecera_lectura), "fichas"),
        ]
        for nombre, codigo, cuerpo, clave in casos:
            self.assertEqual(codigo, 200, nombre)
            filas = cuerpo if clave is None else cuerpo[clave]
            self.assertTrue(filas, "%s no trajo fichas: la prueba no mira nada" % nombre)
            for f in filas:
                self.assertEqual(_columnas_de_una_ficha(f), reales, "%s: columnas distintas de las reales menos el equipo" % nombre)
                self.assertFalse(equipo & set(f), "%s trae columnas del equipo: %s" % (nombre, sorted(equipo & set(f))))

    def test_L9_registro_no_cambia(self):
        codigo, cuerpo = _json(self.puerto, RUTA_BUSCAR, {"q": "Persona", "limite": 5}, {CABECERA_REGISTRO: LLAVE_REGISTRO})
        self.assertEqual(codigo, 200)
        # Lo que `/buscar` devuelve a Registro: la lista de PERSONA_FIELDS (personas.py) y nada más. Es el contrato de Registro, escrito a propósito.
        contrato_registro = {"Id", "nombre", "nombre_whatsapp", "telefono", "telefono_2", "instagram", "email", "email_2", "instrumento",
                             "genero", "Cumpleanos", "notas", "Posible_proveedor"}
        for f in cuerpo["personas"]:
            self.assertTrue(set(f) <= contrato_registro, "/buscar (Registro) cambió: trae %s" % sorted(set(f) - contrato_registro))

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
