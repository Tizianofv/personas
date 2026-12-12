# -*- coding: utf-8 -*-
"""LAS FILAS `por_resolver` DE LA BANDEJA PARA LUCY (pieza 1 de `disenos/fichas-por-resolver-lucy/DISENO.md`).

Dos rutas, las dos con la llave `PERSONAS_LUCY_LLAVE` (cabecera `X-Personas-Lucy-Llave`, que mira `servidor.py` ANTES de leer el cuerpo):

  `POST /api/servicio/personas/por-resolver/decisiones`   solo lee. Agrupa las filas de dato `por_resolver` en DECISIONES (una ficha, otra
                                                          ficha y un tipo de choque) y le pone clase a cada una.
  `POST /api/servicio/personas/por-resolver/cerrar`       cierra UNA decisión sin volver a procesar sus filas. En esta pieza solo la acción
                                                          `cubierto`; las demás (completar, queda_ficha, queda_dato, unir, no_misma, aparte)
                                                          son de las piezas 2 y 4 y contestan 400 `accion_no_disponible`.

LAS CLASES (las decide este módulo; Lucy no tiene ninguna regla de nombres):
  cubierto        todo lo que quedó `no_guardado` es el nombre y las palabras del nombre del dato están todas en el nombre de la ficha.
  completar       todo lo `no_guardado` es el nombre; las palabras de la ficha están todas en el dato (que tiene más) Y el dato entró por un
                  teléfono que ya es de esa ficha. (Solo se clasifica: la acción es de la pieza 2.)
  elegir_nombre   todo lo `no_guardado` es el nombre y ninguna de las dos relaciones se cumple.
  misma_persona   aviso rojo `misma_persona` o `llave_repetida` entre dos fichas distintas y vivas.
  otra            todo lo demás. LO QUE NO SE SABE CLASIFICAR CAE AQUÍ y nunca se cierra solo: tipo de aviso que no está en `PUERTA_AVISOS`,
                  resultado que no se lee, varios choques en una fila, filas de una misma decisión de clases distintas, un aviso abierto del
                  mismo choque que no es de la misma clase, una ficha que no está viva, una fila `por_resolver` que no es dato ni aviso
                  (suelta). Ninguna fila `por_resolver` queda fuera en silencio: las marcas de «Por resolver» (origen `por-resolver`) son
                  lo único que no entra, y se cuentan en `total.marcas_fuera`.

Un aviso rojo abierto SIN fila de dato es una decisión propia (el aviso solo, con el nombre y los valores de su fila): así llegan los avisos de Google.

`cerrar` con `cubierto`: la ficha NO se toca. Primero los avisos abiertos de la decisión pasan a `resuelto` (con `resuelto_por` y `resuelto_en`),
después las filas de dato a `aplicado` (el nombre cuenta como `ya_estaba` y el `resultado` guarda `cierre`). Ese orden es a propósito: si se
corta a medias, las filas de dato siguen saliendo en `decisiones` y la repetición termina lo que falte (al revés, el aviso quedaría abierto sin
decisión que lo cierre). Nada vuelve a `pendiente`. Con `contar: true` hace todo menos escribir (`_nc_o_plan` de `personas.py`).

Qué NO hay aquí (declarado): las acciones de las piezas 2 y 4; en `decisiones`, los conteos de sesiones y pagos de cada ficha y la revisión
de unión (`union`) que el diseño pone para las tarjetas de Telegram (piezas 4 y 5).
"""
import hashlib
import json
import re

import base as _base
import personas

RUTA_DECISIONES = "/api/servicio/personas/por-resolver/decisiones"
RUTA_CERRAR = "/api/servicio/personas/por-resolver/cerrar"
CABECERA_LLAVE = "X-Personas-Lucy-Llave"

CLASES = ("cubierto", "completar", "elegir_nombre", "misma_persona", "otra")
ACCIONES = {"cubierto": "cubierto"}                     # acción -> la clase que la permite (las demás son de las piezas 2 y 4)
CAMPOS = "Id,clave,estado,origen,tipo_aviso,ficha_id,otra_ficha_id,resultado,nombre,telefono_meta,telefono_dicho,id_whatsapp,correo,CreatedAt"
TOPE_LECTURAS = 100                                     # páginas de 200 filas (igual que los avisos de «Por resolver»)
TIPOS_DE_NOMBRE = ("otro_valor",)
TIPOS_DE_PERSONA = ("misma_persona", "llave_repetida")
MAX_QUIEN = 60


class _Incompleta(Exception):
    """La bandeja o las fichas no se pudieron leer enteras: no se decide nada con una lista corta."""


def _entero(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _palabras(celda):
    k = personas.clave_nombre(celda)
    return frozenset(k.split()) if k else frozenset()


def _valor_de(v):
    """El resultado de un valor, sea la forma de la fila de dato (`{"resultado": …}`) o la del aviso (el texto solo)."""
    return v.get("resultado") if isinstance(v, dict) else v


def _leer_resultado(texto):
    try:
        d = json.loads(texto) if isinstance(texto, str) and texto.strip() else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _no_guardados(res):
    """Las casillas que quedaron `no_guardado`, o `None` si algún valor no dice algo claro (entonces no se clasifica)."""
    valores = res.get("valores")
    if not isinstance(valores, dict):
        return None
    claros = ("guardado", "ya_estaba", "no_guardado")
    hechos = {k: _valor_de(v) for k, v in valores.items()}
    if any(v not in claros for v in hechos.values()):
        return None
    return {k for k, v in hechos.items() if v == "no_guardado"}


def _es_rojo(tipo):
    return tipo in personas.PUERTA_AVISOS and not personas.PUERTA_AVISOS[tipo][0]


def _telefono_de_la_ficha(fila, ficha):
    """¿El dato entró por un teléfono que ya es de esa ficha? Compara con la misma regla de teléfono de la puerta."""
    del_dato = {personas.clave_telefono(fila.get(c)) for c in ("telefono_meta", "telefono_dicho")} - {None}
    de_la_ficha = {personas.clave_telefono(ficha.get(c)) for c in ("telefono", "telefono_2")} - {None}
    return bool(del_dato & de_la_ficha)


def _clase_por_nombre(fila, ficha, no_guardados):
    """La clase de un choque de nombre (`otro_valor`) de esta fila contra su ficha."""
    if no_guardados != {"nombre"}:
        return "otra"
    dato, de_ficha = _palabras(fila.get("nombre")), _palabras(ficha.get("nombre"))
    if not dato or not de_ficha:
        return "otra"
    if dato <= de_ficha:
        return "cubierto"
    if de_ficha <= dato:
        return "completar" if _telefono_de_la_ficha(fila, ficha) else "otra"
    return "elegir_nombre"


def _choque_de_la_fila(fila):
    """`(choque, res)` de una fila de dato. `choque` = `(tipo, ficha, otra)` del ÚNICO aviso rojo de su resultado, o `None` si no se puede
    sacar (resultado ilegible, sin aviso rojo, varios, o un tipo que no está en `PUERTA_AVISOS`). Con varios, `choque` es el primero
    y `varios` va en verdadero: la fila se clasifica `otra`, pero cae en una decisión con nombre."""
    res = _leer_resultado(fila.get("resultado"))
    if res is None:
        return None, None, False
    crudos = res.get("avisos") or []
    if not isinstance(crudos, list) or not all(isinstance(a, dict) and a.get("tipo") in personas.PUERTA_AVISOS for a in crudos):
        return None, res, False
    avisos = crudos
    rojos = sorted({(a["tipo"], _entero(a.get("ficha_id")), _entero(a.get("otra_ficha_id"))) for a in avisos if _es_rojo(a["tipo"])},
                   key=lambda t: (t[0], t[1] or 0, t[2] or 0))
    if not rojos:
        return None, res, False
    return rojos[0], res, len(rojos) > 1


def _clase_de(choque, fila, no_guardados, fichas):
    """La clase de UNA fila (dato o aviso) dado su choque `(tipo, ficha, otra)`."""
    tipo, ficha_id, otra_id = choque
    if tipo in TIPOS_DE_NOMBRE:
        ficha = fichas.get(ficha_id)
        return "otra" if ficha is None or no_guardados is None else _clase_por_nombre(fila, ficha, no_guardados)
    if tipo in TIPOS_DE_PERSONA:
        return "misma_persona" if (ficha_id is not None and otra_id is not None and ficha_id != otra_id
                                   and ficha_id in fichas and otra_id in fichas) else "otra"
    return "otra"


def _leer_bandeja():
    """`(filas de dato por_resolver, avisos rojos abiertos, filas sueltas, marcas)` de la bandeja, por `Id`. Toda fila `por_resolver` cae en
    una de las cuatro: nada se descarta en silencio. Las «sueltas» son filas `por_resolver` que no son dato ni aviso abierto; las «marcas»
    son las de «Por resolver» (origen `por-resolver`), que no son filas de la entrada y solo se cuentan. Levanta `_Incompleta` si la lectura
    no llegó al final."""
    datos, avisos, sueltas, marcas = {}, {}, {}, []

    def visitar(_estado, f):
        if personas._es_fila_de_dato_por_resolver(f):
            datos[f["Id"]] = f
        elif personas._es_aviso_abierto(f) and f.get("estado") == "por_resolver":
            avisos[f["Id"]] = f
        elif f.get("origen") == personas.POR_RESOLVER_ORIGEN:
            marcas.append(f.get("Id"))
        else:
            sueltas[f["Id"]] = f
    try:
        completa = _base._bandeja_leer(("por_resolver",), CAMPOS, visitar, 200, TOPE_LECTURAS)
    except _base.SoloLectura:
        raise
    except Exception as e:                                     # noqa: BLE001
        raise _Incompleta() from e
    if not completa:
        raise _Incompleta()
    return datos, avisos, sueltas, marcas


def _fichas_vivas():
    try:
        return {f["Id"]: f for f in personas._leer_fichas_de_la_puerta() if _entero(f.get("Id")) is not None}
    except _base.SoloLectura:
        raise
    except Exception as e:                                     # noqa: BLE001
        raise _Incompleta() from e


def _id_de(choque):
    tipo, ficha, otra = choque
    return hashlib.sha256(("%s|%s|%s" % (ficha, otra, tipo)).encode("utf-8")).hexdigest()[:40]


def _version_de(choque, datos, avisos, fichas, ids):
    """La huella de lo que define la decisión: filas de dato y avisos (Id, estado, resultado) y, de las fichas, su nombre y su clave de teléfono."""
    cuerpo = {"choque": list(choque),
              "datos": [[f["Id"], f.get("estado"), f.get("resultado"), f.get("nombre")] for f in datos],
              "avisos": [[f["Id"], f.get("estado"), f.get("resultado"), f.get("nombre")] for f in avisos],
              "fichas": [[i, (fichas.get(i) or {}).get("nombre"), personas.clave_telefono((fichas.get(i) or {}).get("telefono"))] for i in ids]}
    return hashlib.sha256(json.dumps(cuerpo, sort_keys=True, ensure_ascii=True).encode("utf-8")).hexdigest()[:40]


def _correo_dominio(ficha):
    c = str(ficha.get("email") or "").strip()
    return c.rsplit("@", 1)[1].lower() if "@" in c else None


def _ficha_corta(i, ficha):
    """De cada ficha, lo que una tarjeta puede enseñar: sin teléfono ni correo completos."""
    if ficha is None:
        return {"id": i, "viva": False}
    t = personas.solo_digitos(ficha.get("telefono"))
    return {"id": i, "viva": True, "nombre": personas._celda_texto(ficha.get("nombre")), "telefono_ultimas4": t[-4:] if len(t) >= 4 else None,
            "correo_dominio": _correo_dominio(ficha)}


SIN_CHOQUE = ("sin_aviso", "sin_clasificar")       # decisiones sin ficha: una fila sin aviso rojo legible, o una fila suelta (siempre `otra`)


def calcular():
    """Las decisiones abiertas de la bandeja, calculadas ahora. Devuelve `(decisiones, marcas)`: cada decisión lleva `_filas` y `_avisos`
    para `cerrar`; `marcas` es cuántas filas de «Por resolver» hay (no son filas de la entrada y no entran).
    Un aviso abierto SIN fila de dato es una decisión por sí mismo (el aviso, con el nombre y los valores de su fila). Una fila `por_resolver`
    que no es dato ni aviso abierto es una decisión `otra` (nunca se cierra sola). Levanta `_Incompleta` si algo no se pudo leer entero."""
    datos, avisos, sueltas, marcas = _leer_bandeja()
    fichas = _fichas_vivas()
    por_choque = {}

    def grupo(clave):
        return por_choque.setdefault(clave, {"filas": [], "avisos": [], "clases": set()})
    for f in sorted(datos.values(), key=lambda r: r["Id"]):
        choque, res, varios = _choque_de_la_fila(f)
        if choque is None:
            clave, clase = ("sin_aviso", None, None), "otra"
        else:
            clave = choque
            no_g = _no_guardados(res)
            clase = "otra" if (varios or no_g is None) else _clase_de(choque, f, no_g, fichas)
        d = grupo(clave)
        d["filas"].append(f)
        d["clases"].add(clase)
    for a in sorted(avisos.values(), key=lambda r: r["Id"]):
        choque = (a.get("tipo_aviso"), _entero(a.get("ficha_id")), _entero(a.get("otra_ficha_id")))
        no_g = _no_guardados(_leer_resultado(a.get("resultado")) or {})
        d = grupo(choque)
        d["avisos"].append(a)
        d["clases"].add(_clase_de(choque, a, no_g, fichas) if _es_rojo(choque[0]) else "otra")
    for f in sorted(sueltas.values(), key=lambda r: r["Id"]):
        d = grupo(("sin_clasificar", None, "fila-%d" % f["Id"]))
        d["filas"].append(f)
        d["clases"].add("otra")
    salida = []
    for clave, d in por_choque.items():
        clase = next(iter(d["clases"])) if len(d["clases"]) == 1 else "otra"
        if clave[0] in SIN_CHOQUE:
            clase = "otra"
        ids = [] if clave[0] in SIN_CHOQUE else [i for i in (clave[1], clave[2]) if i is not None]
        primera = (d["filas"] or d["avisos"])[0]
        decision = {
            "decision": _id_de(clave), "version": _version_de(clave, d["filas"], d["avisos"], fichas, ids),
            "clase": clase, "tipo": clave[0], "filas": len(d["filas"]), "avisos": len(d["avisos"]),
            "desde": min((str(f.get("CreatedAt") or "") for f in (d["filas"] or d["avisos"])), default="") or None,
            "fichas": [_ficha_corta(i, fichas.get(i)) for i in ids],
            "_filas": d["filas"], "_avisos": d["avisos"]}
        if clase in ("cubierto", "completar", "elegir_nombre"):
            decision["dato"] = {"nombre": personas._celda_texto(primera.get("nombre")), "origen": primera.get("origen")}
        salida.append(decision)
    salida.sort(key=lambda x: (x["desde"] or "", x["decision"]))
    return salida, len(marcas)


def _publica(d):
    return {k: v for k, v in d.items() if not k.startswith("_")}


def _cuenta_por_clase(decisiones):
    por = {c: {"decisiones": 0, "filas": 0, "avisos": 0} for c in CLASES}
    for d in decisiones:
        por[d["clase"]]["decisiones"] += 1
        por[d["clase"]]["filas"] += d["filas"]
        por[d["clase"]]["avisos"] += d["avisos"]
    return por


def _sin_confirmar():
    return 502, {"ok": False, "estado": "sin_confirmar", "sin_confirmar": True,
                 "error": "No se pudo leer o confirmar la bandeja. Nada se da por hecho: vuelve a pedir las decisiones."}


def decisiones(pedido):
    """`POST …/por-resolver/decisiones`, después de la llave. Cuerpo: `{}` o `{"contar": bool}` (leer no escribe: no cambia nada). Solo lee."""
    if not isinstance(pedido, dict) or not set(pedido) <= {"contar"} or not isinstance(pedido.get("contar", False), bool):
        return 400, {"ok": False, "error": "pedido_ilegible"}
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "error": "sin_bandeja"}
    try:
        lista, marcas = calcular()
    except _Incompleta:
        return _sin_confirmar()
    por_clase = _cuenta_por_clase(lista)
    return 200, {"ok": True, "total": {"decisiones": len(lista), "filas": sum(d["filas"] for d in lista), "avisos": sum(d["avisos"] for d in lista),
                                        "marcas_fuera": marcas, "por_clase": por_clase},
                 "decisiones": [_publica(d) for d in lista]}


def _quien(pedido):
    q = pedido.get("quien_pidio")
    if not isinstance(q, str) or re.search(r"[\x00-\x1f\x7f]", q):
        return None
    q = personas._celda_texto(q)
    return q if q and len(q) <= MAX_QUIEN else None


def _plan_cubierto(d, por):
    """Lo que `cubierto` escribe para esta decisión, en su orden: primero los avisos, luego las filas de dato."""
    cuando = personas._ahora_utc()
    quien = "Lucy (por %s)" % por
    plan = [{"Id": a["Id"], "estado": "resuelto", "resuelto_por": quien, "resuelto_en": cuando} for a in d["_avisos"]]
    for f in d["_filas"]:
        res = _leer_resultado(f.get("resultado")) or {}
        valores = dict(res.get("valores") or {})
        valores["nombre"] = dict(valores.get("nombre") or {}, resultado="ya_estaba")
        cierre = {"por": quien, "cuando": cuando, "accion": "cubierto", "regla": "nombre_contenido_en_la_ficha"}
        nuevo = dict(res, estado="aplicado", valores=valores, cierre=cierre)
        plan.append({"Id": f["Id"], "estado": "aplicado", "resultado": json.dumps(nuevo, sort_keys=True, ensure_ascii=True)})
    return plan


def cerrar(pedido):
    """`POST …/por-resolver/cerrar`, después de la llave. Cuerpo: `{decision, version, accion, quien_pidio}` y, opcional, `contar` (bool).
    Vuelve a calcular la decisión con lo que hay AHORA: si ya no está, su versión cambió o su clase no es la que pide la acción, 409 y no escribe."""
    claves = {"decision", "version", "accion", "quien_pidio", "contar"}
    if (not isinstance(pedido, dict) or not {"decision", "version", "accion", "quien_pidio"} <= set(pedido) or not set(pedido) <= claves
            or not isinstance(pedido.get("contar", False), bool)
            or not all(isinstance(pedido[k], str) and pedido[k] for k in ("decision", "version", "accion"))):
        return 400, {"ok": False, "error": "pedido_ilegible"}
    por = _quien(pedido)
    if por is None:
        return 400, {"ok": False, "error": "quien_pidio_ilegible"}
    if pedido["accion"] not in ACCIONES:
        return 400, {"ok": False, "error": "accion_no_disponible"}
    if not _base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "error": "sin_bandeja"}
    contar = pedido.get("contar", False)
    with personas._POR_RESOLVER_LOCK:
        try:
            d = next((x for x in calcular()[0] if x["decision"] == pedido["decision"]), None)
        except _Incompleta:
            return _sin_confirmar()
        if d is None or d["version"] != pedido["version"]:
            return 409, {"ok": False, "estado": "ya_no_aplica", "error": "Esa decisión cambió o ya no existe. Pide las decisiones otra vez."}
        if d["clase"] != ACCIONES[pedido["accion"]]:
            return 409, {"ok": False, "estado": "clase_no_permite", "error": "La clase de esa decisión no permite esa acción."}
        plan = _plan_cubierto(d, por)
        tabla = personas._por_resolver_tabla()
        planeados = []
        try:
            for cuerpo in plan:
                personas._nc_o_plan(contar, planeados, "PATCH", tabla, cuerpo)
        except _base.SoloLectura:
            raise
        except Exception:                                      # noqa: BLE001
            return _sin_confirmar()
        resumen = {"decision": d["decision"], "filas_de_dato": len(d["_filas"]), "avisos": len(d["_avisos"]),
                   "filas_quedan": "aplicado", "avisos_quedan": "resuelto"}
        if contar:
            return 200, dict(resumen, ok=True, contar=True, estado="contado", escribiria=len(planeados))
        try:                                                   # se relee cada fila: nada se dice cerrado sin haberlo visto cerrado
            for cuerpo in plan:
                fila = personas._entrada_leer_fila(cuerpo["Id"])
                if fila is None or any(fila.get(k) != v for k, v in cuerpo.items() if k in ("estado", "resultado")):
                    return _sin_confirmar()
        except Exception:                                      # noqa: BLE001
            return _sin_confirmar()
    return 200, dict(resumen, ok=True, contar=False, estado="cerrada")

