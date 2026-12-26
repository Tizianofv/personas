# -*- coding: utf-8 -*-
"""Resolver lo que está «por resolver» (`disenos/fichas-por-resolver-lucy`: DISENO.md y CONTRATO.md, pieza 1). Lo usan Lucy (rutas con
su llave) y el panel de Personas (`/ui/api/por-resolver/…`, con la persona de la cookie).

`casos`      junta las filas y avisos abiertos de la bandeja por CASO (una ficha, o dos que pueden ser la misma) y dice qué hay que decidir.
`resolver`   comprueba, escribe la ficha por la puerta de siempre (o une con la unión de siempre), deja la orden para Google y cierra las
             filas y avisos del caso. O deja el caso en el panel con lo averiguado. Lucy necesita prueba; una persona decide.
`deshacer`   devuelve lo que `resolver` hizo y reabre sus filas, solo si nadie cambió la ficha después. Desde ahí Lucy no vuelve a esas fichas.
`resueltas`  la lista de lo hecho.

El registro de cada caso es UNA fila de la bandeja (`origen` `lucy-resuelve`, estados `lucy_*`): se escribe ANTES de tocar la ficha, con lo que
había, así un corte a la mitad se puede terminar o deshacer. Ningún otro lector de la bandeja pide esos estados.

Google no se llama desde aquí: queda una orden en `google_visto` y la cumple la vuelta de contactos (`google_contactos`), que guarda en el
registro lo que Google tenía antes de escribir.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import base as _base
import nombres
import pagos_caja
import personas
import personas_por_resolver as por

RUTA_CASOS = "/api/servicio/personas/por-resolver/casos"
RUTA_RESOLVER = "/api/servicio/personas/por-resolver/resolver"
RUTA_DESHACER = "/api/servicio/personas/por-resolver/deshacer"
RUTA_RESUELTAS = "/api/servicio/personas/por-resolver/resueltas"
RUTAS = (RUTA_CASOS, RUTA_RESOLVER, RUTA_DESHACER, RUTA_RESUELTAS)

ORIGEN = "lucy-resuelve"
EN_CURSO, HECHA, DEJADA, DESHACIENDO, DESHECHA, ANULADA = (
    "lucy_en_curso", "lucy_hecha", "lucy_dejada", "lucy_deshaciendo", "lucy_deshecha", "lucy_anulada")
ESTADOS = (EN_CURSO, HECHA, DEJADA, DESHACIENDO, DESHECHA)
CAMPOS_REGISTRO = "Id,clave,estado,origen,ficha_id,otra_ficha_id,resultado,resuelto_por,resuelto_en"
TIPOS_DE_UNA_FICHA = ("otro_valor", "google_distinto", "telefono_y_correo", "telefono_ajeno")
REGLAS_DE_LUCY = ("1", "2", "juzgado")
DONDE_DE_LA_REGLA_2 = ("correo", "mensaje", "perfil")
MAX_PRUEBA = 500
MAX_NOMBRE = 120
RD = timezone(timedelta(hours=-4))          # Santo Domingo: sin horario de verano


class _Fallo(Exception):
    def __init__(self, codigo, estado, **extra):
        super().__init__(estado)
        self.codigo, self.cuerpo = codigo, dict({"ok": False, "estado": estado}, **extra)


def _no_cumple(motivo, **extra):
    return _Fallo(409, "no_cumple", motivo=motivo, **extra)


def _ilegible():
    return _Fallo(400, "pedido_ilegible")


def _sin_confirmar():
    return _Fallo(502, "sin_confirmar", sin_confirmar=True,
                  error="No se pudo confirmar lo escrito. No se da por hecho: vuelve a mirar el caso antes de repetirlo.")


def _texto(v):
    return personas._celda_texto(v) or ""


def _sha(*partes):
    return hashlib.sha256("|".join(str(p) for p in partes).encode("utf-8")).hexdigest()[:40]


def _json(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=True)


# ---------- el registro ----------
def _tabla():
    return "/api/v2/tables/%s/records" % _base.T_BANDEJA_PERSONAS


def _registros(estados=ESTADOS):
    """Los registros de `resolver`, por `Id`, con su `resultado` ya leído en `r`. Levanta si no se leyeron todos."""
    salida = []

    def visitar(_estado, f):
        if f.get("origen") == ORIGEN:
            salida.append(dict(f, r=por._leer_resultado(f.get("resultado")) or {}))
    if not _base._bandeja_leer(estados, CAMPOS_REGISTRO, visitar, 200, por.TOPE_LECTURAS):
        raise por._Incompleta()
    return sorted(salida, key=lambda f: f["Id"])


def _leer_registro(rid):
    try:
        f = _base.nc("GET", "%s/%d" % (_tabla(), int(rid)))
    except _base.ErrorDeNocodb as e:
        if e.status == 404:
            return None
        raise
    if not isinstance(f, dict) or f.get("origen") != ORIGEN:
        return None
    return dict(f, r=por._leer_resultado(f.get("resultado")) or {})


def _guardar_registro(rid, estado, r, **columnas):
    """Crea (`rid` None) o cambia un registro y lo relee. Devuelve su `Id`."""
    cuerpo = dict(columnas, estado=estado, resultado=_json(r))
    if rid is None:
        rid = _base.nc("POST", _tabla(), body=dict(cuerpo, origen=ORIGEN))["Id"]
    else:
        _base.nc("PATCH", _tabla(), body=dict(cuerpo, Id=rid))
    leido = _leer_registro(rid)
    if leido is None or leido.get("estado") != estado or leido["r"] != json.loads(_json(r)):
        raise _sin_confirmar()
    return rid


def fichas_que_una_persona_deshizo(registros=None):
    """Las fichas de todo caso que una persona deshizo: Lucy no las vuelve a resolver."""
    regs = _registros((DESHACIENDO, DESHECHA)) if registros is None else registros
    return {i for x in regs if x.get("estado") in (DESHACIENDO, DESHECHA) for i in x["r"].get("fichas") or []}


def _cambiadas_despues(registros, fichas):
    """Las fichas cuyo nombre puesto al resolver alguien cambió después."""
    ultimo = {}
    for x in registros:
        if x.get("estado") == HECHA:
            for h in x["r"].get("hecho") or []:
                if h.get("asunto") == "nombre":
                    ultimo[h["ficha"]] = h["ahora"]
    return {i for i, n in ultimo.items() if i in fichas and nombres.visible(fichas[i].get("nombre")) != nombres.visible(n)}


# ---------- los casos ----------
def _casilla_libre(ficha, campo):
    columnas = ("telefono", "telefono_2") if campo == "telefono" else ("email", "email_2")
    return next((c for c in columnas if not _texto(ficha.get(c))), None)


def _clave_de(campo):
    return personas.clave_telefono if campo == "telefono" else personas.clave_correo


def _columnas_de(campo):
    return ("telefono", "telefono_2") if campo == "telefono" else ("email", "email_2")


def _tiene(ficha, campo, valor):
    clave = _clave_de(campo)
    k = clave(valor)
    return k is not None and k in [clave(ficha.get(c)) for c in _columnas_de(campo)]


def _asuntos_de_la_fila(fila, ficha, es_aviso, a_medias=False):
    """Qué hay que decidir por UNA fila o aviso de una ficha: lista de `(id, dict)`."""
    res = por._leer_resultado(fila.get("resultado")) or {}
    valores = res.get("valores") if isinstance(res.get("valores"), dict) else {}

    def pendiente(casilla):
        return not valores or casilla not in valores or por._valor_de(valores[casilla]) == "no_guardado"

    salida = []
    nombre = nombres.visible(fila.get("nombre"))
    if nombres.clave(nombre) and (a_medias or _texto(fila.get("nombre")) != _texto(ficha.get("nombre"))) and pendiente("nombre"):
        salida.append(("nombre", {"asunto": "nombre"}))
    vistos = []
    for columna, campo in (("telefono_dicho", "telefono"), ("telefono_meta", "telefono"), ("correo", "correo")):
        v = _texto(fila.get(columna))
        clave = _clave_de(campo)(v)
        if clave and (campo, clave) not in vistos and pendiente(campo) and not _tiene(ficha, campo, v):
            vistos.append((campo, clave))
            salida.append(("dato:%s:%s" % (campo, clave), {"asunto": "dato", "campo": campo, "valor": clave,
                                                          "casilla_libre": _casilla_libre(ficha, campo),
                                                          "actuales": {c: _texto(ficha.get(c)) for c in _columnas_de(campo)}}))
    bsuid = _texto(fila.get("id_whatsapp"))
    if bsuid and pendiente("id_whatsapp") and bsuid != _texto(ficha.get("bsuid")):
        salida.append(("otro", {"asunto": "otro", "motivo": "otro_id_de_whatsapp"}))
    if not salida:
        con_datos = any(_texto(fila.get(c)) for c in ("telefono_dicho", "telefono_meta", "correo"))
        if es_aviso and fila.get("origen") == "google" and con_datos:       # Google no dice lo mismo y aquí no se ve en qué
            salida.append(("otro", {"asunto": "otro", "motivo": "google_no_dice_lo_mismo"}))
        else:
            salida.append(("nada", {"asunto": "nada"}))
    return salida


def _asunto_nombre(ficha, filas):
    """El asunto del nombre de un caso: los candidatos, la regla 1 y si son cuestión de pocas letras."""
    actual = nombres.visible(ficha.get("nombre"))
    candidatos = {}
    if actual:
        candidatos[actual] = {"nombre": actual, "fuentes": ["ficha"], "por_su_telefono": True}
    for f in filas:
        n = nombres.visible(f.get("nombre"))
        if not nombres.clave(n):
            continue
        c = candidatos.setdefault(n, {"nombre": n, "fuentes": [], "por_su_telefono": False})
        origen = _texto(f.get("origen"))
        if origen and origen not in c["fuentes"]:
            c["fuentes"].append(origen)
        c["por_su_telefono"] = c["por_su_telefono"] or por._telefono_de_la_ficha(f, ficha)
    otros = [c for n, c in candidatos.items() if n != actual]
    regla1 = None
    if actual and all(nombres.relacion(c["nombre"], actual) in ("igual", "cubierto") for c in otros):
        regla1 = {"queda": actual}
    elif actual:
        completos = [c for c in otros if c["por_su_telefono"] and set(c["fuentes"]) - {"google"} and nombres.relacion(c["nombre"], actual) == "completa"
                     and all(nombres.relacion(o["nombre"], c["nombre"]) in ("igual", "cubierto") for o in otros)]
        if completos:
            regla1 = {"queda": completos[0]["nombre"]}
    distintos = [c["nombre"] for c in otros if nombres.clave(c["nombre"]) != nombres.clave(actual)]
    return {"id": "nombre", "asunto": "nombre", "actual": actual, "nombres": list(candidatos.values()), "regla1": regla1,
            "pocas_letras": bool(distintos) and all(nombres.pocas_letras(n, actual) for n in distintos)}


# Lo que la unión decide sola: el nombre, los teléfonos, los correos (si caben) y el id de WhatsApp.
CLASES_QUE_SE_DECIDEN_SOLAS = ("nombre", "id_whatsapp")


def _lo_que_choca(a, b):
    """Para un caso de dos fichas: cuál quedaría, qué choca y qué hay que escoger antes de unir. `None` si no se pudo mirar."""
    try:
        codigo, datos = personas.revisar_union(a, b)
    except _base.SoloLectura:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"[warn] resolver: no se pudo revisar una unión ({type(e).__name__})")
        return None
    if codigo != 200:
        return None
    choques = [c for c in datos.get("casillas") or [] if c.get("estado") == "choque"]

    def solo(c):
        if c["clase"] in personas.UNION_GRUPOS:
            return len(c["opciones"]) <= personas.UNION_CAPACIDAD
        return c["clase"] in CLASES_QUE_SE_DECIDEN_SOLAS
    return {"unible": datos.get("unible"), "por_que_no": [m.get("texto") for m in datos.get("motivos") or []],
            "queda": datos.get("queda"), "sobra": datos.get("sobra"),
            "choques": [{"casilla": c["casilla"], "opciones": c.get("opciones")} for c in choques],
            "hay_que_escoger": [c["casilla"] for c in choques if not solo(c)]}


def _casos_de_grupos(casos, fichas):
    """SOLO PARA EL PANEL: las fichas con el mismo correo o el mismo nombre que no salen ya en un caso de la bandeja (los grupos de
    siempre, `personas.por_resolver_grupos`), como casos. Fuera quedan los que alguien marcó resueltos y las parejas que una persona
    dijo que no son la misma. Lucy no los recibe. Con dos fichas se unen o se separan con `resolver`; con más, se marcan como antes."""
    estado, marcas = personas._por_resolver_leer_marcas()
    if estado != "ok":
        raise por._Incompleta()
    filas = [p["publica"] for p in personas.portal_personas_todas()]
    ya = {frozenset(f["id"] for f in c["fichas"]) for c in casos if c["tipo"] == "fichas"}
    salida = []
    for g in personas.por_resolver_grupos(filas):
        ids = sorted(g["ids"])
        marca = marcas.get(g["clave"])
        if (marca and marca["estado"] == "resuelto") or frozenset(ids) in ya or not all(i in fichas for i in ids):
            continue
        if len(ids) == 2 and personas.no_son_la_misma(*ids):
            continue
        ya.add(frozenset(ids))
        caso = _sha("grupo", g["clave"])
        asunto = ({"asunto": "unir", "id": "unir", "fichas": ids} if len(ids) == 2
                  else {"asunto": "otro", "id": "otro", "motivo": "varias_fichas"})
        datos = [[fichas[i].get(c) for c in ("nombre", "telefono", "telefono_2", "email", "email_2")] for i in ids]
        salida.append({"caso": caso, "version": _sha(caso, _json(datos)), "tipo": "fichas", "desde": None,
                       "fichas": [dict({"id": i, "viva": True}, **{c: _texto(fichas[i].get(c)) for c in
                                                                   ("nombre", "telefono", "telefono_2", "email", "email_2")}) for i in ids],
                       "filas": 0, "avisos": 0, "lucy": {"puede": False, "por_que": "grupo"}, "dejado": None, "asuntos": [asunto],
                       "grupo": {"clave": g["clave"], "titulo": g["titulo"], "valor": g["valor"]},
                       "_items": [], "_fichas": {i: fichas[i] for i in ids}})
    return salida


def _contestado(registros):
    """`{fila: asuntos}` que ya se contestaron, cambiaran o no la ficha. Lo deshecho no cuenta."""
    salida = {}
    for x in registros:
        if x.get("estado") == HECHA:
            for fila, asuntos in (x["r"].get("contestado") or {}).items():
                salida.setdefault(int(fila), set()).update(asuntos)
    return salida


def calcular_casos(de_pantalla=False):
    """Los casos abiertos, calculados ahora: `(casos, marcas, registros)`. Cada caso lleva `_items` para `resolver`. Con
    `de_pantalla` (una persona) entran además los grupos de fichas parecidas. Levanta `por._Incompleta` si algo no se pudo leer entero."""
    datos, avisos, sueltas, marcas = por._leer_bandeja()
    fichas = por._fichas_vivas()
    registros = _registros()
    grupos = {}
    filas = [(f, False) for f in datos.values()] + [(a, True) for a in avisos.values()] + [(s, None) for s in sueltas.values()]
    for f, es_aviso in sorted(filas, key=lambda x: x[0]["Id"]):
        choque = None
        if es_aviso:
            choque = (f.get("tipo_aviso"), por._entero(f.get("ficha_id")), por._entero(f.get("otra_ficha_id")))
        elif es_aviso is False:
            choque = por._choque_de_la_fila(f)[0]
        clave = ("suelto", f["Id"])
        if choque is not None:
            tipo, a, b = choque
            if tipo in por.TIPOS_DE_PERSONA and a != b and a in fichas and b in fichas:
                clave = ("fichas",) + tuple(sorted((a, b)))
            elif tipo in TIPOS_DE_UNA_FICHA and a in fichas:
                clave = ("ficha", a)
        grupos.setdefault(clave, []).append((f, es_aviso, choque))

    deshechas = fichas_que_una_persona_deshizo(registros)
    cambiadas = _cambiadas_despues(registros, fichas)
    dejados = {x["r"].get("caso"): x["r"].get("dejado") for x in registros if x.get("estado") == DEJADA}
    # Un corte pudo dejar el nombre ya escrito y las filas sin cerrar: ese asunto sigue pendiente hasta terminarlo.
    a_medias = {x["r"].get("caso") for x in registros
                if x.get("estado") == EN_CURSO and any(h.get("asunto") == "nombre" for h in x["r"].get("hecho") or [])}
    contestado = _contestado(registros)
    casos = []
    for clave, items in grupos.items():
        tipo = clave[0]
        ids = [] if tipo == "suelto" else list(clave[1:])
        asuntos, de_cada_fila = {}, []
        for f, es_aviso, choque in items:
            if tipo == "fichas":
                suyos = [("unir", {"asunto": "unir", "fichas": ids})]
            elif tipo == "ficha" and choque[0] in ("otro_valor", "google_distinto"):
                suyos = _asuntos_de_la_fila(f, fichas[ids[0]], es_aviso, _sha(*clave) in a_medias)
            else:
                suyos = [("otro", {"asunto": "otro", "motivo": _texto(choque[0]) if choque else "sin_clasificar"})]
            if f["Id"] in contestado:       # lo ya contestado no se vuelve a preguntar; la fila se cierra al contestar lo que le queda
                suyos = [(i, a) for i, a in suyos if i not in contestado[f["Id"]]] or [("nada", {"asunto": "nada"})]
            for i, a in suyos:
                asuntos.setdefault(i, dict(a, id=i))
            de_cada_fila.append((f, es_aviso, {i for i, _ in suyos}))
        if "nombre" in asuntos:
            asuntos["nombre"] = _asunto_nombre(fichas[ids[0]], [f for f, _, s in de_cada_fila if "nombre" in s])
        if len(asuntos) > 1:
            asuntos.pop("nada", None)
            de_cada_fila = [(f, a, s - {"nada"}) for f, a, s in de_cada_fila]
        caso = _sha(*clave)
        por_que = None
        if set(ids) & deshechas or ("nombre" in asuntos and set(ids) & cambiadas):
            por_que = "la_persona_lo_deshizo"
        elif all(a["asunto"] == "otro" for a in asuntos.values()):
            por_que = "sin_clasificar"
        dichos = [[f["Id"], sorted(contestado[f["Id"]])] for f, _, _ in items if f["Id"] in contestado]
        # Una respuesta que no cambia la ficha cambia la versión: así repetirla se reconoce y no se anota dos veces.
        version = _sha(caso, *([_json(dichos)] if dichos else []), _json([[f["Id"]] + [f.get(c) for c in ("estado", "resultado", "nombre", "telefono_meta", "telefono_dicho", "correo")]
                                    for f, _, _ in items]),
                       _json([[fichas[i].get(c) for c in ("nombre", "telefono", "telefono_2", "email", "email_2")] for i in ids]))
        casos.append({"caso": caso, "version": version, "tipo": tipo,
                      "desde": min((str(f.get("CreatedAt") or "") for f, _, _ in items), default="") or None,
                      "fichas": [dict({"id": i, "viva": True}, **{c: _texto(fichas[i].get(c)) for c in
                                                                  ("nombre", "telefono", "telefono_2", "email", "email_2")}) for i in ids],
                      "filas": sum(1 for _, a, _ in items if not a), "avisos": sum(1 for _, a, _ in items if a),
                      "lucy": {"puede": por_que is None, "por_que": por_que}, "dejado": dejados.get(caso),
                      "asuntos": list(asuntos.values()), "_items": de_cada_fila, "_fichas": {i: fichas[i] for i in ids}})
    casos.sort(key=lambda c: (c["desde"] or "", c["caso"]))
    if de_pantalla:
        casos += _casos_de_grupos(casos, fichas)
    return casos, len(marcas), registros


def casos(pedido):
    if not isinstance(pedido, dict) or set(pedido) - {"contar"}:
        return 400, {"ok": False, "estado": "pedido_ilegible"}
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "estado": "sin_bandeja"}
    try:
        lista, marcas, _ = calcular_casos()
        salida = []
        for c in lista:
            c = {k: v for k, v in c.items() if not k.startswith("_")}
            if c["tipo"] == "fichas":
                c["asuntos"] = [dict(a, union=_lo_que_choca(*a["fichas"])) if a["asunto"] == "unir" else a for a in c["asuntos"]]
            salida.append(c)
    except _base.SoloLectura:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"[warn] resolver: no se pudieron leer los casos ({type(e).__name__})")
        r = _sin_confirmar()
        return r.codigo, r.cuerpo
    return 200, {"ok": True, "total": {"casos": len(salida), "filas": sum(c["filas"] for c in salida),
                                        "avisos": sum(c["avisos"] for c in salida), "marcas_fuera": marcas},
                 "casos": salida}


# ---------- comprobar cada acción ----------
def _prueba(accion):
    p = accion.get("prueba")
    if p is None:
        return None
    if not isinstance(p, dict) or set(p) - {"donde", "texto", "cuando", "telefono"} or not all(isinstance(v, str) for v in p.values()):
        raise _ilegible()
    return {k: v[:MAX_PRUEBA] for k, v in p.items()}


def _trae_el_nombre(texto, nombre):
    """¿El texto de la prueba trae el nombre escrito? Palabra por palabra, o pegado (como va en un correo)."""
    local = nombres.clave(texto.split("@")[0]).replace(" ", "") if "@" in texto else ""
    palabras = nombres.clave(nombre).split()
    return set(palabras) <= set(nombres.clave(texto).split()) or (bool(local) and "".join(palabras) in local)


def _revisar_nombre(accion, asunto, persona):
    nombre = accion.get("nombre")
    if not isinstance(nombre, str):
        raise _ilegible()
    if persona:                               # decide: uno de los del caso, o el que escriba
        if not nombres.clave(nombre) or len(nombre) > MAX_NOMBRE:
            raise _no_cumple("nombre_no_sirve")
        return {"asunto": "nombre", "nombre": nombres.visible(nombre), "regla": "persona", "prueba": None}
    regla, prueba = accion.get("regla"), _prueba(accion)
    if regla not in REGLAS_DE_LUCY:
        raise _ilegible()
    if nombre not in [c["nombre"] for c in asunto["nombres"]]:
        raise _no_cumple("nombre_no_esta_en_el_caso")
    if regla == "1" and (asunto["regla1"] or {}).get("queda") != nombre:
        raise _no_cumple("no_es_la_regla_1")
    if regla != "1" and not (prueba and prueba.get("texto", "").strip()):
        raise _no_cumple("falta_prueba")
    if regla == "2":
        if not asunto["pocas_letras"] or prueba.get("donde") not in DONDE_DE_LA_REGLA_2:
            raise _no_cumple("no_es_la_regla_2")
        if not _trae_el_nombre(prueba["texto"], nombre):
            raise _no_cumple("prueba_no_trae_el_nombre")
    return {"asunto": "nombre", "nombre": nombre, "regla": regla, "prueba": prueba}


def _revisar_dato(accion, a, caso, persona):
    casilla = a["casilla_libre"]
    if persona and accion.get("casilla") is not None:          # «Ponerlo en lugar de …»
        casilla = accion["casilla"]
        if casilla not in _columnas_de(a["campo"]):
            raise _ilegible()
    if casilla is None:
        raise _no_cumple("casilla_ocupada")
    clave = _clave_de(a["campo"])
    if any(clave(f.get(c)) == a["valor"] for f in por._fichas_vivas().values() if f["Id"] not in caso["_fichas"]
           for c in _columnas_de(a["campo"])):
        raise _no_cumple("de_otra_ficha")
    ficha = caso["_fichas"][min(caso["_fichas"])]
    p = {"asunto": a["id"], "campo": a["campo"], "valor": a["valor"], "casilla": casilla, "antes": str(ficha.get(casilla) or ""),
         "google_lo_tenia": _google_lo_tenia(min(caso["_fichas"]), a, caso)}
    if persona and accion.get("confirmo_telefono") is not None:
        p["confirmo_telefono"] = accion["confirmo_telefono"]
    return p


def _google_lo_tenia(fid, a, caso):
    """¿El contacto ya tenía ese dato antes de resolver (vino de Google, o la última vuelta lo vio allá)? Entonces no lo puso la
    resolución, y deshacerla no lo quita."""
    clave = _clave_de(a["campo"])
    columna = "correo" if a["campo"] == "correo" else None
    if any(f.get("origen") == "google" and any(clave(f.get(c)) == a["valor"] for c in
                                              ((columna,) if columna else ("telefono_dicho", "telefono_meta")))
           for f, _, _ in caso["_items"]):
        return True
    if not personas.columna_google_id_existe():
        return False
    valor = a["valor"] if columna else personas.normalizar_telefono(a["valor"])
    return nombres.huella(valor or "") in ((_enlace_de(fid)[1].get("g") or {}).get("c" if columna else "t") or [])


def _vacia_de_todo(fid, ficha):
    """Sin correo, sin sesiones y sin pagos. Si algo no se puede leer, levanta."""
    if _texto(ficha.get("email")) or _texto(ficha.get("email_2")):
        return False
    return not _base.sesiones_de_persona(fid) and not pagos_caja.leer(fid)


def _revisar_union(accion, caso, persona):
    motivo, prueba = accion.get("motivo"), _prueba(accion) or {}
    principal = accion.get("telefono_principal")
    if not (principal is None or isinstance(principal, str)):
        raise _ilegible()
    (a, fa), (b, fb) = sorted(caso["_fichas"].items())
    if not persona:
        if accion.get("regla") != "3" or motivo not in ("correo_escrito", "ficha_vacia"):
            raise _no_cumple("no_se_puede_unir", detalle="solo la regla 3 une")
        telefonos = {i: {personas.clave_telefono(f.get(c)) for c in ("telefono", "telefono_2")} - {None}
                     for i, f in caso["_fichas"].items()}
        if motivo == "correo_escrito":
            dicho = prueba.get("texto", "").casefold()
            de = personas.clave_telefono(prueba.get("telefono"))
            sirve = any(de in telefonos[x] and any(k and k in dicho for k in (personas.clave_correo(f.get("email")),
                                                                             personas.clave_correo(f.get("email_2"))))
                        for x, f in ((a, fb), (b, fa)))
            primeros = [nombres.clave(f.get("nombre")).split()[:1] for f in (fa, fb)]
            if de is None or not sirve or not primeros[0] or primeros[0] != primeros[1]:
                raise _no_cumple("no_se_puede_unir", detalle="la prueba del correo no se cumple")
        elif not (telefonos[a] & telefonos[b] and (_vacia_de_todo(a, fa) or _vacia_de_todo(b, fb))):
            raise _no_cumple("no_se_puede_unir", detalle="no comparten teléfono o ninguna está vacía")
        if personas.no_son_la_misma(a, b):
            raise _no_cumple("no_se_puede_unir", detalle="una persona dijo que no son la misma")
    codigo, datos = personas.revisar_union(a, b)
    if codigo != 200 or not datos.get("unible"):
        raise _no_cumple("no_se_puede_unir", detalle="la unión no se puede hacer ahora")
    return {"asunto": "unir", "regla": "persona" if persona else "3", "motivo": motivo, "prueba": prueba or None, "a": a, "b": b,
            "resoluciones": _resoluciones(datos, caso["_fichas"], principal, accion.get("escoger") if persona else None)}


def _resoluciones(datos, fichas, principal, escogido):
    """Lo que se escoge en cada choque de la unión: lo que haya escogido la persona; si no, el nombre más completo y el teléfono principal
    que se diga. Un choque de otra casilla no lo decide nadie aquí."""
    lados = {"queda": fichas[datos["queda"]["id"]], "sobra": fichas[datos["sobra"]["id"]]}
    escogido = escogido if isinstance(escogido, dict) else {}
    salida, faltan = {}, []
    k = personas.clave_telefono(principal)
    lado_del_principal = next((n for n, f in lados.items() if k and k == personas.clave_telefono(f.get("telefono"))), "queda")
    for c in datos["casillas"]:
        if c.get("estado") != "choque":
            continue
        casilla = c["casilla"]
        if casilla in escogido:
            salida[casilla] = escogido[casilla]
        elif c["clase"] in personas.UNION_GRUPOS:
            clave = personas.clave_telefono if c["clase"] == "telefonos" else personas.clave_correo
            primero = k if c["clase"] == "telefonos" else clave(lados["queda"].get("email"))
            valores = sorted((o["valor"] for o in c["opciones"]), key=lambda v: clave(v) != primero)
            if len(valores) > personas.UNION_CAPACIDAD:
                faltan.append(casilla)
            else:
                salida[casilla] = valores
        elif c["clase"] == "nombre":
            largo = {n: len(nombres.palabras(f.get("nombre"))) for n, f in lados.items()}
            salida[casilla] = "sobra" if largo["sobra"] > largo["queda"] else "queda"
        elif c["clase"] == "id_whatsapp":
            salida[casilla] = lado_del_principal
        else:
            faltan.append(casilla)
    if faltan:
        raise _no_cumple("hay_que_escoger", casillas=faltan)
    return salida


def _revisar(acciones, caso, persona):
    """Todas las acciones comprobadas antes de escribir nada."""
    if not isinstance(acciones, list) or not acciones or not all(isinstance(a, dict) for a in acciones):
        raise _ilegible()
    por_id = {a["id"]: a for a in caso["asuntos"]}
    plan, hechos = [], set()
    for accion in acciones:
        i = accion.get("asunto")
        if i not in por_id or i in hechos:
            raise _no_cumple("asunto_no_esta_en_el_caso")
        hechos.add(i)
        a, que = por_id[i], accion.get("accion")
        if not persona and (set(accion) & {"accion", "casilla", "confirmo_telefono", "escoger"}):
            raise _ilegible()
        if que == "no_cambiar":
            plan.append({"asunto": "no_cambiar", "de": i})
        elif que == "no_es_la_misma" and a["asunto"] == "unir":
            plan.append({"asunto": "no_es_la_misma", "a": a["fichas"][0], "b": a["fichas"][1]})
        elif que is not None:
            raise _ilegible()
        elif a["asunto"] == "nombre":
            plan.append(_revisar_nombre(accion, a, persona))
        elif a["asunto"] == "dato":
            plan.append(_revisar_dato(accion, a, caso, persona))
        elif a["asunto"] == "unir":
            plan.append(_revisar_union(accion, caso, persona))
        elif a["asunto"] == "nada":
            plan.append({"asunto": "nada"})
        else:
            raise _no_cumple("asunto_no_esta_en_el_caso")
    return plan, hechos


# ---------- escribir ----------
def notas_de(fid):
    f = personas._union_leer_ficha(fid, ["notas"])
    if f is None:
        raise ValueError("la ficha ya no está")
    return str(f.get("notas") or "")


def con_linea(notas, linea):
    return por._notas_con(notas, "%s: %s" % (por._fecha_rd(), linea))


def _editar(fid, columna, antes, ahora, linea, quien, confirmo_telefono=None):
    """UNA escritura de la ficha (la casilla y la línea en Notas) por la puerta de edición: si alguien la cambió desde `antes`, no pisa."""
    notas = notas_de(fid)
    cuerpo = {"id": fid, "cambios": {columna: ahora, "notas": con_linea(notas, linea)}, "base": {columna: antes, "notas": notas}}
    if confirmo_telefono is not None:
        cuerpo["confirmo_telefono"] = confirmo_telefono
    editables = {columna: personas.PORTAL_EDITABLES[columna], "notas": personas.PORTAL_EDITABLES["notas"]}
    codigo, datos = personas._guardar_edicion_de_persona(cuerpo, quien, editables, lambda cols: por._leer_ficha_filas(fid, cols),
                                                         "LUCY-RESOLVER", portal=True)
    if codigo == 200 and datos.get("estado") in ("guardado", "sin_cambios"):
        return
    if codigo >= 500:
        raise _sin_confirmar()
    if datos.get("motivo") == "cambio_entre_medio":
        raise _Fallo(409, "cambio_entre_medio")
    if datos.get("motivo") == "confirmar_cambio_telefono":
        raise _Fallo(409, "confirmar_cambio_telefono", de=datos.get("de"), a=datos.get("a"), atado=datos.get("atado"))
    raise _no_cumple("la_ficha_no_lo_acepta", detalle=datos.get("error"))


def _celda(fid, columna):
    f = personas._union_leer_ficha(fid, [columna])
    if f is None:
        raise _Fallo(409, "ya_no_aplica")
    return str(f.get(columna) or "")


def _enlace_de(fid):
    f = personas._union_leer_ficha(fid, [personas.CAMPO_GOOGLE_ID, personas.CAMPO_GOOGLE_VISTO]) or {}
    visto = por._leer_resultado(f.get(personas.CAMPO_GOOGLE_VISTO)) or {}
    return f.get(personas.CAMPO_GOOGLE_ID), visto


def _dar_orden(fid, orden):
    """Deja (o quita, con `None`) la orden para Google en la ficha y la relee."""
    _, visto = _enlace_de(fid)
    nuevo = {k: v for k, v in visto.items() if k != "poner"}
    if orden is not None:
        nuevo["poner"] = orden
    if nuevo != visto and not personas.enlazar_ficha_con_google(fid, None, visto=_json(nuevo), orden_vista=visto.get("poner")):
        raise _sin_confirmar()


def _cierres(caso, hechos, por_quien, cuando):
    """`(antes, cambios)` de las filas y avisos cuyos asuntos quedaron todos resueltos. Primero los avisos."""
    antes, cambios = [], []
    for f, es_aviso, suyos in sorted(caso["_items"], key=lambda x: (not x[1], x[0]["Id"])):
        if not suyos <= hechos:
            continue
        completa = personas._entrada_leer_fila(f["Id"])
        if completa is None:
            raise _sin_confirmar()
        antes.append({k: completa.get(k) for k in ("Id", "estado", "resultado", "resuelto_por", "resuelto_en")})
        if es_aviso:
            cambios.append({"Id": f["Id"], "estado": "resuelto", "resuelto_por": por_quien, "resuelto_en": cuando})
        else:
            res = por._leer_resultado(f.get("resultado")) or {}
            res = dict(res, estado="aplicado", cierre={"por": por_quien, "cuando": cuando, "accion": "resolver"})
            cambios.append({"Id": f["Id"], "estado": "aplicado", "resultado": _json(res)})
    return antes, cambios


def _escribir_filas(cambios):
    for c in cambios:
        _base.nc("PATCH", _tabla(), body=c)
    for c in cambios:
        fila = personas._entrada_leer_fila(c["Id"])
        if fila is None or fila.get("estado") != c["estado"]:
            raise _sin_confirmar()


def _lo_hecho(plan, caso):
    """Lo que cambiaría, con lo que hay ahora: la lista `hecho` del contrato."""
    salida = []
    fid = min(caso["_fichas"]) if caso["_fichas"] else None
    for p in plan:
        if p["asunto"] == "nombre":
            salida.append({"asunto": "nombre", "ficha": fid, "antes": str(caso["_fichas"][fid].get("nombre") or ""), "ahora": p["nombre"]})
        elif p["asunto"] in ("unir", "no_es_la_misma"):
            salida.append({"asunto": p["asunto"], "fichas": [p["a"], p["b"]]})
        elif p["asunto"] == "no_cambiar":
            salida.append({"asunto": "no_cambiar", "de": p["de"]})
        elif p["asunto"] != "nada":
            salida.append({"asunto": p["asunto"], "ficha": fid, "casilla": p["casilla"], "antes": p["antes"], "ahora": p["valor"],
                           "google_lo_tenia": p["google_lo_tenia"]})
    return salida


def _clave_libre(clave):
    """`clave` es única en la bandeja: un registro anulado o deshecho la sigue ocupando, así que el siguiente lleva un número detrás.
    Dos que calculen la misma a la vez chocan al crear, antes de tocar la ficha."""
    libre, n = clave, 0
    while _base.nc("GET", _tabla(), query={"where": "(clave,eq,%s)" % libre, "fields": "Id", "limit": 1}).get("list"):
        n += 1
        libre = "%s-%d" % (clave, n)
    return libre


def _ejecutar(caso, plan, hechos, por_quien, quien_tipo, clave, registros, huella):
    fids = sorted(caso["_fichas"])
    fid = fids[0] if fids else None
    cuando = personas._ahora_utc()
    previo = next((x for x in reversed(registros) if x.get("estado") == EN_CURSO and x["r"].get("caso") == caso["caso"]), None)
    hecho = list((previo["r"].get("hecho") or []) if previo else [])
    ya = {(h["asunto"], h.get("casilla")) for h in hecho}
    hecho += [h for h in _lo_hecho(plan, caso) if (h["asunto"], h.get("casilla")) not in ya]   # lo de antes de un corte manda
    antes, cambios = _cierres(caso, hechos, por_quien, cuando)
    de_nombre = next((p for p in plan if p["asunto"] == "nombre"), None)
    guardadas = {x["Id"]: x for x in ((previo["r"].get("filas_antes") or []) if previo else [])}
    for x in antes:
        guardadas.setdefault(x["Id"], x)
    r = dict(previo["r"] if previo else {}, caso=caso["caso"], fichas=fids, por=por_quien, quien=quien_tipo, cuando=cuando, hecho=hecho,
             pedido=huella, version=caso["version"],
             contestado={str(f["Id"]): sorted(s & hechos) for f, _, s in caso["_items"] if s & hechos},
             filas_antes=list(guardadas.values()), regla=next((p["regla"] for p in plan if p.get("regla")), None),
             prueba=next((p["prueba"] for p in plan if p.get("prueba")), None),
             google=(previo["r"].get("google") if previo else None) or "no_hace_falta")
    columnas = {"resuelto_por": por_quien, "resuelto_en": cuando}
    if fid is not None:
        columnas["ficha_id"] = fid
    if len(fids) > 1:
        columnas["otra_ficha_id"] = fids[1]
    if previo is None:
        columnas["clave"] = _clave_libre(clave)
    rid = _guardar_registro(previo["Id"] if previo else None, EN_CURSO, r, **columnas)
    escribio = False
    try:
        for p in plan:
            if p["asunto"] == "unir":
                # La clave de la unión es de ESTE registro: unir otra vez lo que se deshizo es otra unión.
                codigo, datos = personas.unir_fichas(p["a"], p["b"], p["resoluciones"], "lucy-" + _sha(clave, rid), por_quien)
                if codigo >= 500 or (codigo == 200 and datos.get("estado") != "unida"):
                    escribio = True
                    raise _sin_confirmar()
                if codigo != 200:
                    raise _no_cumple("no_se_puede_unir", detalle=datos.get("error"))
                r["union"] = {"union_id": datos.get("union_id"), "queda": datos.get("queda"), "sobra": datos.get("sobra")}
                escribio = True
            elif p["asunto"] == "no_es_la_misma":
                if not personas.apuntar_no_son_la_misma(p["a"], p["b"], por_quien):
                    raise _sin_confirmar()
                escribio = True
            elif p["asunto"] == "nombre":
                actual = _celda(fid, "nombre")
                if actual != str(caso["_fichas"][fid].get("nombre") or ""):
                    raise _Fallo(409, "cambio_entre_medio")
                if actual != p["nombre"]:
                    _editar(fid, "nombre", actual, p["nombre"], "nombre «%s» puesto por %s (%s); antes: «%s»."
                            % (p["nombre"], por_quien, "decisión suya" if p["regla"] == "persona" else "regla %s" % p["regla"], actual),
                            por_quien)
                    escribio = True
            elif p["asunto"] not in ("nada", "no_cambiar"):
                _editar(fid, p["casilla"], p["antes"], p["valor"], "%s «%s» puesto en %s por %s; antes: «%s»."
                        % (p["campo"], p["valor"], p["casilla"], por_quien, p["antes"]), por_quien, p.get("confirmo_telefono"))
                escribio = True
        if de_nombre is not None and personas.columna_google_id_existe():
            enlace, _ = _enlace_de(fid)
            de_google = [f for f, _, s in caso["_items"] if "nombre" in s and f.get("origen") == "google"]
            if enlace or de_google:
                orden = {"h": nombres.huella(nombres.visible(de_nombre["nombre"])), "caso": rid}
                if de_google:
                    orden["con"] = nombres.huella(nombres.clave(de_google[0].get("nombre")))
                r["google"] = "pendiente"
                _guardar_registro(rid, EN_CURSO, r)
                _dar_orden(fid, orden)
                escribio = True
            else:
                r["google"] = "sin_contacto"
        _escribir_filas(cambios)
        _guardar_registro(rid, HECHA, r)
    except _Fallo as e:
        if not escribio and e.codigo < 500:          # no se tocó nada: el registro no cuenta
            _guardar_registro(rid, ANULADA, r)
        raise
    return rid, r


def resolver(pedido, persona=None):
    """`persona`: el nombre de quien decide en el panel (de la cookie). Sin él es Lucy: `quien_pidio` en el cuerpo y prueba."""
    claves = {"caso", "version", "contar", "acciones", "dejar"} | (set() if persona else {"quien_pidio"})
    if (not isinstance(pedido, dict) or set(pedido) - claves or not isinstance(pedido.get("contar", False), bool)
            or not all(isinstance(pedido.get(k), str) and pedido.get(k) for k in ("caso", "version"))
            or ("acciones" in pedido) == ("dejar" in pedido) or (persona and "dejar" in pedido)):
        return 400, {"ok": False, "estado": "pedido_ilegible"}
    if persona:
        por_quien, quien_tipo = "Persona: %s" % _texto(persona)[:por.MAX_QUIEN], "persona"
    else:
        quien = por._quien(pedido)
        if quien is None:
            return 400, {"ok": False, "estado": "quien_pidio_ilegible"}
        por_quien, quien_tipo = "Lucy (por %s)" % quien, "lucy"
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "estado": "sin_bandeja"}
    contar = pedido.get("contar", False)
    clave = "lucy-" + _sha(pedido["caso"], pedido["version"])
    huella = _sha(por_quien, _json(pedido.get("acciones")))
    with personas._POR_RESOLVER_LOCK:
        try:
            lista, _, registros = calcular_casos(de_pantalla=bool(persona))
            caso = next((c for c in lista if c["caso"] == pedido["caso"]), None)
            if caso is None or caso["version"] != pedido["version"]:
                # Lo ya resuelto se busca por caso Y versión: el id de una ficha no cambia, la versión sí. «Ya estaba» solo si es ESTE
                # pedido, y «ya resolvió» solo si el caso ya no está: con algo abierto, el caso cambió y se dice eso.
                if "acciones" in pedido:
                    ya = next((x for x in reversed(registros) if x.get("estado") == HECHA
                               and (x["r"].get("caso"), x["r"].get("version")) == (pedido["caso"], pedido["version"])), None)
                    if ya is not None and ya["r"].get("pedido") == huella:
                        return 200, {"ok": True, "estado": "resuelto", "contar": contar, "ya_estaba": True, "resolucion": ya["Id"],
                                     "hecho": ya["r"].get("hecho"), "quedan": [], "google": ya["r"].get("google")}
                    if ya is not None and persona and caso is None:
                        raise _Fallo(409, "ya_resuelto", por=str(ya["r"].get("por") or "").replace("Persona: ", "", 1))
                raise _Fallo(409, "ya_no_aplica")
            if "dejar" in pedido:
                return _dejar(pedido["dejar"], caso, por_quien, registros, contar)
            if not persona and not caso["lucy"]["puede"]:
                if caso["lucy"]["por_que"] == "la_persona_lo_deshizo":
                    raise _Fallo(409, "la_persona_lo_deshizo")
                raise _no_cumple("asunto_no_esta_en_el_caso")
            plan, hechos = _revisar(pedido["acciones"], caso, bool(persona))
            quedan = [a["id"] for a in caso["asuntos"] if a["id"] not in hechos]
            estado = "parcial" if quedan else "resuelto"
            if contar:
                return 200, {"ok": True, "estado": "contado", "contar": True, "resolucion": None, "hecho": _lo_hecho(plan, caso),
                             "quedan": quedan, "google": _google_que_seria(plan, caso),
                             "cerraria": sum(1 for _, _, s in caso["_items"] if s <= hechos)}
            rid, r = _ejecutar(caso, plan, hechos, por_quien, quien_tipo, clave, registros, huella)
        except _Fallo as e:
            return e.codigo, e.cuerpo
        except _base.SoloLectura:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[warn] resolver: no se terminó ({type(e).__name__})")
            f = _sin_confirmar()
            return f.codigo, f.cuerpo
    return 200, {"ok": True, "estado": estado, "contar": False, "resolucion": rid, "hecho": r["hecho"], "quedan": quedan,
                 "google": r["google"]}


def _google_que_seria(plan, caso):
    if not any(p["asunto"] == "nombre" for p in plan):
        return "no_hace_falta"
    if not personas.columna_google_id_existe():
        return "sin_contacto"
    fid = min(caso["_fichas"])
    de_google = any(f.get("origen") == "google" for f, _, s in caso["_items"] if "nombre" in s)
    return "pendiente" if _enlace_de(fid)[0] or de_google else "sin_contacto"


def _dejar(dejar, caso, quien, registros, contar):
    if (not isinstance(dejar, dict) or set(dejar) - {"averiguado", "sugerido", "preguntar_cliente"}
            or not isinstance(dejar.get("averiguado", ""), str) or not isinstance(dejar.get("sugerido") or "", str)
            or not isinstance(dejar.get("preguntar_cliente", False), bool)):
        raise _ilegible()
    dicho = {"averiguado": dejar.get("averiguado", "")[:MAX_PRUEBA], "sugerido": (dejar.get("sugerido") or "")[:MAX_PRUEBA] or None,
             "preguntar_cliente": dejar.get("preguntar_cliente", False)}
    if not contar:
        previo = next((x for x in registros if x.get("estado") == DEJADA and x["r"].get("caso") == caso["caso"]), None)
        columnas = {"resuelto_por": quien, "resuelto_en": personas._ahora_utc()}
        if previo is None:
            columnas["clave"] = "lucy-dejada-" + caso["caso"]
        _guardar_registro(previo["Id"] if previo else None, DEJADA,
                          {"caso": caso["caso"], "fichas": sorted(caso["_fichas"]), "dejado": dicho}, **columnas)
    return 200, {"ok": True, "estado": "contado" if contar else "dejado", "contar": contar, "resolucion": None, "hecho": [],
                 "quedan": [a["id"] for a in caso["asuntos"]], "google": "no_hace_falta"}


# ---------- deshacer ----------
def deshacer(pedido, persona=None):
    claves = {"resolucion", "contar"} | (set() if persona else {"quien_pidio"})
    if (not isinstance(pedido, dict) or set(pedido) - claves or por._entero(pedido.get("resolucion")) is None
            or pedido["resolucion"] <= 0 or not isinstance(pedido.get("contar", False), bool)):
        return 400, {"ok": False, "estado": "pedido_ilegible"}
    quien = _texto(persona)[:por.MAX_QUIEN] if persona else por._quien(pedido)
    if not quien:
        return 400, {"ok": False, "estado": "quien_pidio_ilegible"}
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "estado": "sin_bandeja"}
    contar = pedido.get("contar", False)
    with personas._POR_RESOLVER_LOCK:
        try:
            x = _leer_registro(pedido["resolucion"])
            if x is None or x.get("estado") not in (EN_CURSO, HECHA, DESHACIENDO, DESHECHA):
                return 404, {"ok": False, "estado": "no_existe"}
            r = x["r"]
            if x["estado"] == DESHECHA:
                return 200, {"ok": True, "estado": "deshecha", "ya_estaba": True, "contar": contar, "no_devuelto": r.get("no_devuelto") or [],
                             "google": r.get("google_restaurado") or "no_hace_falta"}
            if x["estado"] != DESHACIENDO:        # a medio deshacer se termina; si no, primero se mira que nada se haya cambiado después
                cambiado = _cambiado_despues(r)
                if cambiado:
                    return 409, {"ok": False, "estado": "ficha_cambio_despues", "cambiado": cambiado,
                                 "error": "La ficha cambió después. No se deshizo nada: hay que mirarla."}
            if contar:
                return 200, {"ok": True, "estado": "contado", "contar": True, "devolveria": r.get("hecho") or [],
                             "reabriria": len(_por_reabrir(x["Id"], r))}
            return _deshacer(x, "Persona: %s" % quien)
        except _Fallo as e:
            return e.codigo, e.cuerpo
        except _base.SoloLectura:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[warn] resolver: no se terminó de deshacer ({type(e).__name__})")
            f = _sin_confirmar()
            return f.codigo, f.cuerpo


def _cambiado_despues(r):
    """Las casillas que alguien cambió después de resolver (ni como estaban antes ni como se dejaron)."""
    cambiado = []
    for h in r.get("hecho") or []:
        if h["asunto"] in ("nombre", "dato") or h.get("casilla"):
            columna = h.get("casilla") or "nombre"
            actual = _celda(h["ficha"], columna)
            if actual not in (h["antes"], h["ahora"]):
                cambiado.append({"ficha": h["ficha"], "casilla": columna})
    union = r.get("union")
    if union:
        fila = _base.nc("GET", "/api/v2/tables/%s/records/%d" % (_base.T_UNIONES_PERSONAS, int(union["union_id"])))
        if fila.get("estado") == "unida":
            queda = (por._leer_resultado(fila.get("antes")) or {}).get("queda") or {}
            ficha = personas._union_leer_ficha(union["queda"], list(queda)) if queda else {}
            cambiado += [{"ficha": union["queda"], "casilla": c} for c, v in queda.items()
                         if not personas._union_mismo(c, ficha.get(c), v.get("despues"))]
    return cambiado


def _por_reabrir(rid, r):
    """Las filas y avisos que vuelven al deshacer: los que este registro cerró y los que cerró otro contando con lo que este contestó."""
    filas = {f["Id"]: f for f in r.get("filas_antes") or []}
    suyas = {int(i) for i in r.get("contestado") or {}} - set(filas)
    if suyas:
        for y in _registros((HECHA,)):
            if y["Id"] != rid:
                filas.update({f["Id"]: f for f in y["r"].get("filas_antes") or [] if f["Id"] in suyas})
    return [dict(f) for f in filas.values()]


def _deshacer(x, quien):
    rid, r = x["Id"], dict(x["r"])
    _guardar_registro(rid, DESHACIENDO, r)
    no_devuelto = []
    for h in r.get("hecho") or []:
        if h["asunto"] == "unir":
            union = r.get("union")
            a, b = h["fichas"]
            intentos = [(union["queda"], union["sobra"], union["union_id"])] if union else [(a, b, None), (b, a, None)]
            for q, s, uid in intentos:
                codigo, datos = personas.deshacer_union(q, quien, union_visto=uid, sobra_esperada=s)
                if codigo == 200:
                    no_devuelto += datos.get("no_devuelto") or []
                    break
                if codigo >= 500:
                    raise _sin_confirmar()
                if union:
                    raise _no_cumple("no_se_puede_deshacer_la_union", detalle=datos.get("error"))
        elif h["asunto"] == "no_es_la_misma":
            _retirar_no_son_la_misma(*h["fichas"])
        elif h["asunto"] != "no_cambiar":
            columna = h.get("casilla") or "nombre"
            actual = _celda(h["ficha"], columna)
            if actual == h["antes"]:
                continue
            confirmo = {"de": personas._telefono_de_ficha(actual) or actual, "a": personas._telefono_de_ficha(h["antes"]) or h["antes"]} \
                if columna == "telefono" else None
            _editar(h["ficha"], columna, actual, h["antes"], "deshecho por %s; había puesto «%s»." % (quien, h["ahora"]), quien, confirmo)
    google = "no_hace_falta"
    for col, v in (r.get("llenado_por_el_enlace") or {}).items():     # lo que el enlace llenó en la ficha
        actual = _celda(r["fichas"][0], col)
        if actual and actual == v:
            _editar(r["fichas"][0], col, actual, "", "deshecho por %s; lo había traído Google." % quien, quien)
    if r.get("fichas") and not r.get("union") and personas.columna_google_id_existe():
        google = _orden_de_deshacer(rid, r)
    _escribir_filas(_por_reabrir(rid, r))
    r.update(deshecha_por=quien, deshecha_en=personas._ahora_utc(), no_devuelto=no_devuelto)
    if google == "pendiente":
        r["google_restaurado"] = "pendiente"
    _guardar_registro(rid, DESHECHA, r)
    return 200, {"ok": True, "estado": "deshecha", "contar": False, "no_devuelto": no_devuelto, "google": google}


def _orden_de_deshacer(rid, r):
    """Deja en la ficha la orden de deshacer en Google: el nombre de antes, y quitar SOLO los teléfonos y correos que esta
    resolución puso. Sin nada que hacer allá, quita la orden que hubiera quedado."""
    fid = r["fichas"][0]
    enlace, visto = _enlace_de(fid)
    antes = r.get("google_antes")
    puso = r.get("google_puso") or {}
    quitar = {clase: sorted(set(puso.get(clase) or []) |
                            {h["ahora"] for h in r.get("hecho") or []
                             if h["asunto"].startswith("dato:%s:" % campo) and not h.get("google_lo_tenia")})
              for clase, campo in (("t", "telefono"), ("c", "correo"))}
    # Con `antes` ya se intentó escribir en Google, aunque el enlace aún no esté guardado (la vuelta puede ir por la mitad).
    if not (antes or quitar["t"] or quitar["c"]) or not (enlace or antes):
        if (visto.get("poner") or {}).get("caso") == rid:
            _dar_orden(fid, None)
        return "no_hace_falta"
    orden = {"caso": rid, "deshacer": True, "quitar": quitar}
    if antes:
        puesto = next((h["ahora"] for h in r["hecho"] if h["asunto"] == "nombre"), "")
        orden.update(names=antes["names"], nombre=antes["nombre"], puesto=nombres.huella(nombres.visible(puesto)))
    _dar_orden(fid, orden)
    return "pendiente"


def _retirar_no_son_la_misma(a, b):
    """El apunte «no son la misma» se retira cambiándole la clave (la fila se queda)."""
    clave = personas._no_son_la_misma_clave(a, b)
    ya = _base.nc("GET", _tabla(), query={"where": "(clave,eq,%s)" % clave, "fields": "Id", "limit": 1})
    for f in ya.get("list") or []:
        _base.nc("PATCH", _tabla(), body={"Id": f["Id"], "clave": "%s-retirado-%d" % (clave, f["Id"])})


# ---------- lo que la vuelta de Google le pide al caso ----------
def orden_vigente(fid, orden):
    """¿La orden que el plan vio sigue siendo la de la ficha, y el nombre sigue como cuando se dio?"""
    _, visto = _enlace_de(fid)
    if visto.get("poner") != orden:
        return False
    return bool(orden.get("deshacer")) or nombres.huella(nombres.visible(_celda(fid, "nombre"))) == orden.get("h")


def antes_de_google(orden, contacto, cambio, llenado=None, primera=False):
    """Antes de escribir en Google se guarda en el caso el nombre que tenía (solo la primera vez) y, si la resolución es la que
    enlaza el contacto, los teléfonos y correos que se le van a agregar. True solo si quedó guardado."""
    if orden.get("deshacer"):
        return True
    x = _leer_registro(orden.get("caso") or 0)
    if x is None or x.get("estado") not in (EN_CURSO, HECHA):
        return False
    r = dict(x["r"])
    if "names" in cambio and "google_antes" not in r:
        r["google_antes"] = {"names": contacto["nombres_crudos"], "nombre": contacto["nombre"]}
    if primera:
        puso = dict(r.get("google_puso") or {})
        for clase, campo, lado in (("t", "phoneNumbers", "telefonos_crudos"), ("c", "emailAddresses", "correos_crudos")):
            if campo in cambio:
                clave = _clave_de("telefono" if clase == "t" else "correo")
                habia = {clave(e.get("value")) for e in contacto[lado]}
                nuevos = {clave(e.get("value")) for e in cambio[campo]} - habia - {None}
                puso[clase] = sorted(set(puso.get(clase) or []) | nuevos)
        r["google_puso"] = puso
    if llenado:
        r.setdefault("llenado_por_el_enlace", llenado)
    _guardar_registro(x["Id"], x["estado"], r)
    return True


def google_cumplido(orden, no_se_toco=False):
    """Google confirmó (o ya estaba): se apunta en el caso."""
    x = _leer_registro(orden.get("caso") or 0)
    if x is None:
        return False
    r = dict(x["r"])
    r["google_restaurado" if orden.get("deshacer") else "google"] = "no_se_toco" if no_se_toco else "hecho"
    _guardar_registro(x["Id"], x["estado"], r)
    return True


def google_descartado(fid, orden):
    """La orden ya no vale (el nombre de la ficha cambió después): se quita de la ficha y el caso deja de decir «pendiente»."""
    if _enlace_de(fid)[1].get("poner") != orden:
        return
    _dar_orden(fid, None)
    x = _leer_registro(orden.get("caso") or 0)
    if x is not None and x["r"].get("google") == "pendiente":
        _guardar_registro(x["Id"], x["estado"], dict(x["r"], google="descartada"))


# ---------- la lista de lo hecho ----------
def resueltas(pedido):
    if not isinstance(pedido, dict) or set(pedido) - {"contar"}:
        return 400, {"ok": False, "estado": "pedido_ilegible"}
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "estado": "sin_bandeja"}
    try:
        regs = _registros((EN_CURSO, HECHA, DESHACIENDO, DESHECHA))
    except _base.SoloLectura:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"[warn] resolver: no se pudieron leer las resueltas ({type(e).__name__})")
        f = _sin_confirmar()
        return f.codigo, f.cuerpo
    nombre = {EN_CURSO: "a_medias", HECHA: "hecha", DESHACIENDO: "a_medias", DESHECHA: "deshecha"}
    salida = [{"resolucion": x["Id"], "cuando": x["r"].get("cuando"), "por": x["r"].get("por"), "quien": x["r"].get("quien"),
               "fichas": x["r"].get("fichas"), "estado": nombre[x["estado"]],
               "google": x["r"].get("google_restaurado") or x["r"].get("google"), "hecho": x["r"].get("hecho"),
               "regla": x["r"].get("regla"), "prueba": x["r"].get("prueba"), "puede_deshacer": x["estado"] != DESHECHA}
              for x in reversed(regs)]
    return 200, {"ok": True, "resueltas": salida}


# ---------- la última vez que Lucy pasó ----------
PASO_ORIGEN, PASO_ESTADO = "lucy-paso", "lucy_paso"
HORA_DE_LUCY = 9          # su pasada diaria, hora de Santo Domingo (DISENO.md §1)
MARGEN_DE_LUCY = 1        # hasta las 10 no se dice que hoy no pasó


def _ultimo_paso():
    ya = _base.nc("GET", _tabla(), query={"where": "(clave,eq,%s)" % PASO_ORIGEN, "fields": "Id,resuelto_en", "limit": 1})
    return ((ya.get("list") or [None])[0])


def anotar_paso():
    """Lucy acaba de pedir lo que hay por resolver (la llama `servidor.py` con su llave): se anota la hora en UNA fila de la bandeja.
    Si no se puede anotar, a Lucy no le cambia nada."""
    try:
        fila, ahora = _ultimo_paso(), personas._ahora_utc()
        if fila is None:
            _base.nc("POST", _tabla(), body={"clave": PASO_ORIGEN, "origen": PASO_ORIGEN, "estado": PASO_ESTADO, "resuelto_en": ahora})
        else:
            _base.nc("PATCH", _tabla(), body={"Id": fila["Id"], "clave": PASO_ORIGEN, "resuelto_en": ahora})
    except Exception as e:  # noqa: BLE001
        print(f"[warn] resolver: no se pudo anotar la pasada de Lucy ({type(e).__name__})")


def _en_santo_domingo(cuando):
    """Un momento guardado (ISO con desfase) en hora de Santo Domingo, o `None`."""
    try:
        t = datetime.fromisoformat(str(cuando).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(RD)


def atraso_de_lucy(ultima, ahora=None):
    """`None` si va al día o nunca se ha anotado una pasada (no se sabe); si no, `{"fecha", "hora", "ayer"}` de la última."""
    t = _en_santo_domingo(ultima)
    if t is None:
        return None
    ahora = ahora or datetime.now(RD)
    esperada = ahora.date() if ahora.hour >= HORA_DE_LUCY + MARGEN_DE_LUCY else ahora.date() - timedelta(days=1)
    if t.date() >= esperada:
        return None
    return {"fecha": t.strftime("%Y-%m-%d"), "hora": t.strftime("%H:%M"), "ayer": (ahora.date() - t.date()).days == 1}


# ---------- lo que pide la pantalla (con la cookie, nunca con la llave) ----------
MOTIVOS_DE_OTRO = {"otro_id_de_whatsapp": "Llegó con otro ID de WhatsApp.",
                   "google_no_dice_lo_mismo": "Google Contactos y la ficha no dicen lo mismo.",
                   "varias_fichas": "Son más de dos fichas."}


def casos_de_pantalla(programas=None):
    """`GET /ui/api/por-resolver/casos`: los casos del contrato, más los grupos de fichas parecidas y lo que la maqueta enseña de cada
    uno (visitas, de quién viene cada nombre, etiquetas), la última pasada de Lucy y la dirección de Natalia de quien mira
    (`programas`: los de su barra)."""
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "estado": "sin_bandeja"}
    try:
        lista, marcas, registros = calcular_casos(de_pantalla=True)
        publicas = {p["publica"].get("Id"): p["publica"] for p in personas.portal_personas_todas()}
        deshechas = [x for x in registros if x.get("estado") in (DESHACIENDO, DESHECHA)]
        salida = []
        for c in lista:
            items, ids = c.pop("_items"), [f["id"] for f in c["fichas"]]
            c.pop("_fichas")
            for f in c["fichas"]:
                p = publicas.get(f["id"]) or {}
                f.update(visitas=_texto(p.get("Visitas")), ultima_visita=_texto(p.get("Ultima_visita")))
            for x in deshechas:
                if set(ids) & set(x["r"].get("fichas") or []):
                    c["lucy"] = dict(c["lucy"], de=x["r"].get("quien"))
            for a in c["asuntos"]:
                if a["asunto"] == "unir" and not c.get("grupo"):
                    a["union"] = _lo_que_choca(*a["fichas"])
                elif a["asunto"] == "nombre":
                    a["de_lucy"] = [h["ahora"] for x in deshechas if x["r"].get("quien") == "lucy" for h in x["r"].get("hecho") or []
                                    if h.get("asunto") == "nombre" and h.get("ficha") in ids]
                elif a["asunto"] == "otro":
                    frases = [personas._por_resolver_aviso_de(f)["texto"] for f, es_aviso, suyos in items if es_aviso and "otro" in suyos]
                    a["frase"] = MOTIVOS_DE_OTRO.get(a["motivo"]) or (frases[0] if frases else
                                                                      "Llegó un dato que no se puede resolver aquí.")
            salida.append(c)
        paso = _ultimo_paso()
    except _base.SoloLectura:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"[warn] resolver: la pantalla no se pudo armar ({type(e).__name__})")
        r = _sin_confirmar()
        return r.codigo, r.cuerpo
    natalia = next((p.get("url") for p in programas or [] if p.get("id") == "natalia"), None)
    return 200, {"ok": True, "total": {"casos": len(salida), "filas": sum(c["filas"] for c in salida),
                                        "avisos": sum(c["avisos"] for c in salida), "marcas_fuera": marcas},
                 "casos": salida, "natalia": natalia, "lucy_atraso": atraso_de_lucy((paso or {}).get("resuelto_en")),
                 "etiquetas": {c: e for _, campos in personas.PORTAL_FICHA_GRUPOS for c, e, _t in campos}}


def resueltas_de_pantalla(programas=None):
    """`GET /ui/api/por-resolver/resueltas`: la lista del contrato con el nombre de cada ficha y cuál quedó de cada unión."""
    codigo, datos = resueltas({})
    if codigo != 200:
        return codigo, datos
    try:
        regs = {x["Id"]: x["r"] for x in _registros((EN_CURSO, HECHA, DESHACIENDO, DESHECHA))}
        nombres_de = {}
        for x in datos["resueltas"]:
            guardado = regs.get(x["resolucion"]) or {}
            x["caso"] = guardado.get("caso")          # la pantalla dice que está en «Faltan» solo si de verdad está
            x["union"] = guardado.get("union")
            x["google_antes"] = (guardado.get("google_antes") or {}).get("nombre")
            for i in x.get("fichas") or []:
                if i not in nombres_de:
                    f = personas._union_leer_ficha(i, ["nombre"])
                    nombres_de[i] = nombres.visible((f or {}).get("nombre"))
            x["nombres"] = {str(i): nombres_de[i] for i in x.get("fichas") or []}
    except _base.SoloLectura:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"[warn] resolver: la pantalla no se pudo armar ({type(e).__name__})")
        r = _sin_confirmar()
        return r.codigo, r.cuerpo
    return 200, datos
