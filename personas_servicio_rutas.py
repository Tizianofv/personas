# -*- coding: utf-8 -*-
"""LAS CUATRO RUTAS DE SERVICIO DE PERSONAS QUE PIDEN REGISTRO Y CAJA. Solo lectura.

Forma tomada del encargo de la sala (4-nov-2026), que cita `disenos/personas-programa-aparte/DISENO.md` (paso 4 y tabla de la
sección 3) y `disenos/registro-caja-programa-aparte/DISENO.md` 2.1.1. Esos archivos no se leyeron desde este árbol.

Rutas (en `PERSONAS_LECTURA_POST` de `server.py`, despachadas por `Handler.personas_lectura_post`, que valida cada una con SU llave:
cabecera `X-Personas-Registro-Llave`, variable `PERSONAS_REGISTRO_LLAVE`. La de Mercadeo (`X-Personas-Lectura-Llave`,
`PERSONAS_LECTURA_LLAVE`) NO las abre, y la de Registro no abre las de Mercadeo. El agente `personas_registro` de la tabla de credenciales
da el permiso `lee_personas_registro`):
  POST /api/servicio/personas/credito  {"telefono": "<texto>"}
       → 200 {"credito": <número>, "persona_id": <entero o null>}. Sin ficha: credito 0, persona_id null.
  POST /api/servicio/personas/buscar   {"q": "<texto>", "limite": <entero 1..12>}
       → 200 {"personas": [ficha, …]}, con las fichas que devuelve `personas.buscar_personas` (mismo score, mismo orden).
         Con `q` de menos de 2 caracteres (después de recortar) → {"personas": []} SIN leer Personas.
  POST /api/servicio/personas/proyectos/buscar   (llave PROPIA de Proyectos, `X-Personas-Proyectos-Llave`, en `servidor.py`)
       mismo pedido {"q", "limite"}, misma regla (`buscar_para_proyectos` usa `_fichas_que_busca`, la de `buscar`); la respuesta
       es {"personas": [{"id", "nombre"}, …]}: solo esos dos campos, en el mismo orden de ids.
  POST /api/servicio/personas/creditos-vivos  {}
       → 200 {"fichas": [ {Id, nombre, telefono, credito}, … ]}: las de `personas.fichas_con_credito_vivo()` (credito > 0, lista bruta).
         Hay créditos vivos si la lista no está vacía. Ante fallo: 502.
  POST /api/servicio/personas/bandeja  {"estados": [...], "campos": "...", "pagina": <1..1000>, "tope": <1..1000>, "cursor": <0 o más>}
       → 200 {"filas": [fila, …], "ultima": <bool>}. Forma del cliente de Registro (`personas_cliente.py`): una sola llamada para todos los
         estados, filas por `Id` mayor que `cursor` (los `Id` son únicos en la tabla), cada fila con su `estado`, en orden de `Id`.
         `pagina` son las filas por lectura de NocoDB. `tope` son las lecturas de NocoDB que se permiten, contadas juntas para todos los estados
         (como el cuadro); cada estado hace siempre su primera lectura. Si el tope corta antes de terminar: 200 con las filas que quedan
         hasta el `Id` confirmado de todos los estados, y `ultima` falso. Solo 502 si NocoDB falla o no confirma una página.
         NocoDB que no confirma una página, o que falla: 502. Si el tope corta, NO es 502: ver arriba.

Cada función devuelve `(codigo, cuerpo)` y recibe `s`, el módulo `server`, igual que `personas_lectura`.

Lectura: las cuatro usan el lector ESTRICTO de Personas (`personas._anotaciones_leer_tabla`), no `nc_list_all` ni `get_personas`:
`nc_list_all` da por última una respuesta sin `pageInfo` y `get_personas` la toma como lista completa, y eso daría un vacío falso.
Ante cualquier fallo de la lectura: 502 con mensaje fijo, nunca una lista vacía ni un crédito 0.

No pasan por `personas_servicio.Puerta`: esa puerta es para los módulos de zona (Mercadeo, chat, Proveedores, Lucy). Esta ruta
llama a `personas` directo, igual que `personas_lectura.py`.

La bandeja es de Personas (pregunta 2 de la sección 1 de Caja, cerrada por la sala principal el 4-nov-2026: decisión 2 del diseño de Personas).
Este módulo solo la lee, con `s.T_BANDEJA_PERSONAS`; no cambia quién la llama.
"""
import re

import personas

CREDITO_CAMPOS = "Id,credito"
PERSONA_CAMPOS_BUSCAR = personas.PERSONA_FIELDS + ",unida_a,quitada_el"
BUSCAR_LIMITE_MAX = 12
BUSCAR_TEXTO_MINIMO = 2
# Los estados que lee el cuadro de la entrada de la App (`_cuadro_leer`, `server.py`, en 594ec12). El programa no tiene ninguna prueba que los compare con ese cuadro: el cuadro queda fuera (`PORTAL_FUERA_DEL_PROGRAMA`).
BANDEJA_ESTADOS = ("contado", "descartado")
BANDEJA_PAGINA_MAX = 1000
BANDEJA_TOPE_MAX = 1000
_CAMPO = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
ERROR_FIJO_LECTURA = {"ok": False, "error": "No se pudo leer Personas. Inténtalo en un momento."}
ERROR_FIJO_BANDEJA = {"ok": False, "error": "No se pudo leer la bandeja de la entrada. Inténtalo en un momento."}
ERROR_BANDEJA_SIN_TABLA = {"ok": False, "error": "La bandeja de la entrada no está configurada."}


def _entero_en(v, minimo, maximo):
    """Un entero de verdad (ni `True`, ni texto, ni decimal) entre `minimo` y `maximo` (o sin techo si `maximo` es `None`)."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimo and (maximo is None or v <= maximo)


def _telefono_de_credito(telefono):
    """El mismo recorte que `personas.credito_de_cliente`: solo dígitos, y 10 dígitos reciben el «1» de República Dominicana."""
    tel = re.sub(r"\D", "", str(telefono or ""))
    if len(tel) == 10:
        tel = "1" + tel
    return tel


def credito(s, cuerpo):
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"telefono"} and isinstance(cuerpo["telefono"], str)):
        return 400, {"ok": False, "error": "El pedido de crédito es {\"telefono\": \"…\"}, en texto."}
    tel = _telefono_de_credito(cuerpo["telefono"])
    if not tel:
        return 200, {"credito": 0.0, "persona_id": None}
    try:
        filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, CREDITO_CAMPOS, "(telefono,eq,%s)" % tel)
        if not filas:
            return 200, {"credito": 0.0, "persona_id": None}
        persona_id = personas._anotaciones_entero(filas[0].get("Id"))
        if persona_id is None:
            raise ValueError("Id sin forma de entero")
        return 200, {"credito": float(filas[0].get("credito") or 0), "persona_id": persona_id}
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: no hay dato firme que dar
        return 502, dict(ERROR_FIJO_LECTURA)


def _cuerpo_buscar_valido(cuerpo, maximo=BUSCAR_LIMITE_MAX):
    return (isinstance(cuerpo, dict) and set(cuerpo) == {"q", "limite"} and isinstance(cuerpo["q"], str)
            and _entero_en(cuerpo["limite"], 1, maximo))


def _fichas_que_busca(s, cuerpo, campos=PERSONA_CAMPOS_BUSCAR, quitar=("unida_a", "quitada_el"), fuera=False):
    """La regla del buscador, la misma para `buscar` y para `buscar_para_proyectos`: las fichas que casan, en el orden de
    `personas.buscar_en_fichas`. Con `q` de menos de 2 caracteres, `[]` sin leer. Lanza si Personas no se puede leer.
    `campos` es lo que se pide a NocoDB (la lista fija de `buscar` y de Proyectos; `None` = todas las columnas de la tabla) y
    `quitar` las claves que no salen en la respuesta. Lo usan con sus valores de siempre `buscar` y Proyectos; Lucy pide `None` y `()`.
    `fuera` (`?fuera=1`): salen también las fichas unidas y las quitadas (sin filtrar por `ficha_fuera`); quien llama pone `quitar=()`."""
    q = cuerpo["q"].strip()
    if len(q) < BUSCAR_TEXTO_MINIMO:
        return []
    filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, campos)
    fichas = [{k: v for k, v in f.items() if k not in quitar}
              for f in filas if fuera or not personas.ficha_fuera(f)]
    return personas.buscar_en_fichas(fichas, q, cuerpo["limite"])


def buscar(s, cuerpo, fuera=False):
    """`POST /api/servicio/personas/buscar`. Con `fuera` (`?fuera=1`): también las fichas unidas y las quitadas, con `unida_a` y
    `quitada_el` (no se quitan las claves). Sin `fuera`, la respuesta de siempre."""
    if not _cuerpo_buscar_valido(cuerpo):
        return 400, {"ok": False, "error": "El pedido de buscar es {\"q\": \"…\", \"limite\": 1 a 12}."}
    try:
        return 200, {"personas": _fichas_que_busca(s, cuerpo, quitar=() if fuera else ("unida_a", "quitada_el"), fuera=fuera)}
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista vacía falsa
        return 502, dict(ERROR_FIJO_LECTURA)


LUCY_BUSCAR_LIMITE_MAX = 20     # el tope que tiene hoy el filtro de Lucy (`TOPE_BUSQUEDA`, 20); Proyectos sigue con 12


def buscar_para_lucy(s, cuerpo):
    """La búsqueda para Lucy (`POST /api/servicio/personas/lucy/buscar`, llave `PERSONAS_LUCY_LLAVE`). La MISMA regla que `buscar`
    (`_fichas_que_busca`), con tope de 20 en vez de 12. La respuesta es la ficha ENTERA: todas las columnas que devuelve la tabla
    (`campos=None`), con `Id`, sin lista de campos escrita aquí, sin recortar (PRINCIPIOS 2) y sin las de la marca de equipo (`personas.sin_columnas_del_equipo`).
    Lo que cambia frente al filtro de hoy de Lucy está en diferencias.txt."""
    if not _cuerpo_buscar_valido(cuerpo, LUCY_BUSCAR_LIMITE_MAX):
        return 400, {"ok": False, "error": "El pedido de buscar es {\"q\": \"…\", \"limite\": 1 a 20}."}
    try:
        return 200, {"personas": [personas.sin_columnas_del_equipo(f) for f in _fichas_que_busca(s, cuerpo, campos=None, quitar=())]}
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista vacía falsa
        return 502, dict(ERROR_FIJO_LECTURA)


def buscar_para_proyectos(s, cuerpo):
    """La búsqueda para la página de Proyectos (`POST /api/servicio/personas/proyectos/buscar`, llave propia de Proyectos). Mismo
    pedido y misma regla que `buscar`: los mismos ids en el mismo orden. La respuesta trae SOLO `{id, nombre}`: ni teléfono, ni
    correo, ni notas. Ante fallo de lectura: 502 con el mismo texto fijo."""
    if not _cuerpo_buscar_valido(cuerpo):
        return 400, {"ok": False, "error": "El pedido de buscar es {\"q\": \"…\", \"limite\": 1 a 12}."}
    try:
        fichas = _fichas_que_busca(s, cuerpo)
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista vacía falsa
        return 502, dict(ERROR_FIJO_LECTURA)
    return 200, {"personas": [{"id": f.get("Id"), "nombre": f.get("nombre")} for f in fichas]}


# Tope de ids por pedido de nombres. Cifra del agente de Personas (2-dic-2026): ningún documento de Proyectos la fija todavía
# (busqué en `disenos/tareas-en-proyectos/`); es una elección, y la sala la confirma o la cambia.
NOMBRES_IDS_MAX = 50
UNIDA_CADENA_MAX = 10       # saltos que se siguen de ficha unida a ficha que quedó; más que eso, no se resuelve (la fila sale como unida)


def _dato_de_proyectos(id_, ficha, estado, unida_desde=None):
    """La ficha COMPLETA para Proyectos: todos sus datos, con `id` en vez de `Id`, y `estado` (`viva` o `quitada`). Si vino de una
    ficha unida, `unida_desde` es el id que se pidió (`queda_id`/`sobra_id` de `uniones_personas`: la ficha que quedó es `id`).
    Orden de PRINCIPIOS 2 (Tiziano, 18-dic-2026): «Persona debe pasar todos los datos a quien sea que se los pida»."""
    salida = {k: v for k, v in ficha.items() if k != "Id"}
    salida["id"] = id_
    salida["estado"] = estado
    if unida_desde is not None:
        salida["unida_desde"] = unida_desde
    return salida


def _dato_para_pedido(pedido, por_id):
    """Lo que sale por un id pedido (siempre una entrada). Si no existe: `{id, estado «no_existe»}`. Viva: su ficha. Quitada: su ficha con `estado` «quitada».
    Unida: la ficha que quedó (siguiendo `unida_a`), con `unida_desde` = el id pedido. Si la cadena no se resuelve, sale
    `{id, estado «unida», unida_a}` sin datos de la ficha."""
    f = por_id.get(pedido)
    if f is None:
        return {"id": pedido, "estado": "no_existe"}
    if personas.ficha_quitada(f):
        return _dato_de_proyectos(pedido, f, "quitada")
    if not personas.ficha_unida(f):
        return _dato_de_proyectos(pedido, f, "viva")
    destino = personas._anotaciones_entero(f.get("unida_a"))
    for _ in range(UNIDA_CADENA_MAX):
        g = por_id.get(destino)
        if g is None:
            break
        if personas.ficha_quitada(g):
            return _dato_de_proyectos(destino, g, "quitada", unida_desde=pedido)
        if not personas.ficha_unida(g):
            return _dato_de_proyectos(destino, g, "viva", unida_desde=pedido)
        destino = personas._anotaciones_entero(g.get("unida_a"))
    return {"id": pedido, "estado": "unida", "unida_a": f.get("unida_a")}


def nombres_por_id(s, cuerpo, con_unidas=False):
    """La lectura de fichas para la página de Proyectos (`POST /api/servicio/personas/proyectos/nombres`, llave propia de Proyectos).
    Pedido: `{"ids": [entero, ...]}`, de 0 a NOMBRES_IDS_MAX ids, enteros de 1 en adelante. Respuesta: `{"personas": [...]}`, UNA
    entrada por cada id pedido distinto, en el orden en que se pidieron (un id repetido en el pedido da una sola entrada). Cada entrada
    es la ficha completa con `estado` (`_dato_para_pedido`), o `{id, estado «no_existe»}` si el id no existe. Para saber a qué id pedido
    corresponde una entrada: si la ficha es viva, quitada o no existe, `id` es el pedido; si la ficha estaba unida, `id` es la ficha que
    quedó y `unida_desde` es el id pedido (por eso la misma `id` puede salir dos veces, una por cada id pedido). Lista vacía: `[]` sin
    leer. Ante fallo de lectura: 502 con el mismo texto fijo.

    `con_unidas` (solo Reconocimiento): cada entrada «viva» trae `unidas`, los ids que se resuelven en ella, también en cadena."""
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"ids"} and isinstance(cuerpo["ids"], list)
            and len(cuerpo["ids"]) <= NOMBRES_IDS_MAX and all(_entero_en(i, 1, None) for i in cuerpo["ids"])):
        return 400, {"ok": False, "error": "El pedido de nombres es {\"ids\": [1 a 50 enteros]}."}
    pedidos = list(dict.fromkeys(cuerpo["ids"]))
    if not pedidos:
        return 200, {"personas": []}
    try:
        filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, None)      # None: todas las columnas, la ficha entera
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista falsa
        return 502, dict(ERROR_FIJO_LECTURA)
    por_id = {}
    for f in filas:
        i = personas._anotaciones_entero(f.get("Id"))
        if i is not None:
            por_id[i] = f
    salida = [_dato_para_pedido(i, por_id) for i in pedidos]
    if con_unidas:
        unidas = {}
        for i in sorted(por_id):                         # la misma regla de cadena que resuelve un id pedido
            d = _dato_para_pedido(i, por_id)
            if d["estado"] == "viva" and d.get("unida_desde") == i:
                unidas.setdefault(d["id"], []).append(i)
        salida = [dict(d, unidas=unidas.get(d["id"], [])) if d["estado"] == "viva" else d for d in salida]
    return 200, {"personas": salida}


def nombres_para_lucy(s, cuerpo):
    """La ficha por id para Lucy (`POST /api/servicio/personas/lucy/fichas-por-id`): lo mismo que `nombres_por_id` (viva, quitada, unida,
    no_existe; 502 si no se pudo leer), pero SIN las columnas de la marca de equipo (`personas.sin_columnas_del_equipo`). Ese dato sale
    por `personas_equipo.py`. `nombres_por_id` no cambia: Proyectos lo usa como estaba."""
    codigo, cuerpo_salida = nombres_por_id(s, cuerpo)
    if codigo == 200:
        cuerpo_salida = {"personas": [personas.sin_columnas_del_equipo(e) for e in cuerpo_salida["personas"]]}
    return codigo, cuerpo_salida


CAMPOS_FICHAS_TELEFONO = "Id,telefono,telefono_2,unida_a,quitada_el"


def fichas_por_telefono(s, cuerpo):
    """De quién es un teléfono (`POST /api/servicio/personas/proyectos/fichas-por-telefono`, llave de Proyectos). Pedido: `{"telefono": "<texto>"}`.
    Respuesta: `{"fichas": [{"id", "estado"}, ...]}`, una entrada por ficha distinta, con `estado` «viva» o «quitada» (o «unida» si la cadena de
    uniones no se resuelve). Compara con `personas.clave_telefono` contra `telefono` y `telefono_2` (la misma regla que la puerta). Una ficha
    unida sale como la que quedó (`_dato_para_pedido`). Teléfono que no calza con ninguna ficha: `[]`. Fallo de lectura: 502 con el texto fijo."""
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"telefono"} and isinstance(cuerpo["telefono"], str)):
        return 400, {"ok": False, "error": "El pedido de fichas por teléfono es {\"telefono\": \"…\"}, en texto."}
    clave = personas.clave_telefono(cuerpo["telefono"])
    if clave is None:
        return 200, {"fichas": []}
    try:
        filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, CAMPOS_FICHAS_TELEFONO)
        por_id, calzan = {}, []
        for f in filas:
            i = personas._anotaciones_entero(f.get("Id"))
            if clave in (personas.clave_telefono(f.get("telefono")), personas.clave_telefono(f.get("telefono_2"))):
                if i is None:
                    raise ValueError("ficha que calza sin Id entero")
                calzan.append(i)
            if i is not None:
                por_id[i] = f
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista vacía falsa
        return 502, dict(ERROR_FIJO_LECTURA)
    salida, vistos = [], set()
    for i in dict.fromkeys(calzan):
        e = _dato_para_pedido(i, por_id)
        if e["id"] not in vistos:
            vistos.add(e["id"])
            salida.append({"id": e["id"], "estado": e["estado"]})
    return 200, {"fichas": salida}


TEXTO_CAMPOS = "Id,nombre,nombre_whatsapp,telefono,unida_a,quitada_el"


def texto_por_id(s, cuerpo, fuera=False):
    """El nombre para mostrar de cada persona, LEÍDO de Personas (`POST /api/servicio/personas/textos`, llave de lectura).

    Pedido: `{"ids": [entero, ...]}`, de 0 a NOMBRES_IDS_MAX ids, enteros de 1 en adelante. Respuesta:
    `{"personas": [{id, nombre, perfil, numero, texto}, ...]}`, en el orden de los ids pedidos, sin repetidos; `texto` es
    `personas.persona_para_mostrar` (la única regla). Un id que no existe, o cuya ficha está unida o quitada (`ficha_fuera`), no
    sale; no se dice cuál de los casos es. Lista vacía: `[]` sin leer. Fallo de lectura: 502 con el mismo texto fijo."""
    if not (isinstance(cuerpo, dict) and set(cuerpo) == {"ids"} and isinstance(cuerpo["ids"], list)
            and len(cuerpo["ids"]) <= NOMBRES_IDS_MAX and all(_entero_en(i, 1, None) for i in cuerpo["ids"])):
        return 400, {"ok": False, "error": "El pedido de textos es {\"ids\": [1 a 50 enteros]}."}
    pedidos = list(dict.fromkeys(cuerpo["ids"]))
    if not pedidos:
        return 200, {"personas": []}
    try:
        filas = personas._anotaciones_leer_tabla(s.T_PERSONAS, TEXTO_CAMPOS)
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista falsa
        return 502, dict(ERROR_FIJO_LECTURA)
    por_id = {}
    for f in filas:
        i = personas._anotaciones_entero(f.get("Id"))
        if i is not None and (fuera or not personas.ficha_fuera(f)):
            por_id[i] = f
    salida = []
    for i in pedidos:
        if i in por_id:
            f = por_id[i]
            entrada = dict({"id": i}, **personas.persona_para_mostrar(f))
            if fuera:
                # `fuera=1`: la ficha trae su marca de unión (el id de la ficha que quedó, o null) y la fecha de quitada (o null).
                entrada["unida_a"] = personas._anotaciones_entero(f.get("unida_a")) if personas.ficha_unida(f) else None
                entrada["quitada_el"] = f.get("quitada_el") if personas.ficha_quitada(f) else None
            salida.append(entrada)
    return 200, {"personas": salida}


CREDITOS_VIVOS_CAMPOS = "Id,nombre,telefono,credito"


def creditos_vivos(s, cuerpo):
    """La forma de `personas.fichas_con_credito_vivo()` (la que pide el reporte mensual): las fichas con `credito > 0`, con
    `Id`, `nombre`, `telefono` y `credito`. Lista bruta, sin filtrar; la leen con el lector estricto, no con `nc_list_all`."""
    if cuerpo != {}:
        return 400, {"ok": False, "error": "El pedido de creditos-vivos es {}: no lleva parámetros."}
    try:
        return 200, {"fichas": personas._anotaciones_leer_tabla(s.T_PERSONAS, CREDITOS_VIVOS_CAMPOS, "(credito,gt,0)")}
    except Exception:                                    # noqa: BLE001 — `_NoSeSupo` o cualquier fallo: nunca una lista vacía falsa
        return 502, dict(ERROR_FIJO_LECTURA)


def _leer_pagina_de_la_bandeja(s, estados, campos, cursor, pagina, tope):
    """Una página de la bandeja para TODOS los `estados`: `(filas, ultima)`. Las filas salen por `Id` mayor que `cursor`, en orden de `Id`,
    cada una con su `estado`. Lee con `s._bandeja_pagina` (la lectura de la entrada, que confirma cada página con `isLastPage`).

    El tope cuenta las lecturas de NocoDB de todos los estados juntos (como `_bandeja_leer`). Cada estado hace siempre su primera lectura,
    así que la página nunca queda vacía sin razón. Si el tope corta antes de terminar, se devuelven las filas hasta el `Id` que TODOS los
    estados confirman (el menor de los `Id` donde se cortó un estado), con `ultima` falso: lo que venga después se pide con ese `cursor`.
    """
    lecturas, leidas, corte = 0, [], {}
    for estado in estados:
        cur, primera = cursor, True
        while True:
            if not primera and lecturas >= tope:
                corte[estado] = cur                          # aquí se cortó: lo leído de este estado llega hasta `cur`
                break
            primera = False
            pagina_leida, ultima_del_estado = s._bandeja_pagina(estado, cur, pagina, campos)
            lecturas += 1
            leidas.extend((f["Id"], dict(f, estado=estado)) for f in pagina_leida)
            if ultima_del_estado:
                break                                        # este estado terminó: no pone corte
            if not pagina_leida or pagina_leida[-1]["Id"] <= cur:
                raise s._EntradaSinConfirmar()
            cur = pagina_leida[-1]["Id"]
    if corte:
        limite = min(corte.values())
        leidas = [(i, f) for i, f in leidas if i <= limite]
        ultima = False
    else:
        ultima = True
    leidas.sort(key=lambda par: par[0])
    return [f for _, f in leidas], ultima


def bandeja(s, cuerpo):
    claves = {"estados", "campos", "pagina", "tope", "cursor"}
    if not (isinstance(cuerpo, dict) and set(cuerpo) == claves):
        return 400, {"ok": False, "error": "El pedido de bandeja es {estados, campos, pagina, tope, cursor}."}
    estados, campos = cuerpo["estados"], cuerpo["campos"]
    # Tipos ANTES que `set`: un elemento no hashable (lista, dict) no debe lanzar, debe ser 400.
    if not (isinstance(estados, list) and estados and all(isinstance(e, str) for e in estados)
            and len(set(estados)) == len(estados) and all(e in BANDEJA_ESTADOS for e in estados)):
        return 400, {"ok": False, "error": "estados: lista de «contado» y «descartado», sin repetir."}
    if not isinstance(campos, str):
        return 400, {"ok": False, "error": "campos: nombres de columna separados por coma, con Id."}
    partes = [c.strip() for c in campos.split(",")]
    if any(not _CAMPO.match(c) for c in partes) or "Id" not in partes:
        return 400, {"ok": False, "error": "campos: nombres de columna separados por coma, con Id."}
    if not (_entero_en(cuerpo["pagina"], 1, BANDEJA_PAGINA_MAX) and _entero_en(cuerpo["tope"], 1, BANDEJA_TOPE_MAX)
            and _entero_en(cuerpo["cursor"], 0, None)):
        return 400, {"ok": False, "error": "pagina (1 a 1000), tope (1 a 1000) y cursor (0 o más): enteros."}
    if not s.T_BANDEJA_PERSONAS:
        return 503, dict(ERROR_BANDEJA_SIN_TABLA)
    try:
        filas, ultima = _leer_pagina_de_la_bandeja(s, tuple(estados), ",".join(partes), cuerpo["cursor"], cuerpo["pagina"], cuerpo["tope"])
    except Exception:                                    # noqa: BLE001 — NocoDB falló o no confirmó una página: nunca un conteo firme falso
        return 502, dict(ERROR_FIJO_BANDEJA)
    return 200, {"filas": filas, "ultima": ultima}
