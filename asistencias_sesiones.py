# -*- coding: utf-8 -*-
"""LAS ASISTENCIAS DE PERSONAS POR SESIONES (cerrar-nocodb, P6; diseño aprobado 18-dic-2026: las asistencias son de Sesiones).

Personas ya no escribe la tabla `asistencias` por NocoDB para crear: pide a Sesiones (la App de registro, `registro-cds`) por las
rutas que Sesiones publicó (commit `abcbc2aa`, `server.py` → `asistencias_servicio`):

  · `GET  /api/asistencias?persona_id=N`   cabecera `X-Personas-Lectura-Llave`   → 200 lista de `{Id, titulo, checkin_at,
    registrado_por, persona_id, sesion_id}`. Solo lee.
  · `GET  /api/asistencias` (sin `persona_id`)   misma cabecera   → 200 lista de TODAS las asistencias vivas, en una respuesta
    (`leer_todas`, P7); 503 `lectura_fallida` si la base cae.
  · `POST /api/asistencias` `{persona_id, sesion_id, checkin_at, titulo, registrado_por}`  cabecera
    `X-Personas-Registro-Escritura-Llave`  → 201 `{Id, ya_estaba: false}`, o 200 `{Id, ya_estaba: true}` si la persona ya tenía
    asistencia en esa sesión (no crea otra).
  · `DELETE /api/asistencias/<Id>` (sin cuerpo) cabecera `X-Personas-Registro-Escritura-Llave` SIEMPRE → 200 `{ok: true}` (borra la
    asistencia y su enlace persona↔sesión); 404 si ya no existe; 503 con `sin_confirmar` (puede o no haber quedado: se relee).
    Su presencia decide la ruta: sin esa cabecera la App lo trata como pedido de la pantalla. (Forma de la rama
    `trabajo/asistencias-borrar-llave` del repo registro, en revisión; publicada no está aún.)
  · `POST /api/asistencias/enlaces` `{cambios: [{accion: "ligar"|"desligar", persona_id, sesion_id}]}`  cabecera
    `X-Personas-Registro-Escritura-Llave`  → 200 `{ok: true, ...}`: quién estuvo en qué sesión, todos los cambios o ninguno
    (`cambiar_enlaces`). El enlace es de Sesiones: Personas no lo escribe. Contrato: `disenos/mudanza-cierre/ENLACE-PERSONA-SESION.md`.
  · `PATCH /api/asistencias` NO lo usa Personas: la unión necesita la copia con el nombre de la que queda (decisión de la sala).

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
RUTA_ENLACES = "/api/asistencias/enlaces"
# Los campos que la cámara (programa Reconocimiento) le suma a una asistencia (CONTRATOS.md 2.4). Todos opcionales: una Sesiones que
# todavía no los manda en el GET ni los lee en el POST sigue igual. Personas los copia en toda copia de asistencia, tal como llegan.
CAMPOS_CAMARA = ("participacion", "origen", "confirmada_por", "confirmada_el", "enlaces_camara")
CAMPOS_CAMARA_LISTAS = ("enlaces_camara",)


def campos_de_camara(fila):
    """Los campos de la cámara que `fila` (una asistencia leída o una entrada del plan de la unión) trae con algo: los que faltan o
    vienen en `null` no se mandan (Sesiones los toma por su valor por defecto)."""
    return {k: (list(fila[k]) if isinstance(fila[k], list) else fila[k]) for k in CAMPOS_CAMARA if fila.get(k) is not None}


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


class SesionesSinPersona(SesionesRechazo):
    """Sesiones dice que una ficha que se quería ligar no existe (404 con `personas_no_existen`). No cambió nada."""


def _pedir(metodo, cabecera, llave, query=None, cuerpo=None, ruta=RUTA):
    """Una llamada a Sesiones. Devuelve `(codigo, datos)` solo si el código es 2xx y el cuerpo es JSON; si no, levanta."""
    if not llave:
        raise SesionesSinLlave("falta la llave de Personas para %s" % cabecera)
    url = _base.SESIONES_BASE + ruta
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


def leer_todas():
    """TODAS las asistencias vivas (de menor a mayor `Id`), en UNA respuesta: `GET /api/asistencias` sin `persona_id`
    (P7, `cerrar-nocodb` / «Personas sin NocoDB»; la ruta la publica Sesiones). Solo lee. Mismas filas que `leer_de_persona`.
    Nunca una lista por una falla: un 503 (`lectura_fallida`), un 401, un corte o una respuesta que no es lista levantan.
    Quien llama decide qué hacer con el fallo: la lectura estricta lo vuelve «no se pudo leer»."""
    _codigo, datos = _pedir("GET", "X-Personas-Lectura-Llave", _base.PERSONAS_LECTURA_LLAVE)
    if not isinstance(datos, list) or not all(isinstance(f, dict) for f in datos):
        raise SesionesNoContesto("Sesiones no mandó la lista completa de asistencias")
    return datos


def cambiar_enlaces(cambios):
    """Liga y desliga en el enlace persona↔sesión por Sesiones. `cambios` = `[(accion, persona_id, sesion_id)]`, `accion` "ligar" o
    "desligar": todos en un pedido, todos o ninguno, y repetirlo no duplica. Sin cambios no se llama.

    Devuelve las sesiones que Sesiones dice que no existen (o están borradas) y que por eso NO se tocaron: de ellas se quita del
    pedido el ligar y también el desligar, y se repite con el resto. Este pedido no quita un enlace viejo a una sesión que ya
    no está. Solo un 200 `{ok: true}` es «quedó»; todo lo demás levanta (`SesionesSinPersona`, `SesionesRechazo`,
    `SesionesNoContesto`, `SesionesSinLlave`)."""
    pendientes = [{"accion": a, "persona_id": int(p), "sesion_id": int(s)} for a, p, s in cambios]
    no_existen = set()
    while pendientes:
        try:
            _codigo, datos = _pedir("POST", "X-Personas-Registro-Escritura-Llave", _base.PERSONAS_REGISTRO_ESCRITURA_LLAVE,
                                    cuerpo={"cambios": pendientes}, ruta=RUTA_ENLACES)
        except SesionesRechazo as e:
            if e.codigo != 404 or not isinstance(e.cuerpo, dict):
                raise
            if e.cuerpo.get("personas_no_existen"):
                raise SesionesSinPersona(e.codigo, e.cuerpo) from None
            dichas = e.cuerpo.get("sesiones_no_existen") or []
            faltan = {c["sesion_id"] for c in pendientes if c["accion"] == "ligar" and c["sesion_id"] in dichas}
            if not faltan:                  # 404 sin las listas: esa Sesiones no tiene la puerta
                raise
            no_existen |= faltan
            pendientes = [c for c in pendientes if c["sesion_id"] not in faltan]
            continue
        if not isinstance(datos, dict) or datos.get("ok") is not True:
            raise SesionesNoContesto("Sesiones no confirmó el cambio de los enlaces")
        break
    return no_existen


def cuerpo_de_alta(sesion_id, persona_id, checkin_at, titulo, registrado_por, camara=None):
    """El cuerpo del `POST /api/asistencias`; `camara` = lo que dio `campos_de_camara`."""
    return dict({"persona_id": int(persona_id), "sesion_id": int(sesion_id), "checkin_at": checkin_at,
                 "titulo": titulo, "registrado_por": registrado_por or ""}, **(camara or {}))


def alta(sesion_id, persona_id, checkin_at, titulo, registrado_por, camara=None):
    """Crea la asistencia de `persona_id` en `sesion_id` con la fecha `checkin_at` dada. Devuelve `(Id, ya_estaba)`: si la persona
    ya tenía una en esa sesión, Sesiones no crea otra y devuelve la que hay (`ya_estaba` = True); con `camara`, una Sesiones que
    conozca esos campos los junta en la que hay."""
    _codigo, datos = _pedir("POST", "X-Personas-Registro-Escritura-Llave", _base.PERSONAS_REGISTRO_ESCRITURA_LLAVE, cuerpo=cuerpo_de_alta(sesion_id, persona_id, checkin_at, titulo, registrado_por, camara))
    aid = datos.get("Id") if isinstance(datos, dict) else None
    if isinstance(aid, bool) or not isinstance(aid, int):
        raise SesionesNoContesto("Sesiones no devolvió el Id de la asistencia")
    return aid, bool(datos.get("ya_estaba"))


def borrar(asistencia_id, persona_id):
    """Borra la asistencia `asistencia_id` (de la ficha `persona_id`) por `DELETE /api/asistencias/<Id>`. Devuelve:
      · `"borrada"`: Sesiones contestó 200;
      · `"ya_no_existia"`: Sesiones contestó 404 (otra vez, o ya la quitó quien sea): lo mismo que se quería.
    Si la respuesta no llega o llega un `sin_confirmar` (puede o no haber quedado), se RELEE la ficha: si la asistencia ya no está,
    es `"borrada"`; si sigue, se levanta el fallo (quien llama no lo da por hecho). Un 401, un 409 o un 503 `solo_lectura` no
    borran y se levantan tal cual."""
    ruta = RUTA + "/%d" % int(asistencia_id)
    try:
        _pedir("DELETE", "X-Personas-Registro-Escritura-Llave", _base.PERSONAS_REGISTRO_ESCRITURA_LLAVE, ruta=ruta)
        return "borrada"
    except SesionesRechazo as e:
        if e.codigo == 404:
            return "ya_no_existia"
        if e.codigo == 503 and isinstance(e.cuerpo, dict) and e.cuerpo.get("sin_confirmar"):
            pass                                     # se relee abajo
        else:
            raise
    except SesionesNoContesto:
        pass                                         # se relee abajo
    if any(int(a.get("Id", -1)) == int(asistencia_id) for a in leer_de_persona(persona_id)):
        raise SesionesNoContesto("la asistencia %s sigue en Sesiones después de pedir su borrado" % asistencia_id)
    return "borrada"

