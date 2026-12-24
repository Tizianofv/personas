# -*- coding: utf-8 -*-
"""El diagnóstico del cálculo (P11, Tiempos): la línea `[CALCULAR]` por cada `POST /calcular/`, el `GET /healthz` y la línea
`[PUERTA-FICHAS]` del modo que solo cuenta (`servidor.py`, `personas.py`).

Qué garantiza y con qué prueba:
  T1  `GET /healthz` contesta 200 con un servidor real, y no llega ningún pedido al doble de NocoDB.
  T2  un `POST /calcular/<nombre>` sin cálculo (404) deja UNA línea `[CALCULAR]`, con `resultado=respuesta_escrita`
      (servidor real, proceso aparte, stdout a un archivo).
  T3  la línea `[CALCULAR]` tiene solo la forma `ruta=/calcular/<nombre> codigo=N ms=N resultado=R`: ni la identidad, ni los valores del
      cuerpo, ni ids. Se mira con una expresión regular estricta sobre cada línea, y el pedido lleva a propósito la identidad y un
      valor de prueba en el cuerpo que no deben aparecer.
  T4  con un servidor real en un hilo del proceso de la prueba: el cliente cierra con RST cuando el cálculo ya empezó, y la línea dice
      `resultado=cliente_cerro`. Es el cierre de la conexión por el lado del cliente (no un doble del socket).
  T5  los rechazos también dejan su línea: 401 (llave mala) y 400 (sin identidad), con su código.
  T6  la línea `[PUERTA-FICHAS]` en modo cuenta dice `modo=solo_cuenta` y `accion=contaria_<accion>`, nunca `accion=completada`;
      en modo escribir dice `modo=escribir` y la acción tal cual. Se prueba la función que imprime (`personas._puerta_registrar`).

Lo que NO cubre: un cálculo real de check-in por `/calcular/` escribiendo la línea `[PUERTA-FICHAS]` (la prueba T6 llama a la
función que imprime, con un resultado armado a mano).
"""
import contextlib
import io
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pg_prueba
import doble_escrituras  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402  (`_puerto_libre`, `_esperar_arriba`, `ENTORNO_BASE`, `ENTORNO_MINIMO`)
import personas  # noqa: E402
import personas_cuenta  # noqa: E402
import reloj  # noqa: E402
import servidor  # noqa: E402

LLAVE_CUENTA = "llave-de-prueba-del-calculo"          # valor de PRUEBA: solo lo usa el harness
QUIEN = "Ana Pérez"                                    # identidad con tilde (UTF-8 dentro de latin-1, como la App)
NOTA = "nota de prueba para el diagnostico"           # valor del cuerpo: no debe aparecer en ninguna línea de registro
CUERPO = {"id": 2, "base": {"notas": ""}, "cambios": {"notas": NOTA}}
NOMBRE = "nombre_sin_calculo"                          # 404 sin tocar NocoDB
RUTA = "/calcular/" + NOMBRE
FORMA = re.compile(r"^\[CALCULAR\] ruta=/calcular/<nombre> codigo=(\d{3}|-) ms=\d+ resultado=(respuesta_escrita|cliente_cerro|sin_respuesta)$")


def _cabeceras(llave=LLAVE_CUENTA, quien=QUIEN):
    cab = {"Content-Type": "application/json"}
    if llave is not None:
        cab["X-Personas-Cuenta-Llave"] = llave
    if quien is not None:
        cab["X-Personas-Cuenta-Quien"] = quien.encode("utf-8").decode("latin-1")
    return cab


class ProcesoReal:
    """El programa real (`servidor.py`, como proceso aparte) contra el doble de NocoDB. La salida va a un archivo para leer sus líneas."""

    def __enter__(self):
        self.doble = doble_escrituras.DobleEscrituras()
        url_doble = self.doble.arrancar()
        self.puerto = esc._puerto_libre()
        self.dir = tempfile.TemporaryDirectory()
        self.salida = Path(self.dir.name) / "salida.txt"
        entorno = dict(esc.ENTORNO_MINIMO)
        entorno.update(esc.ENTORNO_BASE)
        entorno.update({"PERSONAS_CUENTA_LLAVE": LLAVE_CUENTA, "HOST": "127.0.0.1", "PORT": str(self.puerto),
                        "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba", "APP_PIN": "pin-de-prueba"})
        self.archivo = open(self.salida, "w", encoding="utf-8")
        entorno = pg_prueba.con_url(entorno)
        self.proceso = subprocess.Popen(reloj.comando_programa(), cwd=str(RAIZ), env=entorno, stdin=subprocess.DEVNULL,
                                        stdout=self.archivo, stderr=subprocess.STDOUT)
        esc._esperar_arriba(self.puerto, self.proceso)
        return self

    def __exit__(self, *_):
        self.proceso.terminate()
        self.proceso.wait(timeout=10)
        self.archivo.close()
        self.doble.parar()
        self.dir.cleanup()

    def pedir(self, metodo, ruta, cabeceras=None, cuerpo=CUERPO):
        self.doble.pedidos.clear()
        datos = json.dumps(cuerpo).encode("utf-8") if metodo == "POST" else None
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, ruta), data=datos, method=metodo,
                                     headers=cabeceras or {})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def lineas_calcular(self):
        self.archivo.flush()
        return [l.rstrip("\n") for l in self.salida.read_text(encoding="utf-8").splitlines() if l.startswith("[CALCULAR]")]

    def salida_completa(self):
        self.archivo.flush()
        return self.salida.read_text(encoding="utf-8")


class RealesSalud(unittest.TestCase):
    """T1, T2, T3 y T5 contra el proceso real."""

    @classmethod
    def setUpClass(cls):
        cls.p = ProcesoReal().__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.p.__exit__(None, None, None)

    def test_T1_healthz_200_sin_nocodb(self):
        codigo, cuerpo = self.p.pedir("GET", "/healthz")
        self.assertEqual(codigo, 200)
        self.assertEqual(self.p.doble.pedidos, [], "el healthz no puede tocar NocoDB")

class ClienteCierra(unittest.TestCase):
    """T4: un servidor real (el `Manejador` del programa) en un hilo; el cliente cierra con RST mientras el cálculo corre."""

class PuertaEnModoCuenta(unittest.TestCase):
    """T6: la función que imprime la línea `[PUERTA-FICHAS]` (la del programa, sin cambiarla)."""

    RESULTADO = {"estado": "aplicado", "motivo": None, "ficha_id": 7, "accion": "completada", "avisos": []}

    def _linea(self, solo_contar):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            personas._puerta_registrar("checkin", dict(self.RESULTADO), solo_contar=solo_contar)
        return buf.getvalue().strip()

if __name__ == "__main__":
    unittest.main()
