# -*- coding: utf-8 -*-
"""LOS PAGOS DE UNA FICHA POR CAJA (`disenos/cerrar-nocodb/UNIR-FICHAS.md`, paso 3). Los pagos son de Caja: Personas no los lee ni los
mueve por su cuenta: se lo pide a la puerta de Caja (`caja_puerta_personas.py` del repo `caja`), sin respaldo. Al quitar una unión se le pide además repartir el crédito
(`separar`, `disenos/credito-a-caja/CONTRATO-CAJA.md`), con la misma cabecera.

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

    def __init__(self, codigo, motivo=None):
        super().__init__("Caja contestó %s" % codigo)
        self.codigo, self.motivo = codigo, motivo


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
        try:
            motivo = json.loads(e.read().decode("utf-8")).get("motivo")
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            motivo = None
        raise CajaRechazo(e.code, motivo) from None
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


ESTADOS_QUE_CUENTAN = ("confirmado", "por verificar")     # «rechazado» (anulado) y «duplicado» no son un pago del cliente


def leer_que_cuentan(persona_id):
    """Como `leer`, pero solo los pagos confirmados o por verificar. Los pagos de Caja son cobros (lo que el estudio paga va aparte,
    sin ficha). Un pago sin `estado_pagos` no cuenta."""
    r = _pedir("GET", "%s?persona=%d" % (RUTA, int(persona_id)))
    pagos = r.get("pagos")
    if r.get("leido") is not True or r.get("persona") != int(persona_id) or not isinstance(pagos, list) \
            or not all(isinstance(p, dict) and _es_numero(p.get("Id")) for p in pagos):
        raise CajaNoContesto("Caja no mandó la lista de pagos")
    return sorted({p["Id"] for p in pagos if str(p.get("estado_pagos") or "").strip().lower() in ESTADOS_QUE_CUENTAN})


def cambiar(cambios):
    """Manda `cambios` (la forma del contrato) en un solo pedido. Devuelve el conjunto de pagos que Caja dice que ya no existen."""
    r = _pedir("POST", RUTA + "/enlaces", {"cambios": cambios})
    no_existen = r.get("no_existen")
    if r.get("guardado") is not True or not isinstance(no_existen, list) or not all(_es_numero(p) for p in no_existen):
        raise CajaNoContesto("Caja no confirmó el cambio")
    return set(no_existen)


RUTA_SEPARAR = "/api/servicio/credito/separar"


def separar(persona_id, devuelta_id, llave, quien):
    """Después de quitar una unión: si la ficha que se quedó está en negativo, Caja pasa la diferencia desde la que vuelve (el total
    no cambia). Devuelve `{"movido", "saldo_queda", "saldo_vuelve"}`. Con las dos todavía unidas, `CajaRechazo` con motivo
    `sigue_unida` y nada escrito. `llave` es una por acto: repetirla no mueve dos veces."""
    r = _pedir("POST", RUTA_SEPARAR, {"persona_id": int(persona_id), "devuelta_id": int(devuelta_id), "idempotencia": llave,
                                      "quien": str(quien).strip()[:80]})
    claves = ("movido", "saldo_queda", "saldo_vuelve")
    if not isinstance(r.get("guardado"), bool) \
            or not all(isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) for k in claves):
        raise CajaNoContesto("Caja no confirmó el reparto del crédito")
    return {k: r[k] for k in claves}
