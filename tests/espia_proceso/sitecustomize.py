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


def _decision(url, datos):
    """Lo que el doble decide para esta escritura de una tabla propia: "normal", "falla" (no se escribe, el doble contesta 500) o
    "miente" (no se escribe y se contesta como si sí). Si el doble no contesta, es "normal"."""
    pedido = urllib.request.Request(url + "/__decision_escritura", data=json.dumps(datos).encode("utf-8"), method="POST",
                                    headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=10) as r:
            return json.loads(r.read().decode("utf-8") or "{}").get("accion", "normal")
    except (OSError, ValueError):
        return "normal"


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
        # Las fichas se piden de una vez; las fotos de la App traen su página de 200 (el tamaño de página no es parte del contrato).
        if datos["query"].get("limit") == getattr(base, "_PG_FICHAS_DE_UNA_VEZ", None):
            datos["query"]["limit"] = 200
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

    # Las tablas propias de Personas (P3): cada lectura y escritura (`base.tabla_propia_pg`) avisa como el pedido que NocoDB recibía.
    original_propia = base.tabla_propia_pg
    ids = {tabla: tid for tid, tabla in base._tablas_propias_ids().items()}

    def espia_propia(method, tabla, resto, body=None, query=None):
        verbo = str(method or "").strip().upper()
        datos = {"metodo": verbo, "ruta": "/api/v2/tables/%s%s" % (ids.get(tabla, tabla), resto),
                 "query": {k: str(v) for k, v in sorted((query or {}).items())},
                 "cuerpo": None if verbo == "GET" else body, "fallo": False}
        accion = _decision(url, datos)
        try:
            if accion == "falla" and verbo == "GET":
                datos["fallo"] = True
                raise base.ErrorDeLecturaPg("falla a propósito (la base no contesta)")
            if accion == "falla":
                base._mi_pedido.escrituras = base.escrituras_mandadas_en_este_pedido() + 1     # salió y no contestó: cuenta como mandada
                raise base.ErrorDeNocodb(500, "doble: corte a medias")
            if accion == "miente":
                return {"Id": (body or {}).get("Id")}
            return original_propia(method, tabla, resto, body, query)
        except base.ErrorDeLecturaPg:
            datos["fallo"] = True
            raise
        finally:
            _avisar(url, datos)

    base.tabla_propia_pg = espia_propia

    # P4b: el PATCH de la ficha que quitar, devolver y la unión mandan directo a Postgres (`base.escribir_columnas_de_ficha`): avisa
    # como el pedido que NocoDB recibía (misma ruta, método y cuerpo), y pregunta al doble si esa escritura sale o falla.
    original_ficha = base.escribir_columnas_de_ficha
    ruta_ficha = "/api/v2/tables/%s/records" % base.T_PERSONAS

    def espia_ficha(cuerpo):
        datos = {"metodo": "PATCH", "ruta": ruta_ficha, "query": {}, "cuerpo": cuerpo, "fallo": False}
        accion = _decision(url, datos)
        try:
            if accion == "falla":
                base._mi_pedido.escrituras = base.escrituras_mandadas_en_este_pedido() + 1     # salió y no contestó: cuenta
                raise base.ErrorDeNocodb(500, "doble: corte a medias")
            return original_ficha(cuerpo)
        finally:
            _avisar(url, datos)

    base.escribir_columnas_de_ficha = espia_ficha

    # P4c: el alta (POST) y la edición (PATCH) de la ficha que escribe la puerta mandan directo a Postgres
    # (`base.escribir_ficha_de_puerta`): avisan como el pedido que NocoDB recibía, con la misma ruta, método y cuerpo.
    original_puerta = base.escribir_ficha_de_puerta

    def espia_puerta(metodo, cuerpo):
        verbo = str(metodo or "").strip().upper()
        datos = {"metodo": verbo, "ruta": ruta_ficha, "query": {}, "cuerpo": cuerpo, "fallo": False}
        accion = _decision(url, datos)
        try:
            if accion == "falla":
                base._mi_pedido.escrituras = base.escrituras_mandadas_en_este_pedido() + 1     # salió y no contestó: cuenta
                raise base.ErrorDeNocodb(503, "Personas: no se pudo guardar en personas (falla simulada por la prueba)")
            return original_puerta(verbo, cuerpo)
        finally:
            _avisar(url, datos)

    base.escribir_ficha_de_puerta = espia_puerta


_instalar()
