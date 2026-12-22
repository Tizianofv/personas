# -*- coding: utf-8 -*-
"""La identidad firmada que Compras manda con su llave: verificación, copiada de `registro_caja_identidad.py` de la App de registro
(main 5666692e). Aquí solo se verifica; Personas no firma nada."""
import base64
import hashlib
import hmac
import json
import time

IDENTIDAD_CABECERA = "X-Registro-Caja-Identidad"
FIRMA_CABECERA = "X-Registro-Caja-Firma"
TOLERANCIA_SEG = 120
CLASES = ("individual",)
CLAVES = ("clase", "tecnico_id", "nombre", "rol", "rol_sesion", "al_dia", "t")
# Clave opcional (11-dic-2026): los permisos de Credenciales que trae el pase de Finanzas, como lista de nombres (`entra_finanzas`,
# `inventario_escribe`). Quien no la trae sigue valiendo igual: las identidades firmadas antes de esta clave siguen entrando.
CLAVE_PERMISOS = "permisos"


class IdentidadNoValida(ValueError):
    """La identidad no viene, no está firmada con la llave del programa, está vencida o no tiene la forma esperada."""


def _firma(valor, llave):
    return hmac.new(llave.encode("utf-8"), valor.encode("ascii"), hashlib.sha256).hexdigest()


def _firma(valor, llave):
    return hmac.new(llave.encode("utf-8"), valor.encode("ascii"), hashlib.sha256).hexdigest()


def verificar(valor, firma, llave, ahora=None):
    """La identidad que trae el pedido, si su firma es la de `llave` y no está vencida. Si no, `IdentidadNoValida`."""
    if not llave:
        raise IdentidadNoValida("el programa no tiene llave: no se verifica nada")
    if not valor or not firma:
        raise IdentidadNoValida("falta la identidad o su firma")
    try:
        esperada = _firma(valor, llave)
        if not hmac.compare_digest(esperada.encode("ascii"), str(firma).encode("utf-8", "replace")):
            raise IdentidadNoValida("la firma no es la de la App")
        datos = json.loads(base64.urlsafe_b64decode(valor.encode("ascii")).decode("ascii"))
    except IdentidadNoValida:
        raise
    except (ValueError, UnicodeError, TypeError):
        raise IdentidadNoValida("la identidad no se puede leer")
    if not isinstance(datos, dict) or not set(CLAVES) <= set(datos) <= set(CLAVES) | {CLAVE_PERMISOS}:
        raise IdentidadNoValida("la identidad no tiene la forma esperada")
    if CLAVE_PERMISOS in datos:
        permisos = datos[CLAVE_PERMISOS]
        if not isinstance(permisos, list) or not all(isinstance(p, str) for p in permisos):
            raise IdentidadNoValida("los permisos no son una lista de textos")
    if datos["clase"] not in CLASES:
        raise IdentidadNoValida("clase de identidad desconocida")
    t = datos["t"]
    if not isinstance(t, int) or isinstance(t, bool):
        raise IdentidadNoValida("la hora de la identidad no es un entero")
    ahora = time.time() if ahora is None else ahora
    if abs(ahora - t) > TOLERANCIA_SEG:
        raise IdentidadNoValida("la identidad está vencida")
    if not isinstance(datos["al_dia"], bool):
        raise IdentidadNoValida("la marca de conteo no es booleana")
    for clave in ("nombre", "rol", "rol_sesion"):
        if not isinstance(datos[clave], str):
            raise IdentidadNoValida("%s no es texto" % clave)
    if datos["clase"] == "individual":
        tid = datos["tecnico_id"]
        if not isinstance(tid, int) or isinstance(tid, bool):
            raise IdentidadNoValida("una persona individual necesita su tecnico_id entero")
    elif datos["tecnico_id"] is not None:
        raise IdentidadNoValida("solo una persona individual lleva tecnico_id")
    return datos
