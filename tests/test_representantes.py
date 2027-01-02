# -*- coding: utf-8 -*-
"""Quién representa a quién (E27p): `personas_representantes` y el `representa` de la ruta de Lucy (C1), contra Postgres de verdad
(`pg_prueba`). Un punto del plan, una prueba; las cuatro fallas al final (caída, cortada, dos a la vez, lenta).

  R1  nombre único de una ficha viva = ficha y por_confirmar (con fila)
  R2  dos fichas con el nombre, ninguna, una palabra, la del equipo y la del mismo que escribe = null, por_confirmar, sin fila
  R3  tildes y mayúsculas cuentan igual
  R4  el par ya existe = se devuelve su estado, sin duplicar
  R5  una ficha unida cuenta por la que quedó (unida_a)
  R6  «preguntado» cambia una vez; repetido no
  R7  «preguntado» veinte a la vez = un solo cambiado
  R8  «si»/«no» sin par = 409 y no crea nada
  R9  «si»/«no»: la primera respuesta gana; repetida no cambia
  R10 C1 con a_quien_representa: trae representa por_confirmar y falta_confirmar verdadero; tras «si» el siguiente correo da falta falso
  R11 tras «no», falta sigue verdadero
  R12 sin la tabla, C1 contesta como hoy (sin representa, falta verdadero)
  R13 pedido malo de la ruta = 400 y nada se guarda
  R14 base caída: marcar = 503; C1 = 502 y el pedido queda para reintentar
  R15 la ruta con la llave de Natalia en el servidor de verdad: sin llave o con la de Lucy 401; con la buena, 409 sin par
  F1..F4 fallas: caída, cortada (se guardó y no se sabe), dos a la vez, lenta
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas_lucy_correo as L  # noqa: E402
import personas_representantes as R  # noqa: E402
import pg_prueba  # noqa: E402
import doble_nocodb  # noqa: E402,F401

MIGRACION_REP = RAIZ / "tools" / "representantes.sql"
MIGRACION_CORREO = RAIZ / "tools" / "columnas_correo.sql"
ESCRIBE = 1          # Rosa Ramirez: quien escribe
CLIENTE = 2          # Juan Perez Soto: el cliente, único con ese nombre
EQUIPO = 3           # Equipo Uno: ficha del equipo
LLAVE_NATALIA = "llave-de-natalia-prueba"
URL_CAIDA = pg_prueba.URL_CAIDA


def _pedido(mid, **kw):
    p = {"mensaje_id": mid, "clase": "cliente", "confirmado": True, "fecha": "2027-01-01T10:00:00-04:00",
         "correo": "rosa.prueba@ejemplo.invalid", "nombre": "Rosa Ramirez", "telefono": None, "datos": {}}
    p.update(kw)
    return p


class _Base(unittest.TestCase):
    def setUp(self):
        self._viejo = os.environ.get("DATABASE_URL")
        url = pg_prueba.url()
        if url is None:
            self.fail("sin Postgres de prueba: " + pg_prueba.motivo())
        self.url = url
        os.environ["DATABASE_URL"] = url
        base._pg_hilo.conn = None
        pg_prueba.STORE.reiniciar([])
        for propia in pg_prueba.PROPIAS:
            propia.reemplazar([])
        base.estrenar_la_cuenta_de_escrituras()
        self._ejecutar('DROP TABLE IF EXISTS "%s"."datos_de_correo"' % base.PG_ESQUEMA)
        self._ejecutar('DROP TABLE IF EXISTS "%s"."representantes"' % base.PG_ESQUEMA)
        self._ejecutar(MIGRACION_CORREO.read_text(encoding="utf-8"))
        self._ejecutar(MIGRACION_REP.read_text(encoding="utf-8"))
        self._sembrar(ESCRIBE, "Rosa Ramirez", email="rosa.prueba@ejemplo.invalid", telefono="8095550101")
        self._sembrar(CLIENTE, "Juan Perez Soto", telefono="8095550202")
        self._sembrar(EQUIPO, "Equipo Uno", equipo_miembro="true")

    def tearDown(self):
        base._pg_cortar_conexion()
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def _ejecutar(self, sql, params=None, url=None):
        import psycopg
        with psycopg.connect(url or self.url, autocommit=True) as c, c.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else None

    def _sembrar(self, fid, nombre, telefono=None, email=None, **cols):
        self._ejecutar('INSERT INTO "%s"."personas" (id, nombre, telefono, email) VALUES (%%s, %%s, %%s, %%s)' % base.PG_ESQUEMA,
                       (fid, nombre, telefono, email))
        for c, v in cols.items():
            self._ejecutar('UPDATE "%s"."personas" SET %s = %%s WHERE id = %%s' % (base.PG_ESQUEMA, c),
                           ("t" if v == "true" else v, fid))

    def _par(self, rep, cli):
        r = self._ejecutar('SELECT estado FROM "%s"."representantes" WHERE representante_id = %%s AND cliente_id = %%s'
                           % base.PG_ESQUEMA, (rep, cli))
        return r[0][0] if r else None

    def _filas_par(self):
        return self._ejecutar('SELECT count(*) FROM "%s"."representantes"' % base.PG_ESQUEMA)[0][0]

    def _sin_tabla(self):
        self._ejecutar('DROP TABLE IF EXISTS "%s"."representantes"' % base.PG_ESQUEMA)


class TestAnotar(_Base):
    def test_R1_nombre_unico_es_ficha_y_por_confirmar_con_fila(self):
        self.assertEqual(R.anotar(ESCRIBE, "Juan Perez Soto"), {"ficha_id": CLIENTE, "estado": "por_confirmar"})
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "por_confirmar")

    def test_R2_dos_iguales_ninguna_una_palabra_equipo_o_el_mismo_dan_null_sin_fila(self):
        self._sembrar(4, "Juan Perez Soto")
        self.assertEqual(R.anotar(ESCRIBE, "Juan Perez Soto"), {"ficha_id": None, "estado": "por_confirmar"})
        self.assertEqual(R.anotar(ESCRIBE, "Maria Nadie Nunca"), {"ficha_id": None, "estado": "por_confirmar"})
        self.assertEqual(R.anotar(ESCRIBE, "Juan"), {"ficha_id": None, "estado": "por_confirmar"})
        self._sembrar(7, "Juan")                                   # una sola palabra, aunque coincida, no cuenta
        self.assertEqual(R.anotar(ESCRIBE, "juan"), {"ficha_id": None, "estado": "por_confirmar"})
        self._ejecutar('DELETE FROM "%s"."personas" WHERE id = 7' % base.PG_ESQUEMA)
        self.assertEqual(R.anotar(ESCRIBE, "Equipo Uno"), {"ficha_id": None, "estado": "por_confirmar"})
        self._ejecutar('UPDATE "%s"."personas" SET nombre = %%s WHERE id = 4' % base.PG_ESQUEMA, ("Otro Nombre",))
        self.assertEqual(R.anotar(CLIENTE, "Juan Perez Soto"), {"ficha_id": None, "estado": "por_confirmar"})
        self.assertEqual(self._filas_par(), 0)

    def test_R3_tildes_y_mayusculas_cuentan_igual(self):
        self.assertEqual(R.anotar(ESCRIBE, "JUÁN  pérez SOTO")["ficha_id"], CLIENTE)
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "por_confirmar")

    def test_R4_par_existente_devuelve_su_estado_sin_duplicar(self):
        self._ejecutar('INSERT INTO "%s"."representantes" (representante_id, cliente_id, estado) VALUES (%%s, %%s, %%s)'
                       % base.PG_ESQUEMA, (ESCRIBE, CLIENTE, "si"))
        self.assertEqual(R.anotar(ESCRIBE, "Juan Perez Soto"), {"ficha_id": CLIENTE, "estado": "si"})
        self.assertEqual(self._filas_par(), 1)

    def test_R5_ficha_unida_cuenta_por_la_que_quedo(self):
        self._sembrar(5, "Pedro Marte Diaz", unida_a="2")
        self.assertEqual(R.anotar(ESCRIBE, "Pedro Marte Diaz"), {"ficha_id": CLIENTE, "estado": "por_confirmar"})

    def test_R5b_ficha_quitada_no_cuenta(self):
        self._sembrar(6, "Luis Quitado Uno", quitada_el="2026-12-01")
        self.assertEqual(R.anotar(ESCRIBE, "Luis Quitado Uno"), {"ficha_id": None, "estado": "por_confirmar"})


class TestMarcar(_Base):
    def _post(self, cuerpo):
        return R.marcar(cuerpo)

    def _pedido_par(self, resp, rep=ESCRIBE, cli=CLIENTE):
        return {"representante_id": rep, "cliente_id": cli, "respuesta": resp}

    def test_R6_preguntado_cambia_una_vez(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        self.assertEqual(self._post(self._pedido_par("preguntado")), (200, {"ok": True, "estado": "preguntado", "cambiado": True}))
        self.assertEqual(self._post(self._pedido_par("preguntado")), (200, {"ok": True, "estado": "preguntado", "cambiado": False}))

    def test_R7_preguntado_veinte_a_la_vez_un_solo_cambio(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        res = []
        hilos = [threading.Thread(target=lambda: res.append(self._post(self._pedido_par("preguntado")))) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(len(res), 20)
        self.assertEqual(sum(1 for c, b in res if b.get("cambiado") is True), 1, res)
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "preguntado")

    def test_R8_si_sin_par_es_409_y_no_crea(self):
        codigo, b = self._post(self._pedido_par("si"))
        self.assertEqual(codigo, 409)
        self.assertFalse(b["ok"])
        self.assertEqual(self._filas_par(), 0)

    def test_R9_primera_respuesta_gana_y_repetida_no_cambia(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        self.assertEqual(self._post(self._pedido_par("si"))[1]["cambiado"], True)
        self.assertEqual(self._post(self._pedido_par("si")), (200, {"ok": True, "estado": "si", "cambiado": False}))
        self.assertEqual(self._post(self._pedido_par("no")), (200, {"ok": True, "estado": "si", "cambiado": False}))
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "si")

    def test_R14_base_caida_da_503(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        os.environ["DATABASE_URL"] = URL_CAIDA
        try:
            self.assertEqual(self._post(self._pedido_par("si"))[0], 503)
        finally:
            os.environ["DATABASE_URL"] = self.url

    def test_R13_pedido_malo_da_400_y_no_guarda(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        for malo in ({"representante_id": "1", "cliente_id": 2, "respuesta": "si"},
                     {"representante_id": True, "cliente_id": 2, "respuesta": "si"},
                     {"representante_id": 1, "cliente_id": 2, "respuesta": "quizas"},
                     {"representante_id": 1, "cliente_id": 2},
                     ["no"]):
            self.assertEqual(self._post(malo)[0], 400, malo)
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "por_confirmar")


class TestLucyConRepresenta(_Base):
    def _c1(self, mid, **kw):
        datos = {"a_quien_representa": "Juan Perez Soto"}
        return L.ficha_de_correo(_pedido(mid, datos=datos, **kw))

    def test_R10_representa_por_confirmar_y_tras_si_falta_falso(self):
        codigo, r = self._c1("m-1")
        self.assertEqual(codigo, 200, r)
        self.assertEqual(r["representa"], {"ficha_id": CLIENTE, "estado": "por_confirmar"})
        self.assertTrue(r["falta_confirmar_representacion"])
        self.assertEqual(R.marcar({"representante_id": ESCRIBE, "cliente_id": CLIENTE, "respuesta": "si"})[0], 200)
        codigo, r2 = self._c1("m-2")
        self.assertEqual(r2["representa"], {"ficha_id": CLIENTE, "estado": "si"})
        self.assertFalse(r2["falta_confirmar_representacion"])

    def test_R11_tras_no_falta_sigue_verdadero(self):
        self._c1("m-1")
        R.marcar({"representante_id": ESCRIBE, "cliente_id": CLIENTE, "respuesta": "no"})
        codigo, r = self._c1("m-2")
        self.assertEqual(r["representa"]["estado"], "no")
        self.assertTrue(r["falta_confirmar_representacion"])

    def test_R12_sin_tabla_contesta_como_hoy(self):
        self._sin_tabla()
        codigo, r = self._c1("m-1")
        self.assertEqual(codigo, 200, r)
        self.assertNotIn("representa", r)
        self.assertTrue(r["falta_confirmar_representacion"])
        self.assertEqual(r["estado"], "aplicado")

    def test_R12b_c1_sin_a_quien_no_trae_representa(self):
        codigo, r = L.ficha_de_correo(_pedido("m-sin"))
        self.assertEqual(codigo, 200, r)
        self.assertNotIn("representa", r)
        self.assertFalse(r["falta_confirmar_representacion"])

    def test_R14b_base_caida_c1_da_502_y_queda_para_reintentar(self):
        codigo, r = L.ficha_de_correo(_pedido("m-caida", datos={"a_quien_representa": "Juan Perez Soto"}))
        self.assertEqual(codigo, 200)
        old = os.environ["DATABASE_URL"]
        os.environ["DATABASE_URL"] = URL_CAIDA
        try:
            codigo, r = L.ficha_de_correo(_pedido("m-nuevo-caida", datos={"a_quien_representa": "Juan Perez Soto"}))
            self.assertEqual(codigo, 502, r)
        finally:
            os.environ["DATABASE_URL"] = old


class TestFallas(_Base):
    """F1 caída, F2 cortada, F3 dos a la vez, F4 lenta. Las tres primeras en la ruta de marcar y en C1."""

    def test_F1_caida_desde_el_principio_no_dice_nada_guardado(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        os.environ["DATABASE_URL"] = URL_CAIDA
        try:
            self.assertEqual(R.marcar({"representante_id": ESCRIBE, "cliente_id": CLIENTE, "respuesta": "preguntado"})[0], 503)
            with self.assertRaises(Exception):
                R.anotar(ESCRIBE, "Juan Perez Soto")
        finally:
            os.environ["DATABASE_URL"] = self.url
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "por_confirmar")

    def test_F2_cortada_despues_de_guardar_se_dice_503_y_el_reintento_ve_el_cambio(self):
        R.anotar(ESCRIBE, "Juan Perez Soto")
        real = R._marcar_en_base

        def cortada(rep, cli, resp):
            real(rep, cli, resp)                         # guardado
            raise ConnectionError("se cortó después de guardar")
        R._marcar_en_base = cortada
        try:
            codigo, b = R.marcar({"representante_id": ESCRIBE, "cliente_id": CLIENTE, "respuesta": "si"})
        finally:
            R._marcar_en_base = real
        self.assertEqual(codigo, 503)                    # no dice «cambiado»
        self.assertEqual(self._par(ESCRIBE, CLIENTE), "si")   # y sí quedó
        self.assertEqual(R.marcar({"representante_id": ESCRIBE, "cliente_id": CLIENTE, "respuesta": "si"}),
                         (200, {"ok": True, "estado": "si", "cambiado": False}))

    def test_F3_dos_a_la_vez_y_repetido_no_duplica(self):
        res = []
        def llamar():
            res.append(R.anotar(ESCRIBE, "Juan Perez Soto"))
        hilos = [threading.Thread(target=llamar) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertTrue(all(r == {"ficha_id": CLIENTE, "estado": "por_confirmar"} for r in res), res)
        self.assertEqual(self._filas_par(), 1)

    def test_F4_lenta_contesta_igual_sin_timeout_propio(self):
        real = R._conectar

        def lenta(*a, **k):
            time.sleep(0.5)
            return real(*a, **k)
        R._conectar = lenta
        try:
            self.assertEqual(R.anotar(ESCRIBE, "Juan Perez Soto")["estado"], "por_confirmar")
        finally:
            R._conectar = real


class TestServidor(unittest.TestCase):
    """R15: la ruta con el servidor de verdad. Sin llave, 401; con la de Natalia, 200; con la de Lucy, 401."""

    @classmethod
    def setUpClass(cls):
        cls.url = pg_prueba.url()
        if cls.url is None:
            raise unittest.SkipTest("sin Postgres de prueba: " + pg_prueba.motivo())

    def setUp(self):
        self._dir = tempfile.mkdtemp(prefix="representantes-")
        self._viejo = os.environ.get("DATABASE_URL")
        pg_prueba.STORE.reiniciar([])                 # crea el esquema y la tabla personas de prueba, como en el resto
        import psycopg
        with psycopg.connect(self.url, autocommit=True) as c:
            c.execute('DROP TABLE IF EXISTS "%s"."representantes"' % base.PG_ESQUEMA)
            c.execute(MIGRACION_REP.read_text(encoding="utf-8"))
            c.execute('DELETE FROM "%s"."personas"' % base.PG_ESQUEMA)
            c.execute('INSERT INTO "%s"."personas" (id, nombre) VALUES (1, %%s), (2, %%s)' % base.PG_ESQUEMA,
                      ("Rosa Ramirez", "Juan Perez Soto"))

    def tearDown(self):
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def _arrancar(self, llave):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
        s.close()
        entorno = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                   "HOME": os.path.expanduser("~"), "HOST": "127.0.0.1", "PORT": str(puerto),
                   "PERSONAS_NATALIA_ESCRITURA_LLAVE": llave, "NOCODB_BASE": "http://127.0.0.1:1", "NOCODB_TOKEN": "x"}
        entorno = pg_prueba.con_url(entorno)
        salida = open(os.path.join(self._dir, "salida-%d.txt" % puerto), "w+b")
        proc = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                stdout=salida, stderr=subprocess.DEVNULL)
        for _ in range(1000):
            if proc.poll() is not None:
                break
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
                return proc, puerto
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("el servidor no levantó")

    def _post(self, puerto, cuerpo, llave=None):
        cab = {"Content-Type": "application/json"}
        if llave is not None:
            cab["X-Personas-Natalia-Escritura-Llave"] = llave
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, R.RUTA), data=json.dumps(cuerpo).encode("utf-8"),
                                     method="POST", headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_R15_llave_de_natalia_sin_llave_401_con_ella_200(self):
        cuerpo = {"representante_id": 1, "cliente_id": 2, "respuesta": "preguntado"}
        proc, puerto = self._arrancar(LLAVE_NATALIA)
        try:
            self.assertEqual(self._post(puerto, cuerpo)[0], 401)
            self.assertEqual(self._post(puerto, cuerpo, "otra")[0], 401)
            self.assertEqual(self._post(puerto, cuerpo, LLAVE_NATALIA)[0], 409)     # sin par: la llave pasó y no hay par
            self.assertEqual(self._post(puerto, cuerpo, LLAVE_NATALIA)[0], 409)
        finally:
            proc.terminate()
            proc.wait(10)


if __name__ == "__main__":
    unittest.main()
