# -*- coding: utf-8 -*-
"""EL PRECIO DE REFERENCIA QUE GUARDA COMPRAS (`POST /api/personas/<id>/precio-referencia`), contra `servidor.py` como proceso y
Postgres de prueba. Datos inventados.

  P0  la misma petición a la App (que hoy reenvía a Personas) y a Personas: mismo código, mismo JSON, misma fila. Sin
      `PERSONAS_APP_RAMA` se salta.
  P1  guarda y lo dice; deja quién lo cambió (de la identidad firmada, no del cuerpo).
  P2  llave o identidad malas: rechazo y la fila intacta.
  P3  ficha que no existe o guardada aparte, precio mal escrito, pedido mal armado: rechazo y la fila intacta.
  P4  base caída, o que rechaza al escribir: error, nunca «guardado».
  P5  conexión cortada justo al guardar (antes y después de que la base reciba el COMMIT): «no se sabe», nunca «guardado» ni
      «no se guardó».
  P6  dos a la vez sobre la misma ficha.
  P7  base lenta: espera y contesta lo que quedó.
"""
import copy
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import doble_nocodb as doble_mod  # noqa: E402
import datos_lo_de_mercadeo as datos  # noqa: E402
import test_lo_de_mercadeo_app as app_local  # noqa: E402

LLAVE_PORTAL = "llave-portal-de-prueba"


# El servidor lee la estructura de `personas` de su archivo, como en producción (no se la pide al doble).
DE_VERDAD = {"PRUEBA_ESQUEMA_DE_VERDAD": "1"}


def servidor(extra=None, salida=None):
    return datos.Servidor(dict(DE_VERDAD, **(extra or {})), salida=salida)


def ruta(pid):
    return "/api/personas/%s/precio-referencia" % pid


def pedido(pid=2, nuevo="1750", antes="1500", clave="k1", **otros):
    c = {"id": pid, "cambios": {"Precio_referencia": nuevo}, "base": {"Precio_referencia": antes}, "clave_envio": clave}
    c.update(otros)
    return c


def mandar(s, cuerpo, pid=2, cabeceras=None, tope=60):
    return datos.pedir(s.url, "POST", ruta(pid), cuerpo, datos.compras() if cabeceras is None else cabeceras, tope=tope)


def sql(texto, *valores):
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute(texto.replace("T.", '"%s".' % pg_prueba.ESQUEMA), valores or None)
        return cur.fetchall() if cur.description else []


def precios():
    """Las filas enteras de `personas`, para ver que nada cambió."""
    return sql("SELECT id, \"Precio_referencia\", updated_at, updated_by FROM T.personas ORDER BY id")


def precio(pid=2):
    v = sql('SELECT "Precio_referencia" FROM T.personas WHERE id = %s', pid)[0][0]
    return None if v is None else float(v)


def contar_escrituras():
    """Un disparador que cuenta los UPDATE de `personas` que llegan a confirmarse."""
    sql("CREATE TABLE T.cuenta_de_prueba (n serial)")
    sql('CREATE FUNCTION T.contar_de_prueba() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN '
        'INSERT INTO "%s".cuenta_de_prueba DEFAULT VALUES; RETURN NEW; END $$' % pg_prueba.ESQUEMA)
    sql("CREATE TRIGGER contar BEFORE UPDATE ON T.personas FOR EACH ROW EXECUTE FUNCTION T.contar_de_prueba()")
    return lambda: sql("SELECT count(*) FROM T.cuenta_de_prueba")[0][0]


class _ConServidor(unittest.TestCase):
    extra = None
    salida = None

    def setUp(self):
        self.s = servidor(self.extra, self.salida)
        self.addCleanup(self.s.parar)

    def intacto(self, antes, codigo, cuerpo, esperado):
        self.assertEqual(codigo, esperado, cuerpo)
        self.assertNotEqual(cuerpo.get("estado"), "guardado", cuerpo)
        self.assertEqual(precios(), antes, "la base cambió tras un rechazo")


class Guarda(_ConServidor):
    def test_P1_guarda_y_dice_lo_releido(self):
        codigo, cuerpo = mandar(self.s, pedido())
        self.assertEqual((codigo, cuerpo["estado"], cuerpo["precio_referencia"], cuerpo["base"]),
                         (200, "guardado", 1750, {"Precio_referencia": "1750"}), cuerpo)
        self.assertEqual(precio(), 1750)
        self.assertTrue(sql("SELECT updated_at IS NOT NULL AND updated_by IS NOT NULL FROM T.personas WHERE id = 2")[0][0])
        # y la lista que Compras lee lo enseña
        _, lista = datos.pedir(self.s.url, "GET", datos.PROVEEDORES, None, datos.compras())
        self.assertEqual([f["precio_referencia"] for f in lista["filas"] if f["Id"] == 2], [1750])

    def test_P1_decimal_vacio_y_sin_cambios(self):
        self.assertEqual(mandar(self.s, pedido(5, "810.25", "800.5", "a"), 5)[1]["precio_referencia"], 810.25)
        self.assertEqual(precio(5), 810.25)
        codigo, cuerpo = mandar(self.s, pedido(5, "810.25", "800.5", "b"), 5)
        self.assertEqual((codigo, cuerpo["estado"]), (200, "sin_cambios"), cuerpo)
        codigo, cuerpo = mandar(self.s, pedido(5, "", "810.25", "c"), 5)
        self.assertEqual((codigo, cuerpo["estado"], cuerpo["precio_referencia"], precio(5)), (200, "guardado", None, None), cuerpo)


class Quien(unittest.TestCase):
    def test_P1_queda_quien_lo_cambio(self):
        with tempfile.TemporaryFile("w+") as f:
            s = servidor({"PYTHONUNBUFFERED": "1"}, f)
            try:
                self.assertEqual(mandar(s, pedido(quien="El del cuerpo"))[0], 200)
            finally:
                s.parar()
            f.seek(0)
            texto = f.read()
        self.assertIn("persona_id=2 quien=Persona de prueba quien campos=Precio_referencia", texto)
        self.assertNotIn("El del cuerpo", texto)
        self.assertNotIn("1750", texto)


class Rechazos(_ConServidor):
    def test_P2_llave_o_identidad_malas(self):
        antes = precios()
        for kw, esperado in (({"llave": "otra"}, 401), ({"llave": ""}, 401), ({"identidad": False}, 401),
                             ({"firmada_con": "otra"}, 403), ({"hace": 4000}, 403)):
            with self.subTest(kw=kw):
                self.intacto(antes, *mandar(self.s, pedido(), cabeceras=datos.compras(**kw)), esperado)
        for cab in ({}, datos.lectura(), datos.registro()):
            self.intacto(antes, *mandar(self.s, pedido(), cabeceras=cab), 401)

    def test_P3_ficha_que_no_existe_o_guardada_aparte(self):
        antes = precios()
        codigo, cuerpo = mandar(self.s, pedido(999), 999)
        self.intacto(antes, codigo, cuerpo, 404)
        self.assertEqual(cuerpo["motivo"], "sin_ficha")
        for nuevo, base in (("1750", ""), ("", "")):
            codigo, cuerpo = mandar(self.s, pedido(3, nuevo, base), 3)
            self.intacto(antes, codigo, cuerpo, 409)
            self.assertEqual(cuerpo["motivo"], "quitada")

    def test_P3_precio_mal_escrito_y_pedido_mal_armado(self):
        antes = precios()
        for nuevo in ("-5", "1,5", "1.500,00", "RD$ 100", "cien", "1e5", "nan", "inf", "1.", ".5", "1 500"):
            with self.subTest(nuevo=nuevo):
                codigo, cuerpo = mandar(self.s, pedido(nuevo=nuevo))
                self.intacto(antes, codigo, cuerpo, 422)
        casos = [(pedido(nuevo=1750), 400), (pedido(antes="1400"), 409), (pedido(clave=""), 400), (pedido(pid=5), 400),
                 (pedido(pid="2"), 400), (pedido(pid=True), 400), (dict(pedido(), cambios={}), 400),
                 (dict(pedido(), cambios={"nombre": "Otro"}), 400),
                 (dict(pedido(), cambios={"Precio_referencia": "1", "telefono": "8095559999"}), 400),
                 (dict(pedido(), base={}), 400), ({}, 400), ([1], 400), ("{roto", 400), (None, 400)]
        for cuerpo_pedido, esperado in casos:
            with self.subTest(pedido=cuerpo_pedido):
                self.intacto(antes, *mandar(self.s, cuerpo_pedido), esperado)

    def test_P3_cuerpo_demasiado_grande_o_sin_largo_valido(self):
        antes = precios()
        puerto = int(self.s.url.rsplit(":", 1)[1])
        for largo, esperado in (("1048577", b" 413 "), ("-1", b" 400 "), ("x", b" 400 ")):
            with socket.create_connection(("127.0.0.1", puerto), timeout=10) as c:
                c.sendall(("POST %s HTTP/1.1\r\nHost: x\r\nContent-Length: %s\r\n\r\n" % (ruta(2), largo)).encode())
                self.assertIn(esperado, c.recv(200))
        self.assertEqual(precios(), antes)


class FalloNoPrevisto(unittest.TestCase):
    """Un error que nadie atrapó más abajo (aquí, puesto a la fuerza en la acción del portal): nunca «guardado»."""

    def _con(self, escribio):
        import base
        import personas_portal_escritura as portal
        import personas_proveedores

        def revienta(*_a):
            if escribio:
                base._mi_pedido.escrituras = 1
            raise RuntimeError("fallo de prueba")

        base.estrenar_la_cuenta_de_escrituras()
        self.addCleanup(base.estrenar_la_cuenta_de_escrituras)
        real, portal._ejecutar = portal._ejecutar, revienta
        try:
            return personas_proveedores.precio_de_referencia(ruta(2), 2, datos.compras(), json.dumps(pedido()).encode(),
                                                             datos.LLAVE_COMPRAS)
        finally:
            portal._ejecutar = real

    def test_P4_antes_y_despues_de_escribir(self):
        codigo, cuerpo = self._con(False)
        self.assertEqual((codigo, cuerpo.get("estado")), (500, None), cuerpo)
        self.assertIn("No se guardó nada", cuerpo["error"])
        codigo, cuerpo = self._con(True)
        self.assertEqual((codigo, cuerpo["estado"], cuerpo["sin_confirmar"]), (500, "sin_confirmar", True), cuerpo)


class BaseCaida(unittest.TestCase):
    def test_P4_sin_postgres(self):
        s = servidor({"DATABASE_URL": pg_prueba.URL_CAIDA})
        try:
            codigo, cuerpo = mandar(s, pedido())
        finally:
            s.parar()
        self.assertEqual(codigo, 502, cuerpo)
        self.assertIn("No se guardó nada", cuerpo["error"])
        self.assertNotIn("estado", cuerpo)


class NoDejaEscribir(_ConServidor):
    def test_P4_la_base_rechaza_al_escribir(self):
        antes = precios()
        pg_prueba.caida_de_escrituras(True)
        self.addCleanup(pg_prueba.caida_de_escrituras, False)
        codigo, cuerpo = mandar(self.s, pedido())
        self.intacto(antes, codigo, cuerpo, 502)
        self.assertIn(cuerpo["estado"], ("no_guardado", "sin_confirmar"))


class CorteEnElCommit:
    """Un intermediario delante de Postgres. `modo`: «antes» = el COMMIT no llega a la base; «despues» = llega, y la respuesta
    no vuelve; «relectura» = se guarda y responde, y desde ahí se corta toda consulta sobre `personas`. La conexión con Personas
    se corta."""

    def __init__(self, puerto_pg):
        self.puerto_pg, self.modo, self.cortes, self.guardado = puerto_pg, None, 0, False
        self.escucha = socket.socket()
        self.escucha.bind(("127.0.0.1", 0))
        self.escucha.listen(50)
        self.puerto = self.escucha.getsockname()[1]
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                cliente, _ = self.escucha.accept()
            except OSError:
                return
            servidor = socket.create_connection(("127.0.0.1", self.puerto_pg))
            tragar = threading.Event()
            threading.Thread(target=self._ida, args=(cliente, servidor, tragar), daemon=True).start()
            threading.Thread(target=self._vuelta, args=(servidor, cliente, tragar), daemon=True).start()

    @staticmethod
    def _cortar(s):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _ida(self, cliente, servidor, tragar):
        try:
            while True:
                d = cliente.recv(65536)
                if not d:
                    break
                if self.modo == "relectura":
                    if b"COMMIT\x00" in d:
                        self.guardado = True
                    elif self.guardado and b"SELECT" in d and b"personas" in d:
                        self.cortes += 1
                        break
                elif self.modo and b"COMMIT\x00" in d:
                    self.cortes += 1
                    if self.modo == "antes":
                        break
                    tragar.set()
                    servidor.sendall(d)
                    time.sleep(0.5)                  # que la base confirme
                    break
                servidor.sendall(d)
        except OSError:
            pass
        self._cortar(cliente)
        self._cortar(servidor)

    def _vuelta(self, servidor, cliente, tragar):
        try:
            while True:
                d = servidor.recv(65536)
                if not d:
                    break
                if not tragar.is_set():
                    cliente.sendall(d)
        except OSError:
            pass
        self._cortar(cliente)

    def parar(self):
        self.escucha.close()


class Cortada(unittest.TestCase):
    def setUp(self):
        url = pg_prueba.url()
        puerto_pg = int(url.split("@127.0.0.1:")[1].split("/")[0])
        self.proxy = CorteEnElCommit(puerto_pg)
        self.addCleanup(self.proxy.parar)
        self.s = servidor({"DATABASE_URL": url.replace(":%d/" % puerto_pg, ":%d/" % self.proxy.puerto)
                                 + "&sslmode=disable&gssencmode=disable"})
        self.addCleanup(self.s.parar)

    def _cortar(self, modo):
        self.proxy.modo = modo
        codigo, cuerpo = mandar(self.s, pedido())
        self.proxy.modo = None
        self.assertEqual(self.proxy.cortes, 1, "no se llegó a cortar el COMMIT")
        self.assertEqual((codigo, cuerpo.get("estado"), cuerpo.get("sin_confirmar")), (502, "sin_confirmar", True), cuerpo)
        self.assertNotIn("No se guardó nada", cuerpo["error"])
        return cuerpo

    def test_P5_cortada_despues_de_guardar_y_repetida(self):
        self._cortar("despues")
        self.assertEqual(precio(), 1750)             # quedó, y no se dijo ni que sí ni que no
        codigo, cuerpo = mandar(self.s, pedido())    # el mismo envío otra vez: ve lo que quedó y no escribe
        self.assertEqual((codigo, cuerpo["estado"], cuerpo["precio_referencia"]), (200, "sin_cambios", 1750), cuerpo)

    def test_P5_guardado_y_no_se_pudo_releer(self):
        self.proxy.modo = "relectura"
        codigo, cuerpo = mandar(self.s, pedido())
        self.proxy.modo = None
        self.assertGreaterEqual(self.proxy.cortes, 1, "no se llegó a cortar la relectura")
        self.assertEqual((codigo, cuerpo.get("estado"), cuerpo.get("sin_confirmar")), (502, "sin_confirmar", True), cuerpo)
        self.assertNotIn("No se guardó nada", cuerpo["error"])
        self.assertEqual(precio(), 1750)

    def test_P5_cortada_antes_de_guardar_y_repetida(self):
        self._cortar("antes")
        self.assertEqual(precio(), 1500)
        codigo, cuerpo = mandar(self.s, pedido())
        self.assertEqual((codigo, cuerpo["estado"], precio()), (200, "guardado", 1750), cuerpo)


def _con_cola(s, cuerpo):
    """La cola de entrada del servidor (5) puede cortar alguna de 20 conexiones de golpe antes de atenderla: se vuelve a pedir
    (con la misma llave de envío, como haría Compras)."""
    for _ in range(30):
        try:
            return mandar(s, cuerpo)
        except OSError:
            time.sleep(0.05)
    return mandar(s, cuerpo)


class DosALaVez(_ConServidor):
    def test_P6_el_mismo_envio_veinte_veces(self):
        escrituras = contar_escrituras()
        with ThreadPoolExecutor(20) as hilos:
            salidas = list(hilos.map(lambda _: _con_cola(self.s, pedido()), range(20)))
        self.assertEqual({(c, d["estado"], d["precio_referencia"]) for c, d in salidas}, {(200, "guardado", 1750)})
        self.assertEqual(sum(1 for _, d in salidas if d.get("ya_guardado")), 19)
        self.assertEqual((escrituras(), precio()), (1, 1750))

    def test_P6_veinte_precios_distintos_sobre_el_mismo_de_antes(self):
        escrituras = contar_escrituras()
        with ThreadPoolExecutor(20) as hilos:
            salidas = list(hilos.map(lambda n: (n, _con_cola(self.s, pedido(nuevo=str(2000 + n), clave="c%d" % n))), range(20)))
        ganan = [(n, d) for n, (c, d) in salidas if c == 200]
        self.assertEqual(len(ganan), 1, salidas)
        self.assertEqual({c for _, (c, _d) in salidas}, {200, 409})
        self.assertEqual((escrituras(), precio()), (1, 2000 + ganan[0][0]))

    def test_P6_repetido_tras_irse_sin_la_respuesta(self):
        escrituras = contar_escrituras()
        cuerpo = json.dumps(pedido()).encode()
        lineas = ["POST %s HTTP/1.1" % ruta(2), "Host: x", "Content-Length: %d" % len(cuerpo)]
        lineas += ["%s: %s" % kv for kv in datos.compras().items()]
        with socket.create_connection(("127.0.0.1", int(self.s.url.rsplit(":", 1)[1])), timeout=10) as c:
            c.sendall(("\r\n".join(lineas) + "\r\n\r\n").encode("latin-1") + cuerpo)
        codigo, respuesta = mandar(self.s, pedido())
        self.assertEqual((codigo, respuesta["estado"], precio(), escrituras()), (200, "guardado", 1750, 1), respuesta)


class Lenta(_ConServidor):
    def test_P7_tabla_bloqueada(self):
        import psycopg
        listo = threading.Event()

        def bloquear():
            with psycopg.connect(pg_prueba.url()) as c, c.cursor() as cur:
                cur.execute('LOCK TABLE "%s".personas IN SHARE MODE' % pg_prueba.ESQUEMA)    # se lee, no se escribe
                listo.set()
                time.sleep(12)                        # más que el tope de Compras (10 s)

        hilo = threading.Thread(target=bloquear)
        hilo.start()
        self.assertTrue(listo.wait(10))
        antes = time.monotonic()
        codigo, cuerpo = mandar(self.s, pedido())
        hilo.join()
        self.assertGreaterEqual(time.monotonic() - antes, 10)
        self.assertEqual((codigo, cuerpo["estado"], precio()), (200, "guardado", 1750), cuerpo)


@unittest.skipUnless(app_local.APP and os.path.exists(os.path.join(app_local.APP, "server.py")),
                     "sin PERSONAS_APP_RAMA: no hay App con que comparar")
class ComoLaApp(unittest.TestCase):
    """La App como está en producción: con `PERSONAS_SERVICIO_ESCRITURAS=1` valida y reenvía la escritura a Personas."""

    @classmethod
    def setUpClass(cls):
        cls._sirve = doble_mod.SIRVE_PERSONAS
        doble_mod.SIRVE_PERSONAS = True
        cls.s = servidor({"PERSONAS_PORTAL_LLAVE": LLAVE_PORTAL})
        puerto = datos.puerto_libre()
        entorno = dict(datos.LLAVES, NOCODB_BASE=cls.s.url_doble, NOCODB_TOKEN="token-de-prueba", APP_PIN="0000",
                       NOCODB_T_PERSONAS_ANOTACIONES=doble_mod.TABLA_ANOTACIONES, PYTHONDONTWRITEBYTECODE="1",
                       PERSONAS_SERVICIO_ESCRITURAS="1", PERSONAS_BASE=cls.s.url, PERSONAS_PORTAL_LLAVE=LLAVE_PORTAL,
                       PATH="/usr/bin:/bin", LANG="C.UTF-8")
        cls.app = subprocess.Popen([sys.executable, "-B", "-c", app_local.LANZADOR_APP, app_local.APP, str(puerto)],
                                   cwd=app_local.APP, env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.url_app = "http://127.0.0.1:%d" % puerto
        for _ in range(150):
            try:
                urllib.request.urlopen(cls.url_app + "/", timeout=2).close()
                return
            except urllib.error.HTTPError:
                return
            except OSError:
                if cls.app.poll() is not None:
                    break
                time.sleep(0.2)
        cls.tearDownClass()
        raise RuntimeError("la App no levantó")

    @classmethod
    def tearDownClass(cls):
        doble_mod.SIRVE_PERSONAS = cls._sirve
        cls.app.terminate()
        cls.app.wait(timeout=10)
        cls.s.parar()

    def _una(self, url, pid, cuerpo, cab):
        sql('UPDATE T.personas SET "Precio_referencia" = %s WHERE id = 2', 1500)
        sql('UPDATE T.personas SET "Precio_referencia" = %s WHERE id = 5', 800.5)
        codigo, salida = datos.pedir(url, "POST", ruta(pid), cuerpo, cab)
        if isinstance(salida.get("ficha"), dict):
            for k in ("actualizada", "UpdatedAt"):
                salida["ficha"].pop(k, None)
        return codigo, salida, [(i, p) for i, p, _, _ in precios()]

    def test_P0_la_misma_peticion_la_misma_respuesta(self):
        casos = [(2, pedido(), {}), (5, pedido(5, "900.50", "800.5"), {}), (2, pedido(nuevo="1500"), {}), (2, pedido(nuevo=""), {}),
                 (999, pedido(999), {}), (3, pedido(3, "10", ""), {}), (2, pedido(nuevo="-1"), {}), (2, pedido(nuevo="1,5"), {}),
                 (2, pedido(antes="1400"), {}), (2, pedido(pid=5), {}), (2, pedido(clave=""), {}), (2, {}, {}), (2, [1], {}),
                 (2, "{roto", {}), (2, None, {}), (2, dict(pedido(), cambios={"nombre": "x"}), {}), (2, dict(pedido(), cambios={}), {}),
                 (2, dict(pedido(), base={}), {}), (2, pedido(nuevo=1750), {}),
                 (2, pedido(), {"llave": "otra"}), (2, pedido(), {"llave": ""}), (2, pedido(), {"identidad": False}),
                 (2, pedido(), {"firmada_con": "otra"}), (2, pedido(), {"hace": 4000})]
        vistos = set()
        for n, (pid, cuerpo, kw) in enumerate(casos):
            dos = []
            for lado, url in (("app", self.url_app), ("personas", self.s.url)):
                c = copy.deepcopy(cuerpo)
                if isinstance(c, dict) and c.get("clave_envio"):
                    c["clave_envio"] = "%s-%d" % (lado, n)
                dos.append(self._una(url, pid, c, datos.compras(**kw)))
            with self.subTest(n=n, cuerpo=cuerpo, cabeceras=kw):
                self.assertEqual(dos[0], dos[1])
            vistos.add((dos[1][0], dos[1][1].get("estado")))
        for esperado in ((200, "guardado"), (200, "sin_cambios"), (404, None), (409, None), (422, None), (400, None), (401, None),
                         (403, None)):
            self.assertIn(esperado, vistos)
        # repetir el mismo envío: los dos dicen que ya estaba guardado
        for lado, url in (("app", self.url_app), ("personas", self.s.url)):
            self._una(url, 2, pedido(clave="rep-" + lado), datos.compras())
            codigo, salida = datos.pedir(url, "POST", ruta(2), pedido(clave="rep-" + lado), datos.compras())
            self.assertEqual((codigo, salida["estado"], salida["ya_guardado"]), (200, "guardado", True), (lado, salida))


if __name__ == "__main__":
    unittest.main()
