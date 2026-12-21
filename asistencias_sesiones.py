# -*- coding: utf-8 -*-
"""LAS ASISTENCIAS DE PERSONAS POR SESIONES (cerrar-nocodb, P6; diseño aprobado 18-dic-2026: las asistencias son de Sesiones).

Personas ya no escribe la tabla `asistencias` por NocoDB para crear: pide a Sesiones (la App de registro, `registro-cds`) por las
rutas que Sesiones publicó (commit `abcbc2aa`, `server.py` → `asistencias_servicio`):

  · `GET  /api/asistencias?persona_id=N`   cabecera `X-Personas-Lectura-Llave`   → 200 lista de `{Id, titulo, checkin_at,
    registrado_por, persona_id, sesion_id}`. Solo lee.
  · `POST /api/asistencias` `{persona_id, sesion_id, checkin_at, titulo, registrado_por}`  cabecera
    `X-Personas-Registro-Escritura-Llave`  → 201 `{Id, ya_estaba: false}`, o 200 `{Id, ya_estaba: true}` si la persona ya tenía
    asistencia en esa sesión (no crea otra).
  · `PATCH /api/asistencias` `[{Id, persona_id}, …]` → 200 `{movidas: N}`. NO lo usa Personas en P6: mover la fila dejaría el
    `titulo` (el nombre de la ficha de antes) y la unión necesita la copia con el nombre de la que queda (como hoy). No mueve
    el enlace persona↔sesión.

Las llaves salen de `base` (`PERSONAS_LECTURA_LLAVE`, `PERSONAS_REGISTRO_ESCRITURA_LLAVE`) y la dirección de `base.SESIONES_BASE`.
Sin llave, no se llama (`SesionesSinLlave`): nace cerrada, como las rutas de Sesiones.

Fallos (todos se levantan; quien llama los deja subir y la unión dice «no se confirmó»):
  · `SesionesNoContesto` (un OSError): no hubo respuesta a tiempo (tope `base.SESIONES_TOPE_SEG`), conexión rechazada o cortada.
    En una escritura NO se sabe si Sesiones guardó: quien llama no lo da por hecho.
  · `SesionesRechazo(codigo, cuerpo)`: Sesiones contestó un error (400, 401, 404, 503…). En una escritura tampoco se da por hecho.
"""
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

import base as _base

RUTA = "/api/asistencias"


class SesionesSinLlave(RuntimeError):
    """La llave de Personas para esa ruta no está en el entorno: no se llama a Sesiones."""


class SesionesNoContesto(OSError):
    """Sesiones no contestó a tiempo, no se pudo conectar, o cortó la conexión. En una escritura no se sabe si guardó."""


class SesionesRechazo(RuntimeError):
    """Sesiones contestó con un código que no es de éxito (el cuerpo va como lo mandó)."""

    def __init__(self, codigo, cuerpo):
        super().__init__("Sesiones contestó %s" % codigo)
        self.codigo = codigo
        self.cuerpo = cuerpo


def _pedir(metodo, cabecera, llave, query=None, cuerpo=None):
    """Una llamada a Sesiones. Devuelve `(codigo, datos)` solo si el código es 2xx y el cuerpo es JSON; si no, levanta."""
    if not llave:
        raise SesionesSinLlave("falta la llave de Personas para %s" % cabecera)
    url = _base.SESIONES_BASE + RUTA
    if query:
        url += "?" + urllib.parse.urlencode(query)
    datos = None if cuerpo is None else json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    cabeceras = {"Accept": "application/json", cabecera: llave}
    if datos is not None:
        cabeceras["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=datos, method=metodo, headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=_base.SESIONES_TOPE_SEG) as r:
            codigo, crudo = r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            cuerpo_err = json.loads(e.read().decode("utf-8", "replace") or "null")
        except ValueError:
            cuerpo_err = None
        raise SesionesRechazo(e.code, cuerpo_err) from None
    except (OSError, http.client.HTTPException) as e:          # sin conexión, tiempo agotado, conexión cortada
        raise SesionesNoContesto("no hubo respuesta de Sesiones (%s)" % type(e).__name__) from None
    try:
        respuesta = json.loads(crudo.decode("utf-8"))
    except ValueError:
        raise SesionesNoContesto("Sesiones contestó algo que no se pudo leer") from None
    return codigo, respuesta


def leer_de_persona(persona_id):
    """Las asistencias de una ficha, de menor a mayor `Id`, con la forma que lee Personas (`Id`, `titulo`, `checkin_at`,
    `registrado_por`, `persona_id`, `sesion_id`). Solo lee."""
    _codigo, datos = _pedir("GET", "X-Personas-Lectura-Llave", _base.PERSONAS_LECTURA_LLAVE,
                            query={"persona_id": int(persona_id)})
    if not isinstance(datos, list):
        raise SesionesNoContesto("Sesiones no mandó la lista de asistencias")
    return datos


def alta(sesion_id, persona_id, checkin_at, titulo, registrado_por):
    """Crea la asistencia de `persona_id` en `sesion_id` con la fecha `checkin_at` dada. Devuelve `(Id, ya_estaba)`: si la persona
    ya tenía una en esa sesión, Sesiones no crea otra y devuelve la que hay (`ya_estaba` = True)."""
    _codigo, datos = _pedir("POST", "X-Personas-Registro-Escritura-Llave", _base.PERSONAS_REGISTRO_ESCRITURA_LLAVE, cuerpo={
        "persona_id": int(persona_id), "sesion_id": int(sesion_id), "checkin_at": checkin_at,
        "titulo": titulo, "registrado_por": registrado_por or ""})
    aid = datos.get("Id") if isinstance(datos, dict) else None
    if isinstance(aid, bool) or not isinstance(aid, int):
        raise SesionesNoContesto("Sesiones no devolvió el Id de la asistencia")
    return aid, bool(datos.get("ya_estaba"))
