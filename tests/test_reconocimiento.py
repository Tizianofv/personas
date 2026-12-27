# -*- coding: utf-8 -*-
"""Las puertas del programa Reconocimiento (CONTRATOS.md 2.3, P1 a P4) con `servidor.py` real como proceso aparte, contra Postgres de
verdad (`pg_prueba`). Entre el servidor y la base va un intermediario TCP propio que corta antes o después de guardar. Datos inventados.

  K1  llave mala, vacía, de otra puerta o sin cabecera: 401 en las tres rutas; no se escribe nada.
  K2  con `PERSONAS_RECONOCIMIENTO_LLAVE` vacía en el servidor: 401 aunque se mande vacía.
  B1  buscar: la ficha entera, sin unidas ni quitadas; `q` de menos de 2 letras: lista vacía.
  B2  buscar: pedido mal armado 400; base caída 502.
  F1  fichas-por-id: viva, unida en cadena (con `unida_desde`), quitada, no_existe, cadena sin resolver («unida»); deshecha la unión, viva.
  F2  fichas-por-id: 51 ids o forma mala 400; base caída 502.
  C1  crear: nace una ficha y se contesta entera; repetir el mismo envío da la misma, sin otra.
  C2  crear: el mismo envío 20 veces a la vez deja UNA ficha.
  C3  crear: teléfono de otra ficha escrito de otra forma 409 `telefono_repetido` con `de`; correo 409; mismo valor en las dos casillas 409.
  C4  crear: pedido mal armado 400 `forma_invalida`; no se escribe.
  C5  crear: base caída 502 sin `sin_confirmar`; después el mismo envío sí crea.
  C6  crear: cortado ANTES de guardar: 502 con `sin_confirmar`, no hay ficha; repetir no crea.
  C7  crear: cortado DESPUÉS de guardar: 502 con `sin_confirmar`, la ficha está UNA vez; repetir no crea otra.
  C8  crear: la base tarda más que el tope de quien llama; repetir el mismo envío da la ficha, UNA vez.
  M1  equipo: el lector `reconocimiento` abre `miembros` (sin teléfono) y nada más.
"""
import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb as doble_mod  # noqa: E402
import pg_prueba  # noqa: E402

BASE_RUTA = "/api/servicio/personas/reconocimiento/"
CABECERA = "X-Personas-Reconocimiento-Llave"
LLAVE = "llave-de-prueba-reconocimiento"
LLAVE_EQUIPO = "llave-de-prueba-equipo-reconocimiento"
INTERMEDIARIO = RAIZ / "tests" / "intermediario_pg.py"
QUIEN = {"tecnico_id": 3, "nombre": "Técnico Inventado"}


def _ficha(i, nombre, **mas):
    f = {"Id": i, "nombre": nombre, "nombre_whatsapp": "", "telefono": "", "telefono_2": "", "email": "", "email_2": "",
         "instagram": "", "Cumpleanos": None, "credito": 0, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-10-01T10:00:00Z"}
    f.update(mas)
    return f


FICHAS = [
    _ficha(1, "Ana Inventada", telefono="18097770001", email="ana@ejemplo.test"),
    _ficha(2, "Anabel Inventada", telefono="18097770002"),
    _ficha(3, "Ana Quitada", telefono="18097770003", quitada_el="2026-10-05T00:00:00Z"),
    _ficha(4, "Ana Unida", unida_a=1),
    _ficha(5, "Ana Unida Dos", unida_a=4),
    _ficha(6, "Sin Camino", unida_a=999),
]


def _libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Base(unittest.TestCase):
    LLAVE_DEL_SERVIDOR = LLAVE

    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.doble = doble_mod.Doble()
        url_doble = cls.doble.arrancar()
        cls.carpeta = tempfile.TemporaryDirectory()
        cls.modo = os.path.join(cls.carpeta.name, "modo")
        cls.corte = os.path.join(cls.carpeta.name, "cortes")
        cls._modo("pasa")
        partes = urllib.parse.urlsplit(pg_prueba.url_tcp())
        puerto_proxy = _libre()
        cls.intermediario = subprocess.Popen([sys.executable, "-B", str(INTERMEDIARIO), str(puerto_proxy), str(partes.port), cls.modo, cls.corte],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.puerto = _libre()
        entorno = pg_prueba.con_url({
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~"), "PYTHONIOENCODING": "utf-8",
            "HOST": "127.0.0.1", "PORT": str(cls.puerto), "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
            "PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA, "PERSONAS_RECONOCIMIENTO_LLAVE": cls.LLAVE_DEL_SERVIDOR,
            "PERSONAS_EQUIPO_LLAVE_RECONOCIMIENTO": LLAVE_EQUIPO})
        entorno["DATABASE_URL"] = pg_prueba.url_tcp().replace(":%d/" % partes.port, ":%d/" % puerto_proxy)
        cls.salida = os.path.join(cls.carpeta.name, "servidor.txt")
        with open(cls.salida, "w") as s:
            cls.proceso = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                           stdout=s, stderr=subprocess.STDOUT)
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
        for p in (getattr(cls, "proceso", None), getattr(cls, "intermediario", None)):
            if p is not None and p.poll() is None:
                p.terminate()
                p.wait(timeout=10)
        if getattr(cls, "doble", None) is not None:
            cls.doble.parar()
        if getattr(cls, "carpeta", None) is not None:
            cls.carpeta.cleanup()

    @classmethod
    def _modo(cls, texto):
        with open(cls.modo, "w") as f:
            f.write(texto + "\n")

    def setUp(self):
        self._modo("pasa")
        pg_prueba.STORE.reiniciar([dict(f) for f in FICHAS])

    def _sql(self, sql, params=()):
        with pg_prueba._conexion(pg_prueba.url()) as c, c.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []

    def filas(self):
        return self._sql('SELECT count(*) FROM "%s".personas' % pg_prueba.ESQUEMA)[0][0]

    def con_nombre(self, nombre):
        return self._sql('SELECT id FROM "%s".personas WHERE nombre = %%s' % pg_prueba.ESQUEMA, (nombre,))

    def pedir(self, ruta, cuerpo, llave=LLAVE, cabecera=CABECERA, tope=60):
        cabeceras = {"Content-Type": "application/json"}
        if llave is not None:
            cabeceras[cabecera] = llave
        datos = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode("utf-8")
        ruta = ruta if ruta.startswith("/") else BASE_RUTA + ruta
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, ruta), data=datos, method="POST", headers=cabeceras)
        try:
            with urllib.request.urlopen(req, timeout=tope) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    @staticmethod
    def crear(envio, **datos):
        datos.setdefault("nombre", "Nueva Inventada")
        return {"envio": envio, "datos": datos, "quien": QUIEN}


class Puertas(_Base):
    def test_K1_sin_llave_buena_401_y_no_escribe(self):
        antes = self.filas()
        for ruta, cuerpo in (("buscar", {"q": "ana", "limite": 12}), ("fichas-por-id", {"ids": [1]}), ("crear", self.crear("k1"))):
            for llave in (None, "", "otra", LLAVE_EQUIPO, doble_mod.LLAVE_LECTURA, LLAVE + "x", "ñ"):
                codigo, resp = self.pedir(ruta, cuerpo, llave)
                self.assertEqual((codigo, resp), (401, {"error": "llave de servicio inválida"}), (ruta, llave))
            self.assertEqual(self.pedir(ruta, cuerpo, LLAVE, "X-Personas-Lectura-Llave")[0], 401, ruta)
        self.assertEqual(self.filas(), antes)

    def test_B1_buscar_ficha_entera_sin_unidas_ni_quitadas(self):
        codigo, resp = self.pedir("buscar", {"q": "ana", "limite": 20})
        self.assertEqual(codigo, 200, resp)
        self.assertEqual(sorted(f["Id"] for f in resp["personas"]), [1, 2])
        ana = [f for f in resp["personas"] if f["Id"] == 1][0]
        self.assertEqual((ana["telefono"], ana["email"]), ("18097770001", "ana@ejemplo.test"))
        self.assertEqual(self.pedir("buscar", {"q": "a", "limite": 12}), (200, {"personas": []}))

    def test_B2_buscar_mal_armado_y_base_caida(self):
        for cuerpo in ({"q": "ana"}, {"q": "ana", "limite": 21}, {"q": "ana", "limite": 0}, [1], b"no es json"):
            codigo, resp = self.pedir("buscar", cuerpo)
            self.assertEqual((codigo, resp["ok"]), (400, False), cuerpo)
        self._modo("rechaza")
        # una conexión ya abierta sigue viva: se le corta en la consulta
        for _ in range(3):
            self._modo("corte_medio|SELECT")
            codigo, resp = self.pedir("buscar", {"q": "ana", "limite": 12})
        self.assertEqual((codigo, resp["ok"]), (502, False), resp)
        self.assertNotIn("personas", resp)

    def test_F1_fichas_por_id_cadena_quitada_y_deshecha(self):
        codigo, resp = self.pedir("fichas-por-id", {"ids": [5, 1, 3, 99, 6]})
        self.assertEqual(codigo, 200, resp)
        p = resp["personas"]
        self.assertEqual([(f["id"], f["estado"], f.get("unida_desde")) for f in p],
                         [(1, "viva", 5), (1, "viva", None), (3, "quitada", None), (99, "no_existe", None), (6, "unida", None)])
        self.assertEqual((p[0]["nombre"], p[0]["telefono"]), ("Ana Inventada", "18097770001"))
        self.assertEqual([f.get("unidas") for f in p], [[4, 5], [4, 5], None, None, None])
        self.assertEqual(self.pedir("fichas-por-id", {"ids": [2]})[1]["personas"][0]["unidas"], [])
        self._sql('UPDATE "%s".personas SET unida_a = NULL WHERE id IN (4, 5)' % pg_prueba.ESQUEMA)
        self.assertEqual(self.pedir("fichas-por-id", {"ids": [1]})[1]["personas"][0]["unidas"], [])
        codigo, resp = self.pedir("fichas-por-id", {"ids": [5]})
        self.assertEqual((resp["personas"][0]["id"], resp["personas"][0]["estado"]), (5, "viva"), resp)

    def test_F2_fichas_por_id_mal_armado_y_base_caida(self):
        for cuerpo in ({"ids": list(range(1, 52))}, {"ids": ["1"]}, {"ids": [0]}, {}, {"ids": [True]}):
            self.assertEqual(self.pedir("fichas-por-id", cuerpo)[0], 400, cuerpo)
        for _ in range(3):
            self._modo("corte_medio|SELECT")
            codigo, resp = self.pedir("fichas-por-id", {"ids": [1]})
        self.assertEqual((codigo, resp["ok"]), (502, False), resp)

    def test_C1_crear_y_repetir_da_la_misma(self):
        antes = self.filas()
        cuerpo = self.crear("c1", telefono="8095550001", email="Nueva@Ejemplo.test", cumpleanos="05/03", instrumento="Bajo")
        codigo, resp = self.pedir("crear", cuerpo)
        self.assertEqual(codigo, 200, resp)
        f = resp["persona"]
        self.assertEqual((resp["ok"], f["nombre"], f["telefono"], f["email"], f["Cumpleanos"]),
                         (True, "Nueva Inventada", "18095550001", "nueva@ejemplo.test", "05/03"))
        self.assertNotIn("_releida", f)
        self.assertEqual(self.pedir("crear", cuerpo), (200, resp))
        self.assertEqual(self.filas(), antes + 1)

    def test_C2_veinte_a_la_vez_una_ficha(self):
        antes = self.filas()
        cuerpo = self.crear("c2", nombre="Veinte Inventada")          # sin teléfono: solo el envío impide repetirla

        def pedir(_):
            # El servidor tiene una cola de conexiones corta: una que llega de golpe puede cortarse, y quien llama repite con el mismo envío.
            for intento in range(20):
                try:
                    return self.pedir("crear", cuerpo)
                except OSError:
                    time.sleep(0.05 * intento)
            return self.pedir("crear", cuerpo)

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
            respuestas = list(ex.map(pedir, range(20)))
        self.assertEqual({c for c, _ in respuestas}, {200}, respuestas)
        self.assertEqual(len({r["persona"]["Id"] for _, r in respuestas}), 1)
        self.assertEqual(self.filas(), antes + 1)

    def test_C3_repetidos(self):
        antes = self.filas()
        for i, tel in enumerate(("+1 (809) 777-0001", "809-777-0001", "1 809 777 0001")):
            codigo, resp = self.pedir("crear", self.crear("c3-%d" % i, telefono=tel))
            self.assertEqual((codigo, resp["ok"], resp["motivo"], resp["de"]),
                             (409, False, "telefono_repetido", {"Id": 1, "nombre": "Ana Inventada"}), resp)
            self.assertNotIn("sin_confirmar", resp)
        codigo, resp = self.pedir("crear", self.crear("c3-e", email="ANA@ejemplo.test"))
        self.assertEqual((codigo, resp["motivo"], resp["de"]["Id"]), (409, "correo_repetido", 1), resp)
        codigo, resp = self.pedir("crear", self.crear("c3-m", telefono="8095550009", telefono_2="809-555-0009"))
        self.assertEqual((codigo, resp["motivo"]), (409, "mismo_valor"), resp)
        self.assertEqual(self.filas(), antes)

    def test_C4_mal_armado_400(self):
        antes = self.filas()
        malos = [self.crear("x", cumpleanos="3 de mayo"), self.crear("x", telefono="no tiene"), self.crear("x", credito="100"),
                 self.crear("x", nombre="   "), self.crear("", nombre="A"), {"envio": "x", "datos": {"nombre": "A"}},
                 {"envio": "x", "datos": {"nombre": "A"}, "quien": {"tecnico_id": "3", "nombre": "T"}},
                 {"envio": "x", "datos": {"nombre": 5}, "quien": QUIEN}, b"{"]
        for cuerpo in malos:
            codigo, resp = self.pedir("crear", cuerpo)
            self.assertEqual((codigo, resp["ok"], resp["motivo"]), (400, False, "forma_invalida"), (cuerpo, resp))
        self.assertEqual(self.filas(), antes)

    def test_C5_base_caida_no_creo_y_despues_si(self):
        antes = self.filas()
        cuerpo = self.crear("c5", nombre="Caida Inventada", telefono="8095550005")
        for _ in range(3):
            self._modo("corte_medio|SELECT")
            codigo, resp = self.pedir("crear", cuerpo)
        self.assertEqual((codigo, resp["ok"]), (502, False), resp)
        self.assertNotIn("sin_confirmar", resp)
        self.assertEqual(self.filas(), antes)
        self._modo("pasa")
        self.assertEqual(self.pedir("crear", cuerpo)[0], 200)
        self.assertEqual(self.filas(), antes + 1)

    def _cortar(self, modo, envio, nombre):
        cuerpo = self.crear(envio, nombre=nombre)
        self.pedir("buscar", {"q": "ana", "limite": 1})
        self._modo("%s|INSERT INTO" % modo)
        codigo, resp = self.pedir("crear", cuerpo)
        with open(self.corte, encoding="utf-8") as f:
            self.assertIn(modo, f.read(), "el corte no llegó a dispararse")
        self.assertEqual((codigo, resp["ok"], resp.get("sin_confirmar")), (502, False, True), resp)
        self.assertEqual(self.pedir("crear", cuerpo), (codigo, resp), "repetir el mismo envío contesta lo mismo")
        return len(self.con_nombre(nombre))

    def test_C6_cortado_antes_de_guardar(self):
        self.assertEqual(self._cortar("corte_medio", "c6", "Antes Inventada"), 0)

    def test_C7_cortado_despues_de_guardar(self):
        self.assertEqual(self._cortar("corte_tras_commit", "c7", "Despues Inventada"), 1)

    def test_C8_lenta_repetir_no_duplica(self):
        cuerpo = self.crear("c8", nombre="Lenta Inventada")
        self.pedir("buscar", {"q": "ana", "limite": 1})
        self._modo("tarda|0.3")
        with self.assertRaises(OSError):
            self.pedir("crear", cuerpo, tope=0.5)
        codigo, resp = self.pedir("crear", cuerpo)
        self._modo("pasa")
        self.assertEqual(codigo, 200, resp)
        self.assertEqual(self.con_nombre("Lenta Inventada"), [(resp["persona"]["Id"],)])

    def test_M1_el_lector_reconocimiento_solo_abre_miembros(self):
        self._sql('UPDATE "%s".personas SET equipo_miembro = true, equipo_activo = false, equipo_perfiles = \'tecnico_senior\' WHERE id = 2'
                  % pg_prueba.ESQUEMA)
        codigo, resp = self.pedir("/api/servicio/personas/equipo/miembros", {}, LLAVE_EQUIPO, "X-Personas-Equipo-Llave")
        self.assertEqual(codigo, 200, resp)
        self.assertEqual(resp["miembros"], [{"id": 2, "nombre": "Anabel Inventada", "perfiles": ["tecnico_senior"], "chat": None,
                                             "activo": False}])
        for ruta, cuerpo in (("chat", {"chat": "1"}), ("buscar", {"q": "ana"}), ("acceso", {})):
            self.assertEqual(self.pedir("/api/servicio/personas/equipo/" + ruta, cuerpo, LLAVE_EQUIPO, "X-Personas-Equipo-Llave")[0], 401, ruta)
        self.assertEqual(self.pedir("/api/servicio/personas/equipo/miembros", {}, LLAVE)[0], 401)


class LlaveVacia(_Base):
    LLAVE_DEL_SERVIDOR = ""

    def test_K2_con_la_variable_vacia_nada_abre(self):
        antes = self.filas()
        for ruta, cuerpo in (("buscar", {"q": "ana", "limite": 12}), ("fichas-por-id", {"ids": [1]}), ("crear", self.crear("k2"))):
            for llave in (None, "", LLAVE):
                self.assertEqual(self.pedir(ruta, cuerpo, llave)[0], 401, (ruta, llave))
        self.assertEqual(self.filas(), antes)


if __name__ == "__main__":
    unittest.main()
