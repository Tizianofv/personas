# -*- coding: utf-8 -*-
"""LOS PAGOS DE UNA FICHA POR CAJA (`disenos/cerrar-nocodb/UNIR-FICHAS.md`, paso 3). Los pagos son de Caja: Personas no los lee ni los
mueve por NocoDB, se lo pide a la puerta de Caja (`caja_puerta_personas.py` del repo `caja`), sin respaldo:

    cabecera  X-Personas-Caja-Llave  (`base.PERSONAS_CAJA_LLAVE`); la dirección es `base.CAJA_URL`
    GET  /api/servicio/personas/pagos?persona=N          → 200 {"ok": true, "leido": true, "persona": N, "pagos": [...]}
    POST /api/servicio/personas/pagos/enlaces {"cambios": [{"persona_id", "agregar"?, "quitar"?}]}
         → 200 {"ok": true, "guardado": true, "no_existen": [...]}; una transacción; repetirlo no duplica.

Sin dirección o sin llave no se llama (`CajaSinConfigurar`). Todo lo demás que no sea esa respuesta se levanta: `CajaNoContesto` o
`CajaRechazo`. En el cambio, ninguno de los dos quiere decir «no se guardó»: Personas deja de esperar a los `base.CAJA_TOPE_SEG`
segundos y Caja todavía puede guardar después. Quien llama dice «no se confirmó» y repite el mismo pedido.
"""
import http.client
import json
import urllib.error
import urllib.request

import base as _base

RUTA = "/api/servicio/personas/pagos"
CABECERA = "X-Personas-Caja-Llave"


class CajaSinConfigurar(RuntimeError):
    """Falta `CAJA_URL` o `PERSONAS_CAJA_LLAVE`: no se llama a Caja."""


class CajaNoContesto(OSError):
    """Caja no contestó a tiempo, no se pudo conectar, cortó, o contestó algo que no se entiende."""


class CajaRechazo(RuntimeError):
    """Caja contestó con un código de error."""

    def __init__(self, codigo):
        super().__init__("Caja contestó %s" % codigo)
        self.codigo = codigo


def _pedir(metodo, ruta, cuerpo=None):
    if not _base.CAJA_URL or not _base.PERSONAS_CAJA_LLAVE:
        raise CajaSinConfigurar("faltan CAJA_URL o PERSONAS_CAJA_LLAVE")
    datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
    cabeceras = {"Accept": "application/json", CABECERA: _base.PERSONAS_CAJA_LLAVE}
    if datos is not None:
        cabeceras["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(_base.CAJA_URL + ruta, data=datos, method=metodo, headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=_base.CAJA_TOPE_SEG) as r:
            codigo, crudo = r.status, r.read()
    except urllib.error.HTTPError as e:
        raise CajaRechazo(e.code) from None
    except (OSError, http.client.HTTPException) as e:          # sin conexión, tiempo agotado, conexión cortada
        raise CajaNoContesto("no hubo respuesta de Caja (%s)" % type(e).__name__) from None
    try:
        respuesta = json.loads(crudo.decode("utf-8"))
    except ValueError:
        respuesta = None
    if codigo != 200 or not isinstance(respuesta, dict) or respuesta.get("ok") is not True:
        raise CajaNoContesto("Caja contestó algo que no se entiende")
    return respuesta


def _es_numero(v):
    return isinstance(v, int) and not isinstance(v, bool)


def leer(persona_id):
    """Los `Id` de los pagos ligados a la ficha, de menor a mayor. Solo lee. Lo que no se pudo leer levanta: nunca una lista vacía."""
    r = _pedir("GET", "%s?persona=%d" % (RUTA, int(persona_id)))
    pagos = r.get("pagos")
    if r.get("leido") is not True or r.get("persona") != int(persona_id) or not isinstance(pagos, list) \
            or not all(isinstance(p, dict) and _es_numero(p.get("Id")) for p in pagos):
        raise CajaNoContesto("Caja no mandó la lista de pagos")
    return sorted({p["Id"] for p in pagos})


def cambiar(cambios):
    """Manda `cambios` (la forma del contrato) en un solo pedido. Devuelve el conjunto de pagos que Caja dice que ya no existen."""
    r = _pedir("POST", RUTA + "/enlaces", {"cambios": cambios})
    no_existen = r.get("no_existen")
    if r.get("guardado") is not True or not isinstance(no_existen, list) or not all(_es_numero(p) for p in no_existen):
        raise CajaNoContesto("Caja no confirmó el cambio")
    return set(no_existen)
