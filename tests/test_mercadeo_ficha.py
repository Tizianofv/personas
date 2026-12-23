# -*- coding: utf-8 -*-
"""Lo que el programa Mercadeo pide por ficha: `POST /api/servicio/personas/mercadeo/ficha/{baja,quitar-baja,foto}`, contra Postgres de
verdad (`pg_prueba`). Datos inventados. Corre el código de producción; los cortes se hacen con un relevo TCP entre Personas y Postgres.

  R1  la llave es MERCADEO_ENVIOS_PERSONAS_LLAVE: sin ella, con la de cualquier otro grupo (la de Natalia incluida) o con la variable vacía,
      401; sin quién, 400. Nada escrito.
  R1b esa llave no abre ninguna otra ruta del servidor, y la de Natalia sigue abriendo sus dos rutas.
  R2  pedido raro: 400 y nada escrito (`quien`, `nota`, `valor` de más; ficha que no es un número; canal o día malos).
  R3  la baja queda con quién, cuándo, «desde Mercadeo», canal y día; repetida, `ya_estaba` sin renglón nuevo. Alcanza a las fichas unidas.
  R4  la baja que anotó Natalia no se quita sin `confirmo` y `visto`: 409 que dice quién y desde cuándo, sin escribir; confirmada queda
      «sin preguntar» con quién la quitó, y la historia sigue.
  R5  quitar donde no hay baja: un «sí» o un «no» no se tocan (409); «sin preguntar» contesta `ya_estaba`. Un `visto` viejo no quita.
  R6  la foto: `si` y `no` con quién y «desde Mercadeo»; repetida no duplica; ficha que no existe, 404.
  R7  las fichas unidas: una baja en la que sobró se quita entera.
  F1  base caída, cortada antes de guardar y cortada justo después: nunca «anotado»; repetir deja un solo renglón.
  F2  20 a la vez: un renglón (baja, quitar y foto).
  F3  lenta (la tabla bloqueada): quien llama se cansa; al soltar queda guardado una vez y repetir contesta `ya_estaba`.
"""
import json
import os
import socket
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import base  # noqa: E402
import personas  # noqa: E402
import personas_mercadeo as pm  # noqa: E402
import servidor  # noqa: E402
import test_natalia_credito as nc  # noqa: E402  (el relevo que corta)
import test_buscar_finanzas as fin  # noqa: E402  (las llaves y rutas salidas del código)
import test_llave_finanzas_creditos as todas  # noqa: E402

LLAVE = "llave-de-mercadeo-de-prueba"
DE_NATALIA = "llave-de-natalia-de-prueba"
QUIEN = "Rosa Peña"
FICHAS = [{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001"}, {"Id": 2, "nombre": "Beto Prueba", "telefono": "8095550002"},
          {"Id": 3, "nombre": "Ana P.", "telefono": "8095550001", "unida_a": 1}]


def preparar():
    pg_prueba.FichasPG().reiniciar([dict(f) for f in FICHAS])
    pg_prueba.TablaPropiaPG("personas_anotaciones", ", ".join(
        '"%s" %s' % (c, "bigint" if c == "ficha_id" else "text") for c in personas.ANOTACIONES_COLUMNAS), {}).reiniciar([])


def sql(orden, datos=()):
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute(orden.replace("{T}", '"%s"."personas_anotaciones"' % base.PG_ESQUEMA), datos)
        return cur.fetchall() if cur.description else None


def renglones():
    return sql("SELECT ficha_id, clase, valor, canal, dicho_el, quien, nota, cuando FROM {T} ORDER BY id")


def de_natalia(ficha, valor="baja"):
    codigo, r = personas.anotar_permiso_sin_visto(ficha, {"valor": valor, "canal": "whatsapp", "dicho_el": "2026-01-05"}, "Natalia")
    assert codigo == 200, r


class _Base(unittest.TestCase):
    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        parche = mock.patch.dict(os.environ, {"DATABASE_URL": pg_prueba.url()})
        parche.start()
        self.addCleanup(parche.stop)
        preparar()


class Puerta(_Base):
    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        import subprocess
        import time
        cls.procesos, cls.puertos = [], []
        # cada llave que el programa lee, con un valor distinto: la de Mercadeo por ficha es solo la de envíos
        cls.otras = {v: "valor-de-%s" % v for v in fin.variables_de_llave() + ["COMPRAS_LLAVE_SERVICIO"]}
        cls.otras["PERSONAS_MERCADEO_LLAVE"] = DE_NATALIA
        for llave in (LLAVE, ""):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                puerto = s.getsockname()[1]
            entorno = pg_prueba.con_url(dict(cls.otras, **{"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
                                                           "PYTHONIOENCODING": "utf-8", "HOST": "127.0.0.1", "PORT": str(puerto),
                                                           "MERCADEO_ENVIOS_PERSONAS_LLAVE": llave}))
            p = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            cls.procesos.append(p)
            for _ in range(200):
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
                    break
                except OSError:
                    time.sleep(0.05)
            cls.puertos.append(puerto)

    @classmethod
    def tearDownClass(cls):
        for p in cls.procesos:
            p.terminate()
            p.wait(30)

    def post(self, ruta, cuerpo, llave=LLAVE, quien=QUIEN, puerto=0, cabecera="X-Personas-Mercadeo-Llave"):
        cab = {"Content-Type": "application/json"}
        if llave is not None:
            cab[cabecera] = llave
        if quien is not None:
            cab["X-Personas-Mercadeo-Quien"] = quien.encode("utf-8").decode("latin-1")
        crudo = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
        pedido = urllib.request.Request("http://127.0.0.1:%d/api/servicio/personas/mercadeo/ficha/%s" % (self.puertos[puerto], ruta), crudo, cab)
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    RUTAS = (("baja", {"ficha": 1}), ("quitar-baja", {"ficha": 1}), ("foto", {"ficha": 1, "valor": "si"}))

    def test_R1_llave_y_quien(self):
        malas = [None, "", "otra", LLAVE + "x"] + sorted(self.otras.values())
        self.assertIn(DE_NATALIA, malas)
        self.assertGreaterEqual(len(malas), 15)
        cabeceras = fin.cabeceras_de_llave()
        for ruta, cuerpo in self.RUTAS:
            for llave in malas:
                self.assertEqual(self.post(ruta, cuerpo, llave=llave)[0], 401, (ruta, llave))
            for cabecera in cabeceras:
                if cabecera != "X-Personas-Mercadeo-Llave":
                    self.assertEqual(self.post(ruta, cuerpo, cabecera=cabecera)[0], 401, (ruta, cabecera))
            for llave in (None, "", LLAVE, DE_NATALIA):
                self.assertEqual(self.post(ruta, cuerpo, llave=llave, puerto=1)[0], 401, (ruta, llave))
            for quien in (None, "", "   "):
                self.assertEqual(self.post(ruta, cuerpo, quien=quien)[0], 400, (ruta, quien))
        self.assertEqual(renglones(), [])

    def test_R1b_la_llave_de_envios_no_abre_nada_mas(self):
        cabeceras = {c: LLAVE for c in fin.cabeceras_de_llave()}
        cabeceras.update({"Authorization": "Bearer " + LLAVE, "X-Personas-Ui": "1", "X-Personas-Portal-Quien": "alguien",
                          "X-Personas-Portal-Tipo": "A", "X-Personas-Cuenta-Quien": "alguien", "X-Personas-Natalia-Quien": "alguien",
                          "X-Personas-Mercadeo-Quien": "alguien"})
        nuevas = {("POST", r) for r in servidor.MERCADEO_FICHA_RUTAS}
        rutas = [r for r in todas.rutas_con_llave() + [("POST", todas.RUTA)] if r not in nuevas]
        self.assertGreaterEqual(len(rutas), 70)
        abiertas = [(v, r, c) for v, r in rutas
                    for c in [todas._crudo(self.puertos[0], v, r, cabeceras, {"q": "prueba", "ids": [1], "fila": 1})[0]] if c != 401]
        self.assertEqual(abiertas, [])
        for ruta in servidor.MERCADEO_RUTAS:        # las de Natalia: abren con su llave como antes (400 por el pedido vacío, no 401)
            self.assertEqual(todas._crudo(self.puertos[0], "POST", ruta, {"X-Personas-Mercadeo-Llave": DE_NATALIA})[0], 400, ruta)
        self.assertEqual(renglones(), [])

    def test_R2_pedidos_raros(self):
        malos = [("baja", c) for c in (b"", b"no es json", [], {}, {"ficha": "1"}, {"ficha": True}, {"ficha": 0}, {"ficha": 1.0},
                                       {"ficha": 1, "quien": "X"}, {"ficha": 1, "nota": "x"}, {"ficha": 1, "valor": "si"},
                                       {"ficha": 1, "confirmo": True}, {"ficha": 1, "canal": "paloma"}, {"ficha": 1, "dicho_el": "ayer"},
                                       {"ficha": 1, "dicho_el": "2999-01-01"})]
        malos += [("quitar-baja", c) for c in ({"ficha": 1, "confirmo": "false"}, {"ficha": 1, "confirmo": 1}, {"ficha": 1, "confirmo": True},
                                               {"ficha": 1, "confirmo": True, "visto": "4"}, {"ficha": 1, "valor": "si"})]
        malos += [("foto", c) for c in ({"ficha": 1}, {"ficha": 1, "valor": "baja"}, {"ficha": 1, "valor": True}, {"ficha": 1, "valor": "si", "quien": "X"})]
        for ruta, cuerpo in malos:
            codigo, r = self.post(ruta, cuerpo)
            self.assertEqual((codigo, r["estado"]), (400, "pedido_malo"), (ruta, cuerpo, r))
        self.assertEqual(renglones(), [])

    def test_R3_la_baja_queda_firmada_y_no_se_duplica(self):
        codigo, r = self.post("baja", {"ficha": 2, "canal": "telefono", "dicho_el": "2026-02-01"})
        self.assertEqual((codigo, r["estado"], r["mercadeo"]["permiso"], r["mercadeo"]["quien"]), (200, "anotado", "baja", QUIEN), r)
        (fila,), = [renglones()]
        self.assertEqual(fila[:7], (2, "permiso", "baja", "telefono", "2026-02-01", QUIEN, "Anotado desde Mercadeo"))
        self.assertRegex(fila[7], r"^\d{4}-\d\d-\d\d")
        codigo, r = self.post("baja", {"ficha": 2})
        self.assertEqual((codigo, r["estado"]), (200, "ya_estaba"), r)
        self.assertEqual(len(renglones()), 1)

    def test_R3b_la_baja_tapa_un_si_y_alcanza_a_las_unidas(self):
        de_natalia(1, "si")
        antes = len(renglones())
        codigo, r = self.post("baja", {"ficha": 3})
        self.assertEqual((codigo, r["estado"], r["mercadeo"]["permiso"]), (200, "anotado", "baja"), r)
        self.assertEqual(sorted(f[0] for f in renglones()[antes:] if f[2] == "baja"), [1, 3])

    def test_R4_la_baja_del_cliente_no_se_quita_callada(self):
        de_natalia(2)
        antes = renglones()
        codigo, r = self.post("quitar-baja", {"ficha": 2})
        self.assertEqual((codigo, r["estado"]), (409, "pide_confirmar"), r)
        m = r["mercadeo"]
        self.assertEqual((m["quien"], m["canal"], m["desde"], m["permiso"]), ("Natalia", "whatsapp", "2026-01-05", "baja"))
        self.assertEqual(self.post("quitar-baja", {"ficha": 2, "confirmo": False})[1]["estado"], "pide_confirmar")
        self.assertEqual(renglones(), antes)
        codigo, r = self.post("quitar-baja", {"ficha": 2, "confirmo": True, "visto": m["renglon_visto"]})
        self.assertEqual((codigo, r["estado"], r["mercadeo"]["permiso"]), (200, "anotado", "sin_preguntar"), r)
        self.assertEqual(renglones()[:-1], antes)
        self.assertEqual(renglones()[-1][:7], (2, "permiso", "sin_preguntar", None, None, QUIEN, "Anotado desde Mercadeo"))
        codigo, r = self.post("quitar-baja", {"ficha": 2, "confirmo": True, "visto": m["renglon_visto"]})      # repetido tras un corte
        self.assertEqual((codigo, r["estado"]), (200, "ya_estaba"), r)
        self.assertEqual(len(renglones()), len(antes) + 1)

    def test_R5_quitar_sin_baja_no_toca_nada(self):
        codigo, r = self.post("quitar-baja", {"ficha": 2})
        self.assertEqual((codigo, r["estado"]), (200, "ya_estaba"), r)
        for valor in ("si", "no"):
            de_natalia(2, valor)
            antes = renglones()
            for cuerpo in ({"ficha": 2}, {"ficha": 2, "confirmo": True, "visto": r.get("mercadeo", {}).get("renglon_visto")}):
                codigo, resp = self.post("quitar-baja", cuerpo)
                self.assertEqual((codigo, resp["estado"]), (409, "no_hay_baja"), (valor, resp))
            self.assertEqual(renglones(), antes)

    def test_R5b_un_visto_viejo_no_quita(self):
        de_natalia(2)
        viejo = self.post("quitar-baja", {"ficha": 2})[1]["mercadeo"]["renglon_visto"]
        personas.anotar_permiso(2, {"valor": "si", "visto": viejo, "confirmo": True}, "Otra")
        de_natalia(2)
        antes = renglones()
        codigo, r = self.post("quitar-baja", {"ficha": 2, "confirmo": True, "visto": viejo})
        self.assertEqual((codigo, r["estado"]), (409, "cambio"), r)
        self.assertEqual(renglones(), antes)

    def test_R6_la_foto(self):
        codigo, r = self.post("foto", {"ficha": 2, "valor": "si"})
        self.assertEqual((codigo, r["estado"], r["mercadeo"]["foto"]["valor"], r["mercadeo"]["permiso"]), (200, "anotado", "si", "sin_preguntar"), r)
        self.assertEqual(renglones()[-1][:7], (2, "foto", "si", None, None, QUIEN, "Anotado desde Mercadeo"))
        self.assertEqual(self.post("foto", {"ficha": 2, "valor": "si"})[1]["estado"], "ya_estaba")
        self.assertEqual(self.post("foto", {"ficha": 2, "valor": "no"})[1]["mercadeo"]["foto"]["valor"], "no")
        self.assertEqual(len(renglones()), 2)
        for ruta, cuerpo in (("baja", {"ficha": 99}), ("quitar-baja", {"ficha": 99}), ("foto", {"ficha": 99, "valor": "si"})):
            codigo, r = self.post(ruta, cuerpo)
            self.assertEqual((codigo, r["estado"]), (404, "no_existe"), (ruta, r))
        self.assertEqual(len(renglones()), 2)

    def test_R7_unidas(self):
        de_natalia(3)                                   # anota en las dos fichas del grupo
        visto = self.post("quitar-baja", {"ficha": 1})[1]["mercadeo"]["renglon_visto"]
        codigo, r = self.post("quitar-baja", {"ficha": 1, "confirmo": True, "visto": visto})
        self.assertEqual((codigo, r["estado"]), (200, "anotado"), r)
        filas = sql("SELECT ficha_id, clase, valor, id FROM {T} ORDER BY id")
        for ficha in (1, 3):
            self.assertEqual(personas.anotaciones_estado({ficha}, [{"Id": i, "ficha_id": f, "clase": c, "valor": v} for f, c, v, i in filas])["permiso"],
                             "sin_preguntar", ficha)


class Fallas(_Base):
    def pedidos(self):
        return (("baja", lambda: pm.baja_de_ficha({"ficha": 2}, QUIEN), "permiso"),
                ("foto", lambda: pm.foto_de_ficha({"ficha": 2, "valor": "si"}, QUIEN), "foto"),
                ("quitar", lambda: pm.quitar_baja_de_ficha({"ficha": 2, "confirmo": True, "visto": 1}, QUIEN), "permiso"))

    def partir(self, nombre):
        preparar()
        if nombre == "quitar":
            de_natalia(2)
            sql("SELECT setval(pg_get_serial_sequence(%s, 'id'), 1)", ('"%s"."personas_anotaciones"' % base.PG_ESQUEMA,))
        return len(renglones())

    def test_F1_caida(self):
        for nombre, pedir, _ in self.pedidos():
            antes = self.partir(nombre)
            with mock.patch.dict(os.environ, {"DATABASE_URL": pg_prueba.URL_CAIDA}):
                codigo, r = pedir()
            self.assertEqual((codigo, r["ok"], r["estado"]), (502, False, "no_se_pudo_saber"), (nombre, r))
            self.assertEqual(len(renglones()), antes)

    def test_F1_cortada_antes_y_despues_de_guardar(self):
        for nombre, pedir, _ in self.pedidos():
            for modo, quedan in (("antes", 0), ("despues", 1)):
                antes = self.partir(nombre)
                relevo = nc.Relevo(modo)
                try:
                    with mock.patch.dict(os.environ, {"DATABASE_URL": relevo.url}):
                        codigo, r = pedir()
                finally:
                    relevo.parar()
                self.assertEqual((relevo.cortes, codigo, r["ok"], r["estado"]), (1, 502, False, "sin_confirmar"), (nombre, modo, r))
                self.assertEqual(len(renglones()), antes + quedan, (nombre, modo))
                codigo, r = pedir()                     # repetir lo mismo
                self.assertEqual((codigo, r["estado"]), (200, "anotado" if not quedan else "ya_estaba"), (nombre, modo, r))
                self.assertEqual(len(renglones()), antes + 1, (nombre, modo))

    def test_F2_veinte_a_la_vez(self):
        for nombre, pedir, _ in self.pedidos():
            antes = self.partir(nombre)
            salidas = []
            hilos = [threading.Thread(target=lambda: salidas.append(pedir())) for _ in range(20)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join(120)
            self.assertEqual(sorted(r["estado"] for _, r in salidas), ["anotado"] + ["ya_estaba"] * 19, (nombre, salidas[:2]))
            self.assertEqual(len(renglones()), antes + 1, nombre)

    def test_F3_lenta(self):
        import psycopg
        for nombre, pedir, _ in self.pedidos():
            antes = self.partir(nombre)
            salidas = []
            with psycopg.connect(pg_prueba.url()) as candado, candado.cursor() as cur:
                cur.execute('LOCK TABLE "%s"."personas_anotaciones" IN EXCLUSIVE MODE' % base.PG_ESQUEMA)
                hilo = threading.Thread(target=lambda: salidas.append(pedir()))
                hilo.start()
                hilo.join(1.5)                          # quien llama se cansa aquí
                self.assertTrue(hilo.is_alive(), nombre)
                self.assertEqual(salidas, [])
            hilo.join(60)
            self.assertEqual((salidas[0][0], salidas[0][1]["estado"]), (200, "anotado"), nombre)
            self.assertEqual(pedir()[1]["estado"], "ya_estaba", nombre)
            self.assertEqual(len(renglones()), antes + 1, nombre)


if __name__ == "__main__":
    unittest.main()
