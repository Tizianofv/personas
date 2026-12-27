# -*- coding: utf-8 -*-
"""EL EQUIPO EN PERSONAS, pieza 1 (`disenos/equipo-en-personas/DISENO.md`, aprobado por Tiziano el 3-dic-2026).

Una ficha de Personas puede llevar la marca de miembro del equipo: la marca, los perfiles (lista de tecnico_junior, tecnico_senior, administrativo, pasante,
dueno), el chat de
Telegram y si está activo (`base.EQUIPO_COLUMNAS`). Esta pieza solo LEE. Cada lector tiene su llave propia (una variable por
lector: `PERSONAS_EQUIPO_LLAVE_PROYECTOS`, `_LUCY`, `_NATALIA`, `_REGISTRO`, `_RECONOCIMIENTO`, `_FINANZAS`), en la cabecera `X-Personas-Equipo-Llave`:

  POST /api/servicio/personas/equipo/miembros   {}            -> 200 {"miembros": [{id, nombre, perfiles, chat, activo}, ...]}
                                                                   (con `telefono` además SOLO para la llave de Registro)
  POST /api/servicio/personas/equipo/chat       {"chat": t}   -> 200 {"persona": {id, nombre, perfiles, chat, activo}} o {"persona": null}

Reglas: solo fichas con la marca, no unidas ni guardadas aparte. Los perfiles son una lista de textos normalizados, sin lista cerrada: sale
lo que está guardado (lo decide el catálogo de Credenciales). La búsqueda por chat solo contesta a un miembro ACTIVO; si dos miembros activos tienen el mismo chat, 409 y no se elige
ninguno. Estas lecturas no escriben nada.

Pieza 1 de Credenciales (7-dic-2026, `disenos/equipo-en-personas/DISENO-CREDENCIALES.md` §6): SOLO la llave de Registro
(`PERSONAS_EQUIPO_LLAVE_REGISTRO`, lector «registro») puede llamar a estas dos rutas; cualquier otra llave, 401 y no se lee ni escribe nada:
  POST /api/servicio/personas/equipo/buscar    {"q": t, "limite": 1 a 12} -> 200 {"personas": [{id, nombre, equipo, activo, perfiles}, ...]}
                                                 (fichas no unidas ni guardadas aparte; `q` de menos de 2 letras: lista vacía, sin leer)
  POST /api/servicio/personas/equipo/acceso    {"persona_id": n, "equipo": sí/no, "activo": sí/no, "perfiles": [t, ...]}
                                                 -> 200 {"ok": true, "persona": {id, nombre, equipo, activo, perfiles}}
     Cambia SOLO la marca de equipo, `equipo_activo` y `equipo_perfiles` de una ficha que ya existe. Nunca crea fichas ni toca
     nombre, teléfono, chat ni notas. Cualquier otro campo, o un tipo malo: 400 y no se escribe. Ficha inexistente: 404 (no crea).
     Ficha unida o guardada aparte: 409. Al terminar relee la ficha: si no coincide con lo pedido, 502 con `sin_confirmar`.
     Quitar acceso = `activo` no y `perfiles` vacío; la ficha queda en el equipo (marca sí).
 `telefono` (solo a Registro) es el teléfono PRINCIPAL de la ficha (la casilla `telefono`, la misma que usa `personas._telefono_de_ficha`
para decir el número de una identidad), en dígitos con el 1 de país; si la casilla no es un teléfono, sale `null`. El secundario (`telefono_2`) no sale.
Ninguna respuesta trae correo, notas ni ids de otra tabla; `/equipo/chat` no trae teléfono.

Sin copia: esto lee la ficha de Personas en vivo. Las rutas que ya existen NO muestran estas columnas: `fichas` e `identidad`, que
devuelven la ficha entera, las quitan (`personas.sin_columnas_del_equipo`); las demás piden sus campos y no las incluyen. Esas pruebas
están en `tests/test_equipo.py` (Q11, Q13 a Q15), con las columnas presentes en el doble.
"""
import hmac

import base
import personas
import personas_escritura_rutas
import personas_servicio_rutas

LECTORES = ("proyectos", "lucy", "natalia", "registro", "reconocimiento", "finanzas")
# El contrato de estos es la lista de miembros (reconocimiento: CONTRATOS.md P4; finanzas: REPORTE-MENSUAL-CONTRATO.md 2.1): `chat` no se les abre.
LECTORES_SOLO_MIEMBROS = ("reconocimiento", "finanzas")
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


# --- Pieza 1 de Credenciales (7-dic-2026): buscar una ficha y cambiar su acceso. Solo la llave de Registro (ver la cabecera). ---
EQUIPO_BUSCAR_RUTA = "/api/servicio/personas/equipo/buscar"
EQUIPO_ACCESO_RUTA = "/api/servicio/personas/equipo/acceso"
RUTAS_DE_CREDENCIALES = (EQUIPO_BUSCAR_RUTA, EQUIPO_ACCESO_RUTA)
LECTOR_DE_CREDENCIALES = "registro"   # la llave de Registro (`PERSONAS_EQUIPO_LLAVE_REGISTRO`) es la que usa Credenciales
# Lo ÚNICO que la ruta `acceso` puede escribir en una ficha: la marca, el activo y los perfiles. Sale de `base.EQUIPO_COLUMNAS`, no
# se teclea; `tests/test_equipo_credenciales.py` compara con los PATCH reales que manda.
COLUMNAS_QUE_ESCRIBE_ACCESO = (_COL["marca"], _COL["activo"], _COL["perfiles"])
ACCESO_CAMPOS = ("persona_id", "equipo", "activo", "perfiles")
BUSCAR_CAMPOS = personas_servicio_rutas.PERSONA_CAMPOS_BUSCAR + "," + ",".join(COLUMNAS_QUE_ESCRIBE_ACCESO)
ACCESO_CAMPOS_LEER = "Id,nombre,unida_a,quitada_el," + ",".join(COLUMNAS_QUE_ESCRIBE_ACCESO)
BUSCAR_LIMITE_MAX = personas_servicio_rutas.BUSCAR_LIMITE_MAX
ERROR_NO_SE_GUARDO = personas_escritura_rutas.ERROR_NO_SE_GUARDO


def _estado_de(fila):
    """Lo que Credenciales ve de la ficha: si está en el equipo, si está activa y sus perfiles (los que da la lectura, normalizados)."""
    return {"equipo": fila.get(_COL["marca"]) is True, "activo": fila.get(_COL["activo"]) is True,
            "perfiles": base.perfiles_de(fila.get(_COL["perfiles"]))}


def _entero_positivo(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _cuerpo_buscar_valido(cuerpo):
    return (isinstance(cuerpo, dict) and set(cuerpo) == {"q", "limite"} and isinstance(cuerpo["q"], str)
            and isinstance(cuerpo["limite"], int) and not isinstance(cuerpo["limite"], bool) and 1 <= cuerpo["limite"] <= BUSCAR_LIMITE_MAX)


def buscar(s, cuerpo):
    """`POST .../equipo/buscar`: las fichas que casan con `q` (la regla del buscador de Personas, `personas.buscar_en_fichas`), sin
    unidas ni guardadas aparte. Cada una trae solo `id, nombre, equipo, activo, perfiles`: ni teléfono, ni correo, ni notas.
    `q` de menos de 2 letras: lista vacía y no se lee la base. Si la base no contesta: 502, nunca una lista vacía falsa."""
    if not _cuerpo_buscar_valido(cuerpo):
        return 400, {"ok": False, "error": "El pedido de buscar es {\"q\": \"…\", \"limite\": 1 a %d}." % BUSCAR_LIMITE_MAX}
    q = cuerpo["q"].strip()
    if len(q) < personas_servicio_rutas.BUSCAR_TEXTO_MINIMO:
        return 200, {"personas": []}
    try:
        filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, BUSCAR_CAMPOS)
    except Exception:                                    # noqa: BLE001 — cualquier fallo de lectura: no hay lista firme que dar
        return 502, dict(personas_servicio_rutas.ERROR_FIJO_LECTURA)
    fichas = [f for f in filas if not personas.ficha_fuera(f) and personas._anotaciones_entero(f.get("Id")) is not None]
    casan = personas.buscar_en_fichas(fichas, q, cuerpo["limite"])
    return 200, {"personas": [dict(id=personas._anotaciones_entero(f.get("Id")), nombre=f.get("nombre"), **_estado_de(f)) for f in casan]}


def _cuerpo_acceso_valido(cuerpo):
    return (isinstance(cuerpo, dict) and set(cuerpo) == set(ACCESO_CAMPOS) and _entero_positivo(cuerpo["persona_id"])
            and isinstance(cuerpo["equipo"], bool) and isinstance(cuerpo["activo"], bool) and isinstance(cuerpo["perfiles"], list))


def _perfiles_pedidos(lista):
    """Los perfiles del pedido normalizados y sin repetir, en su orden. `None` si alguno no sirve (`base.normalizar_perfil`)."""
    salida = []
    for valor in lista:
        perfil = base.normalizar_perfil(valor)
        if perfil is None:
            return None
        if perfil not in salida:
            salida.append(perfil)
    return salida


def _sin_confirmar(detalle):
    return 502, {"ok": False, "error": base.MENSAJE_FALLO_TRAS_ESCRIBIR + detalle, "sin_confirmar": True}


def acceso(s, cuerpo):
    """`POST .../equipo/acceso`: cambia la marca de equipo, `equipo_activo` y `equipo_perfiles` de UNA ficha que ya existe, bajo su
    candado. Escribe con un solo PATCH de esas tres columnas y el `Id`; no crea nada. Antes de escribir relee la ficha (inexistente
    → 404; unida o guardada aparte → 409). Después de escribir relee y compara: si no coincide, 502 con `sin_confirmar`."""
    if not _cuerpo_acceso_valido(cuerpo):
        return 400, {"ok": False, "error": "El pedido de acceso es {persona_id: entero, equipo: sí o no, activo: sí o no, "
                                           "perfiles: [textos]}. Nada más."}
    perfiles = _perfiles_pedidos(cuerpo["perfiles"])
    if perfiles is None:
        return 400, {"ok": False, "error": "Un perfil no sirve: texto no vacío, sin coma y de hasta %d letras." % base.PERFIL_LARGO_MAX}
    pid = cuerpo["persona_id"]
    ruta_ficha = "/api/v2/tables/%s/records/%d" % (s.T_PERSONAS, pid)
    with personas._candado_de_ficha(pid):
        try:
            fila = s.nc("GET", ruta_ficha, query={"fields": ACCESO_CAMPOS_LEER})
        except s.ErrorDeNocodb as e:
            if e.status == 404:
                return 404, {"ok": False, "error": "No hay ficha con ese Id. No se guardó."}
            return 502, dict(personas_servicio_rutas.ERROR_FIJO_LECTURA)
        except Exception:                                # noqa: BLE001
            return 502, dict(personas_servicio_rutas.ERROR_FIJO_LECTURA)
        if not isinstance(fila, dict) or personas._anotaciones_entero(fila.get("Id")) is None:
            return 404, {"ok": False, "error": "No hay ficha con ese Id. No se guardó."}
        if personas.ficha_fuera(fila):
            return 409, {"ok": False, "error": "La ficha está unida o guardada aparte: su acceso no se cambia desde aquí. No se guardó."}
        cambio = {"Id": pid, _COL["marca"]: cuerpo["equipo"], _COL["activo"]: cuerpo["activo"], _COL["perfiles"]: ",".join(perfiles) or None}
        try:
            s.escribir_columnas_de_ficha(cambio)         # P4a: directo a Postgres, solo las tres columnas del equipo
        except Exception as e:                           # noqa: BLE001
            if s.escrituras_mandadas_en_este_pedido() > 0:
                return _sin_confirmar("Personas no contestó como se esperaba (%s)." % type(e).__name__)
            return 502, {"ok": False, "error": ERROR_NO_SE_GUARDO}
        try:
            releida = s.nc("GET", ruta_ficha, query={"fields": ACCESO_CAMPOS_LEER})
        except Exception as e:                           # noqa: BLE001
            return _sin_confirmar("no se pudo releer la ficha (%s)." % type(e).__name__)
    if not isinstance(releida, dict):
        return _sin_confirmar("la ficha releída no es una ficha.")
    estado = _estado_de(releida)
    if estado != {"equipo": cuerpo["equipo"], "activo": cuerpo["activo"], "perfiles": perfiles}:
        return _sin_confirmar("al releer, la ficha no tiene lo que se mandó.")
    return 200, {"ok": True, "persona": dict(id=pid, nombre=releida.get("nombre"), **estado)}
