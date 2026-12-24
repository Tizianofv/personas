# -*- coding: utf-8 -*-
"""El saldo de crédito que apunta Natalia (`POST /api/servicio/personas/natalia/credito`), contra Postgres de verdad (`pg_prueba`).
Datos inventados. Corre el código de producción; los cortes se hacen con un relevo TCP entre Personas y Postgres.

  K1  escribe SOLO `credito` (y la fecha y el autor), con sus decimales, y contesta lo releído.
  K2  `antes`: si la ficha ya no lo tiene, 409 `conflicto` con el saldo de ahora y no escribe; vacío y null cuentan como 0.
  K3  ficha que no existe o borrada en la base: 404. Unida o quitada: 409 `no_viva`. Sobrante de una unión sin terminar: 409 `en_union`.
  K4  pedido raro: 400, `guardado` false y nada escrito.
  F1  base caída, cortada antes de guardar y fila bloqueada: `guardado` false y el saldo intacto.
  F2  cortada al guardar: si entró, `guardado` true; si no entró, false; si no se puede releer, null (`sin_confirmar`).
  D1  20 a la vez con el mismo `antes`: una guarda, 19 conflicto.
  D2  la unión de verdad y el portal de verdad a la vez: la unión espera y ve el saldo; el pedido espera y ve la ficha unida; la
      edición del portal y el saldo se quedan los dos.
  R1  por HTTP: sin llave, con otra o con la variable vacía, 401 sin escribir.
"""
import json
import os
import socket
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import base  # noqa: E402
import personas  # noqa: E402
import personas_natalia as pn  # noqa: E402
import personas_portal_escritura as pe  # noqa: E402
import test_ficha_union_pg as u  # noqa: E402
import test_natalia_escritura as ne  # noqa: E402

DDL_UNIONES = "clave text, estado text, queda_id bigint, sobra_id bigint"
FICHAS = [dict(f, credito=c) for f, c in zip(ne.BASE, (500, None, 0, 100, 100, 75.5, 0, 0))]


def saldo(rid, columnas="credito"):
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute('SELECT %s FROM "%s"."personas" WHERE id = %%s' % (columnas, base.PG_ESQUEMA), (rid,))
        f = cur.fetchone()
        return f[0] if columnas == "credito" else f


def sql(orden):
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute(orden.replace("{E}", '"%s"' % base.PG_ESQUEMA))


class Relevo:
    """Relevo TCP hacia el Postgres de prueba. `modo`: `antes` = corta al ver el COMMIT sin pasarlo; `despues` = pasa el COMMIT y
    corta sin devolver la respuesta; `update` = corta al ver el UPDATE; `ciego` = como `antes` y ya no acepta más conexiones."""

    def __init__(self, modo):
        import urllib.parse
        d = urllib.parse.urlsplit(pg_prueba.url())
        self.destino = (d.hostname, d.port)
        self.url = "postgresql://%s@127.0.0.1:{}%s?sslmode=disable&gssencmode=disable&connect_timeout=5" % (d.username, d.path)
        self.modo, self.cortes = modo, 0
        self.escucha = socket.socket()
        self.escucha.bind(("127.0.0.1", 0))
        self.escucha.listen(16)
        self.url = self.url.format(self.escucha.getsockname()[1])
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                cliente, _ = self.escucha.accept()
            except OSError:
                return
            if self.modo == "ciego" and self.cortes:
                cliente.close()
                continue
            servidor = socket.create_connection(self.destino)
            estado = {"tragar": False}
            threading.Thread(target=self._subir, args=(cliente, servidor, estado), daemon=True).start()
            threading.Thread(target=self._bajar, args=(cliente, servidor, estado), daemon=True).start()

    def _subir(self, cliente, servidor, estado):
        marca = b"UPDATE " if self.modo == "update" else b"COMMIT\x00"
        try:
            while True:
                trozo = cliente.recv(65536)
                if not trozo:
                    break
                if marca in trozo and not self.cortes:
                    self.cortes += 1
                    if self.modo == "despues":
                        estado["tragar"] = True
                        servidor.sendall(trozo)
                        continue
                    break
                servidor.sendall(trozo)
        except OSError:
            pass
        self._cerrar(cliente, servidor)

    def _bajar(self, cliente, servidor, estado):
        try:
            while True:
                trozo = servidor.recv(65536)
                if not trozo or estado["tragar"]:
                    break
                cliente.sendall(trozo)
        except OSError:
            pass
        self._cerrar(cliente, servidor)

    @staticmethod
    def _cerrar(*socks):
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()

    def parar(self):
        self.escucha.close()


class _Base(unittest.TestCase):
    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        parche = mock.patch.dict(os.environ, {"DATABASE_URL": pg_prueba.url()})
        parche.start()
        self.addCleanup(parche.stop)
        pg_prueba.FichasPG().reiniciar([dict(f) for f in FICHAS])
        pg_prueba.TablaPropiaPG("uniones_personas", DDL_UNIONES, {}).reiniciar([])

    def pide(self, rid, credito, **mas):
        return pn.credito(dict({"id": rid, "credito": credito}, **mas))


class SaldoTest(_Base):
    def test_K1_solo_el_saldo_con_sus_decimales(self):
        cols = "nombre, telefono, email, notas, bsuid, unida_a, quitada_el"
        antes = saldo(1, cols)
        for valor in (1250.75, 0, 0.125, 3):
            c, r = self.pide(1, valor)
            self.assertEqual((c, r), (200, {"ok": True, "guardado": True, "id": 1, "credito": valor}))
            self.assertEqual(float(saldo(1)), valor)
        self.assertEqual(saldo(1, cols), antes)
        self.assertEqual(saldo(1, "updated_by, updated_at IS NOT NULL"), (base.ESCRITOR_PG, True))
        self.assertEqual(float(saldo(6)), 75.5)

    def test_K2_antes(self):
        c, r = self.pide(1, 600, antes=400)
        self.assertEqual((c, r), (409, {"ok": False, "guardado": False, "estado": "conflicto", "id": 1, "credito": 500}))
        self.assertEqual(saldo(1), 500)
        self.assertEqual(self.pide(1, 600, antes=500)[0], 200)
        self.assertEqual(self.pide(6, 80, antes=75.5)[0], 200)
        self.assertEqual(self.pide(6, 90, antes=80.004)[0], 200)        # menos de medio centavo es lo mismo
        self.assertEqual(self.pide(6, 95, antes=90.01)[0], 409)
        self.assertEqual(self.pide(2, 10, antes=None)[0], 200)          # vacío
        self.assertEqual(self.pide(3, 10, antes=None)[0], 200)          # 0
        sql("UPDATE {E}.personas SET credito = NULL WHERE id = 7")
        c, r = self.pide(7, 10, antes=5)
        self.assertEqual((c, r["credito"]), (409, None))
        self.assertEqual(self.pide(7, 10, antes=0)[0], 200)

    def test_K3_ficha_que_no_se_escribe(self):
        self.assertEqual(self.pide(999, 10), (404, {"ok": False, "guardado": False, "estado": "no_existe"}))
        c, r = self.pide(4, 10)
        # el saldo de la viva lo dice la vista de Caja: la suya (500) y la de la que se le unió (100)
        self.assertEqual((c, r["estado"], r["motivo"], r["viva"]["Id"], r["viva"]["credito"]), (409, "no_viva", "unida", 1, 600))
        c, r = self.pide(5, 10)
        self.assertEqual((c, r["estado"], r["motivo"], r["viva"]), (409, "no_viva", "quitada", None))
        sql("UPDATE {E}.personas SET __nc_deleted = TRUE WHERE id = 3")
        self.assertEqual(self.pide(3, 10)[0], 404)
        sql("INSERT INTO {E}.uniones_personas (estado, queda_id, sobra_id) VALUES ('en_curso', 1, 6), ('unida', 6, 1), ('deshecha', 6, 8)")
        self.assertEqual(self.pide(6, 10), (409, {"ok": False, "guardado": False, "estado": "en_union"}))
        self.assertEqual([self.pide(1, 10)[0], self.pide(8, 10)[0]], [200, 200])
        self.assertEqual((saldo(4), saldo(5), float(saldo(6)), saldo(3)), (100, 100, 75.5, 0))

    def test_K4_pedido_raro(self):
        nan, inf = float("nan"), float("inf")
        raros = [None, [], "x", 5, {}, {"id": 1}, {"credito": 5}, {"id": 1, "credito": 5, "nombre": "x"}, {"id": "1", "credito": 5},
                 {"id": True, "credito": 5}, {"id": 1.0, "credito": 5}, {"id": 0, "credito": 5}, {"id": -1, "credito": 5},
                 {"id": 2 ** 70, "credito": 5}]
        raros += [{"id": 1, "credito": v} for v in (None, True, "5", -0.01, -5, nan, inf, -inf, 10 ** 400, [5], {})]
        raros += [{"id": 1, "credito": 5, "antes": v} for v in (True, "500", nan, inf, 10 ** 400, [500])]
        for pedido in raros:
            c, r = pn.credito(pedido)
            self.assertEqual((c, r["guardado"]), (400, False), str(pedido)[:80])
        self.assertEqual(saldo(1), 500)


class FallasTest(_Base):
    def cortado(self, modo, valor=900):
        relevo = Relevo(modo)
        self.addCleanup(relevo.parar)
        with mock.patch.dict(os.environ, {"DATABASE_URL": relevo.url}):
            c, r = self.pide(1, valor, antes=500)
        self.assertEqual(relevo.cortes, 1)
        return c, r

    def test_F1_caida_cortada_antes_y_bloqueada(self):
        for url in (pg_prueba.URL_CAIDA, ""):
            with mock.patch.dict(os.environ, {"DATABASE_URL": url}):
                c, r = self.pide(1, 900)
            self.assertEqual((c, r["guardado"]), (503, False))
        c, r = self.cortado("update")
        self.assertEqual((c, r["guardado"]), (503, False))
        import psycopg
        with psycopg.connect(pg_prueba.url()) as otro, mock.patch.object(pn, "TOPE_FILA_S", 1):
            otro.execute('SELECT 1 FROM "%s"."personas" WHERE id = 1 FOR UPDATE' % base.PG_ESQUEMA)
            c, r = self.pide(1, 900)
            otro.rollback()
        self.assertEqual((c, r["guardado"]), (503, False))
        self.assertIn("LockNotAvailable", r["error"])                 # lo corta el tope de la fila, antes que el de la orden
        for candado in (personas._UNION_LOCK, personas._FICHA_TELEFONO_LOCK, personas._candado_de_ficha(1)):
            with candado, mock.patch.object(pn, "TOPE_CANDADOS_S", 0.2):
                c, r = self.pide(1, 900)
            self.assertEqual((c, r["guardado"]), (503, False))
        self.assertEqual(saldo(1), 500)
        self.assertEqual(self.pide(1, 900, antes=500)[0], 200)        # los candados quedaron libres

    def test_F2_cortada_al_guardar(self):
        c, r = self.cortado("antes")
        self.assertEqual((c, r["guardado"], saldo(1)), (503, False, 500))
        self.assertNotIn("sin_confirmar", r)
        c, r = self.cortado("ciego")
        self.assertEqual((c, r["guardado"], r["sin_confirmar"], saldo(1)), (503, None, True, 500))
        c, r = self.cortado("despues")
        self.assertEqual((c, r, saldo(1)), (200, {"ok": True, "guardado": True, "id": 1, "credito": 900}, 900))
        c, r = self.pide(1, 900, antes=500)                           # el mismo pedido repetido tras un corte
        self.assertEqual((c, r["estado"], r["credito"]), (409, "conflicto", 900))


class DosALaVezTest(_Base):
    def test_D1_veinte_a_la_vez(self):
        salidas = []
        hilos = [threading.Thread(target=lambda i=i: salidas.append(self.pide(1, 600 + i % 2, antes=500))) for i in range(20)]
        [h.start() for h in hilos]
        [h.join(60) for h in hilos]
        self.assertEqual(sorted(c for c, _ in salidas), [200] + [409] * 19)
        quedo = saldo(1)
        self.assertEqual({r["credito"] for _, r in salidas}, {int(quedo)})


class ConLoDeVerdadTest(unittest.TestCase):
    """La unión y la edición del portal de producción, con los dobles de la unión (`test_ficha_union_pg`) sobre el mismo Postgres."""

    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())

    def _pausa(self, nombre, modulo=None):
        dentro, sigue = threading.Event(), threading.Event()
        modulo = modulo or personas
        original = getattr(modulo, nombre)

        def pausado(*a, **k):
            if not dentro.is_set():
                dentro.set()
                sigue.wait(30)
            return original(*a, **k)
        return dentro, sigue, mock.patch.object(modulo, nombre, pausado)

    def _hilo(self, f, *a):
        salida = []
        h = threading.Thread(target=lambda: salida.append(f(*a)))
        h.start()
        return h, salida

    def test_D2_el_pedido_entra_mientras_la_union_esta_en_medio(self):
        with u.corrida():
            dentro, sigue, parche = self._pausa("_union_marcar")          # planeada y apuntada, sin marcar todavía
            with parche:
                hu, su = self._hilo(u.unir)
                self.assertTrue(dentro.wait(30))
                hc, sc = self._hilo(pn.credito, {"id": u.OTRA, "credito": 300})
                hc.join(1)
                self.assertTrue(hc.is_alive(), sc)
                sigue.set()
                hu.join(60)
                hc.join(60)
            self.assertEqual(su[0][0], 200, su)
            self.assertEqual((sc[0][0], sc[0][1]["estado"], sc[0][1]["motivo"], sc[0][1]["viva"]["Id"]),
                             (409, "no_viva", "unida", u.FICHA))
            self.assertIn(saldo(u.OTRA), (None, 0))

    def test_D2_la_union_entra_mientras_se_apunta_el_saldo(self):
        with u.corrida():
            dentro, sigue, parche = self._pausa("_actualizar", pn)
            with parche:
                hc, sc = self._hilo(pn.credito, {"id": u.OTRA, "credito": 300})
                self.assertTrue(dentro.wait(30))
                hu, su = self._hilo(u.unir)
                hu.join(1)
                self.assertTrue(hu.is_alive(), su)
                sigue.set()
                hc.join(60)
                hu.join(60)
            self.assertEqual(sc[0][0], 200, sc)
            self.assertEqual(su[0][0], 200, su)
            self.assertEqual(su[0][1]["queda"], u.OTRA, su)               # la unión planeó viendo el saldo
            self.assertEqual(saldo(u.OTRA), 300)

    def test_D2_edicion_del_portal_a_la_vez(self):
        with u.corrida():
            antes_notas = saldo(u.FICHA, "notas")[0] or ""
            editar = lambda: pe.responder("editar", "/api/personas/%d" % u.FICHA, (str(u.FICHA),),
                                          json.dumps({"id": u.FICHA, "cambios": {"notas": "nota del portal"}, "base": {"notas": antes_notas}}).encode(), u.QUIEN)
            hilos = [self._hilo(editar) for _ in range(5)] + [self._hilo(pn.credito, {"id": u.FICHA, "credito": 450 + i})
                                                              for i in range(15)]
            [h.join(60) for h, _ in hilos]
            self.assertEqual([s[0][0] for _, s in hilos], [200] * 20, [s for _, s in hilos])
            self.assertIn(saldo(u.FICHA), range(450, 465))
            self.assertEqual(saldo(u.FICHA, "notas"), ("nota del portal",))


class RutaTest(unittest.TestCase):
    LLAVE_BUENA, LLAVE_MEMORIA = "llave-de-escritura-de-prueba", "llave-de-memoria-de-prueba"
    RUTA = "/api/servicio/personas/natalia/credito"

    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.parche = mock.patch.dict(os.environ, {"DATABASE_URL": pg_prueba.url()})
        cls.parche.start()
        pg_prueba.FichasPG().reiniciar([dict(f) for f in FICHAS])
        pg_prueba.TablaPropiaPG("uniones_personas", DDL_UNIONES, {}).reiniciar([])
        cls.procesos = []
        cls.puerto = ne._arrancar(cls, cls.LLAVE_BUENA, cls.LLAVE_MEMORIA)

    @classmethod
    def tearDownClass(cls):
        for p in cls.procesos:
            p.terminate()
            p.wait(30)
        cls.parche.stop()

    def _post(self, puerto, crudo, llave):
        import urllib.error
        import urllib.request
        cab = {"Content-Type": "application/json"}
        if llave is not None:
            cab[pn.CABECERA_LLAVE] = llave
        try:
            r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, self.RUTA), crudo, cab), timeout=30)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_R1_la_llave_y_el_cuerpo(self):
        crudo = json.dumps({"id": 1, "credito": 777}).encode()
        for llave in (None, "", "otra", self.LLAVE_MEMORIA, "lectura-de-prueba", "registro-de-prueba"):
            self.assertEqual(self._post(self.puerto, crudo, llave)[0], 401, llave)
        for llave in (None, "", self.LLAVE_BUENA):
            self.assertEqual(self._post(self.puerto_vacio, crudo, llave)[0], 401)
        for malo in (b"", b"no es json", b"\xff\xfe", b'{"id": 1, "credito": NaN}', b'{"id": 1, "credito": 1e999}'):
            c, r = self._post(self.puerto, malo, self.LLAVE_BUENA)
            self.assertEqual((c, r["guardado"]), (400, False), malo)
        self.assertEqual(saldo(1), 500)
        self.assertEqual(self._post(self.puerto, crudo, self.LLAVE_BUENA),
                         (200, {"ok": True, "guardado": True, "id": 1, "credito": 777}))
        self.assertEqual(saldo(1), 777)


if __name__ == "__main__":
    unittest.main()
