# -*- coding: utf-8 -*-
"""LA LISTA DE TODAS LAS ASISTENCIAS POR SESIONES (P7 de «Personas sin NocoDB»): `GET /api/asistencias` sin `persona_id`, llave de lectura.

  L1  la respuesta entera (de menor a mayor Id), en UNA sola llamada, con la llave de lectura y sin tocar NocoDB.
  L2  el lector estricto (`personas._portal_leer_asistencias_estricta`) da la lista completa cuando Sesiones contesta bien.
  L3  Sesiones caída (nadie escucha): el estricto levanta `PortalNoCargo`; el laxo levanta, y nunca da una lista vacía.
  L4  la conexión se corta antes de la respuesta: estricto levanta `PortalNoCargo`.
  L5  Sesiones lenta (más que el tope): estricto levanta `PortalNoCargo`.
  L6  503 `lectura_fallida`: estricto levanta `PortalNoCargo` (no es lista vacía).
  L7  llave mala: 401 → estricto levanta `PortalNoCargo`; el doble recibió el pedido y lo rechazó.
  L8  Sesiones contesta 200 con algo que no es lista de filas: estricto levanta `PortalNoCargo`.
  L9  sin llave configurada: no se llama a Sesiones y el estricto levanta `PortalNoCargo`.
  L10 una ficha (`persona_id`) sigue igual: `leer_de_persona` no cambia.
  L11 lista vacía de verdad (la base sin asistencias): da [] y NO levanta.
  L12 el laxo de producción con Sesiones caída da el error (lo que cuenta la lista como «no leída»), no una lista.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import asistencias_sesiones  # noqa: E402
import base  # noqa: E402
import doble_duenos  # noqa: E402
import doble_sesiones  # noqa: E402
import personas  # noqa: E402

FILA_1 = {"Id": 901, "titulo": "Clase", "checkin_at": "2026-12-01T14:00:00Z", "registrado_por": "x", "persona_id": 12, "sesion_id": 7}
FILA_2 = {"Id": 902, "titulo": "Clase 2", "checkin_at": "2026-12-02T14:00:00Z", "registrado_por": "x", "persona_id": 11, "sesion_id": 7}


class Sesiones(unittest.TestCase):
    """Sesiones simulado (`doble_sesiones`) con las variables de Personas apuntadas a él."""

    fallas = {}

    def setUp(self):
        self.pedidos = []
        self.filas = [dict(FILA_1), dict(FILA_2)]
        self.doble = doble_sesiones.DobleSesiones(self.filas, lambda metodo, ruta, cuerpo, codigo: self.pedidos.append((metodo, ruta)),
                                                  **self.fallas)
        self.url = self.doble.arrancar()
        self.parches = [
            mock.patch.object(base, "SESIONES_BASE", self.url),
            mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", doble_sesiones.LLAVE_LECTURA),
            mock.patch.object(base, "SESIONES_TOPE_SEG", 0.5),
            mock.patch.object(base, "NOCODB_BASE", "http://127.0.0.1:9"),   # NocoDB no debe ser llamada: si lo es, falla
        ]
        for p in self.parches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.doble.parar)

    def ids(self, lista):
        return [int(f["Id"]) for f in lista]


class ListaCompleta(Sesiones):

    def test_L1_una_llamada_con_la_llave_de_lectura_y_sin_persona_id(self):
        lista = asistencias_sesiones.leer_todas()
        self.assertEqual(self.ids(lista), [901, 902])
        self.assertEqual(self.pedidos, [("GET", "/api/asistencias")], "una sola llamada, sin persona_id")

    def test_L2_el_estricto_da_la_lista_completa(self):
        self.assertEqual(self.ids(personas._portal_leer_asistencias_estricta()), [901, 902])

    def test_L10_una_ficha_sigue_igual(self):
        self.assertEqual(self.ids(asistencias_sesiones.leer_de_persona(12)), [901])

    def test_L11_lista_vacia_de_verdad_no_levanta(self):
        self.filas[:] = []
        self.assertEqual(personas._portal_leer_asistencias_estricta(), [])


class Fallas(Sesiones):
    """Cada falla: el estricto levanta `PortalNoCargo`. Nunca una lista vacía ni a medias."""

    def test_L3_caida_levanta_y_no_da_lista(self):
        with mock.patch.object(base, "SESIONES_BASE", "http://127.0.0.1:%d" % doble_duenos.puerto_cerrado()):
            with self.assertRaises(personas.PortalNoCargo):
                personas._portal_leer_asistencias_estricta()
            with self.assertRaises(asistencias_sesiones.SesionesNoContesto):
                asistencias_sesiones.leer_todas()

    def test_L6_503_levanta_y_no_da_lista(self):
        self.doble.caidas = {"GET"}
        with self.assertRaises(personas.PortalNoCargo):
            personas._portal_leer_asistencias_estricta()

    def test_L7_llave_mala_levanta(self):
        with mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", "llave-mala"):
            with self.assertRaises(personas.PortalNoCargo):
                personas._portal_leer_asistencias_estricta()
        self.assertEqual(self.pedidos, [("GET", "/api/asistencias")], "la llave mala llega al doble y se rechaza")

    def test_L9_sin_llave_no_llama_y_levanta(self):
        with mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", ""):
            with self.assertRaises(personas.PortalNoCargo):
                personas._portal_leer_asistencias_estricta()
        self.assertEqual(self.pedidos, [], "sin llave no se llama a Sesiones")

    def test_L12_el_laxo_con_caida_levanta_no_da_lista(self):
        self.doble.caidas = {"GET"}
        with self.assertRaises(asistencias_sesiones.SesionesRechazo):
            personas._portal_leer_asistencias()


class FallasDeRed(unittest.TestCase):
    """Cortada, lenta y forma mala: se prueban con su propio doble (los modos entran por el constructor)."""

    def _estricto(self, **fallas):
        pedidos = []
        doble = doble_sesiones.DobleSesiones([dict(FILA_1)], lambda *a: pedidos.append(a), pausa_lenta=1.5, **fallas)
        url = doble.arrancar()
        self.addCleanup(doble.parar)
        with mock.patch.object(base, "SESIONES_BASE", url), mock.patch.object(base, "SESIONES_TOPE_SEG", 0.5), \
                mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", doble_sesiones.LLAVE_LECTURA):
            with self.assertRaises(personas.PortalNoCargo):
                personas._portal_leer_asistencias_estricta()

    def test_L4_cortada_levanta(self):
        self._estricto(lectura_cortada=True)

    def test_L5_lenta_levanta(self):
        self._estricto(lectura_lenta=True)

    def test_L8_forma_mala_levanta(self):
        self._estricto(forma_mala=True)


if __name__ == "__main__":
    unittest.main()
