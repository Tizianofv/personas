# -*- coding: utf-8 -*-
"""Lecturas que le faltaban a Natalia (encargo `natalia-ficha-lecturas`, hallazgos H1 y H2), por HTTP y con Postgres de prueba.

H1: `POST /api/servicio/personas/identidad` con `{"correo": C, "unidas": true}` agrega `unidas` (las fichas MARCADAS con ese correo
    exacto). Sin `unidas`, la respuesta es la de siempre.
  U1  con `unidas: true`: `fichas` (las vivas) igual que sin el campo; `unidas` trae solo las marcadas con ese correo exacto.
  U2  sin `unidas`: la respuesta trae solo la clave `fichas`, igual que antes.
  U3  `unidas` que no es true/false (texto, número): 400.
  U4  sin llave de lectura: 401, y con la llave de Registro tampoco entra.
  U5  el correo con otras mayúsculas NO trae la unida (igual que la lectura de vivas: correo exacto).

H2: `POST /api/servicio/personas/buscar-texto` con `{"q": ...}`, llave de LECTURA. Regla de hoy de `natalia/app_fichas.buscar`.
  T1  sin llave de lectura: 401; con la llave de Registro: 401.
  T2  `q` de menos de 3 caracteres (después de quitar espacios): 400, sin leer.
  T3  «ANA» (mayúsculas) y «ana» dan lo mismo: ILIKE.
  T4  «jose» NO trae «José» (ILIKE no quita acentos, como NocoDB `like` en pg).
  T5  teléfono con formato («809-777») no casa con el número guardado sin formato: el texto se compara tal cual.
  T6  `%` y `_` son comodines (como en NocoDB): «a%o» casa con «Ana Olivo»; «_na» casa con «Ana».
  T7  comillas y paréntesis: 200 y sin error; una comilla simple no rompe la consulta.
  T8  campos buscados: nombre, nombre_whatsapp, telefono, telefono_2, email, instagram (y no bsuid ni notas).
  T9  el límite de 20 se toma ANTES de quitar las marcadas: 25 fichas con «Lote», la 1 marcada, dan 19 (como hoy).
  T10 las quitadas salen (como hoy); la respuesta no trae columnas del equipo.
  T11 el texto no se mete en el SQL: una comilla y un `;` no cambian la tabla (la tabla sigue entera después).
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

RUTA_IDENTIDAD = "/api/servicio/personas/identidad"
RUTA_BUSCAR_TEXTO = "/api/servicio/personas/buscar-texto"
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
LLAVE_REGISTRO = "llave-de-prueba-registro-lecturas2"


def _f(id_, nombre, telefono="", email="", unida_a=None, quitada_el=None, **extra):
    base = {"Id": id_, "nombre": nombre, "nombre_whatsapp": "", "telefono": telefono, "telefono_2": "", "bsuid": None,
            "email": email, "email_2": "", "instagram": "", "Cumpleanos": None, "credito": 0, "quitada_el": quitada_el,
            "unida_a": unida_a, "CreatedAt": "2026-10-01T10:00:00Z"}
    base.update(extra)
    return base


FICHAS = [
    _f(1, "Ana Prueba", "18097770001", "ana@correo.test"),
    _f(2, "Ana Olivo", "18097770002", "Ana@Correo.test"),
    _f(3, "José Pérez", "18097770003", "jose@correo.test", instagram="@jjose_t"),
    _f(4, "Carla Quitada", "18097770004", "", quitada_el="2026-10-05T00:00:00Z"),
    _f(5, "Ana Unida", "18097770005", "ana@correo.test", unida_a=1),
    _f(6, "Marcada cero", "18097770006", "ana@correo.test", unida_a=0),
    _f(7, "Otra Marcada", "18097770007", "ana@correo.test", unida_a=1, telefono_2="18097779999"),
    _f(8, "O'Brien (Test)", "18097770008", "obrien@correo.test"),
    _f(9, "Zulema Viva", "18096660009", telefono_2="18296661234", nombre_whatsapp="zorzalwa", bsuid="US.zorzalbsuid",
       notas="zorzalnota"),
]
# 25 fichas «Lote N» (para el límite de 20) con la 1 marcada.
LOTE = [_f(100 + i, "Lote %02d" % i, "1809888%04d" % i) for i in range(1, 26)]
LOTE[0]["unida_a"] = 2


def _libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Lecturas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.doble = doble_mod.Doble()
        url_doble = cls.doble.arrancar()
        pg_prueba.STORE.reiniciar([dict(f) for f in FICHAS + LOTE])
        cls.puerto = _libre()
        entorno = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(cls.puerto),
            "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
            "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
            "PERSONAS_PROYECTOS_LLAVE": "", "PERSONAS_PORTAL_LLAVE": "llave-portal-lecturas2",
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
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, ruta), data=json.dumps(cuerpo).encode("utf-8"),
                                     method="POST", headers=dict({"Content-Type": "application/json"}, **cabeceras))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def identidad(self, cuerpo, llave=doble_mod.LLAVE_LECTURA):
        cab = {} if llave is None else {CABECERA_LECTURA: llave}
        return self._pedir(RUTA_IDENTIDAD, cuerpo, cab)

    def texto(self, q, llave=doble_mod.LLAVE_LECTURA):
        cab = {} if llave is None else {CABECERA_LECTURA: llave}
        return self._pedir(RUTA_BUSCAR_TEXTO, {"q": q}, cab)

    @staticmethod
    def ids(cuerpo):
        return sorted(f["Id"] for f in cuerpo["personas"])


class TestUnidasDelCorreo(_Lecturas):
    def test_U1_con_unidas_trae_las_marcadas_con_ese_correo_exacto(self):
        codigo, cuerpo = self.identidad({"correo": "ana@correo.test", "unidas": True})
        self.assertEqual(codigo, 200)
        self.assertEqual([f["Id"] for f in cuerpo["fichas"]], [1, 6])         # las vivas: la 1, y la 6 (unida_a 0 es viva)
        self.assertEqual([f["Id"] for f in cuerpo["unidas"]], [5, 7])         # la 6 (unida_a 0) no está marcada
        self.assertEqual(cuerpo["unidas"][0]["unida_a"], 1)

    def test_U2_sin_unidas_la_respuesta_es_la_de_siempre(self):
        codigo, cuerpo = self.identidad({"correo": "ana@correo.test"})
        self.assertEqual(codigo, 200)
        self.assertEqual(set(cuerpo), {"fichas"})
        self.assertEqual([f["Id"] for f in cuerpo["fichas"]], [1, 6])
        codigo2, cuerpo2 = self.identidad({"correo": "ana@correo.test", "unidas": False})
        self.assertEqual((codigo2, cuerpo2), (200, cuerpo))

    def test_U3_unidas_que_no_es_booleano_da_400(self):
        for valor in ("si", 1, None):
            codigo, cuerpo = self.identidad({"correo": "ana@correo.test", "unidas": valor})
            self.assertEqual(codigo, 400, valor)

    def test_U4_sin_llave_de_lectura_no_entra(self):
        self.assertEqual(self.identidad({"correo": "ana@correo.test", "unidas": True}, llave=None)[0], 401)
        self.assertEqual(self.identidad({"correo": "ana@correo.test", "unidas": True}, llave=LLAVE_REGISTRO)[0], 401)

    def test_U5_otra_capitalizacion_no_trae_la_unida(self):
        codigo, cuerpo = self.identidad({"correo": "ANA@correo.test", "unidas": True})
        self.assertEqual(codigo, 200)
        self.assertEqual(cuerpo["unidas"], [])


class TestBuscarTextoDeNatalia(_Lecturas):
    def test_T1_llave_de_registro_y_ninguna_mala_no_entran(self):
        self.assertEqual(self.texto("ana", llave=None)[0], 401)
        self.assertEqual(self.texto("ana", llave=LLAVE_REGISTRO)[0], 401)
        self.assertEqual(self.texto("ana", llave="otra")[0], 401)

    def test_T2_menos_de_tres_caracteres_da_400(self):
        self.assertEqual(self.texto("an")[0], 400)
        self.assertEqual(self.texto("  an  ")[0], 400)
        self.assertEqual(self.texto("")[0], 400)

    def test_T3_mayusculas_no_importan(self):
        a = self.texto("ANA")
        b = self.texto("ana")
        self.assertEqual(a, b)
        self.assertIn(1, self.ids(a[1]))
        self.assertIn(2, self.ids(a[1]))

    def test_T4_acentos_no_se_quitan_como_en_like_de_nocodb(self):
        self.assertEqual(self.ids(self.texto("perez")[1]), [])    # «José Pérez»: sin acento no casa
        self.assertEqual(self.ids(self.texto("José")[1]), [3])

    def test_T5_telefono_con_formato_no_casa(self):
        self.assertEqual(self.ids(self.texto("809-777")[1]), [])
        self.assertEqual(self.ids(self.texto("18097770003")[1]), [3])

    def test_T6_porcentaje_y_guion_bajo_son_comodines(self):
        self.assertIn(2, self.ids(self.texto("a%o")[1]))   # «Ana Olivo»
        self.assertIn(1, self.ids(self.texto("_na")[1]))   # «Ana»

    def test_T7_comillas_y_parentesis_no_rompen(self):
        for q in ("O'Brien", "(Test)", 'O"B', "a)b(c"):
            codigo, _ = self.texto(q)
            self.assertEqual(codigo, 200, q)
        self.assertEqual(self.ids(self.texto("O'Brien")[1]), [8])

    def test_T8_campos_buscados_son_los_seis(self):
        # Por instagram (campo buscado): «@jjose_t» sale la 3.
        self.assertEqual(self.ids(self.texto("@jjose_t")[1]), [3])
        # Por email: «obrien@» sale la 8.
        self.assertEqual(self.ids(self.texto("obrien@")[1]), [8])
        # Por telefono_2 de la 7 (marcada): el texto sale, pero la marcada se quita.
        self.assertEqual(self.ids(self.texto("18097779999")[1]), [])
        # Los otros cuatro, uno por uno, con una ficha viva: nombre, nombre_whatsapp, telefono y telefono_2.
        for q in ("Zulema", "zorzalwa", "18096660009", "18296661234"):
            self.assertEqual(self.ids(self.texto(q)[1]), [9], q)
        # Ni bsuid ni notas se buscan.
        for q in ("zorzalbsuid", "zorzalnota"):
            self.assertEqual(self.ids(self.texto(q)[1]), [], q)

    def test_T9_el_limite_se_toma_antes_de_quitar_las_marcadas(self):
        codigo, cuerpo = self.texto("Lote")
        self.assertEqual(codigo, 200)
        # Hay 25 «Lote»; las 20 primeras por Id incluyen la 101 (marcada): salen 19, como hoy en la App.
        self.assertEqual(len(cuerpo["personas"]), 19)
        self.assertNotIn(101, self.ids(cuerpo))
        self.assertEqual(self.ids(cuerpo)[0], 102)

    def test_T10_quitadas_salen_y_sin_columnas_del_equipo(self):
        codigo, cuerpo = self.texto("Carla")
        self.assertEqual(self.ids(cuerpo), [4])
        self.assertNotIn("equipo_miembro", cuerpo["personas"][0])
        self.assertNotIn("equipo_chat", cuerpo["personas"][0])

    def test_T11_el_texto_no_cambia_la_tabla(self):
        self.texto("'; DELETE FROM personas; --")
        codigo, cuerpo = self.texto("Ana")
        self.assertEqual(codigo, 200)
        self.assertGreaterEqual(len(cuerpo["personas"]), 3)


if __name__ == "__main__":
    unittest.main()
