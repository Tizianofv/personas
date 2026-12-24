# -*- coding: utf-8 -*-
"""Las corridas contra dobles que usan varias pruebas: `CorridaFichas` (un doble de NocoDB y de los dueños, con reloj fijo) y `CorridaEntrada`
(un doble con la bandeja de la entrada). No tiene pruebas propias."""
import copy
from unittest import mock

import base
import doble_duenos
import doble_escrituras
import doble_nocodb
import escenarios_entrada as ee
import personas
import personas_entrada

QUIEN = "Prueba"
T_BANDEJA = doble_nocodb.T_BANDEJA          # la bandeja de la prueba (la misma que declara el entorno del servidor del programa)
fila = ee.fila
FECHA = "2026-11-10"
AHORA = "2026-11-10T12:00:00+00:00"
METODOS_ESCRITURA = ("POST", "PATCH", "PUT", "DELETE")


class CorridaFichas:
    """Un doble de NocoDB propio y el apuntado de la base hacia él, con reloj fijo y cachés limpias. Una corrida por escenario."""

    def __init__(self, **kw):
        self.doble = doble_escrituras.DobleEscrituras(**kw)
        self.url = self.doble.arrancar()
        # Los dueños (P7): sesiones, envíos de Mercadeo y asistencias por su ruta, sobre las mismas tablas que NocoDB ve.
        self.duenos = doble_duenos.DobleDuenos(self.doble.tablas[doble_nocodb.T_SESIONES], self.doble.tablas[doble_nocodb.T_MERCADEO_ENVIOS],
                                               asistencias=self.doble.tablas[doble_nocodb.T_ASISTENCIAS]).start()
        self.parches = [
            mock.patch.object(base, "SESIONES_BASE", self.duenos.direccion),
            mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", doble_duenos.LLAVE_SESIONES),
            mock.patch.object(base, "MERCADEO_URL", self.duenos.direccion),
            mock.patch.object(base, "MERCADEO_ENVIOS_PERSONAS_LLAVE", doble_duenos.LLAVE_MERCADEO),
            mock.patch.object(base, "T_PERSONAS_ANOTACIONES", doble_nocodb.TABLA_ANOTACIONES),
            mock.patch.object(base, "T_BANDEJA_PERSONAS", doble_nocodb.T_BANDEJA),
            mock.patch.object(base, "hoy_str", lambda: FECHA),
            mock.patch.object(personas, "_ahora_utc", lambda: AHORA),
        ]

    def __enter__(self):
        for p in self.parches:
            p.start()
        personas.invalidate_personas()
        personas.invalidate_portal_personas()
        return self

    def __exit__(self, *a):
        for p in reversed(self.parches):
            p.stop()
        self.duenos.stop()
        self.doble.parar()

    def escrituras(self):
        """Lo que el doble recibió de escritura, en orden: `{tabla, metodo, cuerpo}`. Las lecturas no entran."""
        salida = []
        for p in self.doble.pedidos:
            if p["metodo"] in METODOS_ESCRITURA:
                tabla = p["ruta"].split("/api/v2/tables/")[1].split("/")[0]
                salida.append({"tabla": tabla, "metodo": p["metodo"], "cuerpo": p["cuerpo"]})
        return salida


class CorridaEntrada:
    """Un doble propio con la bandeja del escenario, y el programa apuntado a él (sin escribir fuera). Un escenario por corrida."""

    def __init__(self, filas, **kw):
        self.doble = doble_escrituras.DobleEscrituras(**kw)
        self.doble.tablas[T_BANDEJA] = copy.deepcopy(filas)
        self.url = self.doble.arrancar()
        self.parches = [
                        mock.patch.object(base, "T_BANDEJA_PERSONAS", T_BANDEJA),
                        mock.patch.object(base, "T_PERSONAS_ANOTACIONES", doble_nocodb.TABLA_ANOTACIONES),
                        mock.patch.object(base, "T_UNIONES_PERSONAS", doble_nocodb.T_UNIONES)]

    def __enter__(self):
        for p in self.parches:
            p.start()
        personas_entrada._ENTRADA_CURSOR[0] = 0
        return self

    def __exit__(self, *a):
        for p in reversed(self.parches):
            p.stop()
        self.doble.parar()

    def escrituras(self):
        """Lo que el doble recibió de escritura (PATCH, POST, PUT, DELETE), en orden: `{tabla, metodo, cuerpo}`."""
        return [{"tabla": "bandeja" if p["ruta"].split("/api/v2/tables/")[1].split("/")[0] == T_BANDEJA else p["ruta"],
                 "metodo": p["metodo"], "cuerpo": p["cuerpo"]}
                for p in self.doble.pedidos if p["metodo"] in ("POST", "PATCH", "PUT", "DELETE")]
