# -*- coding: utf-8 -*-
"""Espía de las pruebas, para los procesos que lanzan las pruebas (solo se activa con PERSONAS_ESPIA_URL en el entorno).

Python lo carga solo al arrancar (PYTHONPATH lo pone delante). Cada lectura de `personas` que hace el programa (`base.leer_personas_pg`)
le avisa al doble de NocoDB de la prueba (POST /__espia) con la ruta y la consulta que NocoDB habría recibido, y sigue con la lectura
de verdad. Si la lectura falla, avisa con `fallo: true`. Sin la variable, no hace nada.
"""
import json
import os
import re
import sys
import urllib.request


def _avisar(url, datos):
    cuerpo = json.dumps(datos).encode("utf-8")
    pedido = urllib.request.Request(url + "/__espia", data=cuerpo, method="POST", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(pedido, timeout=10).close()
    except OSError:
        pass


def _instalar():
    url = os.environ.get("PERSONAS_ESPIA_URL", "").strip()
    if not url:
        return
    raiz = os.getcwd()
    if raiz not in sys.path:
        sys.path.insert(0, raiz)
    import base
    original = base.leer_personas_pg

    def espia(ruta, query):
        datos = {"ruta": ruta, "query": dict(sorted((query or {}).items())), "fallo": False}
        try:
            # `PERSONAS_ESPIA_CAIDA_FILA=1`: la lectura de UNA fila por Id no contesta (la caída de `caidas_fila` del doble).
            if os.environ.get("PERSONAS_ESPIA_CAIDA_FILA") == "1" and re.search(r"/records/\d+$", str(ruta or "")):
                raise base.ErrorDeLecturaPg("fila caída (simulada en la prueba)")
            return original(ruta, query)
        except base.ErrorDeLecturaPg:
            datos["fallo"] = True
            raise
        finally:
            _avisar(url, datos)

    base.leer_personas_pg = espia


_instalar()
