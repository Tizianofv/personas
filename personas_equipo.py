# -*- coding: utf-8 -*-
"""EL EQUIPO EN PERSONAS, pieza 1 (`disenos/equipo-en-personas/DISENO.md`, aprobado por Tiziano el 3-dic-2026).

Una ficha de Personas puede llevar la marca de miembro del equipo: la marca, los perfiles (lista de tecnico_junior, tecnico_senior, administrativo, pasante,
dueno), el chat de
Telegram y si está activo (`base.EQUIPO_COLUMNAS`). Esta pieza solo LEE. Cada lector tiene su llave propia (una variable por
lector: `PERSONAS_EQUIPO_LLAVE_PROYECTOS`, `_LUCY`, `_NATALIA`, `_REGISTRO`), en la cabecera `X-Personas-Equipo-Llave`:

  POST /api/servicio/personas/equipo/miembros   {}            -> 200 {"miembros": [{id, nombre, perfiles, chat, activo}, ...]}
                                                                   (con `telefono` además SOLO para la llave de Registro)
  POST /api/servicio/personas/equipo/chat       {"chat": t}   -> 200 {"persona": {id, nombre, perfiles, chat, activo}} o {"persona": null}

Reglas: solo fichas con la marca, no unidas ni guardadas aparte. Los perfiles son una lista; un valor fuera de la lista no sale. La búsqueda por chat solo contesta a un miembro ACTIVO; si dos miembros activos tienen el mismo chat, 409 y no se elige
ninguno. No se escribe nada. `telefono` (solo a Registro) es el teléfono PRINCIPAL de la ficha (la casilla `telefono`, la misma que usa `personas._telefono_de_ficha`
para decir el número de una identidad), en dígitos con el 1 de país; si la casilla no es un teléfono, sale `null`. El secundario (`telefono_2`) no sale.
Ninguna respuesta trae correo, notas ni ids de otra tabla; `/equipo/chat` no trae teléfono.

Sin copia: esto lee la ficha de Personas en vivo. Las rutas que ya existen NO muestran estas columnas: `fichas` e `identidad`, que
devuelven la ficha entera, las quitan (`personas.sin_columnas_del_equipo`); las demás piden sus campos y no las incluyen. Esas pruebas
están en `tests/test_equipo.py` (Q11, Q13 a Q15), con las columnas presentes en el doble.
"""
import hmac

import base
import personas
import personas_servicio_rutas

LECTORES = ("proyectos", "lucy", "natalia", "registro")
LECTOR_CON_TELEFONO = "registro"      # DISENO.md, tabla «Quién lee qué»: Registro lee nombres y teléfonos del equipo; los demás, no
CABECERA_EQUIPO_LLAVE = "X-Personas-Equipo-Llave"
EQUIPO_MIEMBROS_RUTA = "/api/servicio/personas/equipo/miembros"
EQUIPO_CHAT_RUTA = "/api/servicio/personas/equipo/chat"
CHAT_LARGO_MAX = 64
_COL = base.EQUIPO_COLUMNAS
EQUIPO_CAMPOS = "Id,nombre,telefono,%s,%s,%s,%s,unida_a,quitada_el" % (_COL["marca"], _COL["perfiles"], _COL["chat"], _COL["activo"])


def llaves_de_entorno(entorno):
    """`{lector: llave}` desde las variables `PERSONAS_EQUIPO_LLAVE_<LECTOR>`. Una variable vacía queda vacía (no abre nada)."""
    return {lector: str(entorno.get("PERSONAS_EQUIPO_LLAVE_" + lector.upper(), "") or "").strip() for lector in LECTORES}


def hay_llaves(llaves):
    """¿Hay al menos una llave configurada? Si no, la lectura contesta 503 (como la de Proyectos con la variable vacía)."""
    return any(llaves.values())


def lector_de_la_llave(pedida, llaves):
    """El nombre del lector cuya llave es `pedida`, o `None`. Una llave vacía no acepta nada. Compara todas, en tiempo constante."""
    encontrado = None
    for lector, esperada in llaves.items():
        if esperada and hmac.compare_digest(str(pedida or "").encode("utf-8", "replace"), esperada.encode("utf-8")):
            encontrado = lector
    return encontrado


def _texto(valor):
    """El chat como texto recortado: un número (Telegram) o un texto. Lo demás (vacío, nulo, booleano) es «ninguno»."""
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, str):
        return valor.strip()
    return ""


def _miembro(fila):
    perfiles = base.perfiles_de(fila.get(_COL["perfiles"]))
    return {
        "id": personas._anotaciones_entero(fila.get("Id")),
        "nombre": fila.get("nombre"),
        "perfiles": perfiles,
        "chat": _texto(fila.get(_COL["chat"])) or None,
        "activo": fila.get(_COL["activo"]) is True,
        "telefono": personas._telefono_de_ficha(fila.get("telefono")),
    }


def miembros_leidos(s):
    """Los miembros del equipo: fichas con la marca, no unidas ni guardadas aparte, con id entero. Lanza si Personas no se puede leer."""
    filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, EQUIPO_CAMPOS)
    return [_miembro(f) for f in filas
            if f.get(_COL["marca"]) is True and not personas.ficha_fuera(f) and personas._anotaciones_entero(f.get("Id")) is not None]


def miembros(s, cuerpo, lector):
    """`POST .../equipo/miembros`: el cuerpo va vacío (`{}`, o sin cuerpo). `lector` es el nombre que dio `lector_de_la_llave`.
    Solo el lector «registro» recibe `telefono` (DISENO.md, tabla de quién lee qué); los demás reciben la lista sin ese campo."""
    if cuerpo not in (None, {}):
        return 400, {"ok": False, "error": "El pedido de miembros va vacío: {}."}
    try:
        lista = miembros_leidos(s)
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista falsa
        return 502, dict(personas_servicio_rutas.ERROR_FIJO_LECTURA)
    if lector != LECTOR_CON_TELEFONO:
        lista = [{k: v for k, v in m.items() if k != "telefono"} for m in lista]
    return 200, {"miembros": lista}


def de_chat(s, cuerpo):
    """`POST .../equipo/chat` con `{"chat": texto o número}`: la ficha del miembro ACTIVO con ese chat, o `null`."""
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"chat"} and isinstance(cuerpo["chat"], (str, int))
            and not isinstance(cuerpo["chat"], bool)):
        return 400, {"ok": False, "error": "El pedido de chat es {\"chat\": \"texto o número\"}."}
    texto = _texto(cuerpo["chat"])
    if not texto or len(texto) > CHAT_LARGO_MAX:
        return 400, {"ok": False, "error": "El chat va vacío o es demasiado largo."}
    try:
        lista = miembros_leidos(s)
    except Exception:                                    # noqa: BLE001
        return 502, dict(personas_servicio_rutas.ERROR_FIJO_LECTURA)
    casan = [m for m in lista if m["chat"] == texto and m["activo"]]
    if len(casan) > 1:
        return 409, {"ok": False, "error": "Hay más de un miembro activo con ese chat; no se elige ninguno."}
    return 200, {"persona": {k: v for k, v in casan[0].items() if k != "telefono"} if casan else None}
