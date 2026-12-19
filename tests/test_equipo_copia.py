# -*- coding: utf-8 -*-
"""La pieza 2 del equipo en Personas (`tools/equipo_copia.py`): la decisión de cada miembro de `tecnicos`, el puesto desde el archivo
de la sala, el modo que cuenta, y el modo de escribir contra un DOBLE de NocoDB.

Datos inventados (teléfonos 809-555-xxxx, nombres de prueba). Sin red: `base._nc_directo` y el `_pedir` de `equipo_columnas` se
sustituyen por `DobleNocoDB`, que guarda filas y columnas en memoria y cuenta cada escritura.

  K1  teléfono que coincide con UNA ficha → «marcar» con el Id de esa ficha.
  K2  teléfono sin coincidencia y sin ficha de mismo nombre → «nueva».
  K3  teléfono que coincide con DOS fichas → «dudosa», sin Id.
  K4  teléfono sin coincidencia, pero hay una ficha con el mismo nombre exacto → «dudosa» (no se crea otra).
  K5  sin teléfono: nombre exacto de una sola ficha → «marcar»; con otra mayúscula → «nueva» (la comparación es exacta).
  K6  sin teléfono y dos fichas con ese nombre → «dudosa».
  K7  el `rol` de tecnicos NO decide los perfiles: con rol admin y sin archivo, perfiles vacíos y la fila sigue «marcar».
  K8  dos miembros que caen en el mismo número (un formato con guiones y otro sin ellos) → los dos «dudosa», sin Id.
  K9  una ficha unida (`unida_a`) o guardada aparte (`quitada_el`) no cuenta como candidata.
  K10 `columnas_que_faltan`: las cuatro cuando no hay ninguna; ninguna cuando están las cuatro; solo la que falta.
  K11 el modo que cuenta no escribe: ni `base._nc_directo` con método distinto de GET, ni `equipo_columnas._pedir` POST, ni `escribir`.
  K12 el .txt de conteo no trae nombres, teléfonos ni chats de prueba.
  K13 el archivo de perfiles: «Id -> perfil, perfil»; un Id sin línea o con «->» vacío queda sin perfiles; un perfil fuera de la lista da error.
  K14 el modo de escribir no toca una «dudosa» ni una «nueva»: no crea fichas ni marca las que faltan.
  K15 el miembro inactivo, sin chat, se copia igual: marca, activo = no, perfiles del archivo. No es dudoso.
  K16 --de-verdad crea las columnas que faltan y escribe SOLO las cuatro equipo_* en fichas existentes; no crea fichas.
  K19 la columna de perfiles es una lista cerrada (MultiSelect) con los cinco perfiles.
  K20 --de-verdad escribe equipo_activo igual que tecnicos.activo (también para el inactivo).
  K17 --de-verdad corre dos veces: la segunda no crea columnas, no crea fichas, no escribe nada que cambie el estado.
"""
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "tools"))

import base  # noqa: E402
import equipo_columnas  # noqa: E402
import equipo_copia as ec  # noqa: E402

COLS_EQUIPO = list(base.EQUIPO_COLUMNAS.values())


def _ficha(id_, nombre, telefono=None, **extra):
    f = {"Id": id_, "nombre": nombre, "telefono": telefono, "telefono_2": None}
    f.update(extra)
    return f


def _tec(id_, nombre, rol="tecnico", telefono=None, activo=True, chat_id=None):
    return {"Id": id_, "nombre": nombre, "rol": rol, "telefono": telefono, "activo": activo, "chat_id": chat_id}


class DobleNocoDB:
    """Un NocoDB en memoria para las dos tablas que toca el guion: `tecnicos` y `personas`. Cuenta cada escritura."""

    def __init__(self, tecnicos, fichas, columnas_personas):
        self.cols = {ec.TECNICOS_TABLA: [k for k in (tecnicos[0] if tecnicos else {"Id": 0})], base.T_PERSONAS: list(columnas_personas)}
        self.filas = {ec.TECNICOS_TABLA: [dict(t) for t in tecnicos], base.T_PERSONAS: [dict(f) for f in fichas]}
        self.escrituras = []           # (método, tabla, detalle)

    def pedir(self, metodo, ruta, cuerpo=None, query=None):
        m = re.match(r"^/api/v2/meta/tables/(\w+)(/columns)?$", ruta)
        if m:
            tabla = m.group(1)
            if metodo == "GET":
                return {"columns": [{"title": c, "uidt": "SingleLineText"} for c in self.cols[tabla]]}
            if metodo == "POST":
                self.cols[tabla].append(cuerpo["title"])
                self.escrituras.append(("POST_COLUMNA", tabla, cuerpo["title"]))
                return {}
        m = re.match(r"^/api/v2/tables/(\w+)/records/(\d+)$", ruta)
        if m and metodo == "GET":
            fila = [f for f in self.filas[m.group(1)] if str(f["Id"]) == m.group(2)]
            return dict(fila[0]) if fila else {}
        m = re.match(r"^/api/v2/tables/(\w+)/records$", ruta)
        if m:
            tabla = m.group(1)
            filas = self.filas[tabla]
            if metodo == "GET":
                sel = filas
                w = re.search(r"Id,eq,(\d+)", str((query or {}).get("where", "")))
                if w:
                    sel = [f for f in filas if str(f.get("Id")) == w.group(1)]
                return {"list": [dict(f) for f in sel], "pageInfo": {"isLastPage": True}}
            if metodo == "POST":
                nuevo = dict(cuerpo)
                nuevo["Id"] = max([f["Id"] for f in filas] + [0]) + 1
                filas.append(nuevo)
                self.escrituras.append(("POST", tabla, nuevo["Id"], sorted(cuerpo)))
                return dict(nuevo)
            if metodo == "PATCH":
                for c in cuerpo:
                    fila = next(f for f in filas if f["Id"] == c["Id"])
                    cambio = {k: v for k, v in c.items() if k != "Id" and fila.get(k) != v}
                    fila.update(c)
                    self.escrituras.append(("PATCH", tabla, c["Id"], sorted(c), sorted(cambio)))
                return {}
        raise AssertionError("ruta no prevista por el doble: %s %s" % (metodo, ruta))

    def estado(self):
        return copy.deepcopy({"cols": self.cols, "filas": self.filas})


class TestDecision(unittest.TestCase):

    def test_K1_telefono_unico_marca_la_ficha(self):
        filas = ec.clasificar([_tec(1, "Ana Prueba", telefono="809-555-0101")], [_ficha(10, "Otro Nombre", "8095550101")])
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("marcar", 10))

    def test_K2_telefono_sin_coincidencia_es_nueva(self):
        filas = ec.clasificar([_tec(2, "Beto Prueba", telefono="8095550202")], [_ficha(11, "Carla", "8095550303")])
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("nueva", None))

    def test_K3_dos_fichas_con_el_mismo_telefono_es_dudosa(self):
        fichas = [_ficha(12, "Dani", "8095550404"), _ficha(13, "Dani dos", "8095550404")]
        filas = ec.clasificar([_tec(3, "Dani Prueba", telefono="8095550404")], fichas)
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("dudosa", None))

    def test_K4_telefono_sin_coincidencia_con_nombre_igual_es_dudosa(self):
        filas = ec.clasificar([_tec(4, "Elena Prueba", telefono="8095550505")], [_ficha(14, "Elena Prueba", "8095550606")])
        self.assertEqual(filas[0]["accion"], "dudosa")

    def test_K5_sin_telefono_nombre_exacto_marca_y_otra_mayuscula_es_nueva(self):
        fichas = [_ficha(15, "Fausto Prueba")]
        filas = ec.clasificar([_tec(5, "Fausto Prueba", telefono=None), _tec(6, "FAUSTO PRUEBA", telefono=None)], fichas)
        self.assertEqual((filas[0]["accion"], filas[0]["ficha_id"]), ("marcar", 15))
        self.assertEqual(filas[1]["accion"], "nueva")

    def test_K6_sin_telefono_dos_fichas_con_ese_nombre_es_dudosa(self):
        fichas = [_ficha(16, "Gabi Prueba"), _ficha(17, "Gabi Prueba")]
        filas = ec.clasificar([_tec(7, "Gabi Prueba")], fichas)
        self.assertEqual(filas[0]["accion"], "dudosa")

    def test_K7_el_rol_no_decide_los_perfiles(self):
        filas = ec.clasificar([_tec(8, "Hugo", rol="admin", telefono="8095550707")], [_ficha(18, "Hugo", "8095550707")])
        self.assertEqual((filas[0]["accion"], filas[0]["perfiles"]), ("marcar", []))

    def test_K8_dos_miembros_con_el_mismo_numero_no_se_juntan(self):
        tecnicos = [_tec(10, "Jota", telefono="809-555-0909"), _tec(11, "Karla", telefono="8095550909")]
        filas = ec.clasificar(tecnicos, [_ficha(20, "Jota", "8095550909")])
        self.assertEqual([f["accion"] for f in filas], ["dudosa", "dudosa"])
        self.assertEqual([f["ficha_id"] for f in filas], [None, None])

    def test_K8b_dos_miembros_con_el_mismo_numero_sin_ficha_quedan_dudosos(self):
        # Ninguna ficha: las dos serían «nueva» con el mismo número. Sin este chequeo se crearían dos fichas para una persona.
        tecnicos = [_tec(16, "Lupe", telefono="8095550911"), _tec(17, "Mono", telefono="809-555-0911")]
        filas = ec.clasificar(tecnicos, [])
        self.assertEqual([f["accion"] for f in filas], ["dudosa", "dudosa"])

    def test_K9_ficha_unida_o_quitada_no_cuenta(self):
        fichas = [_ficha(21, "Lara", "8095551010", unida_a=99), _ficha(22, "Mario", "8095551111", quitada_el="2026-11-01")]
        filas = ec.clasificar([_tec(12, "Lara", telefono="8095551010"), _tec(13, "Mario", telefono="8095551111")], fichas)
        self.assertEqual([f["accion"] for f in filas], ["nueva", "nueva"])

    def test_K10_columnas_que_faltan(self):
        self.assertEqual(ec.columnas_que_faltan(set()), COLS_EQUIPO)
        self.assertEqual(ec.columnas_que_faltan(set(COLS_EQUIPO)), [])
        self.assertEqual(ec.columnas_que_faltan(set(COLS_EQUIPO[1:])), [COLS_EQUIPO[0]])

    def test_K13_archivo_de_perfiles(self):
        p = ec.leer_perfiles("# comentario\n7 -> tecnico_junior\n8 | administrativo\n9 ->\n10 -> tecnico_senior, dueno\n")
        self.assertEqual(p, {7: ["tecnico_junior"], 8: ["administrativo"], 9: [], 10: ["tecnico_senior", "dueno"]})
        filas = ec.clasificar([_tec(7, "Nela"), _tec(8, "Omar"), _tec(9, "Pili"), _tec(10, "Sin linea")], [], p)
        self.assertEqual([f["perfiles"] for f in filas], [["tecnico_junior"], ["administrativo"], [], ["tecnico_senior", "dueno"]])
        with self.assertRaises(ValueError):
            ec.leer_perfiles("7 -> jefe\n")
        with self.assertRaises(ValueError):
            ec.leer_perfiles("7 -> técnico\n")

    def test_K15_inactivo_sin_chat_se_copia_con_su_puesto(self):
        filas = ec.clasificar([_tec(30, "Quin Prueba", telefono=None, activo=False, chat_id=None)],
                              [_ficha(31, "Quin Prueba")], {30: ["administrativo"]})
        f = filas[0]
        self.assertEqual((f["accion"], f["ficha_id"], f["activo"], f["chat"], f["perfiles"]), ("marcar", 31, False, False, ["administrativo"]))


class TestColumnaDePerfiles(unittest.TestCase):

    def test_K19_la_columna_de_perfiles_es_lista_cerrada(self):
        cuerpo = equipo_columnas._cuerpo_de_creacion("perfiles", base.EQUIPO_COLUMNAS["perfiles"])
        self.assertEqual(cuerpo["uidt"], "MultiSelect")
        self.assertEqual([o["title"] for o in cuerpo["colOptions"]["options"]],
                         ["tecnico_junior", "tecnico_senior", "administrativo", "pasante", "dueno"])
        self.assertEqual(base.EQUIPO_COLUMNAS["perfiles"], "equipo_perfiles")


class TestUnaFichaUnaPersona(unittest.TestCase):

    def test_K18_telefono_y_nombre_que_caen_en_la_misma_ficha_quedan_dudosos(self):
        # Claves distintas (uno por teléfono, otro por nombre) que llegan a la misma ficha 99: ninguno de los dos se marca.
        tecnicos = [_tec(80, "Ruth Prueba", telefono="8095558080"), _tec(81, "Sami Prueba", telefono=None)]
        fichas = [_ficha(99, "Sami Prueba", "8095558080")]
        filas = ec.clasificar(tecnicos, fichas)
        self.assertEqual([f["accion"] for f in filas], ["dudosa", "dudosa"])
        self.assertEqual([f["ficha_id"] for f in filas], [None, None])


class TestModoQueCuenta(unittest.TestCase):

    def _correr(self, tecnicos, fichas, escrituras):
        doble = DobleNocoDB(tecnicos, fichas, ["Id", "nombre", "telefono", "telefono_2", "unida_a", "quitada_el"])

        def solo_get(metodo, ruta, cuerpo=None, query=None):
            if metodo != "GET":
                raise AssertionError("el modo que cuenta escribió: %s %s" % (metodo, ruta))
            return doble.pedir(metodo, ruta, cuerpo, query)
        fd, salida = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        self.addCleanup(os.unlink, salida)
        # Las lecturas de `personas` van por la puerta de Postgres (`leer_personas_pg`): se llevan al doble de esta prueba.
        with mock.patch.object(base, "leer_personas_pg", side_effect=lambda ruta, query=None: solo_get("GET", ruta, None, query)), \
                mock.patch.object(base, "_nc_directo", side_effect=lambda m, p, body=None, query=None: solo_get(m, p, body, query)), \
                mock.patch.object(equipo_columnas, "_pedir", side_effect=solo_get), \
                mock.patch.object(ec, "escribir", side_effect=AssertionError("escribir sin --de-verdad")):
            with redirect_stdout(io.StringIO()):
                rc = ec.main(["--salida", salida])
        with open(salida, encoding="utf-8") as f:
            return rc, f.read()

    def test_K11_y_K12_no_escribe_y_el_txt_no_trae_datos(self):
        tecnicos = [_tec(31, "Nombre Prueba Uno", telefono="809-555-7001", chat_id="77001"),
                    _tec(32, "Nombre Prueba Dos", telefono="8095557002", activo=False)]
        fichas = [_ficha(41, "Nombre Prueba Uno", "8095557001")]
        rc, txt = self._correr(tecnicos, fichas, [])
        self.assertEqual(rc, 0)
        self.assertIn("marcar: 1", txt)
        self.assertIn("nueva: 1", txt)
        for dato in ("Nombre Prueba", "809-555", "8095557", "77001"):
            self.assertNotIn(dato, txt)


class TestEscribir(unittest.TestCase):

    def test_K14_dudosa_y_nueva_no_se_crean_ni_se_marcan(self):
        tecnicos = [_tec(51, "Pedro Prueba", telefono="8095558001"), _tec(52, "Quique Prueba"), _tec(53, "Rosa Prueba", telefono="8095558003")]
        fichas = [_ficha(61, "Pedro Prueba", "8095558001"), _ficha(62, "Quique Prueba"), _ficha(63, "Quique Prueba")]
        filas = ec.clasificar(tecnicos, fichas)
        self.assertEqual([f["accion"] for f in filas], ["marcar", "dudosa", "nueva"])
        pedidos = []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(equipo_columnas, "main", return_value=0), \
                mock.patch.object(ec.personas, "recibir", side_effect=AssertionError("el guion no crea fichas")), \
                mock.patch.object(base, "nc", side_effect=lambda m, r, body=None, query=None: pedidos.append((m, body))):
            with redirect_stdout(io.StringIO()):
                rc = ec.escribir(filas, tecnicos, os.path.join(tmp, "eq.json"))
        self.assertEqual(rc, 0)
        self.assertEqual([b[0]["Id"] for m, b in pedidos], [61])     # solo la marcada; ni la dudosa ni la nueva

    def test_K16_K17_de_verdad_dos_veces_en_un_doble(self):
        tecnicos = [_tec(1, "Ana Prueba", telefono="809-555-0101", activo=True, chat_id="111"),
                    _tec(2, "Beto Prueba", telefono="8095550202", activo=True, chat_id="222"),
                    _tec(3, "Carla Prueba", telefono=None, activo=False, chat_id=None),
                    _tec(4, "Dani Prueba", telefono="8095550404"),
                    _tec(5, "Elena Prueba", telefono="8095550505")]
        fichas = [_ficha(10, "Otro Nombre", "8095550101", telefono_2=None), _ficha(12, "Carla Prueba"),
                  _ficha(13, "Dani", "8095550404"), _ficha(14, "Dani dos", "8095550404"),
                  _ficha(15, "Elena Prueba", "8095550606")]
        columnas = ["Id", "nombre", "telefono", "telefono_2", "unida_a", "quitada_el"]
        doble = DobleNocoDB(tecnicos, fichas, columnas)
        perfiles = {1: ["tecnico_junior"], 2: ["administrativo"], 3: ["administrativo", "dueno"], 4: ["tecnico_senior"], 5: []}
        fd, perfiles_path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        self.addCleanup(os.unlink, perfiles_path)
        with open(perfiles_path, "w", encoding="utf-8") as f:
            f.write("\n".join("%d -> %s" % (k, ", ".join(v)) for k, v in perfiles.items()))
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        eq = os.path.join(tmp, "equivalencias.json")
        sal = os.path.join(tmp, "cuentas.txt")

        def correr():
            with mock.patch.object(base, "leer_personas_pg", side_effect=lambda ruta, query=None: doble.pedir("GET", ruta, None, query)), \
                    mock.patch.object(base, "_nc_directo", side_effect=doble.pedir), \
                    mock.patch.object(equipo_columnas, "_pedir", side_effect=doble.pedir):
                with redirect_stdout(io.StringIO()):
                    return ec.main(["--de-verdad", "--salida", sal, "--equivalencias", eq, "--perfiles", perfiles_path])

        self.assertEqual(correr(), 0)
        primera = doble.estado()
        with open(eq, encoding="utf-8") as f:
            mapa1 = json.load(f)
        esc1 = list(doble.escrituras)
        # K16: las cuatro columnas se crearon, y solo esas
        self.assertEqual(sorted(c for m, t, c in [(e[0], e[1], e[2]) for e in esc1 if e[0] == "POST_COLUMNA"]), sorted(COLS_EQUIPO))
        self.assertEqual(sum(1 for e in esc1 if e[0] == "POST" and e[1] == base.T_PERSONAS), 0)          # el guion no crea fichas
        for e in esc1:
            if e[0] == "PATCH":
                self.assertTrue(set(e[3]) <= set(COLS_EQUIPO) | {"Id"}, "PATCH fuera de las cuatro columnas: %s" % e[3])
                self.assertTrue(set(e[4]) <= set(COLS_EQUIPO), "cambió otra columna: %s" % e[4])
        tocadas = {e[2] for e in esc1 if e[0] == "PATCH" and e[1] == base.T_PERSONAS}
        self.assertNotIn(14, tocadas)                                                                  # dudosa (dos con mismo número)
        self.assertNotIn(15, tocadas)                                                                  # dudosa (teléfono distinto, mismo nombre)
        self.assertNotIn("2", mapa1)                                                                  # la nueva (Beto) no tiene ficha: falta
        self.assertEqual(mapa1.get("3"), 12)                                                           # inactivo sin chat: copiado a su ficha
        # K20: equipo_activo sale de tecnicos.activo, también para el inactivo (12 = Carla, activo no)
        activo_en_doble = {f["Id"]: f.get("equipo_activo") for f in doble.filas[base.T_PERSONAS]}
        self.assertIs(activo_en_doble[10], True)                                                       # Ana, activa
        self.assertIs(activo_en_doble[12], False)                                                      # Carla, inactiva
        # K17: la segunda vez no crea columnas, no crea fichas y no cambia el estado
        self.assertEqual(correr(), 0)
        self.assertEqual(doble.estado(), primera)
        esc2 = doble.escrituras[len(esc1):]
        self.assertEqual([e for e in esc2 if e[0].startswith("POST")], [])
        self.assertEqual([e for e in esc2 if e[0] == "PATCH" and e[4]], [])                             # ningún PATCH cambia un valor
        with open(eq, encoding="utf-8") as f:
            self.assertEqual(json.load(f), mapa1)


if __name__ == "__main__":
    unittest.main()
