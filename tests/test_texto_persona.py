# -*- coding: utf-8 -*-
"""El nombre para mostrar de una persona, UNA sola regla (`personas.persona_para_mostrar`), leída por `POST /api/servicio/personas/textos`.

Pieza 1 de `disenos/nombre-del-cliente/PLAN.md` (9-dic-2026). Dos partes:
  T1 a T9  la función pura, con fichas inventadas: con nombre; sin nombre con perfil; sin nombre sin perfil; sin número; perfil y
           nombre con solo espacios; número solo; teléfono que no es teléfono; sin datos; espacios de adentro.
  R1 a R6  la ruta, con el doble de NocoDB y el servidor como proceso aparte (camino real): llave mala o ausente da 401 sin leer;
           la respuesta trae `texto` por cada id; un id que no existe no sale; cuerpo malo o más de 50 ids da 400 sin leer;
           variable vacía da 503 sin leer.
  R7 a R9  ids repetidos salen una vez; el orden es el del pedido; un fallo de lectura da 502, nunca 200 con lista vacía.
La llave es la del portal (`PERSONAS_PORTAL_LLAVE`, cabecera `X-Personas-Portal-Llave`): Lucy ya la usa para leer Personas.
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

import pg_prueba
import doble_nocodb as doble_mod  # noqa: E402
import personas  # noqa: E402

RUTA = "/api/servicio/personas/textos"
CABECERA_TEXTOS = "X-Personas-Portal-Llave"
LLAVE_TEXTOS = "llave-de-prueba-portal-personas"


class TextoPura(unittest.TestCase):
    def test_t1_con_nombre_perfil_y_numero(self):
        r = personas.persona_para_mostrar({"nombre": "Ana Pérez", "nombre_whatsapp": "MJ🎸", "telefono": "18091234567"})
        self.assertEqual(r["texto"], "Ana Pérez · perfil MJ🎸 · 18091234567")
        self.assertEqual((r["nombre"], r["perfil"], r["numero"]), ("Ana Pérez", "MJ🎸", "18091234567"))

    def test_t2_sin_nombre_con_perfil_y_numero(self):
        r = personas.persona_para_mostrar({"nombre": "", "nombre_whatsapp": "MJ🎸", "telefono": "8091234567"})
        self.assertEqual(r["texto"], "Sin nombre en la ficha · perfil MJ🎸 · 8091234567")
        self.assertIsNone(r["nombre"])

    def test_t3_sin_nombre_sin_perfil_con_numero(self):
        r = personas.persona_para_mostrar({"nombre": None, "nombre_whatsapp": None, "telefono": "18091234567"})
        self.assertEqual(r["texto"], "Sin nombre en la ficha · 18091234567")

    def test_t4_sin_numero_caso_instagram(self):
        r = personas.persona_para_mostrar({"nombre": "Luis", "nombre_whatsapp": "luis_ig", "telefono": ""})
        self.assertEqual(r["texto"], "Luis · perfil luis_ig · sin número")
        self.assertIsNone(r["numero"])

    def test_t5_espacios_solos_cuentan_como_falta(self):
        r = personas.persona_para_mostrar({"nombre": "   ", "nombre_whatsapp": "  \t ", "telefono": "  "})
        self.assertEqual(r["texto"], "Sin datos de contacto")
        self.assertEqual((r["nombre"], r["perfil"], r["numero"]), (None, None, None))

    def test_t6_solo_numero(self):
        r = personas.persona_para_mostrar({"telefono": "18091234567"})
        self.assertEqual(r["texto"], "Sin nombre en la ficha · 18091234567")

    def test_t7_telefono_que_no_es_telefono_no_sale(self):
        r = personas.persona_para_mostrar({"nombre": "Ana", "telefono": "llamar a la oficina"})
        self.assertEqual(r["texto"], "Ana · sin número")
        self.assertIsNone(r["numero"])

    def test_t8_sin_datos(self):
        self.assertEqual(personas.persona_para_mostrar({})["texto"], "Sin datos de contacto")
        self.assertEqual(personas.persona_para_mostrar(None)["texto"], "Sin datos de contacto")

    def test_t9_espacios_de_adentro_se_juntan(self):
        r = personas.persona_para_mostrar({"nombre": "  Ana    Pérez ", "nombre_whatsapp": " MJ   🎸 ", "telefono": " 18091234567 "})
        self.assertEqual(r["texto"], "Ana Pérez · perfil MJ 🎸 · 18091234567")


def _libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TextoRuta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doble = doble_mod.Doble()
        url_doble = cls.doble.arrancar()
        cls.puerto = _libre()
        entorno = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(cls.puerto),
            "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
            "PERSONAS_PROYECTOS_LLAVE": "",
            "PERSONAS_PORTAL_LLAVE": LLAVE_TEXTOS,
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
        if cls.proceso.poll() is None:
            cls.proceso.terminate()
            cls.proceso.wait(timeout=10)
        cls.doble.parar()

    def _post(self, cuerpo, cabeceras):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, RUTA), data=cuerpo, method="POST",
                                     headers=dict({"Content-Type": "application/json"}, **cabeceras))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def _pedir(self, ids):
        return self._post(json.dumps({"ids": ids}).encode("utf-8"), {CABECERA_TEXTOS: LLAVE_TEXTOS})

    def test_r1_sin_llave_o_con_otra_da_401(self):
        self.assertEqual(self._post(json.dumps({"ids": [1]}).encode(), {})[0], 401)
        self.assertEqual(self._post(json.dumps({"ids": [1]}).encode(), {CABECERA_TEXTOS: "otra"})[0], 401)

    def test_r1b_la_llave_de_otro_lector_no_abre_textos(self):
        # Pareja: la de lectura de Mercadeo y la de Proyectos no abren `textos`; la del portal no abre `nombres` de Proyectos.
        self.assertEqual(self._post(json.dumps({"ids": [1]}).encode(), {"X-Personas-Lectura-Llave": doble_mod.LLAVE_LECTURA})[0], 401)
        self.assertEqual(self._post(json.dumps({"ids": [1]}).encode(), {"X-Personas-Proyectos-Llave": LLAVE_TEXTOS})[0], 401)
        codigo, _ = self._post(b"{\"ids\": [1]}", {"X-Personas-Lectura-Llave": LLAVE_TEXTOS})
        self.assertEqual(codigo, 401)

    def test_r2_con_llave_trae_texto_por_cada_id(self):
        # El doble: la ficha 4 está unida a la 1 (`unida_a`), así que no sale aunque se pida.
        codigo, cuerpo = self._pedir([1, 2, 4])
        self.assertEqual(codigo, 200)
        self.assertEqual([p["id"] for p in cuerpo["personas"]], [1, 2])
        self.assertEqual(cuerpo["personas"][0]["texto"], "Persona de prueba 1 · 18097770001")
        self.assertEqual(cuerpo["personas"][1]["texto"], "Persona de prueba 2 · 18097770002")
        self.assertEqual(cuerpo["personas"][0]["nombre"], "Persona de prueba 1")
        self.assertEqual(cuerpo["personas"][0]["numero"], "18097770001")
        self.assertIsNone(cuerpo["personas"][0]["perfil"])

    def test_r3_id_que_no_existe_no_sale(self):
        codigo, cuerpo = self._pedir([999999, 2])
        self.assertEqual(codigo, 200)
        self.assertEqual([p["id"] for p in cuerpo["personas"]], [2])

    def test_r4_cuerpo_malo_y_tope_dan_400(self):
        self.assertEqual(self._post(b'{"ids": [0]}', {CABECERA_TEXTOS: LLAVE_TEXTOS})[0], 400)
        self.assertEqual(self._post(b'{"ids": [true]}', {CABECERA_TEXTOS: LLAVE_TEXTOS})[0], 400)
        self.assertEqual(self._post(b'{"ids": ["1"]}', {CABECERA_TEXTOS: LLAVE_TEXTOS})[0], 400)
        self.assertEqual(self._pedir(list(range(1, 52)))[0], 400)

    def test_r5_lista_vacia_da_vacia(self):
        self.assertEqual(self._pedir([]), (200, {"personas": []}))

    def test_r7_ids_repetidos_salen_una_vez(self):
        # m6: sin quitar duplicados, el mismo id saldría dos veces.
        codigo, cuerpo = self._pedir([1, 2, 1, 2, 1])
        self.assertEqual(codigo, 200)
        self.assertEqual([p["id"] for p in cuerpo["personas"]], [1, 2])

    def test_r8_orden_del_pedido_no_el_de_la_tabla(self):
        # m7: el orden es el de los ids pedidos; la tabla tiene el 1 antes que el 2.
        codigo, cuerpo = self._pedir([2, 1])
        self.assertEqual(codigo, 200)
        self.assertEqual([p["id"] for p in cuerpo["personas"]], [2, 1])


class TextoLecturaCaida(unittest.TestCase):
    """R9: si la lectura de NocoDB falla, 502 con el texto fijo; NUNCA 200 con lista vacía (eso diría «no hay nadie»)."""

    def test_r9_fallo_de_lectura_da_502_no_lista_vacia(self):
        doble = doble_mod.Doble(caidas=("GET",))
        url_doble = doble.arrancar()
        puerto = _libre()
        entorno = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(puerto),
            "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
            "PERSONAS_PROYECTOS_LLAVE": "", "PERSONAS_PORTAL_LLAVE": LLAVE_TEXTOS,
            "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
        }
        entorno = pg_prueba.con_url(entorno)
        proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(1000):
                if proceso.poll() is not None:
                    break
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
                    break
                except OSError:
                    time.sleep(0.02)
            req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, RUTA), data=b'{"ids": [1]}', method="POST",
                                         headers={"Content-Type": "application/json", CABECERA_TEXTOS: LLAVE_TEXTOS})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    codigo, cuerpo = r.status, json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                codigo, cuerpo = e.code, json.loads(e.read().decode("utf-8"))
            self.assertEqual(codigo, 502)
            self.assertNotIn("personas", cuerpo)
            self.assertIn("No se pudo leer Personas", cuerpo.get("error", ""))
        finally:
            if proceso.poll() is None:
                proceso.terminate()
                proceso.wait(timeout=10)
            doble.parar()


class TextoSinLlave(unittest.TestCase):
    """R6: con `PERSONAS_PORTAL_LLAVE` vacía, 503 con cualquier cabecera, y NocoDB no se toca (el doble no recibe ningún pedido)."""

    def test_r6_variable_vacia_da_503(self):
        doble = doble_mod.Doble()
        url_doble = doble.arrancar()
        puerto = _libre()
        entorno = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(puerto),
            "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA,
            "PERSONAS_PROYECTOS_LLAVE": "", "PERSONAS_PORTAL_LLAVE": "",
            "NOCODB_T_PERSONAS_ANOTACIONES": doble_mod.TABLA_ANOTACIONES,
        }
        entorno = pg_prueba.con_url(entorno)
        proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(1000):
                if proceso.poll() is not None:
                    break
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
                    break
                except OSError:
                    time.sleep(0.02)
            antes = doble.lecturas
            req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, RUTA), data=b'{"ids": [1]}', method="POST",
                                         headers={"Content-Type": "application/json", CABECERA_TEXTOS: LLAVE_TEXTOS})
            try:
                urllib.request.urlopen(req, timeout=60)
                codigo = 200
            except urllib.error.HTTPError as e:
                codigo = e.code
            self.assertEqual(codigo, 503)
            self.assertEqual(doble.lecturas, antes, "con la llave vacía no se lee NocoDB")
        finally:
            if proceso.poll() is None:
                proceso.terminate()
                proceso.wait(timeout=10)
            doble.parar()


if __name__ == "__main__":
    unittest.main()
