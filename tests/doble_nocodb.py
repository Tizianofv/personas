# -*- coding: utf-8 -*-
"""DOBLE DE NOCODB PARA LAS PRUEBAS DE CONTRATO del programa de Personas.

Copiado tal cual de `contrato_dorado/generar.py` de la App de registro, commit `0b48b5d` (sus datos ficticios, su clase
`Doble` que solo contesta GET, y los 16 pedidos `PEDIDOS` con los que se sacó `contrato_dorado/contrato.json`).
Responde solo en 127.0.0.1. No toca NocoDB real.
"""
import copy
import http.server
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

import pg_prueba
import doble_natalia as _doble_natalia
import doble_caja as _doble_caja

LLAVE_LECTURA = "llave-de-prueba-lectura-personas"
TABLA_ANOTACIONES = "mvwveewawqnzjb6"      # = base.T_PERSONAS_ANOTACIONES (id fijo de producción)
T_PERSONAS = "mhh7qqeru2ez8q1"        # constante de server.py (la App la usa tal cual)
T_ASISTENCIAS = "mt5snh0plx7z0ga"    # constante de server.py

PERSONAS = [
    {"Id": 1, "nombre": "Persona de prueba 1", "nombre_whatsapp": "", "telefono": "18097770001", "telefono_2": "",
     "bsuid": "DO.0000000000000001", "email": "p1@ejemplo.test", "email_2": "", "instagram": "", "Cumpleanos": "1990-03-14",
     "credito": 0, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-10-01T10:00:00Z"},
    {"Id": 2, "nombre": "Persona de prueba 2", "nombre_whatsapp": "", "telefono": "18097770002", "telefono_2": "",
     "bsuid": None, "email": "p2@ejemplo.test", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 250, "quitada_el": None, "unida_a": None, "CreatedAt": "2026-10-02T10:00:00Z"},
    {"Id": 3, "nombre": "Persona de prueba 3", "nombre_whatsapp": "", "telefono": "18097770003", "telefono_2": "",
     "bsuid": None, "email": "", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 0, "quitada_el": "2026-10-05T00:00:00Z", "unida_a": None, "CreatedAt": "2026-10-03T10:00:00Z"},
    {"Id": 4, "nombre": "Persona de prueba 4", "nombre_whatsapp": "", "telefono": "18097770001", "telefono_2": "",
     "bsuid": None, "email": "", "email_2": "", "instagram": "", "Cumpleanos": None,
     "credito": 0, "quitada_el": None, "unida_a": 1, "CreatedAt": "2026-10-04T10:00:00Z"},
]
ANOTACIONES = [
    {"Id": 1, "ficha_id": 1, "clase": "origen", "valor": "instagram", "canal": "", "dicho_el": "", "quien": "", "cuando": "2026-10-02T09:00:00Z"},
    {"Id": 2, "ficha_id": 2, "clase": "permiso", "valor": "si", "canal": "", "dicho_el": "", "quien": "", "cuando": "2026-10-03T09:00:00Z"},
]
ASISTENCIAS = [
    {"Id": 1, "persona_id": 1, "checkin_at": "2026-10-20T12:00:00Z"},
    {"Id": 2, "persona_id": 2, "checkin_at": "2026-10-21T12:00:00Z"},
]
# El registro de fichas quitadas (`personas_quitadas`, paso 5c). Su id va en `NOCODB_T_PERSONAS_QUITADAS` tanto en las pruebas del repo
# como en la copia de la App que saca el dorado de `servidor.py` (ruta «borradas»). Dos filas: una «quitada» (sale en la lista) y una
# «devuelta» (no sale: la prueba mira que el filtro por estado funcione). Datos ficticios.
T_QUITADAS = "mmq4jcvsoluyeiz"                # = base.T_PERSONAS_QUITADAS (id fijo de producción)
_ANTES_DE_PRUEBA = {"nombre": "Persona de prueba 3", "nombre_whatsapp": "", "telefono": "18097770003", "telefono_2": "",
                    "email": "", "email_2": "", "bsuid": None, "igsid": None, "caras": None, "quitada_el": "2026-10-05T00:00:00Z"}
QUITADAS = [
    {"Id": 1, "ficha_id": 3, "estado": "quitada", "antes": json.dumps(_ANTES_DE_PRUEBA, ensure_ascii=False),
     "creada_por": "Persona de prueba quien", "creada_en": "2026-10-05T12:00:00Z"},
    {"Id": 2, "ficha_id": 4, "estado": "devuelta", "antes": json.dumps(dict(_ANTES_DE_PRUEBA, nombre="Persona de prueba 4"), ensure_ascii=False),
     "creada_por": "Persona de prueba quien", "creada_en": "2026-10-06T12:00:00Z"},
]
# La bandeja de «Por resolver» (`NOCODB_T_BANDEJA_PERSONAS`, paso 5c parte 2). Una marca de prueba que no coincide con ningún grupo real:
# la lista de «resueltos» de la pantalla queda vacía. Eso NO prueba la rama de «resueltos» (declarado en el mapa).
T_BANDEJA = "m7nvyimvxky528o"                 # = base.T_BANDEJA_PERSONAS (id fijo de producción)
BANDEJA = [
    {"Id": 1, "origen": "por-resolver", "clave": "resuelto-" + "0" * 40, "estado": "resuelto",
     "resuelto_por": "Persona de prueba quien", "resuelto_en": "2026-10-07T12:00:00Z"},
]
# Tablas que LEE «revisar un borrado» (parte 5: `personas.revisar_borrado`) y que el doble no tenía. Van VACÍAS a propósito: ninguna
# ficha del doble tiene sesiones, envíos de Mercadeo ni uniones abiertas. Así la lectura de cada una contesta sin error
# (una tabla que no se conoce da error en el doble, y el dorado lo rechaza). Sus ids son los de la App (`base.T_SESIONES`)
# y los de prueba para las que van por variable de entorno (envíos y uniones). Las conversaciones no van aquí: las cuenta Natalia.
T_SESIONES = "mja78x7qcagta8z"       # constante de base.py (la App la usa tal cual)
T_MERCADEO_ENVIOS = "tabla-envios-prueba"  # Mercadeo: Personas ya no lee esta tabla; es solo el nombre en el cálculo de cuenta
T_UNIONES = "mpsc4pvux3tz2jb"              # = base.T_UNIONES_PERSONAS (id fijo de producción)
# Las golden de `contrato_dorado` guardan estas tablas con los ids de prueba de antes («tabla-…-prueba»). Personas ya usa los ids de
# producción: al comparar, cada pedido grabado vuelve al nombre de la foto (1 a 1, con las constantes de arriba). Las fotos no cambian.
NOMBRE_EN_LA_FOTO = {T_BANDEJA: "tabla-bandeja-prueba", T_QUITADAS: "tabla-quitadas-prueba", T_UNIONES: "tabla-uniones-prueba",
                     TABLA_ANOTACIONES: "tabla-anotaciones-prueba"}


def anadir_tablas_vacias(entorno):
    """Los escenarios «sin tabla» ponían la variable en vacío. Ya no hay variables: el lanzador (`tests/reloj.py`) deja vacía esa
    constante en la prueba. Solo esa prueba: el programa no lee nada de esto. Devuelve el mismo dict, con `PRUEBA_TABLAS_VACIAS`."""
    vacias = [k[len("NOCODB_T_"):] for k, v in entorno.items() if k.startswith("NOCODB_T_") and v == ""]
    if vacias:
        entorno["PRUEBA_TABLAS_VACIAS"] = ",".join(vacias)
    return entorno


def con_esquema_del_doble(entorno, comando=None):
    """(entorno, comando) para que el programa lea la estructura que declara el doble. Solo cambia el comando del programa de este
    árbol (`servidor.py` -> `tests/reloj.py`); el de la App u otro lanzador se deja como está."""
    import sys
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    reloj = os.path.join(raiz, "tests", "reloj.py")
    propio = [sys.executable, "-B", os.path.join(raiz, "servidor.py")]
    comando = list(comando or propio)
    if comando == propio:
        comando = [sys.executable, "-B", reloj, "-"]
    if reloj in comando:
        entorno = dict(entorno, PRUEBA_ESQUEMA_DEL_DOBLE="1")
    return entorno, comando


def comando_servidor(entorno):
    """El comando que arranca el programa para una prueba que necesita un lanzador (con tablas vacías), o el `servidor.py` de siempre."""
    import sys
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if "PRUEBA_TABLAS_VACIAS" in entorno:
        return [sys.executable, "-B", os.path.join(raiz, "tests", "reloj.py"), "2026-11-08"]
    return [sys.executable, "-B", os.path.join(raiz, "servidor.py")]


def sin_esquema(pasos):
    """Los pasos de una foto sin los GET de metadatos a NocoDB (`/api/v2/meta/tables/<t>`): Personas lee la estructura de su archivo
    `esquema_personas.json`. Solo se quitan del lado de la FOTO; del lado real no se quita nada, así que uno que salga queda rojo."""
    def limpio(p):
        if "pedidos" not in p:
            return p
        return dict(p, pedidos=[q for q in p["pedidos"]
                                if not _es_de_esquema(q)])
    return [limpio(p) for p in pasos]


def _es_de_esquema(q):
    return q.get("metodo") == "GET" and str(q.get("ruta", "")).startswith("/api/v2/meta/tables/")


def tras_el_esquema(reales, pasos_foto):
    """Con NocoDB caído, en la foto el paso se paraba en el GET de metadatos. Hoy la estructura es local y el programa llega hasta la
    primera lectura de datos, que falla igual. En esos pasos (la foto pidió SOLO el esquema) se exige una sola lectura de datos del
    lado real y se quita; la respuesta se sigue comparando entera."""
    salida = []
    for real, foto in zip(reales, pasos_foto):
        antes = foto.get("pedidos") or []
        if antes and all(_es_de_esquema(q) for q in antes):
            # O ninguna (el pedido se rechaza solo con la estructura) o una sola, de lectura de datos.
            assert [(q["metodo"], "/records" in q["ruta"]) for q in real["pedidos"]] in ([], [("GET", True)]), real["pedidos"]
            real = dict(real, pedidos=[])
        salida.append(real)
    return salida + list(reales[len(pasos_foto):])


def pedidos_como_la_foto(pedidos, nombres=None):
    """Copia de `pedidos` con los ids de tabla de producción cambiados por el nombre que tiene la foto (en cualquier texto).
    `nombres` (id de producción -> nombre) cambia algún nombre por defecto; la foto de la entrada nombra su bandeja de otra forma."""
    mapa = dict(NOMBRE_EN_LA_FOTO, **(nombres or {}))

    def cambia(x):
        if isinstance(x, str):
            for real, nombre in mapa.items():
                x = x.replace(real, nombre)
            return x
        if isinstance(x, dict):
            return {k: cambia(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [cambia(v) for v in x]
        return x
    return cambia(list(pedidos))


# La tabla `personas` NO es una lista: es `pg_prueba.STORE`, la tabla de Postgres de prueba (lo que se siembra o se escribe por el doble
# se ve ahí, y la lectura de Personas la hace `base.leer_personas_pg`). Las demás tablas siguen en memoria, como antes.
TABLAS = pg_prueba.Tablas()
# Las cuatro tablas propias de Personas (P3): en Postgres de prueba, con los tipos que el programa declara (`personas.*_COLUMNAS`).
if os.path.dirname(os.path.dirname(os.path.abspath(__file__))) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import personas as _personas_tipos  # noqa: E402
# Las columnas que producción tiene de más en la bandeja (esquema medido en producción, 19-dic-2026): `acepta` y `confirmada_cuando`.
BANDEJA_DE_MAS = {"acepta": "SingleLineText", "confirmada_cuando": "SingleLineText"}
pg_prueba.registrar_tabla_propia(T_BANDEJA, "bandeja_personas", dict(_personas_tipos.BANDEJA_COLUMNAS, **BANDEJA_DE_MAS))
pg_prueba.registrar_tabla_propia(T_QUITADAS, "personas_quitadas", _personas_tipos.QUITAR_REGISTRO_COLUMNAS)
pg_prueba.registrar_tabla_propia(T_UNIONES, "uniones_personas", _personas_tipos.UNION_REGISTRO_COLUMNAS)
pg_prueba.registrar_tabla_propia(TABLA_ANOTACIONES, "personas_anotaciones", _personas_tipos.ANOTACIONES_COLUMNAS)
for _tabla, _filas in {TABLA_ANOTACIONES: ANOTACIONES, T_ASISTENCIAS: ASISTENCIAS, T_QUITADAS: QUITADAS, T_BANDEJA: BANDEJA,
                       T_SESIONES: [], T_MERCADEO_ENVIOS: [], T_UNIONES: []}.items():
    dict.__setitem__(TABLAS, _tabla, _filas)
dict.__setitem__(TABLAS, T_PERSONAS, pg_prueba.STORE)
for _tabla in list(pg_prueba.PROPIAS_POR_ID):             # las filas de partida de cada tabla propia (lo que cada corrida vuelve a sembrar)
    pg_prueba.semilla_propia(_tabla, dict.get(TABLAS, _tabla, []))
pg_prueba.STORE.definir_inicial(lambda: copy.deepcopy(PERSONAS))

# Columnas que el doble declara para la tabla de Personas: las que existen en producción (el DDL de `pg_prueba`, medido el
# 19-dic-2026). Antes eran las claves de las filas de prueba más una columna inventada; ya no.
_SISTEMA = {"Id", "CreatedAt", "UpdatedAt"}
COLUMNAS_META = {
    T_PERSONAS: [{"title": c, "uidt": tipo, "system": c in _SISTEMA}
                 for c, tipo in pg_prueba.uidt_produccion().items()],
}
# Parte 6 (`GET /api/persona-instrumentos`): el MultiSelect `instrumento` con opciones de prueba inventadas. NO va en `COLUMNAS_META`:
# las escrituras del portal (`doble_escrituras`, que copia `COLUMNAS_META`) tienen su foto sacada sin ella. Se agrega solo en las
# instancias que lo piden (`Doble(instrumentos=True)` o `doble.instrumentos = True`), y solo en la lectura de meta de Personas.
COLUMNA_INSTRUMENTO = {"title": "instrumento", "uidt": "MultiSelect", "system": False,
                       "colOptions": {"options": [{"title": "Guitarra"}, {"title": "Productor"}, {"title": "DJ"}]}}
# Solo para sacar la foto con el código VIEJO (c0840e4, que lee `personas` por NocoDB): PERSONAS_GOLDEN_CODIGO_VIEJO=1. El código de
# hoy no lo activa: si llega una lectura de Personas por el doble, es un atajo y la prueba sale roja.
SIRVE_PERSONAS = os.environ.get("PERSONAS_GOLDEN_CODIGO_VIEJO") == "1"
# Las columnas que NocoDB da en cada fila de tres tablas propias, medidas en producción el 19-dic-2026 (solo nombres de columnas):
# siempre las mismas, con null en las vacías. El doble las declara así (no por las claves de sus filas, que omiten lo vacío).
# `personas_quitadas` no tiene filas en producción: no se midió; sus columnas salen de la declaración del programa (ver abajo).
COLUMNAS_PROPIAS_PRODUCCION = {
    TABLA_ANOTACIONES: ["CreatedAt", "Id", "UpdatedAt", "canal", "clase", "cuando", "dicho_el", "ficha_id", "nota", "quien", "valor"],
    T_BANDEJA: ["CreatedAt", "Id", "UpdatedAt", "acepta", "clave", "confirmada_cuando", "correo", "estado", "ficha_id", "id_whatsapp",
                "nombre", "nombre_perfil", "origen", "otra_ficha_id", "resuelto_en", "resuelto_por", "resultado", "telefono_dicho",
                "telefono_meta", "tipo_aviso"],
    T_UNIONES: ["CreatedAt", "Id", "UpdatedAt", "antes", "clave", "creada_en", "creada_por", "deshecha_en", "deshecha_por", "estado",
                "plan", "queda_id", "sobra_id", "terminada_en"],
    T_QUITADAS: ["CreatedAt", "Id", "UpdatedAt"] + sorted(_personas_tipos.QUITAR_REGISTRO_COLUMNAS),
}
_CONDICION = re.compile(r"\((\w+),(eq|neq|gt|gte|lt|lte|like),([^)]*)\)")
_QUERY_PERMITIDA = {"fields", "where", "limit", "offset", "sort"}


def _columnas_de(tabla):
    """Las columnas de una tabla del doble: las de meta si la tabla tiene meta (Personas); si no, la unión de las claves de sus filas."""
    if tabla in COLUMNAS_META:
        return [c["title"] for c in COLUMNAS_META[tabla]]
    if tabla in COLUMNAS_PROPIAS_PRODUCCION:
        return list(COLUMNAS_PROPIAS_PRODUCCION[tabla])
    cols = []
    for fila in TABLAS[tabla]:
        for k in fila:
            if k not in cols:
                cols.append(k)
    return cols


class Doble:
    """Doble de NocoDB, solo GET. Lo que pide fuera de lo conocido se registra como error y responde 500 (la prueba lo ve)."""

    def __init__(self, caidas=(), instrumentos=False):
        self.errores = []
        self.no_get = []
        self.lecturas = 0
        self.servidor = None
        # `caidas`: métodos que responden 500 SIEMPRE (la base no contesta). Solo GET aquí. Un pedido caído no es un error del doble.
        self.caidas = set(caidas)
        self.caidas_servidas = 0
        # `instrumentos`: la columna `instrumento` (MultiSelect) aparece en la meta de Personas. Por defecto no (ver COLUMNA_INSTRUMENTO).
        self.instrumentos = instrumentos
        # `escribe` (solo lo pide `tests/test_equipo_credenciales.py`): deja pasar un PATCH de la tabla de fichas, que cambia la fila
        # de ese `Id` con los campos del cuerpo, y lo anota en `escrituras`. Por defecto (False) el PATCH sigue siendo 405, como siempre.
        self.escribe = False
        self.escrituras = []
        self._al_parar = []          # lo que hay que deshacer al apagar (una falla puesta por la prueba)
        # Esquema limpio: la tabla de `personas` vuelve a sus filas de partida en Postgres de prueba. Si `caidas` incluye GET, la base
        # de Personas no contesta (URL de caída): la lectura de Personas es de Postgres, no del doble.
        pg_prueba.STORE.reiniciar(copy.deepcopy(PERSONAS))
        for _nombre, _tid in pg_prueba.PROPIAS_ID_PRINCIPAL.items():     # las tablas propias (P3) vuelven a sus filas de partida
            pg_prueba.PROPIAS_POR_NOMBRE[_nombre].reemplazar(pg_prueba.semilla_de(_tid, []))
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA if "GET" in self.caidas else (pg_prueba.url() or "")
        pg_prueba.espiar_lecturas(self)
        pg_prueba.espiar_tablas_propias(self)
        pg_prueba.espiar_ficha_directa(self)
        pg_prueba.espiar_puerta_de_fichas(self)

    def responder_patch(self, ruta, cuerpo):
        if not self.escribe:
            self.no_get.append("PATCH")
            return 405, {"msg": "doble: solo GET"}
        m = re.fullmatch(r"/api/v2/tables/([^/]+)/records", ruta)
        if not m or m.group(1) != T_PERSONAS:
            self.errores.append("PATCH fuera de la tabla de fichas: %s" % ruta)
            return 404, {"msg": "doble: solo se escribe la tabla de fichas"}
        if not isinstance(cuerpo, dict) or not isinstance(cuerpo.get("Id"), int):
            self.errores.append("PATCH sin Id entero: %r" % (cuerpo,))
            return 400, {"msg": "doble: el PATCH necesita Id"}
        for fila in TABLAS[T_PERSONAS]:
            if fila.get("Id") == cuerpo["Id"]:
                fila.update({k: v for k, v in cuerpo.items() if k != "Id"})
                self.escrituras.append(copy.deepcopy(cuerpo))
                return 200, dict(fila)
        return 404, {"msg": "doble: registro no existe"}

    def _filas(self, tabla, where):
        filas = list(TABLAS[tabla])
        if not where:
            return filas
        partes = _CONDICION.findall(where)
        separadores = set(re.findall(r"~(and|or)", where))
        residuo = re.sub(r"~(and|or)", "", _CONDICION.sub("", where))   # lo que queda fuera de las condiciones y de sus conectores
        if residuo.strip("~") or len(separadores) > 1:
            raise ValueError("where con forma no soportada")
        modo = separadores.pop() if separadores else "and"
        def cumple(fila):
            resultados = []
            for campo, op, valor in partes:
                v = fila.get(campo)
                v = "" if v is None else str(v)
                if op == "eq":
                    resultados.append(v == valor)
                elif op == "neq":
                    resultados.append(v != valor)
                elif op == "like":
                    resultados.append(valor.strip("%").lower() in v.lower())
                elif op in ("gt", "gte", "lt", "lte"):
                    # Comparación numérica (la que usan `Id` y `credito`). Un valor vacío no cumple.
                    if v == "":
                        resultados.append(False)
                    else:
                        a, b = float(v), float(valor)
                        resultados.append({"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op])
                else:
                    raise ValueError("operador de orden no soportado en el doble: " + op)
            return all(resultados) if modo == "and" else any(resultados)
        return [f for f in filas if cumple(f)]

    def responder(self, metodo, ruta, query):
        if ruta == "/prueba/esquema-personas":      # no es NocoDB: lo pide el lanzador de las pruebas (`reloj.py`); no se cuenta
            extra = [COLUMNA_INSTRUMENTO] if self.instrumentos else []
            # `credito` sigue en la tabla medida de producción, pero ya no está en el esquema que lee Personas (`esquema_personas.json`).
            return 200, [c for c in COLUMNAS_META[T_PERSONAS] if c["title"] != "credito"] + extra
        # H3: una tabla propia va por Postgres (base.tabla_propia_pg), no por aquí. Con `PERSONAS_GOLDEN_CODIGO_VIEJO=1` (la copia
        # del código de antes de las propias por Postgres) sí llega aquí: se contesta desde sus filas, como NocoDB.
        if pg_prueba.es_ruta_de_tabla_propia(ruta) and not SIRVE_PERSONAS:
            self.errores.append("%s: %s" % (pg_prueba.ERROR_PROPIA_POR_HTTP, ruta))
            return 500, {"msg": "doble: la tabla propia va por Postgres"}
        if metodo != "GET":
            self.no_get.append(metodo)
            return 405, {"msg": "doble: solo GET"}
        if "GET" in self.caidas:
            self.caidas_servidas += 1
            return 500, {"msg": "doble: la base no contesta"}
        # La tabla de Personas no se lee por aquí: va por `base.leer_personas_pg` (Postgres). Si llega una lectura, es un atajo del código.
        if re.fullmatch(r"/api/v2/tables/%s/records(?:/\d+)?" % T_PERSONAS, ruta) and not SIRVE_PERSONAS:
            self.errores.append("lectura de personas por el doble (debe ir por Postgres): %s" % ruta)
            return 500, {"msg": "doble: la lectura de personas va por Postgres"}
        # Enlaces (`/links/<enlace>/records/<Id>`): VACÍOS, como en el modo de unión de `doble_escrituras`. La ficha del doble no tiene
        # nada enlazado (proyectos, pagos). Una lectura de enlace cuenta como lectura, igual que las demás.
        if re.fullmatch(r"/api/v2/tables/([^/]+)/links/([^/]+)/records/(\d+)", ruta):
            self.lecturas += 1
            return 200, {"list": [], "pageInfo": {"totalRows": 0, "page": 1, "pageSize": 200, "isLastPage": True}}
        # La ruta de metadatos de una tabla (la que lee la App para saber sus columnas): se reconoce por su forma, y solo se lee.
        meta = re.fullmatch(r"/api/v2/[a-z]+/tables/([^/]+)", ruta)
        if meta:
            if meta.group(1) not in COLUMNAS_META:
                self.errores.append("metadatos de tabla desconocida: %s" % ruta)
                return 404, {"msg": "doble: tabla desconocida"}
            self.lecturas += 1
            columnas = list(COLUMNAS_META[meta.group(1)])
            if meta.group(1) == T_PERSONAS and self.instrumentos:
                columnas.append(COLUMNA_INSTRUMENTO)
            return 200, {"id": meta.group(1), "columns": columnas}
        # Un registro por su `Id` (`GET .../records/<Id>`, la forma que lee la ficha del portal). Si no existe: 404, como NocoDB.
        uno = re.fullmatch(r"/api/v2/tables/([^/]+)/records/(\d+)", ruta)
        if uno:
            if uno.group(1) not in TABLAS:
                self.errores.append("tabla desconocida: %s" % ruta)
                return 404, {"msg": "doble: tabla desconocida"}
            self.lecturas += 1
            for fila in TABLAS[uno.group(1)]:
                if fila.get("Id") == int(uno.group(2)):
                    return 200, {c: fila.get(c) for c in _columnas_de(uno.group(1))}
            return 404, {"msg": "doble: registro no existe"}
        m = re.fullmatch(r"/api/v2/tables/([^/]+)/records", ruta)
        if not m or m.group(1) not in TABLAS:
            self.errores.append("tabla desconocida: %s" % ruta)
            return 404, {"msg": "doble: tabla desconocida"}
        if set(query) - _QUERY_PERMITIDA:
            self.errores.append("query no soportada: %s" % sorted(set(query) - _QUERY_PERMITIDA))
            return 500, {"msg": "doble: query no soportada"}
        self.lecturas += 1
        tabla = m.group(1)
        try:
            filas = self._filas(tabla, query.get("where"))
        except ValueError as e:
            self.errores.append(str(e))
            return 500, {"msg": "doble: %s" % e}
        # Como NocoDB: cada fila trae TODAS las columnas de la tabla, y las vacías vienen como null (no se omiten).
        columnas = _columnas_de(tabla)
        if query.get("fields"):
            # Lo que pide `fields` y la tabla no tiene (p. ej. un enlace como `sesiones`) NO sale: NocoDB lo omite, sin error (medido el
            # 19-dic-2026: la lista con `fields` de la puerta de Personas vuelve sin enlaces y con 200).
            campos = [c.strip() for c in query["fields"].split(",") if c.strip()]
            columnas = [c for c in campos if c in columnas]
        filas = [{c: f.get(c) for c in columnas} for f in filas]
        limite = int(query.get("limit", 25))
        desde = int(query.get("offset", 0))
        pagina = filas[desde:desde + limite]
        total = len(filas)
        return 200, {"list": pagina, "pageInfo": {"totalRows": total, "page": desde // max(limite, 1) + 1,
                                                 "pageSize": limite, "isLastPage": desde + len(pagina) >= total}}

    def arrancar(self):
        # El conteo de conversaciones lo pide Personas a Natalia (no a NocoDB): este doble apunta Personas a un Natalia sin filas,
        # que cuenta lo mismo que la tabla vacía de antes.
        self._natalia = _doble_natalia.DobleNatalia()
        self._deshacer_natalia = _doble_natalia.activar_en_personas(self._natalia.arrancar())
        self._deshacer_caja = _doble_caja.activar_en_personas(_doble_caja.DobleCaja({}))
        doble = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query, keep_blank_values=True).items()}
                codigo, cuerpo = doble.responder("GET", url.path, query)
                self._enviar(codigo, cuerpo)

            def _otro(self):
                doble.no_get.append(self.command)
                self._enviar(405, {"msg": "doble: solo GET"})

            def do_PATCH(self):
                url = urllib.parse.urlsplit(self.path)
                largo = int(self.headers.get("Content-Length") or 0)
                cuerpo = json.loads(self.rfile.read(largo).decode("utf-8") or "{}") if largo else {}
                codigo, respuesta = doble.responder_patch(url.path, cuerpo)
                self._enviar(codigo, respuesta)

            def do_POST(self):
                if self.path == "/__decision_escritura":   # una escritura de una tabla propia (P3) pregunta: este doble solo lee, deja pasar
                    return self._enviar(200, {"accion": "normal"})
                if self.path == "/__espia":          # un proceso de la prueba leyó Personas por su puerta (ver espia_proceso/)
                    largo = int(self.headers.get("Content-Length") or 0)
                    datos = json.loads(self.rfile.read(largo).decode("utf-8") or "{}") if largo else {}
                    # Una lectura que falló es una caída servida, no una lectura (como en NocoDB: la caída no cuenta como lectura).
                    if datos.get("metodo", "GET") != "GET":
                        pass                        # una escritura de una tabla propia (P3): no es una lectura de Personas
                    elif datos.get("fallo"):
                        doble.caidas_servidas += 1
                    else:
                        doble.lecturas += 1
                    return self._enviar(200, {})
                self._otro()

            do_PUT = do_DELETE = _otro

            def _enviar(self, codigo, cuerpo):
                datos = json.dumps(cuerpo).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        threading.Thread(target=self.servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        url_doble = "http://127.0.0.1:%d" % self.servidor.server_address[1]
        pg_prueba.fijar_espia(url_doble)
        return url_doble

    def parar(self):
        if getattr(self, "_deshacer_caja", None):
            self._deshacer_caja()
        if getattr(self, "_deshacer_natalia", None):
            self._deshacer_natalia()
            self._natalia.parar()
        if self.servidor:
            self.servidor.shutdown()
            self.servidor.server_close()
        for deshacer in self._al_parar:
            deshacer()
        pg_prueba.quitar_espia()
        os.environ["DATABASE_URL"] = pg_prueba.url() or ""
        pg_prueba.exigir_sin_propias_por_http(self.errores)


# Entradas fijas. `con_llave`: si la cabecera va puesta. Cada una es (nombre, método, ruta, cuerpo, con_llave).
PEDIDOS = [
    ("config_con_llave", "GET", "/api/servicio/personas/config", None, True),
    ("config_sin_llave", "GET", "/api/servicio/personas/config", None, False),
    ("identidad_telefono", "POST", "/api/servicio/personas/identidad", {"identidad": "18097770001"}, True),
    ("identidad_bsuid", "POST", "/api/servicio/personas/identidad", {"identidad": "DO.0000000000000001"}, True),
    ("identidad_sin_ficha", "POST", "/api/servicio/personas/identidad", {"identidad": "18097770999"}, True),
    ("identidad_sin_llave", "POST", "/api/servicio/personas/identidad", {"identidad": "18097770001"}, False),
    ("fichas_con_llave", "POST", "/api/servicio/personas/fichas", {}, True),
    ("fichas_sin_llave", "POST", "/api/servicio/personas/fichas", {}, False),
    ("anotaciones_todas", "POST", "/api/servicio/personas/anotaciones", {}, True),
    ("anotaciones_filtradas", "POST", "/api/servicio/personas/anotaciones",
     {"campos": "Id,ficha_id,clase,valor", "where": [["clase", "eq", "origen"]]}, True),
    ("anotaciones_where_roto", "POST", "/api/servicio/personas/anotaciones",
     {"where": [["clase", "eq", "x(y"]]}, True),
    ("anotaciones_sin_llave", "POST", "/api/servicio/personas/anotaciones", {}, False),
    ("pagina_primera", "POST", "/api/servicio/personas/pagina", {"q": "", "desde": 0, "limite": 2}, True),
    ("pagina_busqueda", "POST", "/api/servicio/personas/pagina", {"q": "prueba de", "desde": 0, "limite": 10, "col": "nombre"}, True),
    ("pagina_columna_mala", "POST", "/api/servicio/personas/pagina", {"q": "", "col": "no_existe"}, True),
    ("pagina_sin_llave", "POST", "/api/servicio/personas/pagina", {"q": ""}, False),
]


def _pedir(puerto, nombre, metodo, ruta, cuerpo, con_llave):
    datos = None if cuerpo is None else json.dumps(cuerpo).encode()
    cabeceras = {"Content-Type": "application/json"} if datos is not None else {}
    if con_llave:
        cabeceras["X-Personas-Lectura-Llave"] = LLAVE_LECTURA
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=datos, method=metodo, headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            codigo, bruto = r.status, r.read()
    except urllib.error.HTTPError as e:
        codigo, bruto = e.code, e.read()
    try:
        cuerpo_resp = json.loads(bruto.decode("utf-8"))
    except ValueError:
        cuerpo_resp = {"__no_json__": bruto.decode("utf-8", "replace")}
    return {"nombre": nombre, "metodo": metodo, "ruta": ruta, "cuerpo": cuerpo, "con_llave": con_llave,
            "status": codigo, "respuesta": cuerpo_resp}


