# -*- coding: utf-8 -*-
"""P5 (`disenos/cerrar-nocodb`): las cuatro fallas del enlace persona↔sesión en el puente de Postgres, con la base de verdad.
  F1  caída: la base no contesta desde el principio. Nada se escribe; se dice 503 y no cuenta como mandado.
  F2  cortada: la conexión se corta justo después del INSERT, antes del COMMIT (intermediario del banco, `corte_tras_commit`).
      El programa dice 503 (no sabe si quedó: cuenta como mandado) y el puente queda como Postgres lo dejó (la fila sí quedó guardada).
  F3  dos a la vez: ver `test_union_enlace_sesiones.test_E5_dos_a_la_vez_deja_una_fila`.
  F4  lenta: la base contesta más tarde que el tope de conexión (intermediario `tarda|12`, tope de 10 s). No llegó a escribirse: 503 y
      nada mandado.
Los cortes van por el intermediario del banco (`herramientas/banco/comun/intermediario.py`); se levanta y se para aquí mismo.
"""
import os
import socket
import subprocess
import shutil
import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import base  # noqa: E402
import pg_prueba  # noqa: E402
import test_calcular_grupo_f as f  # noqa: E402

BANCO = Path("/Users/controlroom/Documents/IA CDS/herramientas/banco/comun")
PERSONA_QUEDA, PERSONA_SOBRA, SESION = 11, 12, 3


def _puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Intermediario:
    """El intermediario del banco entre esta prueba y el Postgres de prueba. Se levanta y se para aquí (lo lanzó esta prueba)."""

    def __init__(self, destino_url, carpeta):
        self.carpeta = Path(carpeta)
        self.modo = self.carpeta / "modo.txt"
        self.log = self.carpeta / "intermediario.log"
        self.puerto = _puerto_libre()
        destino = urllib.parse.urlparse(destino_url).port
        self.modo.write_text("pasa\n", encoding="utf-8")
        self.proc = subprocess.Popen(["/usr/bin/python3", str(BANCO / "intermediario.py"), str(self.puerto), str(destino),
                                      str(self.modo), str(self.log)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", self.puerto), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        self.url = urllib.parse.urlparse(destino_url)._replace(netloc="postgres@127.0.0.1:%d" % self.puerto).geturl()

    def cambiar(self, modo):
        self.modo.write_text(modo + "\n", encoding="utf-8")

    def parar(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)


class FallasDelPuente(unittest.TestCase):
    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())

    def test_F1_caida_no_escribe_y_no_cuenta(self):
        with f.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}):
            os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
            base.estrenar_la_cuenta_de_escrituras()
            with self.assertRaises(base.ErrorDeNocodb) as cm:
                base.escribir_enlace_sesion(True, PERSONA_QUEDA, SESION)
            self.assertEqual(cm.exception.status, 503)
            self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 0)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])

    def test_F2_cortada_tras_el_insert_no_deja_fila_a_medias(self):
        with f.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}) as c:
            carpeta = Path(tempfile.mkdtemp(prefix="p5-corte-"))
            inter = Intermediario(pg_prueba.url(), carpeta)
            try:
                inter.cambiar("corte_tras_commit|_nc_m2m_sesiones_personas")
                os.environ["DATABASE_URL"] = inter.url
                base.estrenar_la_cuenta_de_escrituras()
                with self.assertRaises(base.ErrorDeNocodb) as cm:
                    base.escribir_enlace_sesion(True, PERSONA_QUEDA, SESION)
                self.assertEqual(cm.exception.status, 503)
                self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 1, "la escritura salió: cuenta como mandada")
                self.assertTrue(inter.log.exists() and inter.log.stat().st_size > 0, "el intermediario no dejó registro del corte")
            finally:
                inter.parar()
                os.environ["DATABASE_URL"] = pg_prueba.url() or ""
                shutil.rmtree(carpeta, ignore_errors=True)
            # El intermediario reenvía el COMMIT pero corta la respuesta: Postgres sí guardó la fila. El programa no lo sabía (503), y por
            # eso cuenta como mandada. Lo que se afirma: la fila está (guardada) y el programa dijo «no sé», no «no se guardó».
            self.assertEqual(pg_prueba.puente(), [(PERSONA_QUEDA, SESION), (PERSONA_SOBRA, SESION)])

    def test_F4_lenta_no_escribe_y_no_cuenta(self):
        with f.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_SESIONES, PERSONA_SOBRA): [SESION]}):
            carpeta = Path(tempfile.mkdtemp(prefix="p5-lenta-"))
            inter = Intermediario(pg_prueba.url(), carpeta)
            try:
                inter.cambiar("tarda|12")
                os.environ["DATABASE_URL"] = inter.url
                base.estrenar_la_cuenta_de_escrituras()
                with self.assertRaises(base.ErrorDeNocodb) as cm:
                    base.escribir_enlace_sesion(True, PERSONA_QUEDA, SESION)
                self.assertEqual(cm.exception.status, 503)
                self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 0, "la conexión no abrió: no salió")
            finally:
                inter.parar()
                os.environ["DATABASE_URL"] = pg_prueba.url() or ""
                shutil.rmtree(carpeta, ignore_errors=True)
            self.assertEqual(pg_prueba.puente(), [(PERSONA_SOBRA, SESION)])


if __name__ == "__main__":
    unittest.main()
