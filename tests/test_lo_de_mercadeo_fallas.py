# -*- coding: utf-8 -*-
"""LAS CUATRO FALLAS de lo que Mercadeo y Compras le piden a Personas (solo lectura: nada puede quedar guardado).

  M1  Postgres no contesta: cada ruta lo dice (502, o `falla` verdadero en permisos); ninguna da una lista vacía.
  M2  La conexión con Postgres se muere a mitad de la respuesta: lo mismo; el pedido siguiente, con la red buena, contesta bien.
  M3  Sesiones no contesta, corta, contesta 503 o tarda más que el tope: `con-actividad` dice `vieja`, la lista `actividad_vieja`;
      las filas salen con lo guardado, ninguna de menos. La audiencia no lleva bandera (es una lista, como en la App).
  M4  El mismo pedido 20 veces a la vez, y repetido tras uno cortado: la misma respuesta las 20.
  M5  Postgres lento (tabla bloqueada unos segundos): espera y contesta completo.
  M6  La puerta de Compras sin su llave puesta: cerrada (401) y sin leer.
"""
import errno
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import datos_lo_de_mercadeo as datos  # noqa: E402

PEDIDOS = (
    ("POST", datos.REGLAS, {"fichas": [1, 3], "identidades": ["DO.0000000000000001"]}, datos.lectura),
    ("POST", datos.PERMISOS, {"fichas": [1, 2, 6]}, datos.lectura),
    ("POST", datos.ACTIVIDAD, {}, datos.lectura),
    ("POST", datos.MERCADEO, {"accion": "lista", "q": {}}, datos.lectura),
    ("POST", datos.MERCADEO, {"accion": "audiencia", "busqueda": "", "tiene": []}, datos.lectura),
    ("GET", datos.PROVEEDORES, None, datos.compras),
    ("POST", datos.BUSCAR, {"q": "Ana", "limite": 12}, datos.registro),
)


class Proxy:
    """Un intermediario TCP delante de Postgres. `cortar`: a la respuesta de la primera consulta sobre `personas` manda la mitad
    y cierra la conexión."""

    def __init__(self, puerto_pg):
        self.puerto_pg = puerto_pg
        self.cortar = False
        self.cortes = 0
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
            marca = threading.Event()
            threading.Thread(target=self._ida, args=(cliente, servidor, marca), daemon=True).start()
            threading.Thread(target=self._vuelta, args=(servidor, cliente, marca), daemon=True).start()

    def _ida(self, cliente, servidor, marca):
        try:
            while True:
                d = cliente.recv(65536)
                if not d:
                    break
                if self.cortar and b"SELECT" in d and b"personas" in d and b"information_schema" not in d:
                    marca.set()
                servidor.sendall(d)
        except OSError:
            pass
        finally:
            servidor.close()

    def _vuelta(self, servidor, cliente, marca):
        try:
            while True:
                d = servidor.recv(65536)
                if not d:
                    break
                if marca.is_set():
                    self.cortes += 1
                    cliente.sendall(d[:len(d) // 2])
                    break
                cliente.sendall(d)
        except OSError:
            pass
        finally:
            try:
                cliente.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            cliente.close()

    def parar(self):
        self.escucha.close()


def _pedir(s, i, cuerpo=None, tope=60):
    metodo, ruta, c, cab = PEDIDOS[i]
    return datos.pedir(s.url, metodo, ruta, c, cab(), tope=tope)


class _Comun(unittest.TestCase):
    def _lo_dice(self, ruta, codigo, cuerpo):
        if ruta == datos.PERMISOS:
            self.assertEqual((codigo, cuerpo["falla"], set(cuerpo["permisos"].values())), (200, True, {"no_se_supo"}), cuerpo)
        else:
            self.assertEqual(codigo, 502, (ruta, cuerpo))
            self.assertIn("No se pudo leer", cuerpo["error"])
            self.assertFalse({"filas", "personas", "claves", "total"} & set(cuerpo), cuerpo)


class BaseCaida(_Comun):
    def test_M1_sin_postgres_cada_ruta_lo_dice(self):
        s = datos.Servidor({"DATABASE_URL": pg_prueba.URL_CAIDA})
        try:
            for i, (_, ruta, _, _) in enumerate(PEDIDOS):
                self._lo_dice(ruta, *_pedir(s, i))
        finally:
            s.parar()


class BaseCortada(_Comun):
    def test_M2_conexion_muerta_a_mitad(self):
        url = pg_prueba.url_tcp()
        puerto_pg = int(url.split("@127.0.0.1:")[1].split("/")[0])
        proxy = Proxy(puerto_pg)
        s = datos.Servidor({"DATABASE_URL": url.replace(":%d/" % puerto_pg, ":%d/" % proxy.puerto) + "&sslmode=disable&gssencmode=disable"})
        try:
            buenas = [_pedir(s, i) for i in range(len(PEDIDOS))]
            self.assertEqual([c for c, _ in buenas], [200] * len(PEDIDOS))
            for i, (_, ruta, _, _) in enumerate(PEDIDOS):
                proxy.cortar, antes = True, proxy.cortes
                time.sleep(0)
                codigo, cuerpo = _pedir(s, i)
                proxy.cortar = False
                if proxy.cortes == antes:
                    # La lista de Personas sale de su memoria de 30 s: no hubo consulta que cortar y contesta lo mismo de antes.
                    self.assertEqual((codigo, cuerpo), buenas[i], ruta)
                    continue
                self._lo_dice(ruta, codigo, cuerpo)
                self.assertEqual(_pedir(s, i), buenas[i], ruta + ": tras el corte no volvió a la respuesta buena")
            self.assertGreaterEqual(proxy.cortes, 4)
        finally:
            s.parar()
            proxy.parar()

    def test_M2b_cortada_antes_de_tener_la_lista_en_memoria(self):
        url = pg_prueba.url_tcp()
        puerto_pg = int(url.split("@127.0.0.1:")[1].split("/")[0])
        proxy = Proxy(puerto_pg)
        s = datos.Servidor({"DATABASE_URL": url.replace(":%d/" % puerto_pg, ":%d/" % proxy.puerto) + "&sslmode=disable&gssencmode=disable"})
        try:
            proxy.cortar = True
            for i in (2, 3, 4):
                self._lo_dice(PEDIDOS[i][1], *_pedir(s, i))
            proxy.cortar = False
            codigo, cuerpo = _pedir(s, 2)
            self.assertEqual((codigo, len(cuerpo["filas"])), (200, 6), cuerpo)
        finally:
            s.parar()
            proxy.parar()


class SesionesMal(_Comun):
    def _con(self, modo, pausa=1.0):
        s = datos.Servidor()
        try:
            if modo == "caida":
                s.duenos.stop()
            else:
                s.duenos.modo_asistencias, s.duenos.pausa = modo, pausa
            codigo, cuerpo = _pedir(s, 2)
            self.assertEqual((codigo, cuerpo["vieja"], len(cuerpo["filas"])), (200, True, 6), (modo, cuerpo))
            guardada = [f["publica"] for f in cuerpo["filas"] if f["publica"]["Id"] == 2][0]
            self.assertEqual(guardada["Visitas"], 7)
            codigo, cuerpo = _pedir(s, 3)
            self.assertEqual((codigo, cuerpo["actividad_vieja"], cuerpo["total"]), (200, True, 6), (modo, cuerpo))
            codigo, cuerpo = _pedir(s, 4)
            self.assertEqual((codigo, len(cuerpo)), (200, 6), (modo, cuerpo))
        finally:
            if modo == "caida":
                s.duenos.stop = lambda: None
            s.parar()

    def test_M3_caida(self):
        self._con("caida")

    def test_M3_503_y_cortada(self):
        self._con("503")
        self._con("cortada")

    def test_M3_lenta(self):
        self._con("lenta", pausa=11.0)


def _pedir_con_cola(s, i):
    """Con 20 conexiones de golpe, la cola de entrada de `ThreadingHTTPServer` (5, la de toda ruta del servidor) puede cortar alguna
    antes de atenderla. Esa se vuelve a pedir: es una lectura."""
    for _ in range(20):
        try:
            return _pedir(s, i)
        except OSError as e:
            causa = getattr(e, "reason", e)
            # reset, tubería rota o «argumento inválido» (macOS, al tocar un socket ya cortado)
            if getattr(causa, "errno", None) not in (errno.ECONNRESET, errno.EPIPE, errno.EINVAL):
                raise
            time.sleep(0.05)
    return _pedir(s, i)


def _cortar_como_quien_pide(s, i):
    """Manda el pedido y cierra sin esperar la respuesta."""
    metodo, ruta, cuerpo, cab = PEDIDOS[i]
    datos_ = b"" if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
    lineas = ["%s %s HTTP/1.1" % (metodo, ruta), "Host: 127.0.0.1", "Content-Length: %d" % len(datos_)]
    lineas += ["%s: %s" % kv for kv in cab().items()]
    with socket.create_connection(("127.0.0.1", int(s.url.rsplit(":", 1)[1])), timeout=10) as c:
        c.sendall(("\r\n".join(lineas) + "\r\n\r\n").encode("latin-1") + datos_)


class DosALaVez(_Comun):
    def test_M4_veinte_a_la_vez(self):
        s = datos.Servidor()
        try:
            for i, (_, ruta, _, _) in enumerate(PEDIDOS):
                with ThreadPoolExecutor(20) as hilos:
                    salidas = list(hilos.map(lambda _n, i=i: _pedir_con_cola(s, i), range(20)))
                self.assertEqual(salidas[0][0], 200, ruta)
                self.assertEqual([x for x in salidas if x != salidas[0]], [], ruta)
                _cortar_como_quien_pide(s, i)
                self.assertEqual(_pedir(s, i), salidas[0], ruta + ": repetido tras el corte")
        finally:
            s.parar()


class BaseLenta(_Comun):
    def test_M5_tabla_bloqueada(self):
        s = datos.Servidor()
        try:
            import psycopg
            listo = threading.Event()

            def bloquear():
                with psycopg.connect(pg_prueba.url()) as c, c.cursor() as cur:
                    cur.execute('LOCK TABLE "%s".personas IN ACCESS EXCLUSIVE MODE' % pg_prueba.ESQUEMA)
                    listo.set()
                    time.sleep(3)

            hilo = threading.Thread(target=bloquear)
            hilo.start()
            listo.wait(10)
            antes = time.monotonic()
            codigo, cuerpo = _pedir(s, 5)
            self.assertGreater(time.monotonic() - antes, 2.0)
            hilo.join()
            self.assertEqual((codigo, cuerpo["total"]), (200, 3), cuerpo)
        finally:
            s.parar()


class ComprasSinLlave(_Comun):
    def test_M6_variable_vacia_cerrada_y_sin_leer(self):
        s = datos.Servidor({"COMPRAS_LLAVE_SERVICIO": "", "DATABASE_URL": pg_prueba.URL_CAIDA})
        try:
            for cab in (datos.compras(), datos.compras(llave=""), {}):
                codigo, cuerpo = datos.pedir(s.url, "GET", datos.PROVEEDORES, None, cab)
                self.assertEqual((codigo, cuerpo), (401, {"error": "llave de servicio inválida"}))
        finally:
            s.parar()


if __name__ == "__main__":
    unittest.main()
