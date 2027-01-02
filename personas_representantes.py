# -*- coding: utf-8 -*-
"""Quién representa a quién (E27p, diseño `disenos/correos-de-clientes-flujo`, pregunta 2). Tabla `representantes` de Personas
(`tools/representantes.sql`): una fila por (representante, cliente) con su estado.

  · `anotar(representante_id, nombre_dicho)`: el nombre que dijo un tercero se busca entre las fichas vivas. Cuenta solo el nombre de
    dos palabras o más (mismo `clave_nombre` que la puerta, sin tildes ni mayúsculas). Una sola ficha viva, que no es del equipo y no es
    quien escribe = cliente: se anota con `por_confirmar` (o se devuelve su estado si el par ya estaba). Cero, varias o una palabra =
    `{"ficha_id": null, "estado": "por_confirmar"}` y sin fila. Una ficha unida cuenta por la que quedó (`unida_a`). Si la tabla no
    existe todavía, devuelve None: quien llama contesta como antes.
  · `marcar(cuerpo)`: POST `RUTA` (llave de Natalia, en `NATALIA_ESCRITURA_RUTAS`). Cuerpo `{"representante_id", "cliente_id",
    "respuesta": "preguntado"|"si"|"no"}`. «preguntado» solo cambia a quien llega primero (un solo cambio aunque lleguen veinte). «si» y
    «no» solo sobre un par que existe, y la primera respuesta gana: repetida o distinta después, no cambia nada. Sin par = 409.
"""
import datetime as _dt
import os

import base as _base
import personas

RUTA = "/api/servicio/personas/natalia/representante"
RESPUESTAS = ("preguntado", "si", "no")
ESTADO_INICIAL = "por_confirmar"
ERROR_PEDIDO = {"ok": False, "error": "el pedido de representante no tiene la forma que pide"}
ERROR_BASE = {"ok": False, "error": "no se pudo leer ni guardar en Personas; reintentar"}
ERROR_SIN_PAR = {"ok": False, "cambiado": False, "estado": None, "error": "no hay un par representante-cliente que contestar"}
_MAX_UNIDAS = 10


def _entero(v):
    if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
        return None
    return v


def _conectar():
    import psycopg
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise _base.ErrorDeLecturaPg("falta DATABASE_URL")
    return psycopg.connect(url, connect_timeout=10)


def _tabla():
    return '"%s"."representantes"' % _base.PG_ESQUEMA


def _tabla_personas():
    return '"%s"."personas"' % _base.PG_ESQUEMA


def _sobreviviente(fila_por_id, fid):
    """La ficha que quedó si `fid` se unió (sigue `unida_a`), o None si no existe o la cadena es rara."""
    for _ in range(_MAX_UNIDAS):
        fila = fila_por_id.get(fid)
        if fila is None:
            return None
        if fila["unida_a"] is None:
            return fid
        fid = fila["unida_a"]
    return None


def _cliente_por_nombre(cur, representante_id, nombre_dicho):
    """El id de la única ficha viva (no del equipo, no quien escribe) cuyo nombre es `nombre_dicho`; None si no es una sola."""
    clave = personas.clave_nombre(nombre_dicho)
    if clave is None or len(clave.split()) < 2:
        return None
    cur.execute("SELECT id, nombre, unida_a, quitada_el, equipo_miembro FROM %s" % _tabla_personas())
    filas = cur.fetchall()
    por_id = {f[0]: {"nombre": f[1], "unida_a": f[2], "quitada_el": f[3], "equipo": f[4] is True} for f in filas}
    vivas = set()
    for fid, f in por_id.items():
        if personas.clave_nombre(f["nombre"]) != clave:
            continue
        fin = _sobreviviente(por_id, fid)
        if fin is None or fin == representante_id:
            continue
        fila = por_id[fin]
        if fila["quitada_el"] or fila["equipo"]:
            continue
        vivas.add(fin)
    return vivas.pop() if len(vivas) == 1 else None


def anotar(representante_id, nombre_dicho):
    """`{"ficha_id", "estado"}` de lo que dijo el correo, o None si la tabla `representantes` todavía no existe.
    Lanza si la base no contesta (quien llama responde 502 y Lucy reintenta)."""
    import psycopg
    rep = _entero(representante_id)
    if rep is None:
        raise ValueError("representante_id")
    dicho = nombre_dicho.strip() if isinstance(nombre_dicho, str) else ""
    con = _conectar()
    try:
        with con.cursor() as cur:
            cur.execute("SELECT 1 FROM %s LIMIT 0" % _tabla())       # sin la tabla, nada se contesta distinto de hoy
            cliente = _cliente_por_nombre(cur, rep, dicho) if dicho else None
            if cliente is None:
                con.rollback()
                return {"ficha_id": None, "estado": ESTADO_INICIAL}
            cur.execute("INSERT INTO %s (representante_id, cliente_id, nombre_dicho, estado, creado_en) "
                        "VALUES (%%s, %%s, %%s, %%s, %%s) ON CONFLICT (representante_id, cliente_id) DO NOTHING" % _tabla(),
                        (rep, cliente, dicho, ESTADO_INICIAL, _dt.datetime.now(_dt.timezone.utc)))
            cur.execute("SELECT estado FROM %s WHERE representante_id = %%s AND cliente_id = %%s" % _tabla(), (rep, cliente))
            estado = cur.fetchone()[0]
        con.commit()
        return {"ficha_id": cliente, "estado": estado}
    except psycopg.errors.UndefinedTable:
        con.rollback()
        return None
    finally:
        con.close()


def _cuerpo_ok(cuerpo):
    if not isinstance(cuerpo, dict):
        return None
    rep = _entero(cuerpo.get("representante_id"))
    cli = _entero(cuerpo.get("cliente_id"))
    resp = cuerpo.get("respuesta")
    if rep is None or cli is None or resp not in RESPUESTAS:
        return None
    return rep, cli, resp


def _marcar_en_base(rep, cli, resp):
    """`(codigo, cuerpo)` de la marca; una sola transacción, así dos a la vez no cambian dos veces."""
    ahora = _dt.datetime.now(_dt.timezone.utc)
    con = _conectar()
    try:
        with con.cursor() as cur:
            if resp == "preguntado":
                cur.execute("UPDATE %s SET estado = 'preguntado', preguntado_en = %%s "
                            "WHERE representante_id = %%s AND cliente_id = %%s AND estado = 'por_confirmar' RETURNING estado" % _tabla(),
                            (ahora, rep, cli))
            else:
                cur.execute("UPDATE %s SET estado = %%s, contestado_en = %%s "
                            "WHERE representante_id = %%s AND cliente_id = %%s AND estado IN ('por_confirmar', 'preguntado') "
                            "RETURNING estado" % _tabla(), (resp, ahora, rep, cli))
            fila = cur.fetchone()
            if fila is None:
                cur.execute("SELECT estado FROM %s WHERE representante_id = %%s AND cliente_id = %%s" % _tabla(), (rep, cli))
                actual = cur.fetchone()
                con.commit()
                if actual is None:
                    return 409, dict(ERROR_SIN_PAR)
                return 200, {"ok": True, "estado": actual[0], "cambiado": False}
        con.commit()
        return 200, {"ok": True, "estado": fila[0], "cambiado": True}
    finally:
        con.close()


def marcar(cuerpo):
    """`(codigo, cuerpo)` de la ruta POST `RUTA`. 400 pedido malo; 409 sin par; 503 si la base no contesta."""
    v = _cuerpo_ok(cuerpo)
    if v is None:
        return 400, dict(ERROR_PEDIDO)
    try:
        return _marcar_en_base(*v)
    except Exception:                                  # noqa: BLE001 — la base no contestó o no existe la tabla: nada se dice cambiado
        return 503, dict(ERROR_BASE)
