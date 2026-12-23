# -*- coding: utf-8 -*-
"""La pieza 1 del equipo en Personas (`POST .../equipo/miembros` y `POST .../equipo/chat`) de `servidor.py`, con `personas_equipo.py`.

Una llave por lector (`PERSONAS_EQUIPO_LLAVE_PROYECTOS`, `_LUCY`, `_NATALIA`, `_REGISTRO`, `_RECONOCIMIENTO`, `_FINANZAS`), cabecera `X-Personas-Equipo-Llave`.
Todo con el doble de NocoDB de `tests/doble_nocodb.py` (127.0.0.1). El servidor es un proceso aparte; las fichas del equipo se
añaden a la tabla del doble de ESTE proceso (el doble vive aquí), y se quitan al terminar.

  Q1  con todas las llaves VACÍAS: 503 con cualquier cabecera, y no se lee NocoDB.
  Q2  con llave vacía, mala, la de otro lector (Registro en Lucy, etc.) o sin cabecera: 401, y no se lee NocoDB (ambas rutas).
  Q3  con la llave de cada lector: 200 en `miembros`; la línea `[EQUIPO]` dice el lector (no la llave) y el código.
  Q4  `miembros` trae SOLO las fichas con la marca: no las que no la tienen, no las unidas, y sí las que tienen chat vacío o perfil raro.
  Q5  cada miembro trae solo `id, nombre, perfiles, chat, activo` (ni notas ni correo) a las llaves que no son Registro; ningún dato secreto de prueba sale.
  Q5b SOLO la llave de Registro recibe `telefono`, el principal de la ficha, normalizado; si la casilla no es un teléfono, `null`; el secundario no sale.
      Las otras tres llaves no reciben el campo (ni `null`).
  Q5c `/equipo/chat` no trae `telefono`.
  Q5d la llave de Finanzas (`PERSONAS_EQUIPO_LLAVE_FINANZAS`) abre `miembros`, sin `telefono`; en `chat`, `buscar` y `acceso` da 401
      sin leer. Con SOLO esa variable vacía no abre nada y los demás lectores siguen; con SOLO esa puesta, abre ella y ninguna otra.
  Q6  perfiles: lo guardado, normalizado y en su orden (sin lista cerrada desde 7-dic-2026); `activo` es verdadero solo si la ficha lo tiene en verdadero.
  Q7  `chat` con el texto de la ficha (y con el número en JSON) da la ficha del miembro ACTIVO con ese chat, y nada más.
  Q8  `chat` de un miembro INACTIVO, de una ficha sin marca, de una ficha unida, o inexistente: `persona` = null.
  Q9  dos miembros activos con el mismo chat: 409, y no sale ninguna persona.
  Q10 un cuerpo que no es el de `chat` (o `miembros` con cosas) : 400, y no se lee NocoDB.
  Q11 lo que existe hoy responde IGUAL con las fichas del equipo en la tabla: `buscar` (llave de Registro) da el mismo cuerpo con y sin
      ellas, y ninguna respuesta de `buscar` trae una clave `equipo_*`.
  Q12 la marca no es editable desde el programa: ni `FICHA_EDITABLES` ni `PORTAL_EDITABLES` la traen, y sí queda fuera del aviso de
      «columnas sin clasificar» (`PORTAL_COLUMNAS_NO_DATO`).

Lo que NO ve (declarado): las columnas reales de NocoDB (los nombres son provisionales en `base.EQUIPO_COLUMNAS`; lo confirma
una lectura en producción) y el uso real de Proyectos, Lucy, Natalia y Registro (cada uno pone su llave).
"""
import copy
import json
import os
import secrets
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
import doble_duenos  # noqa: E402
import doble_nocodb as doble_mod  # noqa: E402
import base  # noqa: E402
import personas  # noqa: E402
import personas_equipo  # noqa: E402

RUTA_MIEMBROS = "/api/servicio/personas/equipo/miembros"
RUTA_CHAT = "/api/servicio/personas/equipo/chat"
RUTA_BUSCAR = "/api/servicio/personas/buscar"
CABECERA = "X-Personas-Equipo-Llave"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
# Los lectores salen del módulo de producción (`personas_equipo.LECTORES`) y cada llave se genera al correr la prueba: nada tecleado.
LLAVES = {lector: secrets.token_urlsafe(24) for lector in personas_equipo.LECTORES}
LECTOR_CON_TELEFONO = personas_equipo.LECTOR_CON_TELEFONO
LLAVE_REGISTRO_PERSONAS = "llave-registro-prueba-personas"
ERROR_LLAVE = {"error": "llave de servicio inválida"}
SECRETOS = ("nota equipo secreta", "secreto@equipo.test", "18090000209")   # el secundario de la ficha 109: nunca sale
CAMPOS_MIEMBRO = {"id", "nombre", "perfiles", "chat", "activo"}
CAMPOS_MIEMBRO_REGISTRO = CAMPOS_MIEMBRO | {"telefono"}
C = base.EQUIPO_COLUMNAS
COL_M, COL_P, COL_C, COL_A = C["marca"], C["perfiles"], C["chat"], C["activo"]


def _fila(id_, nombre, **extra):
    """Una ficha con la forma de la tabla de prueba (campos de contacto con datos secretos) y la marca de equipo pedida."""
    base_fila = {"Id": id_, "nombre": nombre, "nombre_whatsapp": "", "telefono": "18090000%03d" % id_, "telefono_2": "",
                 "bsuid": None, "email": "secreto@equipo.test", "email_2": "", "instagram": "", "Cumpleanos": None,
                 "credito": 0, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-11-01T10:00:00Z",
                 "notas": "nota equipo secreta", "Posible_proveedor": None, "instrumento": None, "genero": None}
    base_fila.update(extra)
    return base_fila


# Las fichas del equipo (y las que NO lo son) que se añaden a la tabla de prueba.
FILAS_EQUIPO = [
    _fila(101, "Tecnico Uno", **{COL_M: True, COL_P: "tecnico_junior", COL_C: "700001", COL_A: True}),
    _fila(102, "Administrativa Dos", **{COL_M: True, COL_P: "administrativo", COL_C: "700002", COL_A: False}),
    _fila(103, "Cliente sin marca", **{COL_M: False, COL_P: "tecnico_junior", COL_C: "700003", COL_A: True}),
    _fila(104, "Unida de equipo", **{COL_M: True, COL_P: "tecnico_junior", COL_C: "700004", COL_A: True, "unida_a": 101}),
    _fila(105, "Dos con mismo chat A", **{COL_M: True, COL_P: "tecnico_junior", COL_C: "700005", COL_A: True}),
    _fila(106, "Dos con mismo chat B", **{COL_M: True, COL_P: "administrativo", COL_C: "700005", COL_A: True}),
    _fila(107, "Miembro sin chat", **{COL_M: True, COL_P: "tecnico_junior", COL_C: "", COL_A: True, "telefono": "pendiente"}),
    _fila(108, "Puesto raro", **{COL_M: True, COL_P: "otro", COL_C: "700008", COL_A: True, "telefono": ""}),
    _fila(109, "Varios perfiles", **{COL_M: True, COL_P: "tecnico_senior,administrativo,dueno", COL_C: "700009", COL_A: True,
                                     "telefono_2": "18090000209"}),
]
IDS_EQUIPO = {101, 102, 105, 106, 107, 108, 109}


def _puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Servidor:
    """Un `servidor.py` aparte contra un doble nuevo. `llaves` es el valor de cada `PERSONAS_EQUIPO_LLAVE_<LECTOR>` ("" = vacía)."""

    def __init__(self, llaves):
        self.doble = doble_mod.Doble()
        url_doble = self.doble.arrancar()
        # Los dueños (P7): las asistencias de TODAS las fichas (la lectura estricta de /pagina) salen de Sesiones, no de NocoDB.
        self.duenos = doble_duenos.DobleDuenos(doble_mod.TABLAS[doble_mod.T_SESIONES], doble_mod.TABLAS[doble_mod.T_MERCADEO_ENVIOS],
                                               asistencias=doble_mod.TABLAS[doble_mod.T_ASISTENCIAS],
                                               llave_sesiones=doble_mod.LLAVE_LECTURA).start()
        self.doble.duenos = self.duenos
        self.puerto = _puerto_libre()
        self.registro = tempfile.NamedTemporaryFile("w+", encoding="utf-8", delete=False)
        entorno = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(self.puerto),
            "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
            "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO_PERSONAS,
            "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
            "SESIONES_BASE": self.duenos.direccion, "MERCADEO_URL": self.duenos.direccion,
            "MERCADEO_ENVIOS_PERSONAS_LLAVE": doble_duenos.LLAVE_MERCADEO,
            "NOCODB_T_MERCADEO_ENVIOS": doble_mod.T_MERCADEO_ENVIOS,
        }
        for lector, valor in llaves.items():
            entorno["PERSONAS_EQUIPO_LLAVE_" + lector.upper()] = valor
        entorno = pg_prueba.con_url(entorno)
        self.proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                        stdout=self.registro, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if self.proceso.poll() is not None:
                break
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/healthz" % self.puerto, timeout=5).close()
                return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("el servidor no arrancó")

    def pedir(self, ruta, cuerpo, llave=None, cabecera=CABECERA):
        datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else b""
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, ruta), data=datos, method="POST",
                                     headers={"Content-Type": "application/json"})
        if llave is not None:
            req.add_header(cabecera, llave)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def lineas_equipo(self):
        self.registro.flush()
        with open(self.registro.name, encoding="utf-8") as f:
            return [l.rstrip("\n") for l in f if l.startswith("[EQUIPO]")]

    def parar(self):
        self.proceso.terminate()
        try:
            self.proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proceso.kill()
        self.doble.parar()
        self.duenos.stop()
        self.registro.close()
        os.unlink(self.registro.name)


class TestEquipoEnPersonas(unittest.TestCase):
    # Las fichas se cambian en la tabla de ESTE proceso (`TABLAS[T_PERSONAS]`, una lista nueva) y no en `doble_mod.PERSONAS`, que
    # comparten otras pruebas: así no se filtran a ellas (la prueba de aviso con correo igual se rompía así). Se devuelve la lista previa.
    @classmethod
    def setUpClass(cls):
        cls.previa = copy.deepcopy(doble_mod.TABLAS[doble_mod.T_PERSONAS])   # copia: la tabla viva se vacía al reasignarse
        cls.original = copy.deepcopy(cls.previa)
        cls.srv = _Servidor(LLAVES)

    @classmethod
    def tearDownClass(cls):
        cls.srv.parar()
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = cls.previa

    def _tabla(self, con_equipo):
        # Con el equipo, las fichas de hoy también traen las columnas nuevas (en NocoDB salen como null): así se ve si una ruta
        # de hoy empieza a enseñarlas.
        existentes = [dict(f, **{c: None for c in C.values()}) if con_equipo else copy.deepcopy(f) for f in self.original]
        filas = existentes + (copy.deepcopy(FILAS_EQUIPO) if con_equipo else [])
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = filas

    def setUp(self):
        self._tabla(True)
        self.srv.doble.errores.clear()

    # Q2: sin llave buena, 401 y nada leído, en las dos rutas
    def test_Q2_sin_llave_buena_401_y_no_lee(self):
        malas = [None, "", "x", LLAVES["lucy"] + "-cambiada", LLAVE_REGISTRO_PERSONAS]
        for ruta, cuerpo in ((RUTA_MIEMBROS, {}), (RUTA_CHAT, {"chat": "700001"})):
            for llave in malas:
                antes = self.srv.doble.lecturas
                codigo, cuerpo_resp = self.srv.pedir(ruta, cuerpo, llave)
                self.assertEqual(codigo, 401, (ruta, llave))
                self.assertEqual(cuerpo_resp, ERROR_LLAVE)
                self.assertEqual(self.srv.doble.lecturas, antes, "con llave mala no debe leerse NocoDB: %s %r" % (ruta, llave))

    # Q3: cada lector abre con su llave y la línea dice el lector, no la llave
    def test_Q3_cada_lector_con_su_llave(self):
        for lector, llave in LLAVES.items():
            codigo, cuerpo = self.srv.pedir(RUTA_MIEMBROS, {}, llave)
            self.assertEqual(codigo, 200, lector)
        lineas = self.srv.lineas_equipo()
        for lector in LLAVES:
            self.assertTrue(any("ruta=%s lector=%s codigo=200" % (RUTA_MIEMBROS, lector) in l for l in lineas), lector)
        self.assertFalse(any(LLAVES[l] in "".join(lineas) for l in LLAVES), "una llave salió en el registro")

    # Q4: solo las fichas con la marca, no unidas
    def test_Q4_miembros_solo_con_marca_y_no_unidas(self):
        codigo, cuerpo = self.srv.pedir(RUTA_MIEMBROS, {}, LLAVES["proyectos"])
        self.assertEqual(codigo, 200)
        self.assertEqual({m["id"] for m in cuerpo["miembros"]}, IDS_EQUIPO)
        self.assertNotIn(103, {m["id"] for m in cuerpo["miembros"]})
        self.assertNotIn(104, {m["id"] for m in cuerpo["miembros"]})

    # Q5: sin correo ni notas, y sin teléfono salvo para Registro; ningún dato secreto sale a ninguna llave
    def test_Q5_solo_datos_del_equipo(self):
        for lector, llave in LLAVES.items():
            codigo, cuerpo = self.srv.pedir(RUTA_MIEMBROS, {}, llave)
            self.assertEqual(codigo, 200, lector)
            esperado = CAMPOS_MIEMBRO_REGISTRO if lector == LECTOR_CON_TELEFONO else CAMPOS_MIEMBRO
            for m in cuerpo["miembros"]:
                self.assertEqual(set(m), esperado, lector)
            bruto = json.dumps(cuerpo, ensure_ascii=False)
            for secreto in SECRETOS:
                self.assertNotIn(secreto, bruto, lector)

    # Q5b: el teléfono es el principal, normalizado; no válido = null; el secundario no sale; solo Registro lo recibe
    def test_Q5b_telefono_principal(self):
        codigo, cuerpo = self.srv.pedir(RUTA_MIEMBROS, {}, LLAVES["registro"])
        por_id = {m["id"]: m for m in cuerpo["miembros"]}
        self.assertEqual(por_id[101]["telefono"], "18090000101")
        self.assertEqual(por_id[109]["telefono"], "18090000109")
        self.assertIsNone(por_id[107]["telefono"])
        self.assertIsNone(por_id[108]["telefono"])
        self.assertNotIn("18090000209", json.dumps(cuerpo))

    # Q5c: la búsqueda por chat no trae teléfono
    def test_Q5c_chat_sin_telefono(self):
        codigo, cuerpo = self.srv.pedir(RUTA_CHAT, {"chat": "700009"}, LLAVES["registro"])
        self.assertEqual(codigo, 200)
        self.assertNotIn("telefono", cuerpo["persona"])

    # Q5d: Finanzas lee la lista de miembros y nada más
    def test_Q5d_finanzas_solo_miembros(self):
        codigo, cuerpo = self.srv.pedir(RUTA_MIEMBROS, {}, LLAVES["finanzas"])
        self.assertEqual(codigo, 200)
        self.assertEqual({m["id"] for m in cuerpo["miembros"]}, IDS_EQUIPO)
        for m in cuerpo["miembros"]:
            self.assertEqual(set(m), CAMPOS_MIEMBRO)
        for ruta, pedido in ((RUTA_CHAT, {"chat": "700001"}),
                             (personas_equipo.EQUIPO_BUSCAR_RUTA, {"q": "Tecnico", "limite": 5}),
                             (personas_equipo.EQUIPO_ACCESO_RUTA, {"persona_id": 101, "equipo": True, "activo": True, "perfiles": []})):
            antes = self.srv.doble.lecturas
            codigo, resp = self.srv.pedir(ruta, pedido, LLAVES["finanzas"])
            self.assertEqual((codigo, resp), (401, ERROR_LLAVE), ruta)
            self.assertEqual(self.srv.doble.lecturas, antes, ruta)

    # Q6: perfiles, chat y activo
    def test_Q6_puesto_chat_y_activo(self):
        codigo, cuerpo = self.srv.pedir(RUTA_MIEMBROS, {}, LLAVES["registro"])
        por_id = {m["id"]: m for m in cuerpo["miembros"]}
        self.assertEqual(por_id[101], {"id": 101, "nombre": "Tecnico Uno", "perfiles": ["tecnico_junior"], "chat": "700001", "activo": True,
                                       "telefono": "18090000101"})
        _, de_natalia = self.srv.pedir(RUTA_MIEMBROS, {}, LLAVES["natalia"])
        self.assertEqual({m["id"]: m for m in de_natalia["miembros"]}[101],
                         {"id": 101, "nombre": "Tecnico Uno", "perfiles": ["tecnico_junior"], "chat": "700001", "activo": True})
        self.assertEqual(por_id[102]["perfiles"], ["administrativo"])
        self.assertEqual(por_id[109]["perfiles"], ["tecnico_senior", "administrativo", "dueno"])
        self.assertIs(por_id[102]["activo"], False)
        # Desde la pieza de Credenciales (7-dic-2026) no hay lista cerrada: sale lo que está guardado (normalizado), «otro» también.
        self.assertEqual(por_id[108]["perfiles"], ["otro"])
        self.assertIsNone(por_id[107]["chat"])

    # Q7: chat -> ficha correcta, también con el número en JSON
    def test_Q7_chat_da_la_ficha_correcta(self):
        codigo, cuerpo = self.srv.pedir(RUTA_CHAT, {"chat": "700001"}, LLAVES["lucy"])
        self.assertEqual(codigo, 200)
        self.assertEqual(cuerpo, {"persona": {"id": 101, "nombre": "Tecnico Uno", "perfiles": ["tecnico_junior"], "chat": "700001", "activo": True}})
        codigo, cuerpo = self.srv.pedir(RUTA_CHAT, {"chat": 700008}, LLAVES["proyectos"])
        self.assertEqual(codigo, 200)
        self.assertEqual(cuerpo["persona"]["id"], 108)

    # Q8: nada si el chat no es de un miembro activo
    def test_Q8_nada_si_no_es_miembro_activo(self):
        for chat in ("700002", "700003", "700004", "999999"):
            codigo, cuerpo = self.srv.pedir(RUTA_CHAT, {"chat": chat}, LLAVES["registro"])
            self.assertEqual(codigo, 200, chat)
            self.assertEqual(cuerpo, {"persona": None}, chat)

    # Q9: dos activos con el mismo chat, 409 sin elegir
    def test_Q9_chat_repetido_409(self):
        codigo, cuerpo = self.srv.pedir(RUTA_CHAT, {"chat": "700005"}, LLAVES["lucy"])
        self.assertEqual(codigo, 409)
        self.assertNotIn("persona", cuerpo)

    # Q10: cuerpo malo, 400 sin leer
    def test_Q10_cuerpo_malo_400_y_no_lee(self):
        malos = [{}, {"chat": ""}, {"chat": "   "}, {"chat": True}, {"chat": "700001", "otra": 1}, [], "700001", {"chat": None}]
        for cuerpo in malos:
            antes = self.srv.doble.lecturas
            codigo, _ = self.srv.pedir(RUTA_CHAT, cuerpo, LLAVES["lucy"])
            self.assertEqual(codigo, 400, repr(cuerpo))
            self.assertEqual(self.srv.doble.lecturas, antes, repr(cuerpo))
        codigo, _ = self.srv.pedir(RUTA_MIEMBROS, {"x": 1}, LLAVES["lucy"])
        self.assertEqual(codigo, 400)

    # Q11: lo que existe hoy responde igual; ninguna respuesta de buscar trae claves equipo_*
    def test_Q11_buscar_igual_con_y_sin_equipo(self):
        cuerpo = {"q": "Persona de prueba", "limite": 12}
        self._tabla(False)
        codigo_sin, sin = self.srv.pedir(RUTA_BUSCAR, cuerpo, LLAVE_REGISTRO_PERSONAS, CABECERA_REGISTRO)
        self._tabla(True)
        codigo_con, con = self.srv.pedir(RUTA_BUSCAR, cuerpo, LLAVE_REGISTRO_PERSONAS, CABECERA_REGISTRO)
        self.assertEqual((codigo_sin, sin), (200, sin))
        self.assertEqual(codigo_con, 200)
        self.assertEqual(con, sin)
        self.assertGreater(len(sin["personas"]), 0)
        self.assertNotIn("equipo_", json.dumps(con), "buscar trae una clave equipo_*")

    # Q12: la marca no es editable desde el programa, y no hace aparecer el aviso de columnas sin clasificar
    def test_Q12_la_marca_no_se_escribe_desde_el_programa(self):
        marca = set(C.values())
        self.assertFalse(marca & set(personas.FICHA_EDITABLES))
        self.assertFalse(marca & set(personas.PORTAL_EDITABLES))
        self.assertTrue(marca <= set(personas.PORTAL_COLUMNAS_NO_DATO))


class TestLoQueExisteHoy(unittest.TestCase):
    """Q13 a Q16: las lecturas de hoy no muestran las columnas de la marca aunque existan en NocoDB (con los datos presentes en el doble).
    Se corre el camino de producción: el servidor real, con su propio doble; las columnas nuevas se ponen en la tabla del doble de este
    proceso, y se devuelve la lista previa al terminar."""

    @classmethod
    def setUpClass(cls):
        cls.previa = copy.deepcopy(doble_mod.TABLAS[doble_mod.T_PERSONAS])   # copia: la tabla viva se vacía al reasignarse
        cls.original = copy.deepcopy(cls.previa)
        cls.srv = _Servidor(LLAVES)

    @classmethod
    def tearDownClass(cls):
        cls.srv.parar()
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = cls.previa

    def _tabla(self, con_equipo):
        existentes = [dict(f, **{c: None for c in C.values()}) if con_equipo else copy.deepcopy(f) for f in self.original]
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = existentes + (copy.deepcopy(FILAS_EQUIPO) if con_equipo else [])

    def _pedir_fichas(self, con_equipo):
        self._tabla(con_equipo)
        return self.srv.pedir("/api/servicio/personas/fichas", {}, doble_mod.LLAVE_LECTURA, CABECERA_LECTURA)

    # Q13: /fichas devuelve la ficha entera, pero sin las columnas de la marca; las mismas fichas que sin la marca
    def test_Q13_fichas_sin_columnas_de_equipo(self):
        codigo_con, con = self._pedir_fichas(True)
        codigo_sin, sin = self._pedir_fichas(False)
        self.assertEqual((codigo_con, codigo_sin), (200, 200))
        self.assertNotIn("equipo_", json.dumps(con), "fichas muestra una columna de equipo")
        ids_originales = {f["Id"] for f in self.original}
        por_id_con = {f["Id"]: f for f in con if f["Id"] in ids_originales}
        por_id_sin = {f["Id"]: f for f in sin if f["Id"] in ids_originales}
        self.assertEqual(por_id_con, por_id_sin, "las fichas de hoy cambian al existir la marca")
        self.assertTrue(any(f["Id"] == 101 for f in con), "la ficha del equipo debe estar en fichas (solo sin su marca)")

    # Q14: /identidad: la ficha del equipo por su teléfono sale sin las columnas; la ficha de hoy, igual que sin la marca
    def test_Q14_identidad_sin_columnas_de_equipo(self):
        for telefono in ("18090000101", "18097770001"):
            self._tabla(True)
            codigo_con, con = self.srv.pedir("/api/servicio/personas/identidad", {"identidad": telefono}, doble_mod.LLAVE_LECTURA, CABECERA_LECTURA)
            self._tabla(False)
            codigo_sin, sin = self.srv.pedir("/api/servicio/personas/identidad", {"identidad": telefono}, doble_mod.LLAVE_LECTURA, CABECERA_LECTURA)
            self.assertEqual((codigo_con, codigo_sin), (200, 200), telefono)
            self.assertNotIn("equipo_", json.dumps(con), telefono)
            self.assertTrue(con["fichas"], "la identidad %s debe traer al menos una ficha" % telefono)
            if telefono == "18097770001":
                self.assertEqual(con, sin, telefono)          # una ficha de hoy: igual con o sin la marca
            else:
                self.assertIn(101, [f["Id"] for f in con["fichas"]], "la ficha del equipo debe salir en identidad")

    # Q15: las demás lecturas de fichas que ya existen, con las columnas presentes y la marca puesta
    def test_Q15_las_demas_lecturas_no_muestran_el_equipo(self):
        self._tabla(True)
        casos = [
            (RUTA_BUSCAR, {"q": "Tecnico", "limite": 12}, LLAVE_REGISTRO_PERSONAS, CABECERA_REGISTRO),
            ("/api/servicio/personas/creditos-vivos", {}, LLAVE_REGISTRO_PERSONAS, CABECERA_REGISTRO),
            ("/api/servicio/personas/pagina", {"q": "Tecnico"}, doble_mod.LLAVE_LECTURA, CABECERA_LECTURA),
        ]
        for ruta, cuerpo, llave, cabecera in casos:
            codigo, resp = self.srv.pedir(ruta, cuerpo, llave, cabecera)
            self.assertEqual(codigo, 200, ruta)
            self.assertNotIn("equipo_", json.dumps(resp), "la lectura %s muestra una columna de equipo" % ruta)

    # Q16: `campos_persona` (lo que crean y editan el check-in y el portal) no lleva las columnas de la marca al cuerpo
    def test_Q16_el_checkin_no_escribe_la_marca(self):
        import personas_escrituras
        datos = {"nombre": "Prueba", "telefono": "18091230000", C["marca"]: True, C["perfiles"]: "tecnico_junior",
                 C["chat"]: "700099", C["activo"]: True}
        cuerpo = {}
        personas_escrituras.campos_persona(datos, cuerpo)
        self.assertFalse(set(cuerpo) & set(C.values()), "campos_persona lleva la marca al cuerpo: %s" % sorted(cuerpo))


class TestLlaveDeFinanzasSola(unittest.TestCase):
    """Q5d, la variable: el nombre `PERSONAS_EQUIPO_LLAVE_FINANZAS` es el del contrato con Finanzas."""

    def test_Q5d_sin_su_variable_no_abre_y_los_demas_siguen(self):
        srv = _Servidor(dict(LLAVES, finanzas=""))
        try:
            for llave in (None, "", LLAVES["finanzas"]):
                antes = srv.doble.lecturas
                self.assertEqual(srv.pedir(RUTA_MIEMBROS, {}, llave), (401, ERROR_LLAVE), llave)
                self.assertEqual(srv.doble.lecturas, antes)
            for lector in LLAVES:
                if lector != "finanzas":
                    self.assertEqual(srv.pedir(RUTA_MIEMBROS, {}, LLAVES[lector])[0], 200, lector)
        finally:
            srv.parar()

    def test_Q5d_con_solo_su_variable_abre_ella_y_ninguna_otra(self):
        srv = _Servidor(dict({lector: "" for lector in LLAVES}, finanzas=LLAVES["finanzas"]))
        try:
            self.assertEqual(srv.pedir(RUTA_MIEMBROS, {}, LLAVES["finanzas"])[0], 200)
            for llave in (None, "", "x", LLAVES["registro"], LLAVES["finanzas"] + "-cambiada"):
                self.assertEqual(srv.pedir(RUTA_MIEMBROS, {}, llave), (401, ERROR_LLAVE), llave)
        finally:
            srv.parar()


class TestEquipoSinLlaves(unittest.TestCase):
    def test_Q1_sin_llaves_503_y_no_lee(self):
        srv = _Servidor({lector: "" for lector in LLAVES})
        try:
            for ruta, cuerpo in ((RUTA_MIEMBROS, {}), (RUTA_CHAT, {"chat": "700001"})):
                for llave in (None, "", "cualquiera", LLAVES["lucy"]):
                    antes = srv.doble.lecturas
                    codigo, _ = srv.pedir(ruta, cuerpo, llave)
                    self.assertEqual(codigo, 503, (ruta, llave))
                    self.assertEqual(srv.doble.lecturas, antes)
        finally:
            srv.parar()


if __name__ == "__main__":
    unittest.main()
