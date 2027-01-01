# -*- coding: utf-8 -*-
"""Ruta de Lucy para los correos de clientes (E2 de `disenos/correos-de-clientes-flujo/CONSTRUIR.md`, contrato C1).

  POST /api/servicio/personas/lucy/ficha-de-correo   (llave `PERSONAS_LUCY_LLAVE`, cabecera `X-Personas-Lucy-Llave`; la mira el servidor)

Lo que hace, en este orden, bajo un candado de proceso (un pedido a la vez):
  1. Lee el pedido. Sin `mensaje_id`, sin `clase` válida o con `datos` que no es objeto: 400, y nada se guarda.
  2. Si `datos_de_correo` ya tiene ese `mensaje_id` y quedó aplicado: devuelve lo guardado, sin tocar nada (repetido = misma respuesta).
  3. Si no: calcula con la puerta (`personas.recibir(..., solo_contar=True)`) qué pasaría: la ficha que le toca, si nace, y qué valores
     ya tenían otro dato. Esa respuesta se guarda en `datos_de_correo` ANTES de escribir la ficha, con `aplicado` en falso.
  4. Escribe la ficha por la puerta (`personas.recibir`, origen `correo`), con las columnas de `datos` que la ficha tiene vacías
     (`otros`), y solo entonces marca `aplicado` con la ficha que quedó. Si algo corta en medio, el siguiente pedido con el mismo
     `mensaje_id` retoma desde el paso 4 con la respuesta ya guardada: la ficha no se duplica y la respuesta es la misma.

Reglas del contrato:
  · `confirmado` falso: si ya hay una ficha de esa persona (por correo o por teléfono), no se escribe ni se crea nada: `sin_confirmar`
    con su `ficha_id`. Si no hay ninguna, sí se crea.
  · La ficha de alguien del equipo (`equipo_miembro`) no se completa ni se cambia: `sin_confirmar` con su `ficha_id`.
  · Ficha nueva: `es_cliente` «si» si la clase es cliente, «no» si es otro. Ficha que ya existe: «no» pasa a «si» si la clase es
    cliente; «si» y vacío no se tocan.
  · `a_quien_representa` y `que_hace` no tienen columna: van en `datos_de_correo`; `falta_confirmar_representacion` es verdadero si
    vino `a_quien_representa`. `otros_telefonos`, `otros_correos` y `redes` van solo a `datos_de_correo`.
  · Lo que no cabe o no tiene forma válida (no es texto, vacío, o más de 200 caracteres, o con salto de línea) no tumba lo demás:
    va en `datos_de_correo` y no en la ficha.
"""
import datetime as _dt
import threading

import base as _base
import personas

RUTA = "/api/servicio/personas/lucy/ficha-de-correo"
CLASES = ("cliente", "otro")
# Las columnas de la ficha que C1 llena (E1 las agregó): una lista fija, nunca las de equipo.
COLUMNAS_DATOS = ("empresa", "cargo", "rnc", "direccion", "web", "idioma", "recomendado_por")
# Lo que no tiene columna: se guarda tal cual en `datos_de_correo`.
SOLO_DATOS = ("a_quien_representa", "que_hace", "otros_telefonos", "otros_correos", "redes")
TOPE_TEXTO = 200
CAMPOS_LEER = ("Id", "equipo_miembro", "es_cliente") + COLUMNAS_DATOS
ERROR_BASE = {"ok": False, "error": "no se pudo leer ni guardar en Personas; Lucy reintenta con el mismo mensaje_id"}
ERROR_PEDIDO = {"ok": False, "error": "el pedido de ficha de correo no tiene la forma que pide el contrato C1"}

_LOCK = threading.Lock()
_ESQUEMA_TABLA = None


class _Invalido(Exception):
    pass


class _NoSeConfirmo(Exception):
    """La puerta no confirmó la escritura: se responde 502 y el pedido queda pendiente (Lucy reintenta)."""


def _texto_ok(v):
    """Un valor de texto que cabe en la ficha: texto, sin vacíos en los bordes, de hasta TOPE_TEXTO, sin saltos de línea."""
    if not isinstance(v, str):
        return None
    t = v.strip()
    if not t or len(t) > TOPE_TEXTO or "\n" in t or "\r" in t:
        return None
    return t


def validar(cuerpo):
    """El pedido C1 ya leído: un diccionario con lo que usa el resto. Levanta `_Invalido` si no tiene la forma pedida."""
    if not isinstance(cuerpo, dict):
        raise _Invalido("cuerpo")
    mid = cuerpo.get("mensaje_id")
    if not isinstance(mid, str) or not mid.strip() or len(mid.strip()) > 200:
        raise _Invalido("mensaje_id")
    clase = cuerpo.get("clase")
    if clase not in CLASES:
        raise _Invalido("clase")
    confirmado = cuerpo.get("confirmado", False)
    if not isinstance(confirmado, bool):
        raise _Invalido("confirmado")
    datos = cuerpo.get("datos")
    if datos is None:
        datos = {}
    if not isinstance(datos, dict):
        raise _Invalido("datos")
    fecha = None
    if isinstance(cuerpo.get("fecha"), str):
        try:
            fecha = _dt.datetime.fromisoformat(cuerpo["fecha"].strip().replace("Z", "+00:00")).isoformat()
        except ValueError:
            fecha = None                                   # una fecha que no se lee no tumba el pedido: queda en `datos`
    ficha = {c: _texto_ok(datos.get(c)) for c in COLUMNAS_DATOS}
    return {
        "mensaje_id": mid.strip(),
        "clase": clase,
        "confirmado": confirmado,
        "fecha": fecha,
        "correo": _texto_ok(cuerpo.get("correo")),
        "telefono": _texto_ok(cuerpo.get("telefono")),
        "nombre": _texto_ok(cuerpo.get("nombre")),
        "ficha": {c: v for c, v in ficha.items() if v is not None},
        "recibido": {"clase": clase, "confirmado": confirmado, "fecha": cuerpo.get("fecha"), "correo": cuerpo.get("correo"),
                     "telefono": cuerpo.get("telefono"), "nombre": cuerpo.get("nombre"), "datos": datos},
        "a_quien_representa": _texto_ok(datos.get("a_quien_representa")),
    }


def _conectar():
    import psycopg
    import os
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise _base.ErrorDeLecturaPg("falta DATABASE_URL")
    return psycopg.connect(url, connect_timeout=10)


def _tabla():
    return '"%s"."datos_de_correo"' % _base.PG_ESQUEMA


def _leer_fila(mensaje_id):
    """La fila de `datos_de_correo` de ese mensaje, o None. Lanza si la base no contesta."""
    con = _conectar()
    try:
        with con.cursor() as cur:
            cur.execute("SELECT ficha_id, datos FROM %s WHERE mensaje_id = %%s" % _tabla(), (mensaje_id,))
            fila = cur.fetchone()
        con.rollback()
    finally:
        con.close()
    if fila is None:
        return None
    return {"ficha_id": fila[0], "datos": fila[1] or {}}


def _insertar_pendiente(v, respuesta):
    """Guarda la respuesta calculada antes de escribir la ficha. Si otra fila ya está (no debería: hay candado), no cambia nada."""
    con = _conectar()
    try:
        with con.cursor() as cur:
            cur.execute("INSERT INTO %s (mensaje_id, ficha_id, fecha, correo, datos) VALUES (%%s, %%s, %%s, %%s, %%s::jsonb) "
                        "ON CONFLICT (mensaje_id) DO NOTHING" % _tabla(),
                        (v["mensaje_id"], respuesta.get("ficha_id"), v["fecha"], v["correo"],
                         _json({"datos": v["recibido"], "respuesta": respuesta, "aplicado": False})))
        con.commit()
    finally:
        con.close()


def _marcar_aplicado(v, respuesta):
    con = _conectar()
    try:
        with con.cursor() as cur:
            cur.execute("UPDATE %s SET ficha_id = %%s, datos = %%s::jsonb WHERE mensaje_id = %%s" % _tabla(),
                        (respuesta.get("ficha_id"), _json({"datos": v["recibido"], "respuesta": respuesta, "aplicado": True}),
                         v["mensaje_id"]))
        con.commit()
    finally:
        con.close()


def _json(obj):
    import json
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _dato_de_la_puerta(v, otros):
    dato = {"origen": "correo", "otros": otros}
    if v["correo"]:
        dato["correo"] = v["correo"]
    if v["telefono"]:
        dato["telefono_dicho"] = v["telefono"]
    if v["nombre"]:
        dato["nombre"] = v["nombre"]
    return dato


def _ficha_actual(fid):
    """Las columnas que C1 mira de la ficha que existe, leídas por la puerta de lectura."""
    return _base.leer_personas_pg("/api/v2/tables/%s/records/%d" % (_base.T_PERSONAS, int(fid)),
                                  {"fields": ",".join(CAMPOS_LEER)})


def _vacio(x):
    return str(x or "").strip() == ""


def _analizar(v):
    """Lo que la puerta haría, sin escribir: `(fid, fila, otros, distinto, r0)`. `fid` es None si la ficha nacería."""
    r0 = personas.recibir(_dato_de_la_puerta(v, {}), solo_contar=True)
    fid = r0.get("ficha_id") if r0.get("estado") != "rechazado" else None
    fila = _ficha_actual(fid) if fid is not None else None
    otros, distinto = {}, []
    for col, valor in v["ficha"].items():
        actual = fila.get(col) if fila is not None else None
        if fila is None or _vacio(actual):
            otros[col] = valor                           # solo lo que la ficha tiene vacío (o la ficha nace)
        elif str(actual).strip() != valor:
            distinto.append(col)
    if fila is None:
        otros["es_cliente"] = "si" if v["clase"] == "cliente" else "no"
    elif v["clase"] == "cliente" and str(fila.get("es_cliente") or "").strip() == "no":
        otros["es_cliente"] = "si"
    for valor_puerta, nombre in (("telefono_dicho", "telefono"), ("correo", "correo"), ("nombre", "nombre")):
        if (r0.get("valores") or {}).get(valor_puerta, {}).get("resultado") == "no_guardado" and fila is not None:
            distinto.append(nombre)
    return fid, fila, otros, sorted(set(distinto)), r0


def _calcular(v):
    """La respuesta que daría este pedido, calculada una vez (luego se guarda y se repite tal cual)."""
    fid, fila, otros, distinto, r0 = _analizar(v)
    if r0.get("estado") == "rechazado":
        estado = "rechazado"
    elif fid is not None and (not v["confirmado"] or _es_del_equipo(fila)):
        estado = "sin_confirmar"
    elif r0.get("estado") == "por_resolver":
        estado = "por_resolver"
    else:
        estado = "aplicado"
    creada = estado == "aplicado" and fid is None
    return {"ok": True, "estado": estado, "ficha_id": fid, "creada": creada, "distinto": distinto,
            "falta_confirmar_representacion": v["a_quien_representa"] is not None}


def _es_del_equipo(fila):
    return bool(fila) and fila.get("equipo_miembro") is True


_ESTADO_DE_PUERTA = {"aplicado": "aplicado", "por_resolver": "por_resolver", "rechazado": "rechazado"}


def _continuar(v, respuesta):
    """Escribe la ficha (si la respuesta lo pide) y marca la fila. Devuelve la respuesta final."""
    if respuesta["estado"] not in ("aplicado", "por_resolver"):
        _marcar_aplicado(v, respuesta)
        return respuesta
    fid, fila, otros, _distinto, _r0 = _analizar(v)
    if fid is not None and _es_del_equipo(fila):
        raise _NoSeConfirmo("equipo")
    r = personas.recibir(_dato_de_la_puerta(v, otros))
    if r.get("excepcion") is not None or r.get("estado") in ("sin_confirmar", "detenido") or r.get("estado") not in _ESTADO_DE_PUERTA:
        raise _NoSeConfirmo(str(r.get("estado")))
    final = dict(respuesta, estado=_ESTADO_DE_PUERTA[r["estado"]], ficha_id=r.get("ficha_id") or respuesta.get("ficha_id"))
    if final["estado"] == "rechazado":
        final["ficha_id"] = None
    _marcar_aplicado(v, final)
    return final


def ficha_de_correo(cuerpo):
    """`(codigo, respuesta)` del pedido C1. Nunca dice «guardado» sin que la fila quede marcada `aplicado`."""
    try:
        v = validar(cuerpo)
    except _Invalido:
        return 400, ERROR_PEDIDO
    with _LOCK:
        try:
            fila = _leer_fila(v["mensaje_id"])
            if fila is None:
                _insertar_pendiente(v, _calcular(v))
                fila = _leer_fila(v["mensaje_id"])
            datos = fila["datos"]
            if datos.get("aplicado") is True:
                return 200, datos["respuesta"]
            return 200, _continuar(v, datos["respuesta"])
        except Exception:                                # noqa: BLE001 — la base o la puerta no contestaron: nada se dice guardado
            return 502, dict(ERROR_BASE)
