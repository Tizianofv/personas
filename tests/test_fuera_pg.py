# -*- coding: utf-8 -*-
"""`?fuera=1` en `POST /api/servicio/personas/buscar` (la lista) y `POST /api/servicio/personas/textos` (la ficha por número).

Pedido de Tiziano (18-dic-2026): «Persona debe pasar todos los datos a quien sea que se los pida». Sin el parámetro, la respuesta es
la de siempre. Con `fuera=1`, salen también las fichas unidas y las quitadas, cada una con `unida_a` (número o null) y `quitada_el`
(fecha o null). Otro valor de `fuera` (o más de uno): 400, sin leer NocoDB. Las llaves no cambian.

Corre el servidor del repo como proceso aparte, contra Postgres de verdad (`pg_prueba`) y el doble de NocoDB para lo que no es
`personas` (la lectura de fichas va por Postgres). Los datos son inventados.

  F1  textos sin `fuera`: solo las fichas vivas (1, 2 y la 6, que se unió y se deshizo); la unida (4), la unida a una unida (5) y la
      quitada (3) no salen. Un número que no existe (999) no sale.
  F2  textos con `fuera=1`: salen 1, 3, 4, 5 y 6; cada una con `unida_a` y `quitada_el`; la unida trae SU teléfono y la marca.
  F3  `fuera=0` da byte a byte lo mismo que sin el parámetro.
  F4  un valor que no sea 1 o 0, o más de un `fuera`, da 400 (con llave buena).
  F5  sin llave o con llave mala, `fuera=1` da 401 y no se lee nada.
  F6  número que no existe con `fuera=1`: no sale ninguna entrada para él.
  F7  la cadena de uniones se sigue con `unida_a` hasta la ficha que quedó (5 → 4 → 1), como hace `embudo.py` de Mercadeo; el
      teléfono y el nombre salen de la ficha final.
  F8  buscar sin `fuera`: no trae las unidas (4, 5) ni la quitada (3); la lista no lleva `unida_a` ni `quitada_el`.
  F9  buscar con `fuera=1`: trae 3, 4 y 5, cada una con `unida_a` y `quitada_el`; los demás campos son los mismos de siempre.
  F10 buscar con `fuera=0` da byte a byte lo mismo que sin el parámetro; con `fuera=2` da 400; sin llave con `fuera=1`, 401.
"""
import os
import json
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import doble_nocodb as doble_mod  # noqa: E402

RUTA_TEXTOS = "/api/servicio/personas/textos"
RUTA_BUSCAR = "/api/servicio/personas/buscar"
CABECERA_TEXTOS = "X-Personas-Portal-Llave"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
LLAVE_TEXTOS = "llave-de-prueba-portal-fuera"
LLAVE_REGISTRO = "llave-de-prueba-registro-fuera"

# Las fichas de prueba: las del doble (1 viva, 2 viva, 3 quitada, 4 unida a la 1) más la 5 (unida a la 4: una unida a una unida) y la 6
# (se unió y se deshizo: queda viva). Teléfonos y nombres inventados.
FICHAS = [
    {"Id": 1, "nombre": "Persona de prueba 1", "nombre_whatsapp": "", "telefono": "18097770001", "telefono_2": "",
     "bsuid": "DO.0000000000000001", "email": "p1@ejemplo.test", "email_2": "", "instagram": "", "Cumpleanos": "1990-03-14",
     "credito": 0, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-10-01T10:00:00Z"},
    {"Id": 2, "nombre": "Persona de prueba 2", "nombre_whatsapp": "", "telefono": "18097770002", "telefono_2": "",
     "bsuid": None, "email": "p2@ejemplo.test", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 250, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-10-02T10:00:00Z"},
    {"Id": 3, "nombre": "Persona de prueba 3", "nombre_whatsapp": "", "telefono": "18097770003", "telefono_2": "",
     "bsuid": None, "email": "", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 0, "quitada_el": "2026-10-05T00:00:00Z", "unida_a": None, "CreatedAt": "2026-10-03T10:00:00Z"},
    {"Id": 4, "nombre": "Persona de prueba 4", "nombre_whatsapp": "", "telefono": "18097770001", "telefono_2": "",
     "bsuid": None, "email": "", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 0, "quitada_el": None, "unida_a": 1, "CreatedAt": "2026-10-04T10:00:00Z"},
    {"Id": 5, "nombre": "Persona de prueba 5", "nombre_whatsapp": "Perfil cinco", "telefono": "18097770005", "telefono_2": "",
     "bsuid": None, "email": "", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 0, "quitada_el": None, "unida_a": 4, "CreatedAt": "2026-10-05T10:00:00Z"},
    {"Id": 6, "nombre": "Persona de prueba 6", "nombre_whatsapp": "", "telefono": "18097770006", "telefono_2": "",
     "bsuid": None, "email": "", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 0, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-10-06T10:00:00Z"},
]


def _libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Servidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.doble = doble_mod.Doble()
        url_doble = cls.doble.arrancar()
        # Las fichas de esta prueba (las del doble más la 5 y la 6): se ponen DESPUÉS de crear el doble, que las reinicia.
        pg_prueba.STORE.reiniciar([dict(f) for f in FICHAS])
        cls.puerto = _libre()
        entorno = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(cls.puerto),
            "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
            "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
            "PERSONAS_PROYECTOS_LLAVE": "", "PERSONAS_PORTAL_LLAVE": LLAVE_TEXTOS,
            "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
        }
        entorno = pg_prueba.con_url(entorno)
        cls.proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(1000):
            if cls.proceso.poll() is not None:
                break
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/healthz" % cls.puerto, timeout=5).close()
                return
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("el servidor del repo no levantó")

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "proceso", None) is not None and cls.proceso.poll() is None:
            cls.proceso.terminate()
            cls.proceso.wait(timeout=10)
        if getattr(cls, "doble", None) is not None:
            cls.doble.parar()

    def _pedir(self, ruta, cuerpo, cabeceras):
        """`(codigo, bytes, json)` de un POST. El cuerpo va como JSON; `ruta` puede llevar `?fuera=...`."""
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, ruta), data=json.dumps(cuerpo).encode("utf-8"),
                                     method="POST", headers=dict({"Content-Type": "application/json"}, **cabeceras))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                crudo = r.read()
                return r.status, crudo, json.loads(crudo.decode("utf-8"))
        except urllib.error.HTTPError as e:
            crudo = e.read()
            return e.code, crudo, json.loads(crudo.decode("utf-8"))

    def textos(self, ids, fuera=None, llave=LLAVE_TEXTOS):
        ruta = RUTA_TEXTOS + ("" if fuera is None else "?fuera=%s" % fuera)
        cab = {} if llave is None else {CABECERA_TEXTOS: llave}
        return self._pedir(ruta, {"ids": ids}, cab)

    def buscar(self, q, limite=12, fuera=None, llave=LLAVE_REGISTRO):
        ruta = RUTA_BUSCAR + ("" if fuera is None else "?fuera=%s" % fuera)
        cab = {} if llave is None else {CABECERA_REGISTRO: llave}
        return self._pedir(ruta, {"q": q, "limite": limite}, cab)


class TextosFuera(_Servidor):
    def test_f1_sin_fuera_solo_las_vivas_y_el_que_no_existe_no_sale(self):
        codigo, _, cuerpo = self.textos([1, 2, 3, 4, 5, 6, 999])
        self.assertEqual(codigo, 200)
        self.assertEqual([p["id"] for p in cuerpo["personas"]], [1, 2, 6])
        for p in cuerpo["personas"]:
            self.assertEqual(set(p), {"id", "nombre", "perfil", "numero", "texto"})   # la forma de siempre, sin las marcas

    def test_f2_con_fuera_salen_unidas_y_quitadas_con_su_marca(self):
        codigo, _, cuerpo = self.textos([1, 3, 4, 5, 6, 999], fuera=1)
        self.assertEqual(codigo, 200)
        self.assertEqual([p["id"] for p in cuerpo["personas"]], [1, 3, 4, 5, 6])
        por_id = {p["id"]: p for p in cuerpo["personas"]}
        self.assertEqual((por_id[1]["unida_a"], por_id[1]["quitada_el"]), (None, None))
        self.assertEqual(por_id[3]["quitada_el"], "2026-10-05T00:00:00Z")
        self.assertIsNone(por_id[3]["unida_a"])
        self.assertEqual((por_id[4]["unida_a"], por_id[4]["numero"], por_id[4]["nombre"]), (1, "18097770001", "Persona de prueba 4"))
        self.assertEqual((por_id[5]["unida_a"], por_id[5]["numero"], por_id[5]["perfil"]), (4, "18097770005", "Perfil cinco"))
        self.assertEqual((por_id[6]["unida_a"], por_id[6]["quitada_el"]), (None, None))
        for p in cuerpo["personas"]:
            self.assertEqual(set(p), {"id", "nombre", "perfil", "numero", "texto", "unida_a", "quitada_el"})

    def test_f3_fuera_cero_da_lo_mismo_que_sin_el_parametro(self):
        sin = self.textos([1, 2, 3, 4, 5, 6])
        cero = self.textos([1, 2, 3, 4, 5, 6], fuera=0)
        self.assertEqual(sin[0], cero[0])
        self.assertEqual(sin[1], cero[1])          # byte a byte

    def test_f4_valor_que_no_es_1_ni_0_o_repetido_da_400(self):
        for malo in ("2", "", "true", "si"):
            codigo, _, cuerpo = self.textos([1], fuera=malo)
            self.assertEqual(codigo, 400, malo)
            self.assertEqual(cuerpo["ok"], False)
        codigo, _, _ = self._pedir(RUTA_TEXTOS + "?fuera=1&fuera=0", {"ids": [1]}, {CABECERA_TEXTOS: LLAVE_TEXTOS})
        self.assertEqual(codigo, 400)

    def test_f5_sin_llave_o_con_otra_da_401_tambien_con_fuera(self):
        self.assertEqual(self.textos([1], fuera=1, llave=None)[0], 401)
        self.assertEqual(self.textos([1], fuera=1, llave="otra")[0], 401)
        self.assertEqual(self.textos([1], fuera=7, llave=None)[0], 401)     # la llave se mira antes que `fuera`

    def test_f6_numero_que_no_existe_con_fuera_no_sale(self):
        codigo, _, cuerpo = self.textos([999, 998], fuera=1)
        self.assertEqual((codigo, cuerpo), (200, {"personas": []}))

    def test_f7_la_cadena_de_uniones_se_sigue_hasta_la_ficha_que_quedo(self):
        # Como `embudo.py` (`_embudo_telefono_de_ficha`): sigue `unida_a` hasta una ficha que no está unida y toma su teléfono.
        def siguiente(i):
            codigo, _, cuerpo = self.textos([i], fuera=1)
            self.assertEqual(codigo, 200)
            return cuerpo["personas"][0]
        ficha = siguiente(5)
        saltos = 0
        while ficha["unida_a"] is not None and saltos < 10:
            ficha = siguiente(ficha["unida_a"])
            saltos += 1
        self.assertEqual(saltos, 2)                       # 5 → 4 → 1
        self.assertEqual((ficha["id"], ficha["numero"], ficha["nombre"]), (1, "18097770001", "Persona de prueba 1"))


class BuscarFuera(_Servidor):
    def test_f8_sin_fuera_no_trae_unidas_ni_quitadas_y_sin_marcas(self):
        codigo, _, cuerpo = self.buscar("Persona de prueba")
        self.assertEqual(codigo, 200)
        self.assertEqual(sorted(p["Id"] for p in cuerpo["personas"]), [1, 2, 6])
        for p in cuerpo["personas"]:
            self.assertNotIn("unida_a", p)
            self.assertNotIn("quitada_el", p)

    def test_f9_con_fuera_trae_unidas_y_quitadas_con_su_marca(self):
        codigo, _, cuerpo = self.buscar("Persona de prueba", fuera=1)
        self.assertEqual(codigo, 200)
        self.assertEqual(sorted(p["Id"] for p in cuerpo["personas"]), [1, 2, 3, 4, 5, 6])
        por_id = {p["Id"]: p for p in cuerpo["personas"]}
        self.assertEqual(por_id[3]["quitada_el"], "2026-10-05T00:00:00Z")
        self.assertEqual((por_id[4]["unida_a"], por_id[4]["telefono"], por_id[4]["nombre"]), (1, "18097770001", "Persona de prueba 4"))
        self.assertEqual(por_id[5]["unida_a"], 4)
        self.assertIsNone(por_id[1]["unida_a"])
        self.assertIsNone(por_id[1]["quitada_el"])
        # Los campos de siempre siguen: nombre, nombre_whatsapp, telefono (el perfil va en nombre_whatsapp).
        for p in cuerpo["personas"]:
            for campo in ("nombre", "nombre_whatsapp", "telefono", "unida_a", "quitada_el"):
                self.assertIn(campo, p)

    def test_f10_fuera_cero_igual_que_sin_el_parametro_y_los_errores(self):
        sin = self.buscar("Persona de prueba")
        cero = self.buscar("Persona de prueba", fuera=0)
        self.assertEqual(sin[1], cero[1])          # byte a byte
        self.assertEqual(self.buscar("Persona de prueba", fuera=2)[0], 400)
        self.assertEqual(self.buscar("Persona de prueba", fuera=1, llave=None)[0], 401)
        self.assertEqual(self.buscar("Persona de prueba", fuera=1, llave="otra")[0], 401)


if __name__ == "__main__":
    unittest.main()
