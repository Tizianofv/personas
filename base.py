# -*- coding: utf-8 -*-
"""BASE DE PERSONAS: las constantes de NocoDB y el cliente de NocoDB que `personas.py` y las rutas necesitan.

Viene de la App de registro, commit `0b48b5d`, por bloques copiados por nombre. Las constantes se comparan
con la App en `tests/test_constantes_app.py` (valores de `constantes_app.json`, generados con `generar_constantes.py`).

Lo que NO viene (decisión de la sala, paso 5 de Personas):
  · el desvío de lectura a Postgres (`desvio_listo`, `_sondear`, `_por_desvio`, `DESVIO_*`): el cliente lee SIEMPRE NocoDB, sin plan B;
  · el envío de técnicos (`_anotar_envio_de_tecnicos`, `_envios_de_tecnicos`): `personas.py` no lo usa;
  · la lectura de variables de entorno desde un archivo `.env` (la App sí lo lee; aquí solo `os.environ`).
Sí viene, desde el paso 5b, el contador de escrituras por pedido (`_mi_pedido`, `estrenar_la_cuenta_de_escrituras`,
`escrituras_mandadas_en_este_pedido`) y la reescritura de los errores de un pedido que ya escribió (`marcar_fallo_tras_escribir`,
la regla de `send_json` de la App): sin ellos, las escrituras de Registro no contestarían lo mismo que la App cuando NocoDB falla
después de recibir una escritura.
`SoloLectura` se conserva porque `personas.py` la captura en varios sitios; este cliente no la levanta nunca.
Dos funciones entran tarde con `import personas` dentro (no al cargar), porque `personas.py` importa este módulo.
"""
import base64
import hmac
import json
import math
import os
import re
import socket
import struct
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal


# Copiado de leads.py:61 (en la App, server.py lo re-exporta).
LEADS_CASILLAS_DE_TELEFONO = ("telefono", "telefono_2")

NOCODB_BASE = os.environ.get("NOCODB_BASE", "").strip().rstrip("/")
NOCODB_TOKEN = os.environ.get("NOCODB_TOKEN", "").strip()

# Natalia es dueña de `natalia_conversaciones`: Personas le pide cuántas filas tiene un teléfono (`GET /personas/conversaciones/conteo`,
# cabecera `X-Personas-Llave`). Por omisión, la misma dirección pública que usa Mercadeo. Sin llave, no se llama: el conteo es «no se pudo medir».
NATALIA_BASE = os.environ.get("NATALIA_BASE", "https://natalia-py-production.up.railway.app").strip().rstrip("/")
PERSONAS_CONVERSACIONES_LLAVE = os.environ.get("PERSONAS_CONVERSACIONES_LLAVE", "").strip()

# Sesiones (la App de registro, `registro-cds`) es dueña de las asistencias (P6 de `cerrar-nocodb`): Personas las pide por ruta
# (`asistencias_sesiones.py`). La dirección por omisión es la de producción; la variable la cambia. Sin llave, no se llama.
# El tope de espera es un número de diseño, no medido.
SESIONES_BASE = os.environ.get("SESIONES_BASE", "https://registro-cds-production.up.railway.app").strip().rstrip("/")
PERSONAS_LECTURA_LLAVE = os.environ.get("PERSONAS_LECTURA_LLAVE", "").strip()
PERSONAS_REGISTRO_ESCRITURA_LLAVE = os.environ.get("PERSONAS_REGISTRO_ESCRITURA_LLAVE", "").strip()
SESIONES_TOPE_SEG = 10

# Caja es dueña de los pagos: Personas lee y cambia de ficha los de una ficha por su puerta (`pagos_caja.py`), sin respaldo a NocoDB.
# Sin dirección o sin llave no se llama. El tope de espera es el del diseño (`disenos/cerrar-nocodb/UNIR-FICHAS.md`).
CAJA_URL = os.environ.get("CAJA_URL", "").strip().rstrip("/")
PERSONAS_CAJA_LLAVE = os.environ.get("PERSONAS_CAJA_LLAVE", "").strip()
CAJA_TOPE_SEG = 10

# Mercadeo (P7, `lecturas_duenos.py`): los envíos por salir de una ficha los pide Personas a su ruta. La dirección es la misma
# variable que usan Natalia y la App (`MERCADEO_URL`); sin valor, la ruta nace cerrada. La llave es la de Personas para esa
# ruta (no `PERSONAS_MERCADEO_LLAVE`, que es la otra puerta de Mercadeo hacia Personas).
MERCADEO_URL = os.environ.get("MERCADEO_URL", "").strip().rstrip("/")
MERCADEO_ENVIOS_PERSONAS_LLAVE = os.environ.get("MERCADEO_ENVIOS_PERSONAS_LLAVE", "").strip()

T_SESIONES = "mja78x7qcagta8z"

T_PERSONAS = "mhh7qqeru2ez8q1"

# Pieza 1 del diseño «El equipo vive en Personas» (`disenos/equipo-en-personas/DISENO.md`, aprobado 3-dic-2026): la marca de miembro
# del equipo vive en la ficha de Personas. Son las cuatro columnas de la tabla `personas`; los nombres son provisionales hasta que
# `tools/equipo_columnas.py` (GET de metadatos, y crear solo con `--crear`) confirme qué existe en NocoDB. Ninguna pantalla ni ruta
# del programa las escribe: las pone quien da de alta a un miembro (Tiziano, en NocoDB).
EQUIPO_COLUMNAS = {"marca": "equipo_miembro", "perfiles": "equipo_perfiles", "chat": "equipo_chat", "activo": "equipo_activo"}
# La lista de perfiles de la pieza 1 (Tiziano, 4-dic-2026). Desde el 7-dic-2026 NO valida nada: el catálogo de perfiles es de
# Credenciales (`DISENO-CREDENCIALES.md` §1, respuesta 2) y Personas acepta cualquier perfil del catálogo. La usan solo las
# herramientas de una sola vez (`tools/equipo_columnas.py`, `tools/equipo_copia.py`).
EQUIPO_PERFILES = ("tecnico_junior", "tecnico_senior", "administrativo", "pasante", "dueno")
# Largo máximo de un perfil normalizado (letras). Una elección de la pieza: no sale de ningún documento.
PERFIL_LARGO_MAX = 40


def normalizar_perfil(valor):
    """Un perfil como texto normalizado (espacios de más fuera y dentro quitados, en minúsculas), o `None` si no sirve: no es
    texto, queda vacío, tiene coma (la coma separa los perfiles en la celda de NocoDB) o pasa de `PERFIL_LARGO_MAX`.
    No hay lista: qué perfiles existen lo decide el catálogo de Credenciales."""
    if not isinstance(valor, str):
        return None
    texto = " ".join(valor.split()).lower()
    if not texto or "," in texto or len(texto) > PERFIL_LARGO_MAX:
        return None
    return texto


def perfiles_de(valor):
    """Los perfiles de una celda de la marca (el texto «a,b» que guarda NocoDB, o una lista): normalizados, sin repetir y en el
    orden en que están guardados. Sin lista cerrada: sale todo lo que está guardado y se normaliza; lo que no se normaliza (vacío,
    con coma) no sale."""
    if isinstance(valor, (list, tuple)):
        partes = list(valor)
    elif isinstance(valor, str):
        partes = valor.split(",")
    else:
        partes = []
    salida = []
    for parte in partes:
        perfil = normalizar_perfil(parte)
        if perfil and perfil not in salida:
            salida.append(perfil)
    return salida

# Los ids de las tablas propias de Personas (NocoDB hoy). Fijos en el código: no se leen de variables de entorno.
T_BANDEJA_PERSONAS = "m7nvyimvxky528o"

T_UNIONES_PERSONAS = "mpsc4pvux3tz2jb"

T_PERSONAS_QUITADAS = "mmq4jcvsoluyeiz"

T_PERSONAS_ANOTACIONES = "mvwveewawqnzjb6"

T_ASISTENCIAS = "mt5snh0plx7z0ga"

L_MUSICOS = "ctgr3ukg2fgp2ct"        # sesiones -> personas (m2m; columna renombrada a "Checkin" 19-jun, id estable)

L_ASIS_PERSONA = "c5feh1enr93lxdu"   # asistencias -> persona

L_ASIS_SESION = "c0rtlu1u4dt17kr"    # asistencias -> sesion

T_PROYECTOS = "mrgzxjc0ykmj9pk"

L_PROY_MIEMBROS = "c4dwqncvgjhq4m8"  # proyectos -> personas (miembros del proyecto)

L_PERSONA_SESIONES = "c4bb25mgcv6ghak"

L_PERSONA_PROYECTOS = "cknlb4k94rqjqhq"

L_PERSONA_PAGOS = "cz8lk59aw92xg9p"

L_PERSONA_INSCRIPCIONES = "c7ofb5a4o5qb1q2"

ALQUILER_DESDE = "alquiler_desde"

ALQUILER_HASTA = "alquiler_hasta"

ALQUILER_DEPOSITO = "alquiler_deposito"

CASILLAS_ALQUILER = (ALQUILER_DESDE, ALQUILER_HASTA, ALQUILER_DEPOSITO)

ESTADOS_TERMINALES = ("CANCELADA", "POSPUESTA")

SESION_FIELDS = ("Id,fecha,sala,servicio,estado,nombre,hora_inicio,hora_fin,duracion_horas,"
                 "cantidad_personas,personas_real,horas_alquiler,monto_total,total_real,"
                 "descuento,descuento_motivo,proyecto,adicionales,instrumentacion,equipamiento_extra,"
                 # `asignado_a` es la PROMESA (quién se comprometió a atender) y `atendio` el
                 # ACTA (quién atendió). Se piden los dos y NO son redundantes: la app usa el
                 # primero solo para PRE-CARGAR el segundo en el check-in, y quien está en el
                 # mostrador puede cambiarlo. Que difieran es el dato — dice que alguien se
                 # comprometió y fue otro. Y como se cobra por horas ATENDIDAS, lo que se paga
                 # sigue a `atendio`, nunca a `asignado_a`.
                 "atendio,asignado_a,codigo,event_id,telefono_cliente,"
                 # El PAQUETE al que pertenece la reserva. Se piden los dos campos: el
                 # enlace trae el código, y `paquetes_id` es el respaldo para cuando no
                 # —un enlace de NocoDB vuelve con el `Id` y LA COLUMNA DE DISPLAY, nada
                 # más, así que el código depende de un ajuste de la UI que nadie vigila.
                 # Medido: los dos sobreviven a este `fields` explícito.
                 "paquetes,paquetes_id,"
                 "cuenta_cerrada_en,cuenta_cerrada_por,cuenta_nota,"
                 # AL1: periodo y depósito de un alquiler (la ficha los muestra; no se editan aquí).
                 + ",".join(CASILLAS_ALQUILER))

SESION_FIELDS_LUCY = SESION_FIELDS + ",visita_feedback"

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Santo_Domingo")
except Exception:
    TZ = timezone(timedelta(hours=-4))  # RD no tiene horario de verano

def hoy_str():
    return datetime.now(TZ).strftime("%Y-%m-%d")

class SoloLectura(Exception):
    """NocoDB no contesta: se puede leer (por el desvío) pero NO se puede escribir.

    En este repo NO se levanta nunca: no hay desvío de lectura (ver el encabezado del módulo). Lo de abajo describe la App.

    🔑 NO hereda de `RuntimeError` a propósito. Media docena de sitios de este archivo hacen
    `except RuntimeError` alrededor de una escritura para seguir de largo con un aviso —son
    operaciones de segunda, como ligar un pago después de crearlo—. Si esto fuera un
    `RuntimeError`, esos `except` se lo tragarían y la pantalla diría que el pago se guardó.
    Siendo otra cosa, sube hasta el despachador y se convierte en un 503 con su motivo.

    📌 `pudo_salir` (14-sep-2026): ¿el pedido llegó a mandarse a NocoDB antes de esto? `nc()` lo
    sabe y lo dice: False cuando el desvío ya estaba declarado y ni se intentó, o cuando el
    fallo prueba que no salió (`_no_llego_a_salir`); True cuando `_nc_directo` YA mandó el
    pedido, falló, y ese fallo declaró la caída. Por defecto True:
    lo que no se sabe cuenta como «pudo salir», y entonces nadie puede afirmar «no se guardó».
    Y también es True si OTRO paso del mismo pedido de la persona ya se mandó (ver
    `_mi_pedido`): «este paso no salió» no es «no se guardó nada».
    `error` es el fallo original de NocoDB, si lo hubo.
    """

    def __init__(self, mensaje, pudo_salir=True, error=None):
        super().__init__(mensaje)
        self.pudo_salir = bool(pudo_salir)
        self.error = error

class ErrorDeNocodb(RuntimeError):
    """NocoDB CONTESTÓ con un código de error HTTP. `status` es ese código.

    🔑 Hereda de `RuntimeError` y conserva el mensaje de siempre (`NocoDB <código> en …`) a
    propósito: todos los `except RuntimeError` de este archivo, y `_es_respuesta_de_nocodb`,
    siguen viéndolo igual. Lo que agrega es el código como DATO, para que quien tenga que decidir
    por él (el aviso del guardado del conteo, `causa_del_fallo_al_guardar`) no tenga que leerlo
    del texto.
    """

    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = int(status)

class EsquemaDeNocodbEsSoloLectura(RuntimeError):
    """La app pidió ESCRIBIR el esquema de NocoDB. No se manda: se corta acá.

    Se hereda de `RuntimeError` a propósito: los `except RuntimeError` que ya rodean a `nc()`
    la van a atrapar igual que a un error de NocoDB, así que un llamador viejo no revienta de
    una forma nueva. Y como es su propia clase, un test puede exigir exactamente ésta y no
    confundirla con «NocoDB devolvió 400»."""

_RUTA_ESQUEMA = re.compile(r"/meta/", re.I)

_VERBOS_QUE_LEEN = frozenset({"GET", "HEAD"})

def _es_escritura_de_esquema(method, path):
    """¿Este pedido escribiría el esquema de NocoDB? Mira los VALORES, no el código fuente."""
    return (str(method or "").strip().upper() not in _VERBOS_QUE_LEEN
            and bool(_RUTA_ESQUEMA.search(str(path or ""))))

MENSAJE_FALLO_TRAS_ESCRIBIR = (
    "Algo falló mientras se guardaba, y no se puede confirmar si lo que mandaste quedó "
    "guardado. NO lo repitas todavía: abre la cuenta (o el pago, o la caja) y mira si ya "
    "aparece. Solo si no aparece, vuelve a hacerlo. Detalle técnico: ")

# 📌 ¿ESTE PEDIDO YA MANDÓ ALGUNA ESCRITURA A NOCODB? Cuenta por hilo; `servidor.py` la pone en cero al empezar cada pedido.
# Igual que `_mi_pedido` de la App (`server.py`, `estrenar_la_cuenta_de_escrituras`).
_mi_pedido = threading.local()


def estrenar_la_cuenta_de_escrituras():
    _mi_pedido.escrituras = 0


def escrituras_mandadas_en_este_pedido():
    return getattr(_mi_pedido, "escrituras", 0)


def _no_llego_a_salir(e):
    """¿Este fallo prueba que el pedido NO llegó a NocoDB? Solo cuando ni la conexión se abrió: conexión rechazada o
    nombre que no resuelve. Todo lo demás deja abierta la posibilidad de que NocoDB lo recibiera (copiado de la App)."""
    return (isinstance(e, urllib.error.URLError)
            and isinstance(e.reason, (ConnectionRefusedError, socket.gaierror)))


def marcar_fallo_tras_escribir(status, obj):
    """La regla de `send_json` de la App: si este pedido ya mandó una escritura, un error (≥400, con cuerpo de dict) pudo
    haber quedado guardado. Se le pone delante el aviso y `sin_confirmar: true`. Un pedido sin escritura, igual que antes."""
    if status >= 400 and isinstance(obj, dict) and "sin_confirmar" not in obj and escrituras_mandadas_en_este_pedido() > 0:
        return dict(obj, error=MENSAJE_FALLO_TRAS_ESCRIBIR + str(obj.get("error", "")), sin_confirmar=True)
    return obj


def _nc_directo(method, path, body=None, query=None):
    """La llamada de siempre a la API v2 de NocoDB.

    Lo único que cambió (5-sep-2026): antes de armar la petición se comprueba que no sea una
    escritura al ESQUEMA. Ver el bloque de arriba. Paso 5b: cada escritura se cuenta ANTES de mandarla (si la
    respuesta se pierde, ya cuenta) y se descuenta solo si ni la conexión se abrió (como `_nc_directo` de la App)."""
    if _es_escritura_de_esquema(method, path):
        raise EsquemaDeNocodbEsSoloLectura(
            f"la app NO escribe el esquema de NocoDB, y este pedido lo haría: "
            f"{str(method).upper()} {path}. Quitar o reescribir las opciones de un select "
            f"BORRA el valor de las filas que lo tenían, en silencio y con HTTP 200 "
            f"(medido el 5-sep-2026). Agregar un nombre a `atendio` o `asignado_a` es un "
            f"clic a mano en NocoDB; la pantalla «El equipo» dice cuál falta.")
    url = NOCODB_BASE + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    es_escritura = str(method or "").strip().upper() not in _VERBOS_QUE_LEEN
    if es_escritura:
        _mi_pedido.escrituras = escrituras_mandadas_en_este_pedido() + 1
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"xc-token": NOCODB_TOKEN, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            raw = r.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:300]
        raise ErrorDeNocodb(e.code, f"NocoDB {e.code} en {method} {path}: {detail}")
    except Exception as e:
        if es_escritura and _no_llego_a_salir(e):
            # Ni la conexión se abrió: este pedido no cuenta como mandado.
            _mi_pedido.escrituras = max(0, escrituras_mandadas_en_este_pedido() - 1)
        raise

def nc(method, path, body=None, query=None):
    """Llamada a la API v2 de NocoDB. Sin el desvío de lectura de la App: si NocoDB no contesta, el error sale tal cual.

    Desde la pieza «cerrar NocoDB» (P1 y P2), las LECTURAS de la tabla `personas` no llegan a NocoDB: van por la puerta
    `leer_personas_pg`, con la misma forma. Ningún respaldo: si Postgres falla, levanta."""
    if str(method or "").strip().upper() == "GET" and _RUTA_PERSONAS.match(str(path or "")):
        return leer_personas_pg(path, query or {})
    propia = _tabla_propia_de_ruta(path)
    if propia is not None:
        return tabla_propia_pg(method, propia[0], propia[1], body, query)
    return _nc_directo(method, path, body, query)


# ---------- Lectura de la tabla `personas` directo de Postgres (P1 y P2 de `disenos/cerrar-nocodb`, aprobado 18-dic-2026) ----------
# Las lecturas de `personas` salen de la base por esta puerta, con la misma forma que devolvía NocoDB: nombres de columnas (`Id`,
# `CreatedAt`, `UpdatedAt`), vacíos y nulos, fechas en texto de NocoDB, `where` simple con `~and`/`~or`, `limit`/`offset`,
# `pageInfo`. NO trae todavía (es P5, enlaces): las claves de enlace que NocoDB añade a una lectura sin `fields`
# (`sesiones`, `pagos`, `proyectos`, `inscripciones`, `inscripciones1`, `asistencias_link`, `Maestro Clientes`, `_nc_m2m_*`).
# Las cuatro tablas propias (`bandeja_personas`, `personas_quitadas`, `uniones_personas`, `personas_anotaciones`) van por
# `tabla_propia_pg`, más abajo. Las demás tablas siguen en NocoDB, como estaban.
PG_ESQUEMA = "pzp7kuwj8pmpxn5"          # esquema donde NocoDB guarda la base CDS CRM (medido en producción el 19-dic-2026)
PG_TABLA_PERSONAS = "personas"
_RUTA_PERSONAS = re.compile(r"/api/v2/tables/" + re.escape(T_PERSONAS) + r"/records(?:/(\d+))?\Z")
_PG_PARAMETROS_LISTA = frozenset({"fields", "where", "limit", "offset"})
_PG_PARAMETROS_UNA = frozenset({"fields"})
_PG_PARAMETROS_LISTA_PROPIAS = _PG_PARAMETROS_LISTA | {"sort"}   # las tablas propias: `sort` solo por `Id` (ver _leer_tabla_pg)
_PG_TITULO_A_COLUMNA = {"Id": "id", "CreatedAt": "created_at", "UpdatedAt": "updated_at"}
_PG_COLUMNA_A_TITULO = {"id": "Id", "created_at": "CreatedAt", "updated_at": "UpdatedAt"}
_PG_SISTEMA = frozenset({"__nc_deleted", "nc_order", "nc_row_meta", "created_by", "updated_by"})
_PG_CAMPO = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
_PG_CLAUSULA = re.compile(r"\(([A-Za-z_][A-Za-z0-9_]{0,63}),(eq|neq|gt|gte|lt|lte),([^(),~]*)\)\Z")
_PG_OPERADOR_SQL = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
_PG_LIMITE_POR_DEFECTO = 25             # lo que NocoDB pide cuando no hay `limit`
_pg_hilo = threading.local()
_pg_meta = {"columnas": None, "tablas": {}}
_pg_candado = threading.Lock()


class ErrorDeLecturaPg(RuntimeError):
    """Postgres no contestó, o la consulta no se pudo armar. NO quiere decir que la fila no exista: eso es `ErrorDeNocodb(404)`.
    Un llamador que atrapa `RuntimeError` lo ve igual que a cualquier fallo de lectura."""


def _pg_conexion():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise ErrorDeLecturaPg("falta DATABASE_URL: Personas lee la tabla directo de Postgres")
    conn = getattr(_pg_hilo, "conn", None)
    if conn is not None and getattr(_pg_hilo, "url", None) == url and not conn.closed:
        return conn
    import psycopg
    conn = psycopg.connect(url, connect_timeout=10, autocommit=True)
    conn.read_only = True
    _pg_hilo.conn, _pg_hilo.url = conn, url
    return conn


def _pg_cortar_conexion():
    conn = getattr(_pg_hilo, "conn", None)
    _pg_hilo.conn = None
    if conn is not None:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def _pg_columnas_de(tabla=PG_TABLA_PERSONAS):
    """Nombre físico -> tipo de cada columna de `tabla` en Postgres. Se lee una vez por proceso (`_pg_meta`)."""
    with _pg_candado:
        guardado = _pg_meta["columnas"] if tabla == PG_TABLA_PERSONAS else _pg_meta["tablas"].get(tabla)
        if guardado is None:
            with _pg_conexion().cursor() as cur:
                cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                            "WHERE table_schema = %s AND table_name = %s", (PG_ESQUEMA, tabla))
                cols = {r[0]: r[1] for r in cur.fetchall()}
            if not cols:
                raise ErrorDeLecturaPg("Postgres no tiene la tabla " + (
                    "de Personas (esquema y tabla de base.py)" if tabla == PG_TABLA_PERSONAS else tabla))
            if tabla == PG_TABLA_PERSONAS:
                _pg_meta["columnas"] = cols
            else:
                _pg_meta["tablas"][tabla] = cols
            guardado = cols
        return guardado


def _pg_columnas():
    return _pg_columnas_de(PG_TABLA_PERSONAS)


def _pg_sale_fuera(col):
    """Columnas que NocoDB no muestra en una lectura: las de respaldo de una renombrada, las de marcador y las de sistema."""
    return col in _PG_SISTEMA or "_backup_" in col or col.startswith("_nc_ph_")


def _pg_titulo(campo, cols):
    """El nombre que pide quien llama (título de NocoDB) -> la columna física, o error si no existe. Nada se adivina."""
    if not isinstance(campo, str) or not _PG_CAMPO.match(campo):
        raise ErrorDeLecturaPg("nombre de campo no válido")
    col = _PG_TITULO_A_COLUMNA.get(campo, campo)
    if col not in cols or _pg_sale_fuera(col):
        raise ErrorDeLecturaPg("la columna no existe en Personas: " + campo)
    return col


# Claves de enlace de NocoDB (`sesiones`, `pagos`, ... y los `_nc_m2m_*`): no son columnas de Postgres (P5 de `cerrar-nocodb`).
_PG_CLAVES_DE_ENLACE = frozenset({"sesiones", "pagos", "proyectos", "inscripciones", "inscripciones1", "asistencias_link", "Maestro Clientes"})


def _pg_es_enlace(campo):
    return campo in _PG_CLAVES_DE_ENLACE or campo.startswith("_nc_m2m_")


def _pg_valor(v):
    """El valor como lo daba NocoDB: fechas en texto con `+00:00` (las columnas son UTC sin zona), números enteros sin `.0`."""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S") + "+00:00"
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def _pg_condicion(where, cols, vivas):
    """`(campo,op,valor)` unidos todos por `~and` o todos por `~or`, con los operadores que usa Personas. Lo que no encaja levanta:
    no se manda a NocoDB ni se adivina. Devuelve `(condicion SQL, valores)`; los valores van como parámetros, nunca pegados."""
    from psycopg import sql
    partes = re.split(r"(~and|~or)", str(where))
    conectores = set(partes[1::2])
    if len(conectores) > 1:
        raise ErrorDeLecturaPg("where mezcla ~and y ~or: la puerta de Personas no lo arma")
    piezas, valores = [], []
    for clausula in partes[0::2]:
        m = _PG_CLAUSULA.match(clausula)
        if not m:
            raise ErrorDeLecturaPg("where que la puerta de Personas no entiende")
        col = _pg_titulo(m.group(1), cols)
        piezas.append(sql.SQL("{} {} %s").format(sql.Identifier(col), sql.SQL(_PG_OPERADOR_SQL[m.group(2)])))
        valores.append(m.group(3))
    unir = sql.SQL(" OR ") if "~or" in conectores else sql.SQL(" AND ")
    return sql.SQL("({}) AND {}").format(unir.join(piezas), vivas), tuple(valores)


def _pg_entero(query, nombre, minimo, por_defecto):
    try:
        n = int(query.get(nombre, por_defecto))
    except (TypeError, ValueError):
        raise ErrorDeLecturaPg(nombre + " no es un entero")
    if n < minimo:
        raise ErrorDeLecturaPg(nombre + " fuera de rango")
    return n


def leer_personas_pg(ruta, query):
    """La puerta de lectura de `personas`. `ruta` es `/api/v2/tables/<T_PERSONAS>/records` (lista, con `pageInfo`) o
    `.../records/<Id>` (una fila; `ErrorDeNocodb(404)` si no existe). Un fallo de Postgres sale como `ErrorDeLecturaPg`:
    «no existe» y «no pude leer» no se confunden."""
    m = _RUTA_PERSONAS.match(str(ruta or ""))
    if not m:
        raise ErrorDeLecturaPg("ruta que la puerta de Personas no lee")
    return _leer_tabla_pg(PG_TABLA_PERSONAS, m.group(1), query)


def _leer_tabla_pg(nombre, id_una, query):
    """La lectura por Postgres de una tabla (`personas` o una de las cuatro propias). `id_una` es el `Id` de una fila o `None` (lista)."""
    from psycopg import sql
    query = dict(query or {})
    una = id_una is not None
    if una:
        permitidos = _PG_PARAMETROS_UNA
    else:
        permitidos = _PG_PARAMETROS_LISTA if nombre == PG_TABLA_PERSONAS else _PG_PARAMETROS_LISTA_PROPIAS
    extra = set(query) - permitidos
    if extra:
        raise ErrorDeLecturaPg("parámetro que la puerta de Personas no lleva: " + ",".join(sorted(extra)))
    try:
        cols = _pg_columnas_de(nombre)
        visibles = None
        if str(query.get("fields") or "").strip():
            # Una clave de enlace de NocoDB no está en Postgres: se pide y no sale (lo mismo que antes, cuando NocoDB no la traía
            # en una fila de `fields` sin ese enlace). Si solo se pidieron enlaces, la consulta lee `id` y no se muestra.
            pedidas = [c.strip() for c in str(query["fields"]).split(",") if c.strip()]
            columnas = [_pg_titulo(c, cols) for c in pedidas if not _pg_es_enlace(c)]
            visibles = {_PG_COLUMNA_A_TITULO.get(c, c) for c in columnas}
            if not columnas:
                columnas = ["id"]
        else:
            base_cols = ["id", "created_at", "updated_at"]
            columnas = base_cols + [c for c in cols if c not in base_cols and not _pg_sale_fuera(c)]
        titulos = [_PG_COLUMNA_A_TITULO.get(c, c) for c in columnas]
        salida_de = (lambda d: d) if visibles is None else (lambda d: {k: v for k, v in d.items() if k in visibles})
        seleccion = sql.SQL(", ").join(sql.Identifier(c) for c in columnas)
        tabla = sql.SQL("{}.{}").format(sql.Identifier(PG_ESQUEMA), sql.Identifier(nombre))
        vivas = sql.SQL("{} IS NOT TRUE").format(sql.Identifier("__nc_deleted"))
        conexion = _pg_conexion()
        if una:
            with conexion.cursor() as cur:
                cur.execute(sql.SQL("SELECT {} FROM {} WHERE {} AND {} = %s").format(
                    seleccion, tabla, vivas, sql.Identifier("id")), (int(id_una),))
                fila = cur.fetchone()
            if fila is None:
                raise ErrorDeNocodb(404, "Personas: la fila no existe (lectura por Postgres)")
            return salida_de({t: _pg_valor(v) for t, v in zip(titulos, fila)})
        if query.get("sort") not in (None, "", "Id", "-Id"):
            raise ErrorDeLecturaPg("sort que la puerta no lleva: solo Id o -Id")
        if query.get("sort") not in (None, "") and nombre == PG_TABLA_PERSONAS:
            raise ErrorDeLecturaPg("sort que la puerta de Personas no lleva")
        limite = _pg_entero(query, "limit", 1, _PG_LIMITE_POR_DEFECTO)
        desde = _pg_entero(query, "offset", 0, 0)
        if query.get("where") in (None, ""):
            condicion, valores = vivas, ()
        else:
            condicion, valores = _pg_condicion(query["where"], cols, vivas)
        sentido = " DESC" if query.get("sort") == "-Id" else ""      # `sort` solo llega como `Id` o `-Id` (la bandeja pide `Id`)
        with conexion.cursor() as cur:
            cur.execute(sql.SQL("SELECT count(*) FROM {} WHERE {}").format(tabla, condicion), valores)
            total = cur.fetchone()[0]
            cur.execute(sql.SQL("SELECT {} FROM {} WHERE {} ORDER BY {}" + sentido + " LIMIT %s OFFSET %s").format(
                seleccion, tabla, condicion, sql.Identifier("id")), tuple(valores) + (limite, desde))
            filas = cur.fetchall()
        lista = [salida_de({t: _pg_valor(v) for t, v in zip(titulos, f)}) for f in filas]
        return {"list": lista, "pageInfo": {
            "totalRows": total, "page": desde // limite + 1, "pageSize": limite,
            "isFirstPage": desde == 0, "isLastPage": desde + len(lista) >= total}}
    except (ErrorDeLecturaPg, ErrorDeNocodb):
        raise
    except Exception as e:  # noqa: BLE001 — cualquier fallo de Postgres es «no pude leer», nunca «no existe»
        _pg_cortar_conexion()
        raise ErrorDeLecturaPg("no se pudo leer Personas en Postgres (" + type(e).__name__ + ")") from e


# ---------- Tablas propias de Personas directo en Postgres (P3 de `escrituras-directas`, 19-dic-2026) ----------
# `bandeja_personas`, `personas_quitadas`, `uniones_personas` y `personas_anotaciones` se leen y se escriben en la base por esta
# puerta, con la forma que daba NocoDB. Se reconocen por su id de NocoDB (fijo en este archivo), el mismo que llega en la ruta.
# Sin enlaces: una ruta `/links/` o un `DELETE` se rechaza con 400, no se ignora (ningún llamador de estas cuatro lo usa).
# Las columnas salen de la base (information_schema): un nombre que la base no tiene es 400 y no se guarda nada.
ESCRITOR_PG = "personas"            # created_by / updated_by: quién escribe (NocoDB ponía el usuario del token)
_RUTA_TABLA = re.compile(r"/api/v2/tables/([^/?]+)(/.*)?\Z")
_RUTA_REGISTRO_PROPIO = re.compile(r"/records(?:/(\d+))?\Z")
_PG_NO_SE_ESCRIBE = frozenset({"id", "created_at", "updated_at", "created_by", "updated_by"}) | _PG_SISTEMA
_PG_TEXTO = ("text", "character varying")


def _tablas_propias_ids():
    """{id de NocoDB: tabla de Postgres} de las cuatro tablas propias, con los ids fijos de arriba."""
    pares = ((T_BANDEJA_PERSONAS, "bandeja_personas"), (T_PERSONAS_QUITADAS, "personas_quitadas"),
             (T_UNIONES_PERSONAS, "uniones_personas"), (T_PERSONAS_ANOTACIONES, "personas_anotaciones"))
    return {tid: tabla for tid, tabla in pares if tid}


def _tabla_propia_de_ruta(path):
    """`(tabla de Postgres, resto de la ruta)` si la ruta es de una de las cuatro; `None` si es de otra tabla."""
    m = _RUTA_TABLA.match(str(path or ""))
    if not m:
        return None
    tabla = _tablas_propias_ids().get(m.group(1))
    return None if tabla is None else (tabla, m.group(2) or "")


def _tabla_sql(tabla):
    from psycopg import sql
    return sql.SQL("{}.{}").format(sql.Identifier(PG_ESQUEMA), sql.Identifier(tabla))


def tabla_propia_pg(method, tabla, resto, body=None, query=None):
    """La puerta de las cuatro tablas propias. `resto` es la ruta sin `/api/v2/tables/<id>` (p. ej. `/records` o `/records/12`).
    Lectura: la misma de `personas` (`_leer_tabla_pg`), con todas las columnas y las vacías en null, como NocoDB. Escritura: POST o PATCH,
    cada una en su transacción (`_escribir_tabla_pg`)."""
    verbo = str(method or "").strip().upper()
    m = _RUTA_REGISTRO_PROPIO.match(str(resto or ""))
    if not m:
        raise ErrorDeNocodb(400, "Personas: la ruta de %s no la hace la puerta de Postgres (%s %s)" % (tabla, verbo, resto))
    if verbo in _VERBOS_QUE_LEEN:
        return _leer_tabla_pg(tabla, m.group(1), query or {})
    if verbo not in ("POST", "PATCH") or query:
        raise ErrorDeNocodb(400, "Personas: %s sobre %s no se hace por la puerta de Postgres" % (verbo, tabla))
    return _escribir_tabla_pg(verbo, tabla, m.group(1), body)


def _columnas_de_escritura(cuerpo, cols, tabla):
    """El cuerpo de NocoDB como columnas de Postgres. Un nombre que la base no tiene, o que la puerta no escribe, es 400."""
    salida = {}
    for titulo, valor in cuerpo.items():
        if titulo == "Id":
            continue
        columna = _PG_TITULO_A_COLUMNA.get(titulo, titulo) if isinstance(titulo, str) else titulo
        if not isinstance(titulo, str) or not _PG_CAMPO.match(titulo) or columna not in cols \
                or columna in _PG_NO_SE_ESCRIBE or _pg_sale_fuera(columna):
            raise ErrorDeNocodb(400, "Personas: columna que la puerta de Postgres no escribe en %s: %s" % (tabla, titulo))
        if isinstance(valor, bool) and cols[columna] in _PG_TEXTO:
            # Un booleano en una columna de texto (p. ej. `acepta` de la bandeja: Natalia escribe «si» o «no») no se guarda como «true».
            raise ErrorDeNocodb(400, "Personas: %s es texto, no un booleano (%s)" % (titulo, tabla))
        if isinstance(valor, (dict, list)):
            valor = json.dumps(valor, ensure_ascii=False)
        if valor == "" and cols[columna] not in _PG_TEXTO:
            valor = None                        # en una columna que no es texto, «» es vacío (como en NocoDB)
        salida[columna] = valor
    return salida


def _fila_visible(cur, tabla, cols, rid):
    """La fila `rid` con las columnas que NocoDB muestra, con los nombres de NocoDB (misma forma que una lectura)."""
    from psycopg import sql
    visibles = sorted(c for c in cols if c not in _PG_SISTEMA and not _pg_sale_fuera(c))
    cur.execute(sql.SQL("SELECT {} FROM {} WHERE id = %s").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in visibles), _tabla_sql(tabla)), (rid,))
    fila = cur.fetchone()
    return {_PG_COLUMNA_A_TITULO.get(c, c): _pg_valor(v) for c, v in zip(visibles, fila)}


def _escribir_tabla_pg(verbo, tabla, id_ruta, cuerpo, permitidas=None):
    """POST (fila nueva) o PATCH (columnas del cuerpo a la fila `Id`), en una transacción; devuelve la fila como la daba NocoDB.
    Cuenta la escritura en `_mi_pedido` igual que `_nc_directo`: si no se abrió la conexión, no salió y se descuenta.
    `permitidas` (si se da) es la lista de columnas que este camino escribe; una columna fuera de ella es 400 y no se guarda nada."""
    import psycopg
    from psycopg import sql
    if not isinstance(cuerpo, dict):
        raise ErrorDeNocodb(400, "Personas: el cuerpo de la escritura a %s no es un objeto" % tabla)
    try:
        cols = _pg_columnas_de(tabla)
    except ErrorDeLecturaPg as e:
        raise ErrorDeNocodb(503, str(e)) from e
    if verbo == "POST":
        if "Id" in cuerpo or id_ruta is not None:
            raise ErrorDeNocodb(400, "Personas: al crear una fila no se manda Id (%s)" % tabla)
        rid = None
    else:
        if "Id" not in cuerpo and id_ruta is None:
            raise ErrorDeNocodb(400, "Personas: el PATCH a %s no trae Id" % tabla)
        rid = cuerpo["Id"] if "Id" in cuerpo else int(id_ruta)
        if isinstance(rid, bool) or not isinstance(rid, int) or (id_ruta is not None and int(id_ruta) != rid):
            raise ErrorDeNocodb(400, "Personas: el Id del PATCH a %s no es uno solo" % tabla)
    datos = _columnas_de_escritura(cuerpo, cols, tabla)
    if permitidas is not None and set(datos) - set(permitidas):
        raise ErrorDeNocodb(400, "Personas: columna que este camino no escribe en %s: %s"
                            % (tabla, ",".join(sorted(set(datos) - set(permitidas)))))
    if permitidas is not None and not datos:
        raise ErrorDeNocodb(400, "Personas: el PATCH a %s no trae columnas que cambiar" % tabla)
    url = os.environ.get("DATABASE_URL", "").strip()
    _mi_pedido.escrituras = escrituras_mandadas_en_este_pedido() + 1

    def _no_salio():
        _mi_pedido.escrituras = max(0, escrituras_mandadas_en_este_pedido() - 1)

    if not url:
        _no_salio()
        raise ErrorDeNocodb(503, "Personas: falta DATABASE_URL; %s no se guardó" % tabla)
    try:
        con = psycopg.connect(url, connect_timeout=10)
    except Exception as e:  # noqa: BLE001
        _no_salio()
        raise ErrorDeNocodb(503, "Personas: no se pudo conectar a Postgres para escribir %s (%s)" % (tabla, type(e).__name__)) from e
    try:
        with con:                               # COMMIT al salir bien; ROLLBACK si algo levanta
            with con.cursor() as cur:
                ahora = datetime.now(timezone.utc).replace(tzinfo=None)
                if verbo == "POST":
                    datos.update(created_at=ahora, updated_at=ahora, created_by=ESCRITOR_PG, updated_by=ESCRITOR_PG)
                    cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
                        _tabla_sql(tabla), sql.SQL(", ").join(sql.Identifier(c) for c in datos),
                        sql.SQL(", ").join(sql.Placeholder() for _ in datos)), tuple(datos.values()))
                    rid = cur.fetchone()[0]
                else:
                    datos.update(updated_at=ahora)
                    # Quién edita queda en `updated_by` en TODAS las tablas, la ficha también: NocoDB lo ponía siempre (medido por la sala
                    # el 19-dic-2026: 938 de 938 fichas editadas tienen `updated_by` = personas). Antes la ficha solo llevaba su fecha.
                    datos.update(updated_by=ESCRITOR_PG)
                    cur.execute(sql.SQL("UPDATE {} SET {} WHERE id = %s AND __nc_deleted IS NOT TRUE RETURNING id").format(
                        _tabla_sql(tabla), sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in datos)),
                        tuple(datos.values()) + (rid,))
                    if cur.fetchone() is None:
                        raise ErrorDeNocodb(404, "Personas: la fila %s no existe en %s" % (rid, tabla))
                return _fila_visible(cur, tabla, cols, rid)
    except ErrorDeNocodb:
        raise
    except (psycopg.DataError, psycopg.IntegrityError, psycopg.ProgrammingError) as e:
        raise ErrorDeNocodb(400, "Personas: Postgres rechazó la escritura en %s (%s)" % (tabla, type(e).__name__)) from e
    except Exception as e:  # noqa: BLE001 — se mandó y no se sabe si quedó: cuenta como mandada
        raise ErrorDeNocodb(503, "Personas: no se pudo guardar en %s (%s)" % (tabla, type(e).__name__)) from e
    finally:
        con.close()

# P5 (`disenos/cerrar-nocodb`): el enlace persona↔sesión (`_nc_m2m_sesiones_personas`, `L_MUSICOS` en NocoDB) se lee y se escribe en
# Postgres, con la misma clave que usa la App (`(personas_id, sesiones_id)`). Lo que cambia es el medio: la lógica de unir y deshacer no.
PUENTE_SESIONES = "_nc_m2m_sesiones_personas"


def _puente_sesiones_sql():
    from psycopg import sql
    return sql.SQL("{}.{}").format(sql.Identifier(PG_ESQUEMA), sql.Identifier(PUENTE_SESIONES))


def sesiones_de_persona(persona_id):
    """Los `Id` de sesión ligados a la ficha `persona_id` en el puente, de menor a mayor. Solo lee."""
    from psycopg import sql
    try:
        con = _pg_conexion()
        with con.cursor() as cur:
            cur.execute(sql.SQL("SELECT sesiones_id FROM {} WHERE personas_id = %s ORDER BY 1").format(_puente_sesiones_sql()),
                        (int(persona_id),))
            return [int(r[0]) for r in cur.fetchall()]
    except ErrorDeLecturaPg:
        raise
    except Exception as e:  # noqa: BLE001
        raise ErrorDeLecturaPg("no se pudo leer el enlace persona-sesión (%s)" % type(e).__name__) from e


def escribir_enlace_sesion(ligar, persona_id, sesion_id):
    """P5: liga (`ligar=True`, INSERT ... ON CONFLICT DO NOTHING: nunca duplica) o desliga (DELETE) la ficha `persona_id` con la sesión
    `sesion_id` en el puente, en una transacción. Mismos errores que `_escribir_tabla_pg`: sin conexión no salió (503, no cuenta);
    una falla después de mandar cuenta como mandada (503)."""
    import psycopg
    from psycopg import sql
    url = os.environ.get("DATABASE_URL", "").strip()
    _mi_pedido.escrituras = escrituras_mandadas_en_este_pedido() + 1

    def _no_salio():
        _mi_pedido.escrituras = max(0, escrituras_mandadas_en_este_pedido() - 1)

    if not url:
        _no_salio()
        raise ErrorDeNocodb(503, "Personas: falta DATABASE_URL; el enlace persona-sesión no se guardó")
    try:
        con = psycopg.connect(url, connect_timeout=10)
    except Exception as e:  # noqa: BLE001
        _no_salio()
        raise ErrorDeNocodb(503, "Personas: no se pudo conectar a Postgres para el enlace persona-sesión (%s)" % type(e).__name__) from e
    try:
        with con:
            with con.cursor() as cur:
                if ligar:
                    cur.execute(sql.SQL("INSERT INTO {} (personas_id, sesiones_id) VALUES (%s, %s) ON CONFLICT DO NOTHING").format(
                        _puente_sesiones_sql()), (int(persona_id), int(sesion_id)))
                else:
                    cur.execute(sql.SQL("DELETE FROM {} WHERE personas_id = %s AND sesiones_id = %s").format(
                        _puente_sesiones_sql()), (int(persona_id), int(sesion_id)))
    except (psycopg.DataError, psycopg.IntegrityError, psycopg.ProgrammingError) as e:
        raise ErrorDeNocodb(400, "Personas: Postgres rechazó el enlace persona-sesión (%s)" % type(e).__name__) from e
    except Exception as e:  # noqa: BLE001 — se mandó y no se sabe si quedó: cuenta como mandada
        raise ErrorDeNocodb(503, "Personas: no se pudo guardar el enlace persona-sesión (%s)" % type(e).__name__) from e
    finally:
        con.close()


# Copiado de mercadeo.py:1321 (en la App, server.py lo re-exporta).
MERCADEO_ENVIO_ESTADOS = {"pendiente": "Sin decidir", "aprobado": "Aprobado", "quitado": "Quitado", "en_camino": "En camino", "aceptado": "Aceptado por WhatsApp", "no_salio": "No salió"}      # cómo se dice cada estado de un mensaje en la pantalla de Aprobaciones

def nc_list_all(table, query=None):
    """Pagina hasta traer todos los registros de una tabla."""
    out, offset = [], 0
    while True:
        q = dict(query or {})
        q.update({"limit": 200, "offset": offset})
        page = nc("GET", f"/api/v2/tables/{table}/records", query=q)
        out.extend(page.get("list", []))
        info = page.get("pageInfo", {})
        if info.get("isLastPage", True):
            return out
        offset += 200

def nc_link_path(table, link_id, record_id):
    return f"/api/v2/tables/{table}/links/{link_id}/records/{int(record_id)}"

def nc_unlink(table, link_id, record_id, target_ids):
    """Quita el vínculo, NO la fila. Idempotente: sin objetivos no hace ni una request, y
    NocoDB acepta sin protestar que se le pida quitar un link que ya no está."""
    ids = [int(i) for i in (target_ids or [])]
    if not ids:
        return
    nc("DELETE", nc_link_path(table, link_id, record_id), body=[{"Id": i} for i in ids])

CARA_DIMS = 128

CARA_BYTES = CARA_DIMS * 4          # 512

CARA_B64_CHARS = 684                # len(base64.b64encode(b"\0" * 512))

CARA_RANURAS = 3

CARA_COLUMNA = "caras"

CARA_SEPARADOR = "|"

_caras_cache = {"data": None}

_caras_lock = threading.Lock()

def _cara_desde_base64(texto):
    """Los 128 `float32` de una cara, o `None` si eso no es una cara.

    `None` es el único «no»: quien llame decide qué contesta. Se rechaza lo que no mida 512
    bytes y lo que traiga un número que no sea finito — un `NaN` en un vector envenena toda
    comparación posterior, porque cualquier cuenta con él vuelve a dar `NaN` y el orden por
    distancia deja de significar nada.
    """
    if not isinstance(texto, str) or len(texto) != CARA_B64_CHARS:
        return None
    try:
        crudo = base64.b64decode(texto, validate=True)
    except (ValueError, TypeError):
        return None
    if len(crudo) != CARA_BYTES:
        return None
    # `<` = little-endian, DICHO. El navegador lo escribe con un `DataView` en little-endian
    # explícito (ver `vectorABase64` en `app.js`), así que acá no se supone la endianidad de
    # ninguna máquina: las dos puntas dicen lo mismo en voz alta.
    vec = struct.unpack("<%df" % CARA_DIMS, crudo)
    if not all(math.isfinite(x) for x in vec):
        return None
    return vec

def _cara_a_base64(vec):
    """El camino de vuelta, para guardar. Falla ruidoso si le dan algo que no es un vector."""
    if len(vec) != CARA_DIMS:
        raise ValueError(f"un vector de cara son {CARA_DIMS} números, vinieron {len(vec)}")
    return base64.b64encode(struct.pack("<%df" % CARA_DIMS, *vec)).decode("ascii")

def _caras_de_celda(texto):
    """Los vectores guardados en una celda, descartando en silencio lo que no lo sea.

    Lo ilegible se tira en vez de reventar: una celda que alguien tocó a mano en NocoDB no
    puede dejar sin cámara a todo el estudio. Lo que se pierde es un reconocimiento; lo que se
    ganaría rompiendo es nada.
    """
    salida = []
    for trozo in str(texto or "").split(CARA_SEPARADOR):
        trozo = trozo.strip()
        if not trozo:
            continue
        vec = _cara_desde_base64(trozo)
        if vec is not None:
            salida.append(vec)
    return salida[-CARA_RANURAS:]

def invalidate_caras():
    with _caras_lock:
        _caras_cache["data"] = None

# P4a (`disenos/cerrar-nocodb`): las columnas chicas de la ficha que Personas escribe DIRECTO a Postgres. El resto de `personas`
# sigue escribiéndose por NocoDB (crear, la puerta de recibir, los enlaces). `google_id` es `personas.CAMPO_GOOGLE_ID`.
# P4b: se amplía con `PG_FICHA_DE_UNION` (quitar, devolver y la unión escriben la ficha directo también).
PG_FICHA_DE_UNION = frozenset({
    # P4b (`disenos/cerrar-nocodb`): las columnas que `quitar_ficha`, `devolver_ficha` y la unión (`unir`, `continuar`, `deshacer`)
    # escriben en la ficha, y solo esas: las de `personas.UNION_CLASES` menos `credito` (la unión no la escribe nunca), más `quitada_el`
    # (la marca de borrado) y `unida_a` (la marca de unión). `tests/test_ficha_union_pg.py` compara esta lista con `UNION_CLASES`.
    "nombre", "nombre_whatsapp", "telefono", "telefono_2", "email", "email_2", "bsuid", "igsid", "caras",
    "instagram", "Cumpleanos", "Monto_tipico", "Forma_pago", "Sala_preferida", "Fuentes", "Maestro Clientes",
    "inscripciones", "Riesgo_noshow", "Agendo", "Ultima_visita", "Maestro_id", "Posible_proveedor",
    "Precio_referencia", "Visitas", "notas", "Tono", "Clave", "Resumen", "Comportamiento_reserva",
    "Preferencias_operativas", "Sensibilidad_precio", "Consumo", "instrumento", "genero",
    "quitada_el", "unida_a",
})
PG_FICHA_DIRECTO = frozenset({CARA_COLUMNA, "google_id"} | set(EQUIPO_COLUMNAS.values())) | PG_FICHA_DE_UNION


def escribir_columnas_de_ficha(cuerpo):
    """P4a: un PATCH de la ficha (`personas`) directo a Postgres, con la forma del de las tablas propias (`tabla_propia_pg`):
    cambian SOLO las columnas del cuerpo que están en `PG_FICHA_DIRECTO`, el resto de la fila queda igual y `updated_at` se pone en
    UTC como lo ponía NocoDB. Devuelve la fila como la daba NocoDB. Los errores son los mismos de siempre: sin conexión no salió
    (`ErrorDeNocodb` 503, y no cuenta como mandado); una falla después de mandar cuenta como mandada (lo mira el que llama)."""
    if not isinstance(cuerpo, dict) or "Id" not in cuerpo:
        raise ErrorDeNocodb(400, "Personas: el PATCH de la ficha no trae Id")
    return _escribir_tabla_pg("PATCH", PG_TABLA_PERSONAS, None, cuerpo, permitidas=PG_FICHA_DIRECTO)


def escribir_ficha_de_puerta(metodo, cuerpo):
    """P4c (`disenos/cerrar-nocodb`): el alta (POST) y la edición (PATCH) de la ficha que hace `personas._puerta_recibir`, directo a
    Postgres, en la misma forma que daba NocoDB. POST: una fila nueva (el número lo da la secuencia `personas_id_seq`; las columnas que
    no van toman su valor por omisión, como en NocoDB) y `created_at`/`updated_at` en UTC, `created_by`/`updated_by` = `ESCRITOR_PG`;
    devuelve la fila como la daba NocoDB (`Id` incluido). PATCH: las columnas del cuerpo a la fila `Id` y `updated_at` en UTC, sin
    `permitidas`: la puerta escribe lo que ya podía escribir por NocoDB (identidad y `otros`), ni más ni menos.
    Una lista (una columna de opciones múltiples) se guarda como texto separado por comas: así lo supone la comparación de la puerta
    (`_puerta_otro_coincide`). NO medido contra NocoDB en producción: es el supuesto de P4c, declarado en `hallazgos.txt`. Los errores son los de `_escribir_tabla_pg`: 503 sin conexión (no salió), 400 si la base
    rechaza la fila, 503 si falla después de mandarla (cuenta como mandada, lo mira quien llama)."""
    m = str(metodo or "").strip().upper()
    if m not in ("POST", "PATCH"):
        raise ErrorDeNocodb(400, "Personas: la escritura de la ficha no es POST ni PATCH (%s)" % metodo)
    if not isinstance(cuerpo, dict):
        raise ErrorDeNocodb(400, "Personas: el cuerpo de la ficha no es un objeto")
    plano = {k: (",".join(str(x) for x in v) if isinstance(v, (list, tuple)) else v) for k, v in cuerpo.items()}
    fila = _escribir_tabla_pg(m, PG_TABLA_PERSONAS, None, plano)
    if m == "POST":
        # Lo que contesta un alta es el cuerpo que se mandó con su `Id` (la forma de la foto de la App y del doble de NocoDB): no la fila.
        return dict(cuerpo, Id=fila["Id"])
    return fila


class FichaUnida(Exception):
    """La ficha está marcada como unida a otra: no se le guarda una cara."""

class FichaQuitada(Exception):
    """La ficha está guardada aparte (la quitaron de Personas): no se le guarda una cara ni se le registra una visita."""

def _opciones_de_columna(col):
    """Los títulos de las opciones de UNA columna Select/MultiSelect, tal como NocoDB la describe."""
    return [o["title"] for o in (col.get("colOptions") or {}).get("options", [])]

TODAS_LAS_COLUMNAS = object()

# La estructura de `personas` vive en Personas: `esquema_personas.json` (la foto que dio NocoDB en producción el 21-dic-2026, con
# `title`, `column_name`, `uidt`, `dt`, `system`, `pv` y, en las listas cerradas, `options`). Personas no le pregunta el esquema a NocoDB.
# `tests/test_esquema_personas.py` compara ese archivo con las columnas reales de la tabla de Postgres de prueba.
_ARCHIVO_ESQUEMA_PERSONAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "esquema_personas.json")
with open(_ARCHIVO_ESQUEMA_PERSONAS, encoding="utf-8") as _f:
    _ESQUEMA_PERSONAS = json.load(_f)


def esquema_personas():
    """Las columnas de `personas` con la forma que daba NocoDB: `title`, `column_name`, `uidt`, `dt`, `system`, `pv` y, si es
    lista cerrada, `colOptions.options[].title`. Una copia nueva en cada llamada (quien llama puede tocarla)."""
    salida = []
    for x in _ESQUEMA_PERSONAS:
        c = {k: x.get(k) for k in ("title", "column_name", "uidt", "dt", "system", "pv")}
        if "options" in x:
            c["colOptions"] = {"options": [{"title": t} for t in x["options"]]}
        salida.append(c)
    return salida


def _opciones_select(table_id, titulo, columnas=None):
    """Opciones (títulos) de una columna Select/MultiSelect de `personas`, o la descripción de columnas.

    Lee `esquema_personas()` (el archivo de Personas), no NocoDB. Solo la tabla `personas` tiene esquema: otra tabla es un error.
    Con `columnas` —una lista de títulos— devuelve `{título: columna o None}`; con `TODAS_LAS_COLUMNAS`, la lista completa."""
    if table_id != T_PERSONAS:
        raise ValueError("el esquema de Personas es solo el de la tabla personas")
    columnas_todas = esquema_personas()
    if columnas is TODAS_LAS_COLUMNAS:
        return columnas_todas
    if columnas is not None:
        por_titulo = {c.get("title"): c for c in columnas_todas}
        return {t: por_titulo.get(t) for t in columnas}
    col = next((c for c in columnas_todas if c.get("title") == titulo), None)
    return _opciones_de_columna(col) if col else []

CAMPOS_DE_UNA_FICHA = "Id,telefono,telefono_2,unida_a,quitada_el"

SALTOS_DE_UNION = 10        # cuántas marcas `unida_a` se siguen antes de dar la ficha por inexistente

ENTRADA_ORIGENES = ("mensaje", "dictado", "reserva", "recuperado", "correo", "formulario", "web")   # igual que la App (`server.py` ENTRADA_ORIGENES): «correo» (pieza 1-bis, 19-nov-2026), «formulario» (F6-2, 21-nov-2026) y «web» (W2, 21-nov-2026)
# Igual que la App (`server.py` ENTRADA_PERMISO_CANAL): origen → canal del permiso de promociones, para los orígenes cuya fila puede traer `acepta` = sí (los demás lo ignoran).
ENTRADA_PERMISO_CANAL = {"formulario": "formulario", "web": "web"}

class _EntradaSinConfirmar(Exception):
    """Una lectura o escritura de la bandeja o de las fichas no se confirmó."""

def _entrada_id(x):
    return x if isinstance(x, int) and not isinstance(x, bool) else None

def _resumen_del_fallo(motivo):
    """La clase del fallo y su código HTTP si lo trae. Sin el mensaje, que repite el `where`. Copia de `server.py` de la App (`_resumen_del_fallo`)."""
    if not isinstance(motivo, BaseException):
        return "sin detalle"
    clase = type(motivo).__name__
    status = getattr(motivo, "status", None)
    return f"{clase} {status}" if status is not None else clase

def _bandeja_leer(estados, campos, visitar, tamano, tope, pagina_de=None):
    """Pasa a `visitar` las filas de la bandeja con alguno de esos `estados`, por páginas con cursor por `Id`; devuelve si no queda ninguna sin leer.

    `pagina_de` es quien lee una página (la de NocoDB por defecto, o la de Personas para el cuadro): misma forma, `(filas, es_la_última)`.
    El tope cuenta las lecturas de todos los estados juntos, en orden: al agotarse, la lectura siguiente es un sondeo de una fila.
    """
    lecturas = 0
    leer = pagina_de or _bandeja_pagina
    for estado in estados:
        cursor = 0
        while True:
            sondeo = lecturas >= tope
            lecturas += 1
            pagina, ultima = leer(estado, cursor, 1 if sondeo else tamano, campos)
            if sondeo:
                if pagina:
                    return False
                if not ultima:
                    raise _EntradaSinConfirmar()
                break
            for fila in pagina:
                visitar(estado, fila)
            if ultima:
                break
            if not pagina or pagina[-1]["Id"] <= cursor:
                raise _EntradaSinConfirmar()
            cursor = pagina[-1]["Id"]
    return True

def _bandeja_pagina(estado, cursor, limite, campos):
    """Una página de la bandeja. La lectura real es de `personas.py` (perezoso: `personas` importa este módulo)."""
    import personas
    return personas._bandeja_pagina(estado, cursor, limite, campos)


def _clave_telefono_de_personas(celda):
    """`personas.clave_telefono`, pedido al momento de la llamada (perezoso: `personas` importa este módulo)."""
    import personas
    return personas.clave_telefono(celda)

def _sesiones_por_telefono(tels):
    """Las sesiones cuyo `telefono_cliente` es uno de esos teléfonos, pedidas a Sesiones por su ruta
    (`lecturas_duenos.sesiones_de_telefonos`, P7). Levanta si no se pudo leer: nunca una lista vacía por falla.

    El filtro aplica `clave_telefono` a cada fila devuelta y descarta las que no sean de la ficha.
    """
    if not tels:
        return []
    import lecturas_duenos                                   # perezoso: lecturas_duenos importa base
    filas, _conteo = lecturas_duenos.sesiones_de_telefonos(tels)
    return [f for f in filas if _clave_telefono_de_personas(f.get("telefono_cliente")) in tels]

_APRENDIZAJE_CAMPOS_NUNCA = ("caras", "bsuid", "credito")

PORTAL_COLUMNAS_VETADAS = tuple(sorted((set(_APRENDIZAJE_CAMPOS_NUNCA) | {CARA_COLUMNA}) - {"credito"}))
