# -*- coding: utf-8 -*-
"""LAS RUTAS DE LECTURA DE PERSONAS PARA MERCADEO (P2 de `disenos/mercadeo-programa-aparte/DISENO.md`, sección 4.8).

Las llama Mercadeo, cuando pase al programa aparte, con la llave `PERSONAS_LECTURA_LLAVE` (cabecera `X-Personas-Lectura-Llave`,
permiso `lee_personas_mercadeo`). En P2 nadie las llama todavía.

Rutas (todas de SOLO LECTURA: ninguna escribe, ninguna pasa un `PATCH`, `POST` o `DELETE` a la base):
  POST /api/servicio/personas/identidad   {"identidad": "<teléfono o ID de WhatsApp>"}  → clave, número y fichas de ESA identidad
  POST /api/servicio/personas/fichas      {}                                             → TODA la tabla de fichas, sin filtrar
  POST /api/servicio/personas/pagina      {q, orden, desde, limite, ver, col}           → una página de la lista (`portal_personas_pagina`)
  POST /api/servicio/personas/anotaciones {campos?, where?}                             → filas de la tabla de anotaciones
  GET  /api/servicio/personas/config                                                    → constantes `PORTAL_*` y nombres de error
  POST /api/servicio/personas/opciones    {}                                             → opciones de los campos de selección (`opciones`)
  POST /api/servicio/personas/reglas      {celdas?, fichas?, identidades?, fechas?}      → las reglas de Personas, en un lote (`reglas`)
  POST /api/servicio/personas/permisos    {"fichas": [Id, …]}                            → el permiso de cada ficha (`permisos`)
  POST /api/servicio/personas/con-actividad {}                                           → la lista con su actividad (`con_actividad`)
  POST /api/servicio/mercadeo/personas    {"accion": "lista"|"audiencia", …}             → la lista y la audiencia de Mercadeo (`mercadeo_personas`)
Las cuatro últimas son las de la App de registro (`personas_lectura.py` y `mercadeo.py`), con las mismas respuestas.

Cada función devuelve `(codigo, cuerpo)`. `s` es el módulo `server`: se le pide cada nombre al momento de la llamada, igual que la
puerta `mercadeo_personas.Puerta`, para que lo que una prueba reemplaza en `server` lo vea la ruta.

Qué sale por cada una (campos exactos):
  · fichas: todas las columnas que la puerta de datos devuelve para `personas` sin `fields`, MENOS las de la marca de equipo
    (`personas.sin_columnas_del_equipo`; desde la pieza 1 del equipo, 3-dic-2026, esas columnas existen y no salen aquí), leídas con el
    lector ESTRICTO de Personas (`personas._anotaciones_leer_tabla`, el que usan leads y embudo). Salen TODAS las filas, también las
    unidas y las guardadas (`quitada_el`): el filtro se queda en cada consumidor.
  · identidad: `clave` (texto o `null`), `numero` (texto o `null`), `fichas` (filas de `fichas` cuyo teléfono da esa clave, sin las
    guardadas aparte `quitada_el` y sin las columnas de la marca de equipo, igual que `fichas`). Las dos lecturas (el número y las fichas) son el lector ESTRICTO de Personas.
  · anotaciones: las columnas de `campos` (o todas si no hay `campos`) de `T_PERSONAS_ANOTACIONES`, filtradas por `where`, leídas
    con el mismo lector estricto que fichas.
  · pagina: la salida de `personas.portal_personas_pagina` leyendo con el lector ESTRICTO de la lista (`personas._portal_leer_todas_estricta`)
    y el ESTRICTO de asistencias (`personas._portal_leer_asistencias_estricta`), no con los de producción. Es la misma salida que la función
    directa con esos dos lectores; los lectores de producción no cambian.
  · config: `PORTAL_PAGINA`, `PORTAL_PAGINA_MAX`, `PORTAL_BUSQUEDA_MAX`, `PORTAL_ORDEN_POR_OMISION` y `errores` (los dos nombres).

Errores de lectura: `identidad`, `fichas`, `anotaciones` y `pagina` contestan 502 con `ERROR_FIJO_LECTURA` cuando el lector estricto no puede
dar la tabla COMPLETA (respuesta sin `pageInfo`, total que no cuadra o que no es entero, fila ilegible, páginas que no terminan, error de
la base): nunca 200 con una lista corta. `pagina` lee también `asistencias` con el lector ESTRICTO (`_portal_leer_asistencias_estricta`):
las da Sesiones en una sola respuesta (P7); si Sesiones no contesta, corta, da 503 o 401, o no manda una lista de filas, el lector levanta
`PortalNoCargo` y la ruta contesta 502 con el mismo mensaje fijo; nunca 200 con `actividad_vieja` ni con una lista vacía. El lector laxo de
asistencias (`_portal_leer_asistencias`) es el de la lista de producción y de la ficha abierta, y esta ruta no lo usa.

`where` de anotaciones: lista de tripletas `[campo, operador, valor]`, unidas con `~and`. El campo es un identificador; el operador
es uno de `OPERADORES`; el valor es texto de hasta `VALOR_MAX` caracteres SIN `(`, `)`, `,` ni `~` (esos caracteres romperían la
sintaxis `(campo,op,valor)`). Cualquier otra forma es 400 sin leer nada.
"""
import re

import personas
import personas_mercadeo_lista
import personas_natalia

OPERADORES = ("eq", "neq", "gt", "gte", "lt", "lte", "like")
VALOR_MAX = 200
_CAMPO = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
_VALOR_PROHIBIDO = re.compile(r"[(),~]")
ERRORES_CON_NOMBRE = ("PortalNoCargo", "_NoSeSupo")
ERROR_FIJO_LECTURA = {"ok": False, "error": "No se pudo leer Personas. Inténtalo en un momento."}


def _pedido_identidad(cuerpo):
    if isinstance(cuerpo, dict) and set(cuerpo) == {"identidad"} and isinstance(cuerpo["identidad"], str) and cuerpo["identidad"].strip():
        return cuerpo["identidad"].strip(), None
    return None, "El pedido es {\"identidad\": \"…\"}: el teléfono o el ID de WhatsApp, en texto."


def _fichas_para_numero(s, where):
    """Lo que pide la regla de identidades para sacar el número (`Id`, `telefono`, `bsuid`; `igsid` si se pregunta por él), con el lector ESTRICTO de Personas."""
    campos = "Id,telefono,bsuid,igsid" if "(igsid," in where else "Id,telefono,bsuid"
    return personas._anotaciones_leer_tabla(s.T_PERSONAS, campos, where)


def identidad(s, cuerpo):
    # Dos formas nuevas para Natalia (`personas_natalia.py`): un lote de identidades o un correo. La forma de siempre no cambia.
    if isinstance(cuerpo, dict) and set(cuerpo) == {"identidades"}:
        return personas_natalia.leer_identidades(cuerpo)
    if isinstance(cuerpo, dict) and set(cuerpo) in ({"correo"}, {"correo", "unidas"}):
        return personas_natalia.leer_correo(cuerpo)
    ident, error = _pedido_identidad(cuerpo)
    if error:
        return 400, {"ok": False, "error": error}
    try:
        clave = personas.clave_telefono(ident)
        numero = personas.numeros_de_identidades_estricto([ident], lambda where: _fichas_para_numero(s, where))[ident]
        fichas = []
        if clave is not None:
            def casa(f):
                return not personas.ficha_quitada(f) and personas._telefono_de_ficha(f.get("telefono")) == clave

            # Primero de quién es el número (solo tres columnas, sin crédito); después, enteras, solo esas fichas, miradas otra vez.
            ids = [f.get("Id") for f in personas._anotaciones_leer_tabla(s.T_PERSONAS, "Id,telefono,quitada_el") if casa(f)]
            if ids:
                fichas = [personas.sin_columnas_del_equipo(f) for f in personas.fichas_por_numero(ids) if casa(f)]
    except Exception:                                    # noqa: BLE001 — el texto del error no sale (puede traer datos de la base)
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"clave": clave, "numero": numero, "fichas": fichas}


FICHAS_IDS_MAX = 100


def _ids_validos(ids):
    """La lista de ids del pedido `{"ids": [...]}`: enteros >= 1 (sin booleanos), sin repetir. `None` si la forma no sirve."""
    if not isinstance(ids, list):
        return None
    if not all(isinstance(i, int) and not isinstance(i, bool) and i >= 1 for i in ids):
        return None
    return set(ids)


def fichas(s, cuerpo):
    """POST /api/servicio/personas/fichas.

    Con `{}`: TODAS las fichas de la tabla, sin filtrar. Salen también las unidas y las quitadas, con `unida_a` y `quitada_el` crudos
    (el que las quiera sin ellas lo filtra). No tiene parámetro `fuera`: un `?fuera=` no se lee ni se rechaza.

    Con `{"ids": [n, ...]}`: solo esas fichas, con las mismas filas crudas (también unidas y quitadas). Un id que no existe no sale.
    Tope `FICHAS_IDS_MAX` ids distintos: más, 400. Otra forma (no es lista, un id que no es entero >= 1, otra clave) → 400."""
    if cuerpo == {}:
        pedidos = None
    elif isinstance(cuerpo, dict) and set(cuerpo) == {"ids"}:
        pedidos = _ids_validos(cuerpo["ids"])
        if pedidos is None:
            return 400, {"ok": False, "error": "El pedido de fichas es {} o {\"ids\": [números enteros mayores que 0]}."}
        if len(pedidos) > FICHAS_IDS_MAX:
            return 400, {"ok": False, "error": "Demasiados ids: el máximo es %d." % FICHAS_IDS_MAX}
    else:
        return 400, {"ok": False, "error": "El pedido de fichas es {} o {\"ids\": [números enteros mayores que 0]}."}
    try:
        filas = (personas._anotaciones_leer_tabla(s.T_PERSONAS) if pedidos is None else personas.fichas_por_numero(pedidos))
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: no hay lista completa
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, [personas.sin_columnas_del_equipo(f) for f in filas]


TIPOS_DE_SELECCION = {"SingleSelect": False, "MultiSelect": True}     # uidt -> ¿acepta varias?


def opciones(s, cuerpo):
    """POST /api/servicio/personas/opciones con `{}`: las opciones de TODOS los campos de selección de la ficha.

    200 {"campos": {"<columna>": {"varias": true|false, "opciones": ["…", …]}, …}}. Los campos salen del esquema de Personas
    (`esquema_personas.json`, por `_opciones_select`): todo `SingleSelect` y `MultiSelect`, sin lista escrita aquí. No lee la base ni
    la base. Si no se puede dar completo (ningún campo de selección, o uno sin opciones): 502 con `ERROR_FIJO_LECTURA`; nunca 200 con
    un mapa o una lista vacía. `equipo_perfiles` sale con la lista del esquema, pero Personas no valida ese campo contra ella
    (`base.normalizar_perfil`). Otro cuerpo: 400."""
    if cuerpo != {}:
        return 400, {"ok": False, "error": "El pedido de opciones es {}."}
    try:
        campos = {}
        for col in s._opciones_select(s.T_PERSONAS, None, columnas=s.TODAS_LAS_COLUMNAS):
            if col.get("uidt") not in TIPOS_DE_SELECCION:
                continue
            lista = s._opciones_de_columna(col)
            if not lista or not all(isinstance(o, str) and o for o in lista):
                raise ValueError("campo de selección sin opciones")
            campos[col["title"]] = {"varias": TIPOS_DE_SELECCION[col["uidt"]], "opciones": lista}
        if not campos:
            raise ValueError("sin campos de selección")
    except Exception:                                    # noqa: BLE001 — nunca una respuesta a medias
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"campos": campos}


def columnas(s, cuerpo):
    """POST /api/servicio/personas/columnas con `{}`: TODAS las columnas de la ficha con su tipo.

    200 {"columnas": [{"nombre": "<columna>", "tipo": "<tipo>"}, …]}, en el orden del esquema de Personas (`esquema_personas.json`, por
    `_opciones_select`). `nombre` es el título y `tipo` el `uidt` del esquema (`PhoneNumber`, `MultiSelect`…). No lee
    la base. Las opciones de los campos de selección las da `opciones`. Si no se puede dar completo (ninguna columna, una sin
    nombre o sin tipo, o un nombre repetido): 502 con `ERROR_FIJO_LECTURA`; nunca 200 con una lista a medias. Otro cuerpo: 400."""
    if cuerpo != {}:
        return 400, {"ok": False, "error": "El pedido de columnas es {}."}
    try:
        lista = [{"nombre": col["title"], "tipo": col["uidt"]}
                 for col in s._opciones_select(s.T_PERSONAS, None, columnas=s.TODAS_LAS_COLUMNAS)]
        if not lista or not all(isinstance(v, str) and v for c in lista for v in c.values()):
            raise ValueError("columna sin nombre o sin tipo")
        if len({c["nombre"] for c in lista}) != len(lista):
            raise ValueError("nombre de columna repetido")
    except Exception:                                    # noqa: BLE001 — nunca una respuesta a medias
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"columnas": lista}


def _campos_validos(campos):
    if campos is None:
        return None
    if not isinstance(campos, str):
        return "campos"
    partes = [c.strip() for c in campos.split(",")]
    if not partes or any(not _CAMPO.match(c) for c in partes):
        return "campos"
    return ",".join(partes)


def _where_valido(where):
    if where is None:
        return None, None
    if not isinstance(where, list) or not where:
        return None, "where"
    trozos = []
    for t in where:
        if not (isinstance(t, list) and len(t) == 3):
            return None, "where"
        campo, op, valor = t
        if not (isinstance(campo, str) and _CAMPO.match(campo)) or op not in OPERADORES:
            return None, "where"
        if not isinstance(valor, str) or len(valor) > VALOR_MAX or _VALOR_PROHIBIDO.search(valor):
            return None, "where"
        trozos.append("(%s,%s,%s)" % (campo, op, valor))
    return "~and".join(trozos), None


def anotaciones(s, cuerpo):
    if not isinstance(cuerpo, dict) or not set(cuerpo) <= {"campos", "where"}:
        return 400, {"ok": False, "error": "El pedido de anotaciones es {campos?, where?}."}
    campos = _campos_validos(cuerpo.get("campos"))
    if campos == "campos":
        return 400, {"ok": False, "error": "campos: nombres de columna separados por coma."}
    where, error = _where_valido(cuerpo.get("where"))
    if error:
        return 400, {"ok": False, "error": "where: lista de [campo, operador, valor] con operadores conocidos y valores sin ( ) , ~."}
    if not s.T_PERSONAS_ANOTACIONES:
        return 503, {"ok": False, "error": "La tabla de anotaciones no está configurada."}
    try:
        filas = personas._anotaciones_leer_tabla(s.T_PERSONAS_ANOTACIONES, campos, where)
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: no hay lista completa
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, filas


def pagina(s, cuerpo):
    claves = {"q", "orden", "desde", "limite", "ver", "col"}
    if not isinstance(cuerpo, dict) or not set(cuerpo) <= claves:
        return 400, {"ok": False, "error": "El pedido de pagina es {q?, orden?, desde?, limite?, ver?, col?}."}
    q = cuerpo.get("q", "")
    orden = cuerpo.get("orden", "asc")
    desde = cuerpo.get("desde", 0)
    limite = cuerpo.get("limite", personas.PORTAL_PAGINA)
    ver = cuerpo.get("ver")
    col = cuerpo.get("col", personas.PORTAL_ORDEN_POR_OMISION)
    malos = (not isinstance(q, str) or len(q) > personas.PORTAL_BUSQUEDA_MAX
             or orden not in ("asc", "desc")
             or isinstance(desde, bool) or not isinstance(desde, int) or desde < 0
             or isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= personas.PORTAL_PAGINA_MAX
             or col not in personas.PORTAL_ORDENABLES
             or (ver is not None and (isinstance(ver, bool) or not isinstance(ver, int))))
    if malos:
        return 400, {"ok": False, "error": "Parámetros de la página fuera de forma."}
    try:
        salida = personas.portal_personas_pagina(q, orden, desde, limite, ver=ver, col=col, leer=personas._portal_leer_todas_estricta,
                                                 leer_asistencias=personas._portal_leer_asistencias_estricta)
    except Exception as e:                               # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: no hay lista completa
        if type(e).__name__ in ERRORES_CON_NOMBRE:
            return 502, dict(ERROR_FIJO_LECTURA)
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, salida


def config(s):
    return 200, {"PORTAL_PAGINA": personas.PORTAL_PAGINA,
                 "PORTAL_PAGINA_MAX": personas.PORTAL_PAGINA_MAX,
                 "PORTAL_BUSQUEDA_MAX": personas.PORTAL_BUSQUEDA_MAX,
                 "PORTAL_ORDEN_POR_OMISION": personas.PORTAL_ORDEN_POR_OMISION,
                 "errores": list(ERRORES_CON_NOMBRE)}


# ---------- lo que la App de registro calculaba para Mercadeo: `reglas`, `permisos`, `con-actividad` y `mercadeo/personas` ----------
# Copiado de `personas_lectura.py` de la App (main 5666692e) para que Mercadeo lo pida aquí. Mismos topes, textos y códigos.
REGLAS_LOTE_MAX = 1000
REGLAS_TEXTO_MAX = 200
REGLAS_CLAVES = ("celdas", "fichas", "identidades", "fechas")
REGLAS_TIPOS_FECHA = ("fecha", "cumple")
REGLAS_PIDE_FICHAS = "Id,telefono,bsuid,quitada_el"
PERMISOS_FORMA = ("El pedido es {\"fichas\": [Id, …]}: Id enteros mayores que cero, hasta %d. Sin otra clave."
                  % REGLAS_LOTE_MAX)
PERMISOS_INTENTOS_DE_LECTURA = 3
PERMISOS_CAMPOS_ANOTACIONES = "Id,ficha_id,clase,valor,canal,dicho_el,quien,cuando"
PERMISOS_CAMPOS_MARCAS = "Id,unida_a"
CON_ACTIVIDAD_FORMA = "El pedido de con-actividad es {}: no lleva parámetros."
MERCADEO_PERSONAS_ACCIONES = ("lista", "audiencia")
MERCADEO_PERSONAS_CLAVES_LISTA = ("q", "tiene", "desde", "limite")
MERCADEO_PERSONAS_FORMA = ("El pedido es {\"accion\": \"lista\", \"q\": {q?, tiene?, desde?, limite?}} o "
                           "{\"accion\": \"audiencia\", \"busqueda\": \"…\", \"tiene\": [canales]}. Textos de hasta %d letras."
                           % REGLAS_TEXTO_MAX)


def _es_id(v):
    """Un `Id` de ficha: entero de verdad (ni `True`, ni texto, ni decimal) y mayor que cero."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


def _texto_o_nulo(v):
    return v is None or (isinstance(v, str) and len(v) <= REGLAS_TEXTO_MAX)


def reglas(s, cuerpo):
    """POST /api/servicio/personas/reglas: las reglas de Personas por lote, en el mismo orden que el pedido.

    `claves` (`clave_telefono` de cada celda), `quitadas` ({Id: bool}; un Id que no está sale null), `numeros` ({identidad: número o
    null}, sin las guardadas aparte) y `fechas` (número de día, [mes, día] o null). La tabla de fichas se lee una vez y solo si hace
    falta. Lectura que no se da completa: 502. Lote de más de `REGLAS_LOTE_MAX` o forma distinta: 400 sin leer."""
    if not isinstance(cuerpo, dict) or not set(cuerpo) <= set(REGLAS_CLAVES):
        return 400, {"ok": False, "error": "El pedido de reglas es {celdas?, fichas?, identidades?, fechas?}."}
    celdas, fichas_ids = cuerpo.get("celdas", []), cuerpo.get("fichas", [])
    identidades, fechas = cuerpo.get("identidades", []), cuerpo.get("fechas", [])
    if not all(isinstance(x, list) for x in (celdas, fichas_ids, identidades, fechas)):
        return 400, {"ok": False, "error": "Cada parte del lote de reglas es una lista."}
    if any(len(x) > REGLAS_LOTE_MAX for x in (celdas, fichas_ids, identidades, fechas)):
        return 400, {"ok": False, "error": "El lote de reglas pasa de %d por lista. No se leyó nada." % REGLAS_LOTE_MAX}
    forma = (all(_texto_o_nulo(c) for c in celdas)
             and all(_es_id(f) for f in fichas_ids)
             and all(isinstance(i, str) and len(i) <= REGLAS_TEXTO_MAX for i in identidades)
             and all(isinstance(f, dict) and set(f) == {"valor", "tipo"} and f["tipo"] in REGLAS_TIPOS_FECHA and _texto_o_nulo(f["valor"])
                     for f in fechas))
    if not forma:
        return 400, {"ok": False, "error": "celdas: texto o null; fichas: Id enteros; identidades: texto; "
                                           "fechas: {valor, tipo} con tipo fecha o cumple. Texto de hasta %d." % REGLAS_TEXTO_MAX}
    try:
        claves = [personas.clave_telefono(c) for c in celdas]
        leida = []                                            # la tabla se lee UNA vez por pedido, y solo si alguien la pide

        def tabla():
            if not leida:
                leida.append(personas._anotaciones_leer_tabla(
                    s.T_PERSONAS, personas.campos_de_identidad(REGLAS_PIDE_FICHAS, identidades)))
            return leida[0]

        quitadas, numeros = {}, {}
        if fichas_ids:
            quitada_de = {f.get("Id"): personas.ficha_quitada(f) for f in tabla()}
            quitadas = {i: quitada_de.get(i) for i in fichas_ids}
        if identidades:
            numeros = personas.numeros_de_identidades_estricto(
                identidades, lambda _donde: [f for f in tabla() if not personas.ficha_quitada(f)])
        leidas = []
        for f in fechas:
            if f["tipo"] == "fecha":
                leidas.append(personas._leer_fecha(f["valor"]))
            else:
                cumple = personas._leer_cumple(f["valor"])
                leidas.append(None if cumple is None else list(cumple))
    except Exception:                                    # noqa: BLE001 — el texto del error no sale (puede traer datos)
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"claves": claves, "quitadas": quitadas, "numeros": numeros, "fechas": leidas}


def _permisos_leer(tabla, campos):
    """La tabla entera por el lector estricto; si cambió mientras se leía se repite (`PERMISOS_INTENTOS_DE_LECTURA`)."""
    for intento in range(PERMISOS_INTENTOS_DE_LECTURA):
        try:
            return personas._anotaciones_leer_tabla(tabla, campos)
        except personas._NoSeSupo as e:
            if e.motivo != "lectura_cambio" or intento == PERMISOS_INTENTOS_DE_LECTURA - 1:
                raise


def permisos(s, cuerpo):
    """POST /api/servicio/personas/permisos con {"fichas": [Id, …]}: {"permisos": {Id: permiso}, "falla": bool}.

    Cada permiso es `sin_preguntar`, `si`, `no`, `baja` o `no_se_supo` (la baja se mira en el grupo de fichas unidas). Si las
    anotaciones o las marcas de unión no se pudieron leer: 200 con `falla` verdadero y todos `no_se_supo`, como la App. Sin tabla de
    anotaciones: 503."""
    if not isinstance(cuerpo, dict) or set(cuerpo) != {"fichas"} or not isinstance(cuerpo["fichas"], list):
        return 400, {"ok": False, "error": PERMISOS_FORMA}
    ids = cuerpo["fichas"]
    if len(ids) > REGLAS_LOTE_MAX:
        return 400, {"ok": False, "error": "El lote de permisos pasa de %d fichas. No se leyó nada." % REGLAS_LOTE_MAX}
    if not all(_es_id(f) for f in ids):
        return 400, {"ok": False, "error": PERMISOS_FORMA}
    tabla = (s.T_PERSONAS_ANOTACIONES or "").strip()
    if not tabla:
        return 503, {"ok": False, "error": "La tabla de anotaciones no está configurada."}
    try:
        try:
            filas = _permisos_leer(tabla, PERMISOS_CAMPOS_ANOTACIONES)
            marcas = _permisos_leer(s.T_PERSONAS, PERMISOS_CAMPOS_MARCAS)
        except Exception as e:  # noqa: BLE001 — cada ficha dice «no se supo» y `falla` lo dice
            print("[permisos] no se pudieron leer las anotaciones (%s)" % type(e).__name__)
            return 200, {"permisos": {i: "no_se_supo" for i in ids}, "falla": True}
        salida = {}
        for i in ids:
            try:
                estado = personas.anotaciones_estado(personas.anotaciones_grupo(i, marcas), filas)
                salida[i] = estado["permiso"] if estado.get("sabido") is True else "no_se_supo"
            except personas._NoSeSupo:
                salida[i] = "no_se_supo"
    except Exception:                                    # noqa: BLE001 — el texto del error no sale (puede traer datos)
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"permisos": salida, "falla": False}


def con_actividad(s, cuerpo):
    """POST /api/servicio/personas/con-actividad con {}: {"filas": [...], "vieja": bool}, `portal_personas_con_actividad()` entera.

    Las asistencias las da Sesiones; si no se pudieron leer es 200 con `vieja` verdadero (las filas llevan lo guardado), como la App.
    Si no se pudo leer la tabla de personas: 502."""
    if cuerpo != {}:
        return 400, {"ok": False, "error": CON_ACTIVIDAD_FORMA}
    try:
        filas, vieja = personas.portal_personas_con_actividad()
    except Exception:                                    # noqa: BLE001 — el texto del error no sale (puede traer datos)
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"filas": filas, "vieja": bool(vieja)}


def mercadeo_personas(s, cuerpo):
    """POST /api/servicio/mercadeo/personas: la lista y la audiencia de Mercadeo (`personas_mercadeo_lista`).

    `{"accion": "lista", "q": {q?, tiene?, desde?, limite?}}` (textos) responde lo de `lista_de_personas`; si no se pudieron leer las
    asistencias lleva `actividad_vieja`. `{"accion": "audiencia", "busqueda": "…", "tiene": [canales]}` responde la lista de filas;
    esta forma no puede llevar la bandera: con Sesiones caída, `Visitas` y `Ultima_visita` son lo guardado (igual que en la App).
    Forma distinta: 400 sin leer."""
    if not isinstance(cuerpo, dict) or cuerpo.get("accion") not in MERCADEO_PERSONAS_ACCIONES:
        return 400, {"ok": False, "error": MERCADEO_PERSONAS_FORMA}
    if cuerpo["accion"] == "lista":
        return _mercadeo_personas_lista(cuerpo)
    return _mercadeo_personas_audiencia(cuerpo)


def _mercadeo_personas_lista(cuerpo):
    q = cuerpo.get("q")
    if set(cuerpo) != {"accion", "q"} or not isinstance(q, dict) or not set(q) <= set(MERCADEO_PERSONAS_CLAVES_LISTA):
        return 400, {"ok": False, "error": MERCADEO_PERSONAS_FORMA}
    if not all(isinstance(v, str) and len(v) <= REGLAS_TEXTO_MAX for v in q.values()):
        return 400, {"ok": False, "error": MERCADEO_PERSONAS_FORMA}
    try:
        return personas_mercadeo_lista.lista_de_personas(dict(q))
    except Exception:                                    # noqa: BLE001 — no hay lista completa, y el texto del error no sale
        return 502, dict(ERROR_FIJO_LECTURA)


def _mercadeo_personas_audiencia(cuerpo):
    busqueda, tiene = cuerpo.get("busqueda"), cuerpo.get("tiene")
    if (set(cuerpo) != {"accion", "busqueda", "tiene"} or not isinstance(busqueda, str) or len(busqueda) > REGLAS_TEXTO_MAX
            or not isinstance(tiene, list) or len(tiene) > REGLAS_LOTE_MAX):
        return 400, {"ok": False, "error": MERCADEO_PERSONAS_FORMA}
    canales = personas_mercadeo_lista.TIENE
    if any(not isinstance(c, str) or c not in canales for c in tiene):
        return 400, {"ok": False, "error": "tiene solo puede traer: " + ", ".join(canales) + " (en una lista)."}
    texto = ",".join(c for c in canales if c in tiene)     # la forma canónica: en el orden de los canales, sin repetir
    _, error = personas_mercadeo_lista.filtro_valido(busqueda, texto)
    if error:
        return 400, {"ok": False, "error": error}
    try:
        filas = personas_mercadeo_lista.audiencia(busqueda, texto)
    except Exception:                                    # noqa: BLE001 — no hay lista completa, y el texto no sale
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, filas
