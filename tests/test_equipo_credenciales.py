# -*- coding: utf-8 -*-
"""La pieza 1 de Credenciales en Personas (7-dic-2026, `disenos/equipo-en-personas/DISENO-CREDENCIALES.md` §6): las rutas
`POST .../equipo/buscar` y `POST .../equipo/acceso` de `servidor.py`, con `personas_equipo.py`, por el camino real (un
`servidor.py` aparte, HTTP de verdad) contra el doble de NocoDB de `tests/doble_nocodb.py`, que aquí deja pasar el PATCH de la
tabla de fichas (`Doble.escribe`) y anota cada escritura en `Doble.escrituras`.

Solo la llave de Registro (`PERSONAS_EQUIPO_LLAVE_REGISTRO`, lector «registro») abre estas dos rutas.

  B1  con las cuatro llaves VACÍAS: 503 en las dos rutas, y no se lee ni se escribe NocoDB.
  B2  sin llave, vacía, mala, o con la llave de CUALQUIER otro lector (Lucy, Proyectos, Natalia) o la de Personas-Registro: 401,
      y no se lee ni se escribe nada.
  B3  `buscar` por nombre (sin acentos ni mayúsculas), con las cinco claves de la respuesta y ningún dato de contacto; no trae
      unidas ni guardadas aparte; `q` de menos de 2 letras da lista vacía sin leer; cuerpos malos dan 400 sin leer.
  B4  `acceso` marca una ficha existente: marca, activo y perfiles (un perfil que no estaba en la lista de antes también entra);
      la respuesta relee y coincide; el resto de la ficha no cambia (diferencia fila a fila).
  B5  quitar acceso: activo no y perfiles vacíos; la marca sigue (la ficha queda en el equipo); chat, teléfono, nombre y notas no cambian.
  B6  cualquier otro campo en el cuerpo, falta de uno, o un tipo malo: 400 y ningún PATCH.
  B7  ficha inexistente: 404 y ningún PATCH (no crea).
  B8  ficha unida o guardada aparte: 409 y ningún PATCH.
  B9  perfiles repetidos o con espacios se normalizan y no se repiten.
  B10 la lista de campos que la ruta escribe sale del código real: los PATCH reales solo traen `Id` y las tres columnas de
      `base.EQUIPO_COLUMNAS` (marca, activo, perfiles); el chat no.
  B11 si la escritura se manda y la relectura no coincide, 502 con `sin_confirmar`; si falla antes de mandar, 502 «No se guardó».
  B12 normalización de perfiles (sin lista): `base.normalizar_perfil` y `base.perfiles_de`.

Lo que NO ve (declarado): el tipo real de la columna `equipo_perfiles` en NocoDB (en `tools/equipo_columnas.py` se creó como
MultiSelect con las 5 opciones de la pieza 1; si la columna sigue así, un perfil nuevo del catálogo solo se guarda si NocoDB
acepta la opción nueva: lo dice la relectura de B11, no el doble). Y las columnas reales (los nombres son los de `base.EQUIPO_COLUMNAS`).
"""
import copy
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb as doble_mod  # noqa: E402
import base  # noqa: E402
import personas  # noqa: E402
import personas_equipo  # noqa: E402
import test_equipo as te  # noqa: E402  (solo para `_Servidor`, `_fila`, `LLAVES` y los datos del equipo; sus pruebas no se repiten aquí)

RUTA_BUSCAR = personas_equipo.EQUIPO_BUSCAR_RUTA
RUTA_ACCESO = personas_equipo.EQUIPO_ACCESO_RUTA
C = base.EQUIPO_COLUMNAS
COL_M, COL_P, COL_C, COL_A = C["marca"], C["perfiles"], C["chat"], C["activo"]
LLAVE_REGISTRO = te.LLAVES["registro"]
ERROR_LLAVE = {"error": "llave de servicio inválida"}
CAMPOS_BUSCAR_PERSONA = {"id", "nombre", "equipo", "activo", "perfiles"}
SECRETOS_Y_CONTACTO = te.SECRETOS + ("18090000201", "18090000101")

# Fichas propias de esta prueba: una de Peña (la búsqueda la encuentra), una unida y una guardada aparte (no salen ni se escriben).
EXTRAS = [
    te._fila(201, "María Peña", **{COL_M: False, COL_P: None, COL_C: None, COL_A: None}),
    te._fila(202, "José Peña Unida", **{COL_M: False, "unida_a": 201}),
    te._fila(203, "Quitada Peña", **{COL_M: True, COL_P: "tecnico_junior", COL_C: "700203", COL_A: True,
                                     "quitada_el": "2026-11-01T10:00:00Z"}),
]


def _ids(cuerpo):
    return {p["id"] for p in cuerpo["personas"]}


class TestCredencialesEnPersonas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previa = copy.deepcopy(doble_mod.TABLAS[doble_mod.T_PERSONAS])   # copia: la tabla viva se vacía al reasignarse
        cls.original = copy.deepcopy(cls.previa)
        cls.srv = te._Servidor(te.LLAVES)
        cls.srv.doble.escribe = True

    @classmethod
    def tearDownClass(cls):
        cls.srv.parar()
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = cls.previa

    def setUp(self):
        filas = [dict(f, **{c: None for c in C.values()}) for f in self.original]
        filas += copy.deepcopy(te.FILAS_EQUIPO) + copy.deepcopy(EXTRAS)
        doble_mod.TABLAS[doble_mod.T_PERSONAS] = filas
        self.srv.doble.errores.clear()
        self.srv.doble.escrituras.clear()
        self.srv.doble.no_get.clear()

    def fila(self, id_):
        return next(f for f in doble_mod.TABLAS[doble_mod.T_PERSONAS] if f["Id"] == id_)

    def acceso(self, cuerpo):
        return self.srv.pedir(RUTA_ACCESO, cuerpo, LLAVE_REGISTRO)

    def buscar(self, q, limite=12):
        return self.srv.pedir(RUTA_BUSCAR, {"q": q, "limite": limite}, LLAVE_REGISTRO)

    def _sin_escribir_ni_leer(self, antes_lecturas):
        self.assertEqual(self.srv.doble.lecturas, antes_lecturas, "no debe leerse NocoDB")
        self.assertEqual(self.srv.doble.escrituras, [], "no debe escribirse NocoDB")
        self.assertEqual(self.srv.doble.no_get, [], "no debe mandarse ningún pedido que no sea GET")

    # B2: llave que no es la de Registro, 401 y nada leído ni escrito, en las dos rutas
    def test_B2_otra_llave_o_mala_401_sin_leer_ni_escribir(self):
        malas = [None, "", "x", te.LLAVES["lucy"], te.LLAVES["proyectos"], te.LLAVES["natalia"], te.LLAVE_REGISTRO_PERSONAS]
        cuerpos = ((RUTA_BUSCAR, {"q": "pena", "limite": 5}),
                   (RUTA_ACCESO, {"persona_id": 201, "equipo": True, "activo": True, "perfiles": ["tecnico_junior"]}))
        for ruta, cuerpo in cuerpos:
            for llave in malas:
                antes = self.srv.doble.lecturas
                codigo, respuesta = self.srv.pedir(ruta, cuerpo, llave)
                self.assertEqual(codigo, 401, (ruta, llave))
                self.assertEqual(respuesta, ERROR_LLAVE)
                self._sin_escribir_ni_leer(antes)
        self.assertIs(self.fila(201)[COL_M], False, "la ficha no debe tocarse con otra llave")

    # B3: buscar
    def test_B3_buscar_por_nombre_sin_datos_de_contacto(self):
        codigo, cuerpo = self.buscar("pena")
        self.assertEqual(codigo, 200)
        ids = _ids(cuerpo)
        self.assertIn(201, ids)
        self.assertNotIn(202, ids, "una ficha unida no sale")
        self.assertNotIn(203, ids, "una ficha guardada aparte no sale")
        for p in cuerpo["personas"]:
            self.assertEqual(set(p), CAMPOS_BUSCAR_PERSONA)
        bruto = repr(cuerpo)
        for secreto in SECRETOS_Y_CONTACTO:
            self.assertNotIn(secreto, bruto)
        _, sin_acentos = self.buscar("maria")
        self.assertIn(201, _ids(sin_acentos), "buscar sin acentos ni mayúsculas debe encontrar «María»")
        _, con_equipo = self.buscar("tecnico uno")
        self.assertEqual([p for p in con_equipo["personas"] if p["id"] == 101],
                         [{"id": 101, "nombre": "Tecnico Uno", "equipo": True, "activo": True, "perfiles": ["tecnico_junior"]}])

    def test_B3b_q_corta_y_limite_y_cuerpos_malos(self):
        antes = self.srv.doble.lecturas
        codigo, cuerpo = self.buscar("p")
        self.assertEqual((codigo, cuerpo), (200, {"personas": []}))
        self.assertEqual(self.srv.doble.lecturas, antes, "una búsqueda de menos de 2 letras no lee NocoDB")
        codigo, cuerpo = self.buscar("pena", limite=1)
        self.assertLessEqual(len(cuerpo["personas"]), 1)
        malos = [{"q": "pena"}, {"q": 5, "limite": 3}, {"q": "pena", "limite": 0}, {"q": "pena", "limite": 13},
                 {"q": "pena", "limite": True}, {"q": "pena", "limite": 2, "extra": 1}, "pena", []]
        for cuerpo in malos:
            antes = self.srv.doble.lecturas
            codigo, _ = self.srv.pedir(RUTA_BUSCAR, cuerpo, LLAVE_REGISTRO)
            self.assertEqual(codigo, 400, repr(cuerpo))
            self.assertEqual(self.srv.doble.lecturas, antes, repr(cuerpo))

    # B4: marcar perfiles de una ficha existente; el resto no cambia
    def test_B4_marcar_perfiles_y_releer(self):
        antes = copy.deepcopy(self.fila(201))
        codigo, cuerpo = self.acceso({"persona_id": 201, "equipo": True, "activo": True,
                                      "perfiles": ["Tecnico Senior", "gerente general"]})
        self.assertEqual(codigo, 200, cuerpo)
        self.assertEqual(cuerpo, {"ok": True, "persona": {"id": 201, "nombre": "María Peña", "equipo": True, "activo": True,
                                                         "perfiles": ["tecnico senior", "gerente general"]}})
        despues = self.fila(201)
        cambiadas = {k for k in set(antes) | set(despues) if antes.get(k) != despues.get(k)} - {"UpdatedAt"}
        self.assertNotEqual(antes["UpdatedAt"], despues["UpdatedAt"], "la ficha se actualiza su fecha, como NocoDB")
        self.assertEqual(cambiadas, {COL_M, COL_A, COL_P}, "solo deben cambiar la marca, el activo y los perfiles")
        self.assertEqual(despues[COL_P], "tecnico senior,gerente general")
        codigo, buscado = self.buscar("maria")
        self.assertIn({"id": 201, "nombre": "María Peña", "equipo": True, "activo": True,
                       "perfiles": ["tecnico senior", "gerente general"]}, buscado["personas"])

    # B5: quitar acceso: activo no, sin perfil, la marca sigue, el contacto no cambia
    def test_B5_quitar_acceso_deja_sin_perfil_y_en_el_equipo(self):
        antes = copy.deepcopy(self.fila(101))
        codigo, cuerpo = self.acceso({"persona_id": 101, "equipo": True, "activo": False, "perfiles": []})
        self.assertEqual(codigo, 200, cuerpo)
        self.assertEqual(cuerpo["persona"], {"id": 101, "nombre": "Tecnico Uno", "equipo": True, "activo": False, "perfiles": []})
        despues = self.fila(101)
        cambiadas = {k for k in set(antes) | set(despues) if antes.get(k) != despues.get(k)} - {"UpdatedAt"}
        self.assertNotEqual(antes["UpdatedAt"], despues["UpdatedAt"], "la ficha se actualiza su fecha, como NocoDB")
        self.assertEqual(cambiadas, {COL_A, COL_P}, "quitar acceso no toca el chat, el teléfono, el nombre ni las notas")
        self.assertEqual(despues[COL_M], True)
        self.assertIsNone(despues[COL_P])
        self.assertEqual(despues[COL_C], "700001")
        _, buscado = self.buscar("tecnico uno")
        self.assertIn({"id": 101, "nombre": "Tecnico Uno", "equipo": True, "activo": False, "perfiles": []}, buscado["personas"])

    # B6: el cuerpo es exacto: otros campos, faltas y tipos malos, 400 sin escribir
    def test_B6_solo_esos_campos_y_tipos_exactos(self):
        bueno = {"persona_id": 201, "equipo": True, "activo": True, "perfiles": ["tecnico_junior"]}
        malos = [dict(bueno, nombre="Otro"), dict(bueno, telefono="18090000999"), dict(bueno, chat="700999"),
                 dict(bueno, notas="x"), dict(bueno, Id=5), dict(bueno, **{COL_C: "700999"}),
                 {k: v for k, v in bueno.items() if k != "perfiles"}, {k: v for k, v in bueno.items() if k != "activo"},
                 dict(bueno, persona_id="201"), dict(bueno, persona_id=0), dict(bueno, persona_id=True),
                 dict(bueno, equipo="si"), dict(bueno, equipo=1), dict(bueno, activo=None),
                 dict(bueno, perfiles="tecnico_junior"), dict(bueno, perfiles=[""]), dict(bueno, perfiles=["a,b"]),
                 dict(bueno, perfiles=[7]), dict(bueno, perfiles=[None]), dict(bueno, perfiles=["x" * 41]),
                 [bueno], "201", None]
        for cuerpo in malos:
            antes = self.srv.doble.lecturas
            codigo, _ = self.srv.pedir(RUTA_ACCESO, cuerpo, LLAVE_REGISTRO)
            self.assertEqual(codigo, 400, repr(cuerpo))
            self._sin_escribir_ni_leer(antes)
        self.assertIs(self.fila(201)[COL_M], False)

    # B7: ficha inexistente, 404 y no crea
    def test_B7_ficha_inexistente_404_y_no_crea(self):
        filas_antes = len(doble_mod.TABLAS[doble_mod.T_PERSONAS])
        antes = self.srv.doble.lecturas
        codigo, cuerpo = self.acceso({"persona_id": 99999, "equipo": True, "activo": True, "perfiles": []})
        self.assertEqual(codigo, 404)
        self.assertNotIn("persona", cuerpo)
        self.assertEqual(len(doble_mod.TABLAS[doble_mod.T_PERSONAS]), filas_antes)
        self.assertEqual(self.srv.doble.escrituras, [])
        self.assertEqual(self.srv.doble.no_get, [])
        self.assertGreater(self.srv.doble.lecturas, antes)

    # B8: unida o guardada aparte, 409 y no escribe
    def test_B8_unida_o_guardada_aparte_409(self):
        for pid in (202, 203):
            antes = copy.deepcopy(self.fila(pid))
            codigo, _ = self.acceso({"persona_id": pid, "equipo": True, "activo": True, "perfiles": ["tecnico_junior"]})
            self.assertEqual(codigo, 409, pid)
            self.assertEqual(self.fila(pid), antes)
        self.assertEqual(self.srv.doble.escrituras, [])

    # B9: repetidos y espacios
    def test_B9_perfiles_normalizados_y_sin_repetir(self):
        codigo, cuerpo = self.acceso({"persona_id": 201, "equipo": True, "activo": True,
                                      "perfiles": ["Tecnico  Senior", "tecnico senior", " PASANTE "]})
        self.assertEqual(codigo, 200, cuerpo)
        self.assertEqual(cuerpo["persona"]["perfiles"], ["tecnico senior", "pasante"])
        self.assertEqual(self.fila(201)[COL_P], "tecnico senior,pasante")

    # B10: las columnas que la ruta escribe salen de los PATCH reales
    def test_B10_columnas_que_escribe_salen_del_codigo_real(self):
        # P4a: el PATCH del acceso va directo a Postgres, así que NocoDB no ve ninguna escritura. Lo que cambió en la fila de
        # Postgres (sin `UpdatedAt`, que se pone siempre) tiene que ser solo lo que la ruta escribe.
        cambiadas = set()
        for pid, acceso in ((201, {"persona_id": 201, "equipo": True, "activo": True, "perfiles": ["tecnico_junior"]}),
                            (101, {"persona_id": 101, "equipo": True, "activo": False, "perfiles": []})):
            antes = copy.deepcopy(self.fila(pid))
            self.acceso(acceso)
            despues = self.fila(pid)
            cambiadas |= {k for k in set(antes) | set(despues) if antes.get(k) != despues.get(k)} - {"UpdatedAt"}
        self.assertEqual(set(personas_equipo.COLUMNAS_QUE_ESCRIBE_ACCESO), {COL_M, COL_A, COL_P})
        self.assertTrue(cambiadas <= set(personas_equipo.COLUMNAS_QUE_ESCRIBE_ACCESO), cambiadas)
        self.assertNotIn(COL_C, cambiadas)
        self.assertFalse(cambiadas & {"nombre", "telefono", "telefono_2", "notas", "email", "chat_id"})
        self.assertEqual(self.srv.doble.escrituras, [], "ningún PATCH del acceso llega a NocoDB")

    def test_B11a_sin_confirmar_si_la_relectura_no_coincide(self):
        codigo, cuerpo = _Falso(guarda=False).acceso_de_prueba()
        self.assertEqual(codigo, 502)
        self.assertTrue(cuerpo.get("sin_confirmar"))
        self.assertIn(base.MENSAJE_FALLO_TRAS_ESCRIBIR.split(".")[0], cuerpo["error"])

    def test_B11b_fallo_antes_de_mandar_no_se_guardo(self):
        codigo, cuerpo = _Falso(guarda=True, falla_patch=True, escrituras=0).acceso_de_prueba()
        self.assertEqual((codigo, cuerpo), (502, {"ok": False, "error": personas_equipo.ERROR_NO_SE_GUARDO}))

    def test_B11c_fallo_despues_de_mandar_sin_confirmar(self):
        codigo, cuerpo = _Falso(guarda=True, falla_patch=True, escrituras=1).acceso_de_prueba()
        self.assertEqual(codigo, 502)
        self.assertTrue(cuerpo.get("sin_confirmar"))

    def test_B12_normalizar_y_perfiles_de_sin_lista(self):
        self.assertEqual(base.normalizar_perfil(" Tecnico   Senior "), "tecnico senior")
        self.assertEqual(base.normalizar_perfil("x" * base.PERFIL_LARGO_MAX), "x" * base.PERFIL_LARGO_MAX)
        for malo in ("", "   ", "a,b", "x" * (base.PERFIL_LARGO_MAX + 1), None, 7, ["a"]):
            self.assertIsNone(base.normalizar_perfil(malo), repr(malo))
        self.assertEqual(base.perfiles_de("b,a,b, ,c"), ["b", "a", "c"])
        self.assertEqual(base.perfiles_de(["X", 3, None, "y,z"]), ["x"])
        self.assertEqual(base.perfiles_de("gerente general,otro_cualquiera"), ["gerente general", "otro_cualquiera"])
        self.assertEqual(base.perfiles_de(None), [])


class _Falso:
    """Un Personas de mentira para la prueba de «sin confirmar»: la ficha de 5 existe; el PATCH no la cambia («guarda=False»),
    o falla. `escrituras` es el número que `escrituras_mandadas_en_este_pedido` dice que hubo."""

    T_PERSONAS = "tabla-falsa"

    def __init__(self, guarda, falla_patch=False, escrituras=0):
        self.guarda = guarda
        self.falla_patch = falla_patch
        self.escrituras = escrituras
        self.ficha = {"Id": 5, "nombre": "Falsa", COL_M: False, COL_A: False, COL_P: None, "unida_a": None, "quitada_el": None}
        self.ErrorDeNocodb = base.ErrorDeNocodb

    def nc(self, metodo, ruta, body=None, query=None):
        return dict(self.ficha)

    def escribir_columnas_de_ficha(self, body):
        if self.falla_patch:
            raise base.ErrorDeNocodb(503, "falla de prueba")
        if self.guarda and body:
            self.ficha.update({k: v for k, v in body.items() if k != "Id"})
        return {}

    def escrituras_mandadas_en_este_pedido(self):
        return self.escrituras

    def acceso_de_prueba(self):
        return personas_equipo.acceso(self, {"persona_id": 5, "equipo": True, "activo": True, "perfiles": ["tecnico junior"]})


class _CandadoVigilado:
    """Un Personas de mentira que anota si el candado de la ficha está tomado en cada lectura y escritura de `acceso`."""

    T_PERSONAS = "tabla-falsa"
    ErrorDeNocodb = base.ErrorDeNocodb

    def __init__(self):
        self.tomado = []
        self.ficha = {"Id": 5, "nombre": "Falsa", COL_M: False, COL_A: False, COL_P: None, "unida_a": None, "quitada_el": None}

    def nc(self, metodo, ruta, body=None, query=None):
        self.tomado.append((metodo, personas._candado_de_ficha(5).locked()))
        return dict(self.ficha)

    def escribir_columnas_de_ficha(self, body):
        self.tomado.append(("PATCH", personas._candado_de_ficha(5).locked()))
        return {}

    def escrituras_mandadas_en_este_pedido(self):
        return 0


class TestCandadoDeLaFicha(unittest.TestCase):
    def test_B13_el_candado_cubre_leer_escribir_y_releer(self):
        vigilado = _CandadoVigilado()
        personas_equipo.acceso(vigilado, {"persona_id": 5, "equipo": True, "activo": True, "perfiles": ["tecnico junior"]})
        metodos = [m for m, _ in vigilado.tomado]
        self.assertEqual(metodos, ["GET", "PATCH", "GET"])
        self.assertTrue(all(tomado for _, tomado in vigilado.tomado), vigilado.tomado)


class TestCredencialesSinLlaves(unittest.TestCase):
    def test_B1_sin_llaves_503_y_no_lee_ni_escribe(self):
        srv = te._Servidor({lector: "" for lector in te.LLAVES})
        srv.doble.escribe = True
        try:
            cuerpos = ((RUTA_BUSCAR, {"q": "pena", "limite": 3}),
                       (RUTA_ACCESO, {"persona_id": 201, "equipo": True, "activo": True, "perfiles": []}))
            for ruta, cuerpo in cuerpos:
                for llave in (None, "", "cualquiera", te.LLAVES["registro"]):
                    antes = srv.doble.lecturas
                    codigo, _ = srv.pedir(ruta, cuerpo, llave)
                    self.assertEqual(codigo, 503, (ruta, llave))
                    self.assertEqual(srv.doble.lecturas, antes)
                    self.assertEqual(srv.doble.escrituras, [])
        finally:
            srv.parar()


if __name__ == "__main__":
    unittest.main()
