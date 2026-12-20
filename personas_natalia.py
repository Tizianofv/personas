# -*- coding: utf-8 -*-
"""LAS ESCRITURAS DE NATALIA SOBRE LA FICHA Y LA BANDEJA (encargo ficha-directa, pasos 2 a 4; contrato en la carpeta de la sala).

Rutas (cabecera `X-Personas-Natalia-Escritura-Llave`, variable `PERSONAS_NATALIA_ESCRITURA_LLAVE`; la llave se mira ANTES del cuerpo):
  POST /api/servicio/personas/natalia/asegurar   {"identidad": "<teléfono o BSUID>"}
       Que la persona tenga ficha. Si hay una viva, la devuelve; si hay dos o más, no crea y avisa con `duplicada`; si no hay,
       la crea SOLO con su llave (`{telefono}` o `{bsuid}`).
  POST /api/servicio/personas/natalia/completar  {"id": n, "campos": {telefono|bsuid|email|nombre: valor}}
       Escribe solo lo que la ficha tiene vacío. Lo que ya tiene otro valor no se toca (`distinto`). Ficha unida o quitada: no escribe.
  POST /api/servicio/personas/natalia/contacto   {"id": n|null, "identidad", "telefono", "bsuid", "nombre", "email", "numero_confirmado": true|false}
       Guarda el contacto en la ficha que Natalia escoge. `telefono` es el número DICTADO (la ruta decide si lo escribe: no si ya
       es el `telefono_2` de esa ficha) y `bsuid` se PISAN (regla de Tiziano, decisión ya tomada);
       `nombre` y `email` solo si faltan (el correo con `parche_de_correo`). Con `id` la ficha que ya lleva OTRO `bsuid` no se
       toca sin `numero_confirmado: true`: contesta `rechazado` (motivo `numero_de_otro_usuario`) y no escribe.
       Con `id` null crea la ficha como Natalia la crea hoy: por su identidad (BSUID o teléfono) y luego con el número dictado.
       Con BSUID y sin ficha con ese BSUID: si el número está en exactamente una ficha viva, contesta `existia` con esa ficha y no
       escribe; con dos o más, crea una nueva.
  POST /api/servicio/personas/natalia/bandeja/buscar  {"clave": "..."}      -> el Id de la fila de la bandeja con esa clave, o null.
  POST /api/servicio/personas/natalia/bandeja/crear   {casillas de Natalia} -> el Id de la fila nueva.
  POST /api/servicio/personas/natalia/campo      {id, campo: nombre|email|nombre_whatsapp, valor, quien, valor_antes}
       Escribe un campo de identidad aprobado, sobrescribiendo el que haya. 200 guardado | ya_estaba; 409 no_viva | valor_antes_cambio;
       404 si no hay ficha. Ver `campo_identidad`.

Cada respuesta de asegurar y de contacto trae `encontrada_por` (`telefono` | `telefono_confirmado` | `correo` | `bsuid` |
`duplicada` | null): Natalia la usa para mandar los mismos avisos de hoy. `ajenas` (solo al crear por contacto) cuenta las
fichas que ya tenían el número dictado.

Candados (los mismos que la puerta de `personas.py`, en este orden: primero el de teléfono, luego el de la ficha): asegurar
y contacto toman `_FICHA_TELEFONO_LOCK`; completar y contacto con `id` toman además `_candado_de_ficha(id)`. Así una ficha
no se duplica por la ruta y la puerta a la vez, y la ruta no escribe sobre una ficha que la unión marca en ese momento.

Las reglas del teléfono (`normalizar_tel`, `es_valido`, `es_bsuid`, `es_identidad_de_canal`, `email_valido`, `parche_de_correo`)
son copias de `natalia/natalia/telefono.py` y `natalia/natalia/fichas.py` (6c6820d). Lo compara `tests/test_natalia_escritura.py`
contra muchos números, y el cambio de la sala no toca esta copia sin cambiar esa prueba.
"""
import contextlib
import os
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import base as _base
import personas as _personas   # los candados de la puerta: `_FICHA_TELEFONO_LOCK` y `_candado_de_ficha`

LLAVE_ENV = "PERSONAS_NATALIA_ESCRITURA_LLAVE"
CABECERA_LLAVE = "X-Personas-Natalia-Escritura-Llave"
ACCIONES_SERVICIO = {
    "asegurar": "/api/servicio/personas/natalia/asegurar",
    "completar": "/api/servicio/personas/natalia/completar",
    "contacto": "/api/servicio/personas/natalia/contacto",
    "bandeja_buscar": "/api/servicio/personas/natalia/bandeja/buscar",
    "bandeja_crear": "/api/servicio/personas/natalia/bandeja/crear",
    "campo": "/api/servicio/personas/natalia/campo",
}

# ── Reglas de Natalia (copias; ver la cabecera) ─────────────────────────────────────────────
AREAS_RD = ("809", "829", "849")
_RE_NANP_10 = re.compile(r"[2-9]\d{2}[2-9]\d{6}\Z")
_RE_BSUID = re.compile(r"\A[A-Z]{2}\.[A-Za-z0-9]{1,128}\Z")
_RE_IDENTIDAD_DE_CANAL = re.compile(r"\A(ig|fb):[0-9]{1,64}\Z")
_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+\.[^@\s]+$")
ZONA = os.getenv("TZ", "America/Santo_Domingo")
TABLA_BANDEJA = "bandeja_personas"          # la tabla propia de la bandeja (la misma que `base.T_BANDEJA_PERSONAS` en NocoDB)


def es_bsuid(x):
    return bool(_RE_BSUID.match(str(x if x is not None else "").strip()))


def es_identidad_de_canal(x):
    return bool(_RE_IDENTIDAD_DE_CANAL.match(str(x if x is not None else "").strip()))


def es_sin_numero(x):
    return es_bsuid(x) or es_identidad_de_canal(x)


def normalizar_tel(x):
    """`natalia/telefono.py:normalizar`: el número en dígitos con el «1» de país cuando es RD o del plan +1; si no, los dígitos tal cual."""
    if es_sin_numero(x):
        return ""
    digitos = re.sub(r"\D", "", str(x if x is not None else ""))
    if len(digitos) == 10 and (digitos[:3] in AREAS_RD or _RE_NANP_10.match(digitos)):
        return "1" + digitos
    return digitos


def es_valido(x):
    return len(normalizar_tel(x)) >= 11


def email_valido(email):
    """`natalia/fichas.py:email_valido`: el correo sin espacios si tiene forma de correo; `""` si no."""
    e = (email or "").strip()
    return e if _RE_EMAIL.match(e) else ""


def correo_de_ficha(ficha):
    return email_valido((ficha or {}).get("email"))


def parche_de_correo(ficha, correo):
    """`natalia/fichas.py:parche_de_correo`: se escribe si la ficha NO tiene un correo válido; el viejo queda en `notas`."""
    if not correo or correo_de_ficha(ficha):
        return {}
    viejo = str((ficha or {}).get("email") or "").strip()
    parche = {"email": correo}
    if viejo:
        hoy = datetime.now(ZoneInfo(ZONA)).date().isoformat()
        nota = f"correo anterior (no válido): {viejo} · reemplazado el {hoy}"
        previas = str((ficha or {}).get("notas") or "").strip()
        parche["notas"] = f"{previas}\n{nota}".strip()
    return parche


# ── Acceso a la base (una conexión y una transacción por pedido) ────────────────────────────
class _SinBase(Exception):
    pass


def _conectar():
    import psycopg
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise _SinBase("falta DATABASE_URL")
    return psycopg.connect(url, connect_timeout=10)


@contextlib.contextmanager
def _transaccion():
    """Una conexión y una transacción: COMMIT al salir bien, ROLLBACK si algo levanta, y la conexión se cierra siempre."""
    con = _conectar()
    try:
        with con:
            yield con
    finally:
        con.close()


def _candado_de_bandeja(cur, clave):
    """El candado de la base por la clave de la fila de la bandeja. Dura lo que la transacción. (Las fichas no usan este:
    usan los candados de la puerta, en `personas.py`, para que la ruta y la puerta se excluyan entre sí.)"""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (clave,))


def _columnas_visibles(cur):
    cols = _base._pg_columnas_de(_base.PG_TABLA_PERSONAS)
    return sorted(c for c in cols if not _base._pg_sale_fuera(c))


def _como_fila(visibles, valores):
    """Una fila de la base como la daba NocoDB: títulos de NocoDB y valores de `_pg_valor`."""
    return {_base._PG_COLUMNA_A_TITULO.get(c, c): _base._pg_valor(v) for c, v in zip(visibles, valores)}


def _fila(cur, rid, visibles):
    from psycopg import sql
    cur.execute(sql.SQL("SELECT {} FROM {} WHERE id = %s").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in visibles), _base._tabla_sql(_base.PG_TABLA_PERSONAS)), (rid,))
    fila = cur.fetchone()
    return None if fila is None else _como_fila(visibles, fila)


def _vivas_por_telefono(cur, tel, visibles):
    """Las fichas que tienen el número en `telefono` o en `telefono_2` y no están unidas (`unida_a` vacío), como `fichas.por_telefono`."""
    return _vivas(cur, "telefono = %s OR telefono_2 = %s", (tel, tel), visibles)


def _vivas_por_bsuid(cur, bsuid, visibles):
    return _vivas(cur, "bsuid = %s", (bsuid,), visibles)


def _vivas(cur, condicion, valores, visibles):
    """Las filas vivas que cumplen `condicion`, con las columnas visibles, en UNA sola ida a la base."""
    from psycopg import sql
    cur.execute(sql.SQL("SELECT {} FROM {} WHERE ({}) AND (unida_a IS NULL OR unida_a = 0) AND __nc_deleted IS NOT TRUE ORDER BY id").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in visibles), _base._tabla_sql(_base.PG_TABLA_PERSONAS), sql.SQL(condicion)), valores)
    return [_como_fila(visibles, v) for v in cur.fetchall()]


def _insertar(cur, datos, visibles):
    """Alta de una ficha con `datos` (columnas ya validadas), igual que el POST de la puerta: fechas en UTC, `created_by`/`updated_by`."""
    from psycopg import sql
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    datos = dict(datos, created_at=ahora, updated_at=ahora, created_by=_base.ESCRITOR_PG, updated_by=_base.ESCRITOR_PG)
    cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
        _base._tabla_sql(_base.PG_TABLA_PERSONAS), sql.SQL(", ").join(sql.Identifier(c) for c in datos),
        sql.SQL(", ").join(sql.Placeholder() for _ in datos)), tuple(datos.values()))
    return cur.fetchone()[0]


def _actualizar(cur, rid, datos):
    from psycopg import sql
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    datos = dict(datos, updated_at=ahora, updated_by=_base.ESCRITOR_PG)
    cur.execute(sql.SQL("UPDATE {} SET {} WHERE id = %s AND __nc_deleted IS NOT TRUE").format(
        _base._tabla_sql(_base.PG_TABLA_PERSONAS),
        sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in datos)), tuple(datos.values()) + (rid,))


def _identidad(ident):
    """(clave, columna, valor): la llave con la que se busca y se crea la ficha. `None` si no es ni teléfono válido ni BSUID."""
    s = str(ident or "").strip()
    if es_bsuid(s):
        return ("bsuid:" + s, "bsuid", s)
    tel = normalizar_tel(s)
    if tel and es_valido(s):
        return ("tel:" + tel, "telefono", tel)
    return None


# ── Rutas ───────────────────────────────────────────────────────────────────────────────────
def _buscar_por(columna):
    return _vivas_por_telefono if columna == "telefono" else _vivas_por_bsuid


def asegurar(cuerpo):
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"identidad"} and isinstance(cuerpo["identidad"], str)):
        return 400, {"ok": False, "error": "el pedido es {\"identidad\": \"...\"}"}
    llave = _identidad(cuerpo["identidad"])
    if llave is None:
        return 200, {"accion": "error", "ficha": None, "encontrada_por": None}
    _clave, columna, valor = llave
    por = columna                                   # «telefono» o «bsuid»: cómo se encontró
    try:
        with _personas._FICHA_TELEFONO_LOCK, _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                vivas = _buscar_por(columna)(cur, valor, visibles)
                if len(vivas) == 1:
                    return 200, {"accion": "existia", "ficha": vivas[0], "encontrada_por": por}
                if len(vivas) > 1:
                    return 200, {"accion": "duplicada", "ficha": None, "encontrada_por": "duplicada"}
                rid = _insertar(cur, {columna: valor}, visibles)
                despues = _buscar_por(columna)(cur, valor, visibles)
                if len(despues) > 1:
                    return 200, {"accion": "duplicada", "ficha": None, "encontrada_por": "duplicada"}
                return 200, {"accion": "creada", "ficha": _fila(cur, rid, visibles), "encontrada_por": None}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001 — el texto puede traer datos de la base: no sale
        return 503, {"ok": False, "error": "Personas: no se pudo asegurar la ficha (%s)" % type(e).__name__}


CAMPOS_COMPLETAR = ("telefono", "bsuid", "email", "nombre")


def _valor_para(campo, crudo):
    """El valor que Natalia pide escribir en `campo`: `""` si no sirve (y se rechaza). Es la misma regla de `fichas.completar`."""
    if campo == "telefono":
        return "" if es_sin_numero(crudo) else normalizar_tel(str(crudo))
    if campo == "bsuid":
        return str(crudo).strip() if es_bsuid(crudo) else ""
    if campo == "email":
        return email_valido(crudo).lower()
    return str(crudo).strip()


def _aplicar_completar(cur, fila, campos, visibles):
    """Decide qué escribir de `campos` en la ficha `fila` (ya leída dentro del candado). Devuelve (resultado, patch)."""
    res = {"escrito": [], "ya_estaba": [], "distinto": [], "rechazado": []}
    patch = {}
    for campo, crudo in campos.items():
        if not str(crudo if crudo is not None else "").strip():
            continue
        valor = _valor_para(campo, crudo)
        if not valor:
            res["rechazado"].append(campo)
            continue
        if campo == "email":
            parche = parche_de_correo(fila, valor)
            if parche:
                patch.update(parche)
                res["escrito"].append(campo)
            elif correo_de_ficha(fila).lower() == valor:
                res["ya_estaba"].append(campo)
            else:
                res["distinto"].append(campo)
            continue
        actual = fila.get(campo)
        if not str(actual if actual is not None else "").strip():
            patch[campo] = valor
            res["escrito"].append(campo)
        elif (normalizar_tel(str(actual)) if campo == "telefono" else str(actual).strip()) == valor:
            res["ya_estaba"].append(campo)
        else:
            res["distinto"].append(campo)
    return res, patch


def _ficha_viva_de(cur, fila, visibles):
    """Para una ficha unida: la ficha a la que la unió (`unida_a`), si esa está viva. `None` si no hay."""
    if fila is None or not fila.get("unida_a"):
        return None
    otra = _fila(cur, int(fila["unida_a"]), visibles)
    return otra if otra and not otra.get("unida_a") else None


def completar(cuerpo):
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"id", "campos"} and isinstance(cuerpo["id"], int)
            and not isinstance(cuerpo["id"], bool) and cuerpo["id"] >= 1 and isinstance(cuerpo["campos"], dict)
            and set(cuerpo["campos"]) <= set(CAMPOS_COMPLETAR)):
        return 400, {"ok": False, "error": "el pedido es {\"id\": n, \"campos\": {telefono|bsuid|email|nombre}}"}
    rid = cuerpo["id"]
    try:
        with _personas._FICHA_TELEFONO_LOCK, _personas._candado_de_ficha(rid), _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                fila = _fila(cur, rid, visibles)
                if fila is None or fila.get("Id") is None:
                    return 404, {"ok": False, "error": "no existe la ficha"}
                if fila.get("unida_a") or fila.get("quitada_el"):
                    viva = _ficha_viva_de(cur, fila, visibles)
                    return 409, {"ok": False, "estado": "no_viva", "viva": viva}
                res, patch = _aplicar_completar(cur, fila, cuerpo["campos"], visibles)
                if patch:
                    _actualizar(cur, rid, patch)
                return 200, dict(res, id=rid, ficha=_fila(cur, rid, visibles))
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo completar la ficha (%s)" % type(e).__name__}


CAMPOS_CONTACTO = ("id", "identidad", "telefono", "bsuid", "nombre", "email", "numero_confirmado")


def _encontrada_por(fila, ident_bsuid, tel, correo):
    """Cómo encontró Natalia la ficha, con el mismo orden de `tools.guardar_contacto` (de ahí salen sus avisos): «bsuid» (la ficha ya
    lleva ese BSUID), «telefono» (el número dictado está en `telefono` o `telefono_2`), «telefono_confirmado» (ese número está en
    una ficha que ya lleva OTRO BSUID), «correo» (el correo es el de la ficha) o None."""
    if ident_bsuid and str(fila.get("bsuid") or "").strip() == ident_bsuid:
        return "bsuid"
    if tel and tel in (normalizar_tel(fila.get("telefono")), normalizar_tel(fila.get("telefono_2"))):
        otro = str(fila.get("bsuid") or "").strip()
        return "telefono_confirmado" if otro and otro != ident_bsuid else "telefono"
    if correo and str(fila.get("email") or "") == correo:
        return "correo"
    return None


def contacto(cuerpo):
    if not (isinstance(cuerpo, dict) and set(cuerpo) == set(CAMPOS_CONTACTO)):
        return 400, {"ok": False, "error": "el pedido trae exactamente: id, identidad, telefono, bsuid, nombre, email, numero_confirmado"}
    rid = cuerpo["id"]
    if rid is not None and (not isinstance(rid, int) or isinstance(rid, bool) or rid < 1):
        return 400, {"ok": False, "error": "id: entero mayor que 0, o null"}
    if not isinstance(cuerpo["numero_confirmado"], bool):
        return 400, {"ok": False, "error": "numero_confirmado: true o false"}
    llave = _identidad(cuerpo["identidad"])
    if llave is None:
        return 200, {"accion": "error", "ficha": None, "escrito": [], "encontrada_por": None}
    _clave, columna, ident = llave
    ident_bsuid = ident if columna == "bsuid" else ""
    tel = normalizar_tel(cuerpo["telefono"]) if es_valido(cuerpo["telefono"]) else ""
    bsuid = str(cuerpo["bsuid"]).strip() if cuerpo["bsuid"] and es_bsuid(cuerpo["bsuid"]) else ""
    correo = email_valido(cuerpo["email"]).lower()
    try:
        candado_ficha = _personas._candado_de_ficha(rid) if rid is not None else contextlib.nullcontext()
        with _personas._FICHA_TELEFONO_LOCK, candado_ficha, _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                if rid is None:
                    return _contacto_nueva(cur, visibles, cuerpo, columna, ident, tel)
                fila = _fila(cur, rid, visibles)
                if fila is None:
                    return 404, {"ok": False, "error": "no existe la ficha"}
                if fila.get("unida_a") or fila.get("quitada_el"):
                    return 409, {"ok": False, "estado": "no_viva", "viva": _ficha_viva_de(cur, fila, visibles)}
                # Decisión 4 (guardar_contacto): no se le quita el BSUID a otra cuenta sin que el cliente lo confirme. Se mira con la
                # ficha recién leída, dentro del candado; sin confirmar no se escribe nada.
                otro_bsuid = str(fila.get("bsuid") or "").strip()
                if bsuid and otro_bsuid and otro_bsuid != bsuid and not cuerpo["numero_confirmado"]:
                    return 200, {"accion": "rechazado", "motivo": "numero_de_otro_usuario", "ficha": None, "escrito": [],
                                 "encontrada_por": None}
                encontrada = _encontrada_por(fila, ident_bsuid, tel, correo)
                datos = {}
                if bsuid:
                    datos["bsuid"] = bsuid                       # se pisa (regla de Tiziano)
                # El número dictado se escribe (se pisa, regla de Tiziano), salvo que ya sea el `telefono_2` de esa ficha: igual que
                # `guardar_contacto` (`numero_ya_es_su_segundo`), una escritura de Natalia nunca cambia de casilla un número.
                es_segundo = encontrada in ("telefono", "telefono_confirmado") and normalizar_tel(fila.get("telefono")) != tel
                if tel and not es_segundo:
                    datos["telefono"] = tel
                res, patch = _aplicar_completar(cur, fila, {k: v for k, v in (("nombre", cuerpo["nombre"]), ("email", cuerpo["email"])) if v},
                                                visibles)
                datos.update(patch)
                if datos:
                    _actualizar(cur, rid, datos)
                return 200, {"accion": "actualizada", "ficha": _fila(cur, rid, visibles),
                             "escrito": sorted(set(datos) | set(res["escrito"])), "encontrada_por": encontrada}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo guardar el contacto (%s)" % type(e).__name__}


def _contacto_nueva(cur, visibles, cuerpo, columna, ident, tel):
    """`id` null: crea la ficha como Natalia la crea hoy (`fichas.asegurar` con su identidad y luego `completar`). La llave es la
    IDENTIDAD (BSUID o teléfono). Dos o más fichas con esa identidad: `duplicada`, y no crea. Con identidad BSUID y sin ficha con ese
    BSUID: si el número dictado está en EXACTAMENTE una ficha viva (`telefono` o `telefono_2`), no crea ni escribe: contesta `existia`
    con esa ficha (`encontrada_por` telefono) para que Natalia decida. Con dos o más fichas con el número, crea una nueva (como
    `guardar_contacto`). Con ninguna, crea. Todo esto bajo el candado de teléfono que ya toma `contacto`."""
    vivas = _buscar_por(columna)(cur, ident, visibles)
    if len(vivas) > 1:
        return 200, {"accion": "duplicada", "ficha": None, "escrito": [], "encontrada_por": "duplicada"}
    if vivas:
        return 200, {"accion": "existia", "ficha": vivas[0], "escrito": [], "encontrada_por": columna}
    con_ese_numero = _vivas_por_telefono(cur, tel, visibles) if tel else []
    if columna == "bsuid" and len(con_ese_numero) == 1:
        return 200, {"accion": "existia", "ficha": con_ese_numero[0], "escrito": [], "encontrada_por": "telefono"}
    ajenas = len(con_ese_numero)
    datos = {columna: ident}
    if tel and columna == "bsuid":
        datos["telefono"] = tel                  # Natalia completa el número dictado después de crear con el BSUID
    for campo, crudo in (("nombre", cuerpo["nombre"]), ("email", cuerpo["email"])):
        if str(crudo or "").strip():
            valor_c = _valor_para(campo, crudo)
            if valor_c:
                datos[campo] = valor_c
    rid = _insertar(cur, datos, visibles)
    return 200, {"accion": "creada", "ficha": _fila(cur, rid, visibles), "escrito": sorted(datos),
                 "encontrada_por": None, "ajenas": ajenas}


CAMPOS_IDENTIDAD = ("nombre", "email", "nombre_whatsapp")
CAMPO_IDENTIDAD_CLAVES = {"id", "campo", "valor", "quien", "valor_antes"}


def _igual_campo(campo, actual, valor):
    """¿La ficha ya lleva este valor? Como `completar`: el correo sin mayúsculas, lo demás sin espacios en los bordes."""
    a = str(actual if actual is not None else "").strip()
    return (a.lower() == valor) if campo == "email" else (a == valor)


def campo_identidad(cuerpo):
    """`POST /api/servicio/personas/natalia/campo`: escribe UN campo de identidad (`nombre`, `email`, `nombre_whatsapp`) que una persona
    aprobó, sobrescribiendo el que haya. Lo pide Natalia desde `ficha_propuestas.decidir()` (la rama de identidad).

    Orden dentro del candado: ficha no existe → 404; unida o quitada → 409 `no_viva`; ya lleva ese valor → 200 `ya_estaba` (repetir el
    pedido no falla ni cambia nada); el valor actual no es `valor_antes` → 409 `valor_antes_cambio` con los dos valores (como
    `decidir()` hoy); si no, escribe y relee → 200 `guardado`. Lo único que escribe es esa columna. `quien` no se guarda en la fila
    (`updated_by` queda `personas`): sale en la línea `[NATALIA-CAMPO]` que deja la escritura."""
    if not (isinstance(cuerpo, dict) and set(cuerpo) == CAMPO_IDENTIDAD_CLAVES):
        return 400, {"ok": False, "error": "el pedido es {id, campo, valor, quien, valor_antes}"}
    rid, campo = cuerpo["id"], cuerpo["campo"]
    if not (isinstance(rid, int) and not isinstance(rid, bool) and rid >= 1):
        return 400, {"ok": False, "error": "id: entero mayor que 0"}
    if campo not in CAMPOS_IDENTIDAD:
        return 400, {"ok": False, "error": "campo: nombre, email o nombre_whatsapp"}
    if not isinstance(cuerpo["quien"], str) or not cuerpo["quien"].strip():
        return 400, {"ok": False, "error": "quien: texto no vacío"}
    if not isinstance(cuerpo["valor"], str):
        return 400, {"ok": False, "error": "valor: texto"}
    if cuerpo["valor_antes"] is not None and not isinstance(cuerpo["valor_antes"], str):
        return 400, {"ok": False, "error": "valor_antes: texto o null"}
    valor = email_valido(cuerpo["valor"]).lower() if campo == "email" else cuerpo["valor"].strip()
    if not valor:
        return 400, {"ok": False, "error": "valor: no puede estar vacío ni tener forma de correo mal hecho"}
    valor_antes = cuerpo["valor_antes"] if cuerpo["valor_antes"] is not None else ""
    try:
        with _personas._FICHA_TELEFONO_LOCK, _personas._candado_de_ficha(rid), _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                fila = _fila(cur, rid, visibles)
                if fila is None or fila.get("Id") is None:
                    return 404, {"ok": False, "error": "no existe la ficha"}
                if fila.get("unida_a") or fila.get("quitada_el"):
                    return 409, {"ok": False, "estado": "no_viva", "viva": _ficha_viva_de(cur, fila, visibles)}
                actual = fila.get(campo)
                if _igual_campo(campo, actual, valor):
                    return 200, {"ok": True, "estado": "ya_estaba", "id": rid, "campo": campo, "valor": valor, "ficha": fila}
                if str(actual if actual is not None else "") != valor_antes:
                    return 409, {"ok": False, "estado": "valor_antes_cambio", "valor_antes": cuerpo["valor_antes"],
                                 "valor_actual": actual, "error": "el valor cambió desde que se propuso: refresca y decide de nuevo"}
                _actualizar(cur, rid, {campo: valor})
                print("[NATALIA-CAMPO] persona_id=%s quien=%s campo=%s" % (rid, cuerpo["quien"].strip(), campo))
                releida = _fila(cur, rid, visibles)
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo guardar el campo (%s)" % type(e).__name__}
    return 200, {"ok": True, "estado": "guardado", "id": rid, "campo": campo, "valor": valor, "ficha": releida}


# ── Bandeja (la tabla propia `bandeja_personas`) ─────────────────────────────────────────────
CASILLAS_BANDEJA = ("clave", "origen", "estado", "id_whatsapp", "telefono_meta", "telefono_dicho", "nombre", "nombre_perfil",
                    "correo", "acepta", "confirmada_cuando")


def bandeja_buscar(cuerpo):
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"clave"} and isinstance(cuerpo["clave"], str) and cuerpo["clave"]):
        return 400, {"ok": False, "error": "el pedido es {\"clave\": \"...\"}"}
    try:
        from psycopg import sql
        with _transaccion() as con:
            with con.cursor() as cur:
                cur.execute(sql.SQL("SELECT id FROM {} WHERE clave = %s AND __nc_deleted IS NOT TRUE ORDER BY id LIMIT 1").format(
                    _base._tabla_sql(TABLA_BANDEJA)), (cuerpo["clave"],))
                fila = cur.fetchone()
                return 200, {"Id": fila[0] if fila else None}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo leer la bandeja (%s)" % type(e).__name__}


def bandeja_crear(cuerpo):
    if not (isinstance(cuerpo, dict) and "clave" in cuerpo and set(cuerpo) <= set(CASILLAS_BANDEJA)):
        return 400, {"ok": False, "error": "la bandeja recibe solo sus casillas, con clave"}
    try:
        from psycopg import sql
        with _transaccion() as con:
            with con.cursor() as cur:
                _candado_de_bandeja(cur, "bandeja:" + str(cuerpo["clave"]))
                cur.execute(sql.SQL("SELECT id FROM {} WHERE clave = %s AND __nc_deleted IS NOT TRUE ORDER BY id LIMIT 1").format(
                    _base._tabla_sql(TABLA_BANDEJA)), (cuerpo["clave"],))
                ya = cur.fetchone()
                if ya:
                    return 200, {"Id": ya[0], "creada": False}
                ahora = datetime.now(timezone.utc).replace(tzinfo=None)
                datos = dict(cuerpo, created_at=ahora, updated_at=ahora, created_by=_base.ESCRITOR_PG, updated_by=_base.ESCRITOR_PG)
                cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
                    _base._tabla_sql(TABLA_BANDEJA), sql.SQL(", ").join(sql.Identifier(c) for c in datos),
                    sql.SQL(", ").join(sql.Placeholder() for _ in datos)), tuple(datos.values()))
                return 200, {"Id": cur.fetchone()[0], "creada": True}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo crear la fila de la bandeja (%s)" % type(e).__name__}


# ── Lecturas que Natalia necesita (campos nuevos de `POST /identidad`; la forma de hoy no cambia) ───────────────────────────
TAMANO_LOTE = 25            # como `fichas.TAMANO_LOTE_IDENTIDADES` de Natalia


def _condicion_de_identidad(ident):
    """(condición SQL, valores, columnas que cuentan) para una identidad, igual que `fichas._claves_de_identidad` de Natalia.
    BSUID -> `bsuid`; `ig:` -> `igsid`; teléfono -> `telefono` o `telefono_2`. `fb:` no tiene columna en `personas` (no existe
    `fb_psid` en la tabla de producción): no hay por dónde buscarla, así que da `None` y la lista sale vacía."""
    s = str(ident or "").strip()
    if es_bsuid(s):
        return "bsuid = %s", (s,), [("bsuid", s)]
    if es_identidad_de_canal(s):
        if s.startswith("fb:"):
            return None, (), []
        return "igsid = %s", (s[3:],), [("igsid", s[3:])]
    tel = normalizar_tel(s)
    if not tel:
        return None, (), []
    return "telefono = %s OR telefono_2 = %s", (tel, tel), [("telefono", tel), ("telefono_2", tel)]


def leer_identidades(cuerpo):
    """`POST /identidad` con `{"identidades": [...]}` (1 a 25): por cada identidad, las fichas VIVAS que la llevan. Una sola ida a
    la base por lote (`fichas.por_identidades`). Un error de la base sale 503, no una lista corta."""
    ids = cuerpo.get("identidades") if isinstance(cuerpo, dict) else None
    if not (isinstance(ids, list) and 1 <= len(ids) <= TAMANO_LOTE and all(isinstance(i, str) for i in ids)):
        return 400, {"ok": False, "error": "el pedido es {\"identidades\": [1 a 25 textos]}"}
    try:
        from psycopg import sql
        with _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                condiciones, valores, pedidos = [], [], {}
                for ident in dict.fromkeys(ids):
                    cond, vals, cuentan = _condicion_de_identidad(ident)
                    pedidos[ident] = cuentan
                    if cond:
                        condiciones.append("(%s)" % cond)
                        valores.extend(vals)
                resultados = {i: [] for i in pedidos}
                if condiciones:
                    cur.execute(sql.SQL("SELECT {} FROM {} WHERE ({}) AND (unida_a IS NULL OR unida_a = 0) AND __nc_deleted IS NOT TRUE ORDER BY id").format(
                        sql.SQL(", ").join(sql.Identifier(c) for c in visibles), _base._tabla_sql(_base.PG_TABLA_PERSONAS),
                        sql.SQL(" OR ".join(condiciones))), tuple(valores))
                    filas = [_como_fila(visibles, v) for v in cur.fetchall()]
                    cols_visibles = {c for c in visibles}
                    for ident, cuentan in pedidos.items():
                        for col, val in cuentan:
                            if col not in cols_visibles:
                                continue
                            for f in filas:
                                if str(f.get(col) or "") == val and f not in resultados[ident]:
                                    resultados[ident].append(f)
                return 200, {"resultados": resultados}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo leer (%s)" % type(e).__name__}


def _marcadas_por_correo(cur, correo, visibles):
    """Las fichas MARCADAS (`unida_a` con número, distinto de 0) cuyo correo es EXACTAMENTE ese. Mismo criterio que
    `_vivas` y que `natalia/fichas.marcada`: el 0 es viva. Una sola ida a la base."""
    from psycopg import sql
    cur.execute(sql.SQL("SELECT {} FROM {} WHERE email = %s AND unida_a IS NOT NULL AND unida_a <> 0 AND __nc_deleted IS NOT TRUE "
                        "ORDER BY id").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in visibles), _base._tabla_sql(_base.PG_TABLA_PERSONAS)), (correo,))
    return [_como_fila(visibles, v) for v in cur.fetchall()]


# La búsqueda de texto de la App de Natalia (`POST /api/servicio/personas/buscar-texto`, llave de LECTURA). Es la regla que hoy hace
# `natalia/app_fichas.buscar` por NocoDB: `like` en seis campos, unidos con `~or`; `like` es ILIKE (sin quitar acentos) y `%` y `_`
# del texto son comodines. Se toman las primeras 20 que casan (incluidas las marcadas y las quitadas, como hoy) y de esas se sacan
# las marcadas: el mismo orden de sus pasos. El texto va como parámetro, nunca dentro del SQL.
BUSCAR_TEXTO_CAMPOS = ("nombre", "nombre_whatsapp", "telefono", "telefono_2", "email", "instagram")
BUSCAR_TEXTO_MINIMO = 3
BUSCAR_TEXTO_LIMITE = 20


def buscar_texto(cuerpo):
    """`{"q": "..."}` (3 caracteres o más, sin contar espacios de los extremos). Devuelve `{"personas": [...]}` con las mismas filas
    que daba la lectura de NocoDB de la App, sin las columnas del equipo. Un error de la base sale 503, no una lista corta."""
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"q"} and isinstance(cuerpo["q"], str)):
        return 400, {"ok": False, "error": "el pedido es {\"q\": \"...\"}"}
    texto = cuerpo["q"].strip()
    if len(texto) < BUSCAR_TEXTO_MINIMO:
        return 400, {"ok": False, "error": "escribe al menos %d caracteres" % BUSCAR_TEXTO_MINIMO}
    try:
        from psycopg import sql
        patron = "%" + texto + "%"
        with _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                cond = sql.SQL(" OR ").join(sql.SQL("{} ILIKE %s").format(sql.Identifier(c)) for c in BUSCAR_TEXTO_CAMPOS)
                cur.execute(sql.SQL("SELECT {} FROM {} WHERE ({}) AND __nc_deleted IS NOT TRUE ORDER BY id LIMIT %s").format(
                    sql.SQL(", ").join(sql.Identifier(c) for c in visibles), _base._tabla_sql(_base.PG_TABLA_PERSONAS), cond),
                    (patron,) * len(BUSCAR_TEXTO_CAMPOS) + (BUSCAR_TEXTO_LIMITE,))
                filas = [_como_fila(visibles, v) for v in cur.fetchall()]
        # «Marcada» como `natalia/fichas.marcada`: `unida_a` vacío, 0 o "0" es una ficha viva.
        vivas = [_personas.sin_columnas_del_equipo(f) for f in filas if f.get("unida_a") in (None, "", 0, "0", False)]
        return 200, {"personas": vivas}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo leer (%s)" % type(e).__name__}


def leer_correo(cuerpo):
    """`POST /identidad` con `{"correo": "..."}`: las fichas VIVAS cuyo correo es EXACTAMENTE ese (distingue mayúsculas y no
    quita espacios), como el `eq` de NocoDB que usa `tools._fichas_con_ese_correo` de Natalia (su `where` es `(email,eq,C)`).
    Las unidas no salen (`sin_marcadas`).
    Con `{"correo": "...", "unidas": true}` la respuesta trae además `unidas`: las fichas MARCADAS con ese mismo correo (las que
    `correos_por_encargo._ficha_unida` necesita). Sin `unidas`, la respuesta es la de siempre, byte a byte."""
    correo = cuerpo.get("correo") if isinstance(cuerpo, dict) else None
    if not isinstance(correo, str) or not correo.strip():
        return 400, {"ok": False, "error": "el pedido es {\"correo\": \"...\"}"}
    if isinstance(cuerpo, dict) and "unidas" in cuerpo and not isinstance(cuerpo["unidas"], bool):
        return 400, {"ok": False, "error": "el pedido es {\"correo\": \"...\", \"unidas\": true o false}"}
    con_unidas = isinstance(cuerpo, dict) and cuerpo.get("unidas") is True
    try:
        with _transaccion() as con:
            with con.cursor() as cur:
                visibles = _columnas_visibles(cur)
                filas = _vivas(cur, "email = %s", (correo,), visibles)
                if not con_unidas:
                    return 200, {"fichas": filas}
                return 200, {"fichas": filas, "unidas": _marcadas_por_correo(cur, correo, visibles)}
    except _SinBase as e:
        return 503, {"ok": False, "error": "Personas: %s" % e}
    except Exception as e:  # noqa: BLE001
        return 503, {"ok": False, "error": "Personas: no se pudo leer (%s)" % type(e).__name__}
