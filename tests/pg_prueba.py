# -*- coding: utf-8 -*-
"""Postgres de prueba para las pruebas de Personas (mudanza de NocoDB a Postgres, `disenos/cerrar-nocodb`).

Qué hace:
  * Un solo cluster de Postgres por corrida (el primero que lo pide), en su propia carpeta temporal y en su propio puerto. Se apaga
    solo al salir del proceso (`pg_ctl stop`). Si `PERSONAS_PG_PRUEBA_URL` está puesta, usa ese Postgres en vez de levantar uno.
  * La URL entra por el socket local (`host=<carpeta>`): abrir una conexión así cuesta varias veces menos que por TCP, y cada petición del
    programa abre una. Las pruebas que meten un intermediario TCP delante de la base piden `url_tcp()`.
  * Si no hay binarios de Postgres, `url()` devuelve None y `motivo()` dice por qué: quien la usa se SALTA (nunca pasa en verde).
  * La tabla `personas` vive en el esquema de producción (`base.PG_ESQUEMA`). `FichasPG` es la tabla que ven las pruebas: lo que se
    siembra o se escribe por los dobles de NocoDB (`doble_nocodb`, `doble_escrituras`) se guarda ahí, de verdad, y la lectura de Personas
    la hace el código de producción (`base.leer_personas_pg`), no el doble.
  * Esquema limpio por prueba: cada doble que se crea reinicia la tabla con sus filas de partida.
  * Los procesos que lanza una prueba reciben `DATABASE_URL` por `con_url()`; con una caída de GET, la URL apunta a un puerto cerrado.
"""
import atexit
import copy
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import urllib.parse
from datetime import date, datetime
from decimal import Decimal

RAIZ_TESTS = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(RAIZ_TESTS)

ESQUEMA = "pzp7kuwj8pmpxn5"         # = base.PG_ESQUEMA (la base del estudio); la prueba crea y borra su propio esquema
TABLA = "personas"
URL_CAIDA = "postgresql://postgres@127.0.0.1:1/caida_de_prueba?connect_timeout=2"   # un puerto cerrado: «la base no contesta»

# El esquema de `personas` en producción (lectura de columnas del 19-dic-2026, nombres y tipos, sin filas). La tabla de prueba lo tiene
# entero: así `fields` pide las mismas columnas que pediría contra la base real. Lo que una prueba siembra con otro nombre se agrega.
DDL_COLUMNAS = """
 nombre text, telefono varchar, instagram text, instrumento text, genero text, notas text,
 telefono_cife7czysaem43m_backup_mgbs1l text, genero_cq8ou0irs4izrrq_backup_eo59jb text, notas_cuh6r1zrvrtr2wx_backup_rp6alj text,
 "Cumpleanos" text, email varchar, _nc_ph_cwsa6s8mnbjc0sf text, instrumento_cpmkn2yel9z0tr6_backup_f3k27j text, nombre_whatsapp text,
 _nc_ph_cm9wkb2jl3hm4c5 text, "Maestro_id" bigint, "Agendo" text, "Resumen" text, "Tono" text, "Clave" text,
 "Comportamiento_reserva" text, "Preferencias_operativas" text, "Sensibilidad_precio" text, "Riesgo_noshow" text, "Consumo" text,
 "Visitas" bigint, "Ultima_visita" date, "Monto_tipico" text, "Forma_pago" text, "Sala_preferida" text, "Fuentes" text,
 "Cumpleanos_ca17mkpi82kc5er_backup_miwv1b" date, credito numeric, bsuid text, caras text, telefono_2 varchar, email_2 varchar,
 unida_a bigint, "Posible_proveedor" text, "Precio_referencia" numeric, quitada_el text, equipo_miembro boolean DEFAULT false,
 equipo_perfiles text, equipo_chat text, equipo_activo boolean DEFAULT false, igsid text,
 antes_total_rd numeric, antes_fechas_visita text, antes_servicios text, antes_total_hojas_rd numeric, antes_otros text,
 empresa text, cargo text, rnc text, direccion text, web text, idioma text, recomendado_por text, es_cliente text
"""  # las ocho de correo (E1, tools/columnas_correo.sql) van al final: la base de prueba las tiene como producción después de la migración
# La vista de Caja de la que Personas lee el saldo, como nace en el paso 1 (sobre la casilla): copia de
# `caja_credito.vista_casilla()` de Caja.
VISTA_CREDITO = (
    "CREATE VIEW {E}.caja_credito_saldo AS "
    "WITH RECURSIVE arbol(persona_id, ficha_id) AS ("
    " SELECT id, id FROM {E}.personas WHERE unida_a IS NULL"
    " UNION"
    " SELECT a.persona_id, p.id FROM {E}.personas p JOIN arbol a ON p.unida_a = a.ficha_id) "
    "SELECT a.persona_id::bigint AS persona_id, COALESCE(sum(p.credito), 0)::numeric AS saldo "
    "FROM arbol a JOIN {E}.personas p ON p.id = a.ficha_id GROUP BY a.persona_id").format(E=ESQUEMA)

_BASE = ("id serial PRIMARY KEY, created_at timestamp, updated_at timestamp, created_by varchar, updated_by varchar, "
         "nc_order numeric, __nc_deleted boolean, nc_row_meta jsonb")
_TIPOS = {"credito": "numeric", "unida_a": "bigint", "Visitas": "bigint", "Ultima_visita": "date", "Maestro_id": "bigint",
          "Precio_referencia": "numeric", "antes_total_rd": "numeric", "antes_total_hojas_rd": "numeric", "equipo_miembro": "boolean", "equipo_activo": "boolean"}
_SISTEMA = frozenset({"__nc_deleted", "nc_order", "nc_row_meta", "created_by", "updated_by"})
_TITULO_A_COLUMNA = {"Id": "id", "CreatedAt": "created_at", "UpdatedAt": "updated_at"}
_COLUMNA_A_TITULO = {"id": "Id", "created_at": "CreatedAt", "updated_at": "UpdatedAt"}

def uidt_produccion():
    """El tipo de NocoDB (`uidt`) de cada columna visible de `personas`, a partir del tipo del DDL: numeric → Decimal, bigint → Number,
    date → Date, boolean → Checkbox, texto → SingleLineText; Id → Number; las fechas de sistema → DateTime. Así `formas_de_ficha` ve el
    mismo tipo que vería en producción (el precio es numérico, no texto)."""
    tipos = {}
    for c in " ".join(DDL_COLUMNAS.split()).split(","):
        if not c.strip():
            continue
        partes = c.split()
        tipos[partes[0].strip('"')] = partes[1].lower()
    mapa = {"numeric": "Decimal", "bigint": "Number", "date": "Date", "boolean": "Checkbox"}
    salida = {"Id": "Number", "CreatedAt": "DateTime", "UpdatedAt": "DateTime"}
    for nombre in columnas_produccion():
        if nombre in salida:
            continue
        col = nombre
        for n, t in tipos.items():
            if _COLUMNA_A_TITULO.get(n, n) == nombre:
                col = n
        salida[nombre] = mapa.get(tipos.get(col, "text"), "SingleLineText")
    return salida


def columnas_produccion():
    """Los títulos de las columnas de `personas` que NocoDB MUESTRA: el DDL de arriba menos las de respaldo (`_backup_`) y las de
    marcador (`_nc_`), más Id y las fechas. Medido el 19-dic-2026 con un GET de solo lectura: una fila sin `fields` trae 42 de estas
    columnas más 7 enlaces (`sesiones`, `pagos`...) y 4 `_nc_m2m_*`; `base._pg_sale_fuera` tiene la misma regla."""
    nombres = [c.split()[0].strip('"') for c in " ".join(DDL_COLUMNAS.split()).split(",") if c.strip()]
    visibles = [n for n in nombres if "_backup_" not in n and not n.startswith("_nc_")]
    return ["Id", "CreatedAt", "UpdatedAt"] + [_COLUMNA_A_TITULO.get(n, n) for n in visibles]


_estado = {"url": None, "motivo": None, "dir": None, "proceso_pg": None, "bindir": None}
_candado = threading.RLock()


def _bindir():
    candidatos = []
    for ejecutable in ("pg_ctl", "initdb", "postgres"):
        ruta = shutil.which(ejecutable)
        if ruta:
            candidatos.append(os.path.dirname(ruta))
    candidatos += ["/opt/homebrew/opt/postgresql@16/bin", "/usr/local/opt/postgresql@16/bin"]
    for d in candidatos:
        if all(os.path.exists(os.path.join(d, b)) for b in ("pg_ctl", "initdb", "postgres")):
            return d
    return None


def _puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _parar():
    d, bindir = _estado.get("dir"), _estado.get("bindir")
    if d and bindir and os.path.exists(os.path.join(d, "postmaster.pid")):
        subprocess.run([os.path.join(bindir, "pg_ctl"), "-D", d, "stop", "-m", "fast", "-w", "-t", "30"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    if d:
        shutil.rmtree(d, ignore_errors=True)
        _estado["dir"] = None


def _arrancar():
    externa = os.environ.get("PERSONAS_PG_PRUEBA_URL", "").strip()
    if externa:
        _estado["url"] = externa
        return
    bindir = _bindir()
    if not bindir:
        _estado["motivo"] = "no hay binarios de Postgres (pg_ctl, initdb, postgres) en el PATH ni en Homebrew"
        return
    _estado["bindir"] = bindir
    entorno = dict(os.environ, LC_ALL="C", LANG="C")
    d = tempfile.mkdtemp(prefix="personas-pg-")
    _estado["dir"] = d
    atexit.register(_parar)
    try:
        subprocess.run([os.path.join(bindir, "initdb"), "-D", d, "-U", "postgres", "-A", "trust", "-E", "UTF8", "--locale=C"],
                       env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=180)
        puerto = _puerto_libre()
        subprocess.run([os.path.join(bindir, "pg_ctl"), "-D", d, "-o", "-p %d -h 127.0.0.1 -k %s -c fsync=off -c synchronous_commit=off -c full_page_writes=off" % (puerto, d),
                        "-l", os.path.join(d, "log.txt"), "-w", "-t", "90", "start"],
                       env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=180)
    except (subprocess.SubprocessError, OSError) as e:
        _estado["motivo"] = "no se pudo levantar el Postgres de prueba (%s)" % type(e).__name__
        _parar()
        return
    _estado["url"] = "postgresql://postgres@127.0.0.1:%d/postgres?connect_timeout=10&host=%s" % (puerto, urllib.parse.quote(d, safe=""))


def url():
    """La URL del Postgres de prueba de esta corrida, o None si no hay (ver `motivo()`). NO toca DATABASE_URL: quien arma el
    entorno de un proceso (un doble, `con_url`) decide si la base es esta o una caída; si no, cada llamada pisaba la caída."""
    with _candado:
        if _estado["url"] is None and _estado["motivo"] is None:
            _arrancar()
        return _estado["url"]


def url_tcp():
    """La misma base por TCP (127.0.0.1 y su puerto), sin el socket local: para quien pone un intermediario delante."""
    u = url()
    return u and re.sub(r"&host=[^&]*", "", u)


def motivo():
    return _estado["motivo"] or "sin Postgres de prueba"


ESPIA_DIR = os.path.join(RAIZ_TESTS, "espia_proceso")
_espia = {"url": None}


def fijar_espia(url_doble, caida_fila=False):
    """El doble que atiende esta prueba: los procesos que lanza reciben el espía de lecturas de Personas (ver espia_proceso/).
    `caida_fila`: la lectura de UNA fila por Id no contesta (la caída de `caidas_fila`), también en los procesos que lanza."""
    _espia["url"] = url_doble
    _espia["caida_fila"] = bool(caida_fila)


def quitar_espia():
    _espia["url"] = None


def con_url(entorno):
    """El entorno de un proceso que lanza la prueba: la misma base que este proceso (la de caída si el doble la puso) y, si hay doble,
    el espía que avisa de cada lectura de Personas. Va en cada `Popen`."""
    salida = dict(entorno)
    salida["DATABASE_URL"] = os.environ.get("DATABASE_URL") or url() or ""
    # Natalia (conteo de conversaciones) y Caja (pagos): si un doble las puso en este proceso, el servidor lanzado las usa también.
    for clave in ("NATALIA_BASE", "PERSONAS_CONVERSACIONES_LLAVE", "CAJA_URL", "PERSONAS_CAJA_LLAVE"):
        if os.environ.get(clave):
            salida[clave] = os.environ[clave]
    if _espia["url"]:
        salida["PERSONAS_ESPIA_URL"] = _espia["url"]
        salida["PYTHONPATH"] = ESPIA_DIR
        if _espia.get("caida_fila"):
            salida["PERSONAS_ESPIA_CAIDA_FILA"] = "1"
    return salida


def caida_de_escrituras(activa):
    """La base falla al ESCRIBIR la ficha y sigue leyendo: un disparador que rechaza cada UPDATE de `personas`. `activa=False` lo quita.
    Lo usa un escenario con `caida_escritura_pg` (P4a: la escritura de `caras` ya no pasa por NocoDB, así que su caída es esta)."""
    tabla = '"%s"."%s"' % (ESQUEMA, TABLA)
    with compartida().cursor() as cur:
        cur.execute("DROP TRIGGER IF EXISTS caida_de_prueba ON " + tabla)
        cur.execute('DROP FUNCTION IF EXISTS "%s".caida_de_prueba()' % ESQUEMA)
        if activa:
            cur.execute('CREATE FUNCTION "%s".caida_de_prueba() RETURNS trigger LANGUAGE plpgsql AS $f$ '
                        "BEGIN RAISE EXCEPTION 'caida de prueba' USING ERRCODE = 'XX000'; END $f$" % ESQUEMA)
            cur.execute("CREATE TRIGGER caida_de_prueba BEFORE UPDATE ON " + tabla +
                        ' FOR EACH ROW EXECUTE FUNCTION "%s".caida_de_prueba()' % ESQUEMA)


def _conexion(u):
    import psycopg
    # Sin planes preparados: el doble agrega columnas (ALTER TABLE) mientras corre, y un plan guardado de una consulta fija falla con
    # «cached plan must not change result type».
    return psycopg.connect(u, autocommit=True, connect_timeout=10, prepare_threshold=None)


_compartidas = {}


def compartida():
    """La conexión de las pruebas a la base de esta corrida, una por proceso: la preparación de cada prueba abría varias. Es
    `autocommit`, así que compartirla no comparte transacción. NO la cierres (nada de `with compartida()`)."""
    u = url()
    with _candado:
        c = _compartidas.get(u)
        if c is None or c.closed or c.broken:
            c = _compartidas[u] = _conexion(u)
        return c


def _valor(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


class FilaPG(dict):
    """Una fila de la tabla de prueba. Lo que se asigna o se actualiza en ella se escribe en Postgres (write-through)."""

    def __init__(self, almacen, datos):
        dict.__init__(self, datos)
        self._almacen = almacen

    def __setitem__(self, clave, valor):
        dict.__setitem__(self, clave, valor)
        if clave != "Id":
            self._almacen._escribir_campo(self["Id"], clave, valor)

    def __delitem__(self, clave):
        dict.__delitem__(self, clave)
        if clave != "Id":
            self._almacen._escribir_campo(self["Id"], clave, None)

    def update(self, *args, **kwargs):
        for k, v in dict(*args, **kwargs).items():
            self[k] = v

    def setdefault(self, clave, valor=None):
        if clave not in self:
            self[clave] = valor
        return self[clave]

    def pop(self, clave, *defecto):
        if clave in self:
            valor = self[clave]
            del self[clave]
            return valor
        if defecto:
            return defecto[0]
        raise KeyError(clave)

    def __deepcopy__(self, memo):
        return {k: copy.deepcopy(v, memo) for k, v in self.items()}

    def __reduce_ex__(self, protocolo):
        return (dict, (dict(self),))


# P5: el puente persona↔sesión (`_nc_m2m_sesiones_personas`, con la forma medida: `(personas_id, sesiones_id)`, clave compuesta). Vive en el
# mismo esquema que `personas`; cuando se reinicia el esquema vuelve con las filas de `PUENTE_INICIAL` (las que puso el último doble).
PUENTE_SESIONES = "_nc_m2m_sesiones_personas"
PUENTE_INICIAL = []


def poner_puente_inicial(pares):
    """Lo que tendrá el puente tras el próximo reinicio del esquema: `pares` = [(personas_id, sesiones_id)]."""
    PUENTE_INICIAL[:] = sorted({(int(p), int(s)) for p, s in pares})


def reiniciar_puente():
    """El puente vuelve a su estado de `PUENTE_INICIAL` ya (no al próximo reinicio de `personas`: esa tabla no se reinicia si ya está lista,
    y el puente de la prueba anterior quedaba). Sin base de prueba no hace nada: la prueba se salta."""
    from psycopg import sql
    u = url()
    if u is None:
        return
    with _candado:
        c = compartida()
        with c.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(ESQUEMA)))
            cur.execute(sql.SQL("DROP TABLE IF EXISTS {}.{}").format(sql.Identifier(ESQUEMA), sql.Identifier(PUENTE_SESIONES)))
            cur.execute(sql.SQL("CREATE TABLE {}.{} (personas_id integer NOT NULL, sesiones_id integer NOT NULL, "
                                "PRIMARY KEY (personas_id, sesiones_id))").format(sql.Identifier(ESQUEMA), sql.Identifier(PUENTE_SESIONES)))
            for p, s_ in PUENTE_INICIAL:
                cur.execute(sql.SQL("INSERT INTO {}.{} (personas_id, sesiones_id) VALUES (%s, %s)").format(
                    sql.Identifier(ESQUEMA), sql.Identifier(PUENTE_SESIONES)), (p, s_))


def puente():
    """Las filas del puente en la base de prueba ahora, ordenadas: [(personas_id, sesiones_id)]."""
    from psycopg import sql
    with _candado:
        c = _conexion(url())
        with c.cursor() as cur:
            cur.execute(sql.SQL("SELECT personas_id, sesiones_id FROM {}.{} ORDER BY 1, 2").format(
                sql.Identifier(ESQUEMA), sql.Identifier(PUENTE_SESIONES)))
            return [(int(a), int(b)) for a, b in cur.fetchall()]


CON_CLAVE_UNICA = ("bandeja_personas", "uniones_personas")      # en la base real `clave` es única en estas dos


class FichasPG:
    """La tabla `personas` de prueba, con la forma de una lista de dicts (la que usan los dobles y sus pruebas)."""

    def __init__(self, nombre=TABLA, ddl=None):
        self._nombre = nombre                   # la tabla física: `personas`, o una tabla propia de Personas (ver TablaPropiaPG)
        self._ddl = ddl or DDL_COLUMNAS
        self._tipos_nuevos = {}                 # tipo de Postgres de las columnas que la tabla trae de NocoDB (las demás, de `_TIPOS`)
        self._candado = threading.RLock()
        self._columnas = set()
        self._tipos = {}
        self._listo = False
        self._inicial = None

    # ---- conexión y esquema ----
    def _con(self):
        u = url()
        if u is None:
            import unittest
            raise unittest.SkipTest("saltada: %s" % motivo())
        return compartida()

    def _tabla(self):
        from psycopg import sql
        return sql.SQL("{}.{}").format(sql.Identifier(ESQUEMA), sql.Identifier(self._nombre))

    def _invalidar_base(self):
        import base
        if hasattr(base, "_pg_meta"):          # código sin puerta de Postgres (la copia de la versión anterior): nada que borrar
            base._pg_meta["columnas"] = None
            base._pg_meta["tablas"] = {}
            base._pg_hilo.conn = None

    def reiniciar(self, filas):
        """Esquema limpio: borra la tabla de prueba, la crea con las columnas de partida y pone `filas`."""
        from psycopg import sql
        with self._candado:
            c = self._con()
            with c.cursor() as cur:
                if self._nombre == TABLA:
                    cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(ESQUEMA)))
                    cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(ESQUEMA)))
                    for propia in PROPIAS:              # el esquema se borró: sus tablas propias vuelven, vacías (como un esquema limpio)
                        propia.reiniciar([])
                    cur.execute(sql.SQL("CREATE TABLE {}.{} (personas_id integer NOT NULL, sesiones_id integer NOT NULL, "
                                        "PRIMARY KEY (personas_id, sesiones_id))").format(sql.Identifier(ESQUEMA),
                                                                                         sql.Identifier(PUENTE_SESIONES)))
                    for p, s_ in PUENTE_INICIAL:
                        cur.execute(sql.SQL("INSERT INTO {}.{} (personas_id, sesiones_id) VALUES (%s, %s)").format(
                            sql.Identifier(ESQUEMA), sql.Identifier(PUENTE_SESIONES)), (p, s_))
                else:
                    cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(ESQUEMA)))
                    cur.execute(sql.SQL("DROP TABLE IF EXISTS {}.{}").format(sql.Identifier(ESQUEMA), sql.Identifier(self._nombre)))
                cur.execute(sql.SQL("CREATE TABLE {} (" + _BASE + "," + self._ddl + ")").format(self._tabla()))
                if self._nombre == TABLA:
                    cur.execute(VISTA_CREDITO)
                if self._nombre in CON_CLAVE_UNICA:
                    cur.execute(sql.SQL("CREATE UNIQUE INDEX ON {} (clave)").format(self._tabla()))
                cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
                            (ESQUEMA, self._nombre))
                filas_meta = cur.fetchall()
                self._columnas = {r[0] for r in filas_meta}
                self._tipos = {r[0]: r[1] for r in filas_meta}
            self._listo = True
            self._invalidar_base()
            for f in filas:
                self.append(f)

    def definir_inicial(self, fn):
        """La función que da las filas de partida si alguien usa la tabla sin pasar por un doble."""
        self._inicial = fn

    def _asegurar(self):
        if not self._listo:
            self.reiniciar(self._inicial() if callable(self._inicial) else (self._inicial or []))

    def olvidar(self):
        """Para la prueba que borra el esquema por su cuenta: la próxima vez se vuelve a crear (y con él, las tablas propias)."""
        self._listo = False
        for propia in PROPIAS:                  # el esquema se borró: las tablas propias también
            propia._listo = False
        self._invalidar_base()

    def _asegurar_columna(self, col, cur, valor=None):
        from psycopg import sql
        if col in self._columnas:
            return
        # Una columna que el doble no declara: un Checkbox (valor `true`/`false`) es booleano; lo demás, texto.
        tipo = self._tipos_nuevos.get(col, _TIPOS.get(col, "boolean" if isinstance(valor, bool) else "text"))
        cur.execute(sql.SQL("ALTER TABLE {} ADD COLUMN {} " + tipo).format(self._tabla(), sql.Identifier(col)))
        self._columnas.add(col)
        self._tipos[col] = "bigint" if tipo == "bigint" else tipo
        self._invalidar_base()

    def _valor_de(self, col, v):
        """Un valor como lo guarda NocoDB: en una columna que no es texto, «» es vacío (nulo)."""
        if v == "" and self._tipos.get(col, "text") not in ("text", "character varying"):
            return None
        return _valor(v)

    def _columna(self, titulo):
        if not isinstance(titulo, str) or not titulo:
            raise ValueError("nombre de columna no válido: %r" % (titulo,))
        return _TITULO_A_COLUMNA.get(titulo, titulo)

    # ---- escritura ----
    def append(self, fila):
        from psycopg import sql
        self._asegurar()
        datos = dict(fila)
        with self._candado:
            c = self._con()
            with c.cursor() as cur:
                pares = []
                for k, v in datos.items():
                    if k == "Id" and v is None:
                        continue
                    col = self._columna(k)
                    if col in _SISTEMA:
                        raise ValueError("columna de sistema no se siembra: " + k)
                    self._asegurar_columna(col, cur, v)
                    pares.append((col, self._valor_de(col, v)))
                if pares:
                    cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
                        self._tabla(), sql.SQL(", ").join(sql.Identifier(c_) for c_, _ in pares),
                        sql.SQL(", ").join(sql.Placeholder() for _ in pares)), tuple(v for _, v in pares))
                else:
                    cur.execute(sql.SQL("INSERT INTO {} DEFAULT VALUES RETURNING id").format(self._tabla()))
                nuevo = cur.fetchone()[0]
                if "Id" in datos and datos["Id"] is not None:
                    cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({}, 'id'), GREATEST((SELECT max(id) FROM {}), 1))").format(
                        sql.Literal("%s.%s" % (ESQUEMA, self._nombre)), self._tabla()))
            return FilaPG(self, self._leer_fila(nuevo))

    def _escribir_campo(self, id_fila, titulo, valor):
        from psycopg import sql
        with self._candado:
            c = self._con()
            with c.cursor() as cur:
                col = self._columna(titulo)
                self._asegurar_columna(col, cur)
                cur.execute(sql.SQL("UPDATE {} SET {} = %s WHERE id = %s").format(self._tabla(), sql.Identifier(col)),
                            (self._valor_de(col, valor), id_fila))

    def reemplazar(self, filas):
        from psycopg import sql
        with self._candado:
            if not self._listo:
                self.reiniciar([])
            else:
                with self._con().cursor() as cur:
                    cur.execute(sql.SQL("DELETE FROM {}").format(self._tabla()))
        for f in list(filas):
            self.append(f)

    # ---- lectura ----
    def _leer_fila(self, id_fila):
        from psycopg import sql
        c = self._con()
        cols = sorted(self._columnas - {"__nc_deleted", "nc_order", "nc_row_meta", "created_by", "updated_by"})
        with c.cursor() as cur:
            cur.execute(sql.SQL("SELECT {} FROM {} WHERE id = %s").format(
                sql.SQL(", ").join(sql.Identifier(x) for x in cols), self._tabla()), (id_fila,))
            fila = cur.fetchone()
        return {_COLUMNA_A_TITULO.get(x, x): _lectura(v) for x, v in zip(cols, fila)}

    def _filas(self):
        from psycopg import sql
        self._asegurar()
        with self._candado:
            c = self._con()
            cols = sorted(self._columnas - _SISTEMA)
            with c.cursor() as cur:
                cur.execute(sql.SQL("SELECT id, {} FROM {} WHERE __nc_deleted IS NOT TRUE ORDER BY id").format(
                    sql.SQL(", ").join(sql.Identifier(x) for x in cols), self._tabla()))
                filas = cur.fetchall()
        salida = []
        for fila in filas:
            id_fila = fila[0]
            todas = {_COLUMNA_A_TITULO.get(x, x): _lectura(v) for x, v in zip(cols, fila[1:])}
            salida.append(FilaPG(self, todas))
        return salida

    def __iter__(self):
        return iter(self._filas())

    def __len__(self):
        return len(self._filas())

    def __getitem__(self, i):
        filas = self._filas()
        if isinstance(i, slice):
            return filas[i]
        return filas[i]

    def __setitem__(self, i, valor):
        if isinstance(i, slice) and i == slice(None, None, None):
            self.reemplazar(valor)
            return
        raise TypeError("la tabla de prueba solo acepta [:] = lista")

    def extend(self, filas):
        for f in list(filas):
            self.append(f)

    def __deepcopy__(self, memo):
        return [copy.deepcopy(dict(f), memo) for f in self._filas()]

    def __eq__(self, otra):
        return list(self._filas()) == otra

    def __repr__(self):
        return "FichasPG(%d filas)" % len(self._filas())


def _lectura(v):
    if isinstance(v, datetime):
        # Como NocoDB (medido el 19-dic-2026: «9999-99-99 99:99:99+99:99», texto): `CreatedAt` y `UpdatedAt` salen así.
        return v.strftime("%Y-%m-%d %H:%M:%S") + "+00:00"
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


STORE = FichasPG()


def espiar_lecturas(doble):
    """Anota en el doble cada lectura de Personas que hace el código (`base.leer_personas_pg`) como el pedido GET que NocoDB recibía:
    misma ruta, misma consulta, mismo contador. Los datos siguen saliendo de Postgres por la puerta de producción; solo cambia que
    la traza de pedidos de la prueba sigue viendo la lectura. Se deshace al apagar el doble (`doble._al_parar`)."""
    import base
    if not hasattr(base, "leer_personas_pg"):      # código sin puerta de Postgres (la copia de la versión anterior): la lectura va por NocoDB
        return
    original = base.leer_personas_pg

    def espia(ruta, query):
        q = {k: str(v) for k, v in sorted((query or {}).items())}     # como llega por HTTP: todo texto
        # Las fichas se piden de una vez; las fotos de la App traen su página de 200 (el tamaño de página no es parte del contrato).
        if q.get("limit") == str(getattr(base, "_PG_FICHAS_DE_UNA_VEZ", None)):
            q["limit"] = "200"
        if hasattr(doble, "pedidos"):
            doble.pedidos.append({"metodo": "GET", "ruta": ruta, "query": q, "cuerpo": None})
        try:
            # `caidas_fila` (la caída de UNA fila por Id): la lectura de esa fila no contesta. Como la fila ya no sale del doble, la caída
            # se simula aquí: la misma lectura falla como falla Postgres (ErrorDeLecturaPg), y el resto de las lecturas sigue.
            if "GET" in getattr(doble, "caidas_fila", ()) and re.search(r"/records/\d+$", str(ruta or "")):
                raise base.ErrorDeLecturaPg("fila caída (simulada en la prueba)")
            salida = original(ruta, query)
            if hasattr(doble, "lecturas"):          # una lectura que contestó cuenta; una caída cuenta como caída (abajo)
                doble.lecturas += 1
            return salida
        except base.ErrorDeLecturaPg:
            if hasattr(doble, "caidas_servidas"):
                doble.caidas_servidas += 1
            raise
    base.leer_personas_pg = espia
    doble._al_parar.append(lambda: setattr(base, "leer_personas_pg", original))


T_PERSONAS = "mhh7qqeru2ez8q1"      # = doble_nocodb.T_PERSONAS (la constante de server.py)


# ---- Tablas propias de Personas (P3, `escrituras-directas`): cada una en su tabla de Postgres de prueba ----
# Con la forma de la lista de dicts, como `STORE`. Sus filas viven en la base que la prueba levanta; el código de producción las lee
# y escribe por `base.tabla_propia_pg`, no el doble.
PROPIAS = []                        # las tablas propias de esta prueba (al borrarse el esquema de `personas`, se olvidan)
PROPIAS_POR_ID = {}                 # id de NocoDB (el de la variable `NOCODB_T_...`) -> su tabla de Postgres de prueba
PROPIAS_POR_NOMBRE = {}             # nombre de la tabla de Postgres -> su tabla (la misma aunque el id de NocoDB cambie por escenario)
PROPIAS_ID_PRINCIPAL = {}           # nombre de la tabla de Postgres -> el primer id de NocoDB que se registró (el del doble)
PROPIAS_SEMILLA = {}                # nombre de la tabla de Postgres -> sus filas de partida (las que declara `doble_nocodb`), sin cambios


def semilla_propia(id_nocodb, filas):
    """Guarda las filas de partida de una tabla propia (por su id de NocoDB). Son lo que cada corrida vuelve a sembrar."""
    PROPIAS_SEMILLA[PROPIAS_POR_ID[id_nocodb]._nombre] = copy.deepcopy(list(filas))


def semilla_de(id_nocodb, valor):
    """Una copia de las filas de partida de la tabla `id_nocodb` para sembrar un doble. Si es propia, son sus filas de partida (no las
    vivas de Postgres, que pueden traer las de otra corrida); si no, una copia de `valor`."""
    if id_nocodb in PROPIAS_POR_ID and PROPIAS_POR_ID[id_nocodb]._nombre in PROPIAS_SEMILLA:
        return copy.deepcopy(PROPIAS_SEMILLA[PROPIAS_POR_ID[id_nocodb]._nombre])
    return copy.deepcopy(valor)
_TIPO_NOCODB_A_PG = {"Number": "bigint", "SingleLineText": "text", "LongText": "text", "DateTime": "timestamp"}


class TablaPropiaPG(FichasPG):
    """Una tabla propia de Personas en Postgres de prueba (`bandeja_personas`, `personas_quitadas`, ...)."""

    def __init__(self, nombre, ddl, tipos):
        FichasPG.__init__(self, nombre, ddl)
        self._tipos_nuevos = dict(tipos)

    def reemplazar(self, filas):
        """Como NocoDB al sembrar: la tabla vuelve a sus filas de partida y su numeración (la secuencia de `Id`) empieza de nuevo."""
        with self._candado:
            self.reiniciar(list(filas))
    def __repr__(self):
        return "TablaPropiaPG(%s, %d filas)" % (self._nombre, len(self._filas()))


def registrar_tabla_propia(id_nocodb, nombre, columnas_nocodb):
    """Una tabla propia con el id de NocoDB del doble. `columnas_nocodb` es el dict de tipos de NocoDB que declara el programa
    (`personas.BANDEJA_COLUMNAS` y compañía): de ahí salen el DDL y los tipos de Postgres, sin teclearlos aquí."""
    tipos = {c: _TIPO_NOCODB_A_PG[t] for c, t in columnas_nocodb.items()}
    ddl = ", ".join('"%s" %s' % (c, t) for c, t in tipos.items())
    store = TablaPropiaPG(nombre, ddl, tipos)
    PROPIAS.append(store)
    PROPIAS_POR_ID[id_nocodb] = store
    PROPIAS_POR_NOMBRE[nombre] = store
    PROPIAS_ID_PRINCIPAL.setdefault(nombre, id_nocodb)
    return store


ERROR_PROPIA_POR_HTTP = "tabla propia por NocoDB (debe ir por la puerta de Postgres)"


def es_ruta_de_tabla_propia(ruta):
    """Si la ruta de NocoDB es de una de las tablas propias registradas. Un pedido así que llega al doble es un atajo del código."""
    m = re.match(r"/api/v2/tables/([^/?]+)", str(ruta or ""))
    return bool(m) and m.group(1) in PROPIAS_POR_ID


def exigir_sin_propias_por_http(errores):
    """Al apagar un doble: si una tabla propia llegó por HTTP (y no por `base.tabla_propia_pg`), la prueba sale roja."""
    malas = [e for e in errores if str(e).startswith(ERROR_PROPIA_POR_HTTP)]
    if malas:
        raise AssertionError("%d pedido(s) de tablas propias fueron por NocoDB y no por Postgres: %s" % (len(malas), malas[0]))


def alias_tabla_propia(id_nocodb, nombre):
    """Otro id de NocoDB para la misma tabla propia (un escenario que pone su propio id en la variable). En Postgres es una sola tabla:
    lo que el escenario siembra con su id es lo que lee y escribe el programa con ese mismo id."""
    PROPIAS_POR_ID[id_nocodb] = PROPIAS_POR_NOMBRE[nombre]


def espiar_tablas_propias(doble):
    """Anota en el doble cada pedido a las tablas propias (`base.tabla_propia_pg`) como lo recibiría NocoDB: misma ruta, método, query y
    cuerpo. Antes de ejecutar, pregunta al doble qué hacer (`decidir_escritura`: normal, falla o miente), igual que el espía de los
    procesos (espia_proceso/). Los datos siguen en Postgres; la traza (`pedidos`) y los contadores quedan en el doble. Se deshace al apagar."""
    import base
    if not hasattr(base, "tabla_propia_pg"):      # código sin la puerta de Postgres (la copia del código de antes): sus propias van por NocoDB
        return
    original = base.tabla_propia_pg
    ids = dict(PROPIAS_ID_PRINCIPAL)                # tabla de Postgres -> el id de NocoDB del doble

    def espia(method, tabla, resto, body=None, query=None):
        verbo = str(method or "").strip().upper()
        ruta = "/api/v2/tables/%s%s" % (ids.get(tabla, tabla), resto)
        q = {k: str(v) for k, v in sorted((query or {}).items())}
        datos = {"metodo": verbo, "ruta": ruta, "query": q, "cuerpo": None if verbo == "GET" else body}
        if hasattr(doble, "pedidos"):
            doble.pedidos.append(dict(datos))
        accion = doble.decidir_escritura(datos).get("accion", "normal") if hasattr(doble, "decidir_escritura") else "normal"
        if accion == "falla":
            if verbo == "GET":
                if hasattr(doble, "caidas_servidas"):
                    doble.caidas_servidas += 1
                raise base.ErrorDeLecturaPg("falla a propósito (la base no contesta)")
            base._mi_pedido.escrituras = base.escrituras_mandadas_en_este_pedido() + 1     # la escritura salió y no contestó: cuenta
            raise base.ErrorDeNocodb(500, "doble: la base no contesta (a propósito)")
        if accion == "miente":
            return {"Id": (body or {}).get("Id")}
        try:
            salida = original(method, tabla, resto, body, query)
        except base.ErrorDeLecturaPg:
            if verbo == "GET" and hasattr(doble, "caidas_servidas"):
                doble.caidas_servidas += 1
            raise
        if verbo == "GET" and hasattr(doble, "lecturas"):
            doble.lecturas += 1
        return salida
    base.tabla_propia_pg = espia
    doble._al_parar.append(lambda: setattr(base, "tabla_propia_pg", original))


_ESPIA_FICHA = {"original": None, "doble": None}


def espiar_ficha_directa(doble):
    """P4b: anota en el doble el `PATCH` a la ficha que quitar, devolver y la unión mandan DIRECTO a Postgres
    (`base.escribir_columnas_de_ficha`), con la misma forma que el que mandaba NocoDB (ruta de la tabla de fichas, método, cuerpo).
    Así cada prueba que miraba `pedidos` o `escrituras` del doble sigue viendo la misma escritura. El dato se escribe de verdad en
    Postgres. Con una falla pedida por el doble (`caidas` con PATCH, o `decidir_escritura` «falla») no se escribe, la escritura cuenta
    como mandada y levanta un 500, igual que el doble de NocoDB. Un solo espía por proceso, que anota en el doble vigente: al apagar
    el doble deja de anotar (no se apila otro espía encima)."""
    import base
    if _ESPIA_FICHA["original"] is None:
        _ESPIA_FICHA["original"] = base.escribir_columnas_de_ficha

        def espia(cuerpo):
            doble_vigente = _ESPIA_FICHA["doble"]
            original = _ESPIA_FICHA["original"]
            if doble_vigente is None:
                return original(cuerpo)
            ruta = "/api/v2/tables/%s/records" % base.T_PERSONAS
            datos = {"metodo": "PATCH", "ruta": ruta, "query": {}, "cuerpo": copy.deepcopy(cuerpo)}
            if hasattr(doble_vigente, "pedidos"):
                doble_vigente.pedidos.append(dict(datos))
            accion = "normal"
            if "PATCH" in set(getattr(doble_vigente, "caidas", ())):
                accion = "falla"
            elif hasattr(doble_vigente, "decidir_escritura"):
                accion = doble_vigente.decidir_escritura(datos).get("accion", "normal")
            if accion == "falla":
                base._mi_pedido.escrituras = base.escrituras_mandadas_en_este_pedido() + 1     # salió y no contestó: cuenta
                raise base.ErrorDeNocodb(500, "doble: la base no contesta (a propósito)")
            salida = original(cuerpo)
            if hasattr(doble_vigente, "escrituras"):      # el doble de NocoDB anota solo las que contesta bien
                doble_vigente.escrituras.append(copy.deepcopy(cuerpo))
            return salida
        base.escribir_columnas_de_ficha = espia
    _ESPIA_FICHA["doble"] = doble
    doble._al_parar.append(lambda: _ESPIA_FICHA.update(doble=None) if _ESPIA_FICHA["doble"] is doble else None)


_ESPIA_PUERTA = {"original": None, "doble": None}


def espiar_puerta_de_fichas(doble):
    """P4c: anota en el doble el alta (POST) y la edición (PATCH) de la ficha que escribe la puerta (`personas._puerta_recibir`) con
    `base.escribir_ficha_de_puerta`. Antes iban a NocoDB por HTTP y el doble las recibía; ahora van a Postgres. La forma que ven las
    pruebas es la misma: ruta de la tabla de fichas, método y cuerpo, en `pedidos` y `escrituras`. El dato se escribe de verdad en
    Postgres de prueba. Con una falla pedida por el doble (`caidas` con el método, o `decidir_escritura` «falla») no se escribe, la
    escritura cuenta como mandada y levanta un 500, igual que el doble de NocoDB. Un solo espía por proceso (como `espiar_ficha_directa`)."""
    import base
    if _ESPIA_PUERTA["original"] is None:
        _ESPIA_PUERTA["original"] = base.escribir_ficha_de_puerta

        def espia(metodo, cuerpo):
            doble_vigente = _ESPIA_PUERTA["doble"]
            original = _ESPIA_PUERTA["original"]
            if doble_vigente is None:
                return original(metodo, cuerpo)
            verbo = str(metodo or "").strip().upper()
            ruta = "/api/v2/tables/%s/records" % base.T_PERSONAS
            datos = {"metodo": verbo, "ruta": ruta, "query": {}, "cuerpo": copy.deepcopy(cuerpo)}
            if hasattr(doble_vigente, "pedidos"):
                doble_vigente.pedidos.append(dict(datos))
            accion = "normal"
            if verbo in set(getattr(doble_vigente, "caidas", ())):
                accion = "falla"
            elif hasattr(doble_vigente, "decidir_escritura"):
                accion = doble_vigente.decidir_escritura(datos).get("accion", "normal")
            if accion == "falla":
                base._mi_pedido.escrituras = base.escrituras_mandadas_en_este_pedido() + 1     # salió y no contestó: cuenta
                raise base.ErrorDeNocodb(503, "Personas: no se pudo guardar en personas (falla simulada por la prueba)")
            salida = original(verbo, cuerpo)
            if hasattr(doble_vigente, "escrituras"):
                doble_vigente.escrituras.append(copy.deepcopy(cuerpo))
            return salida
        base.escribir_ficha_de_puerta = espia
    _ESPIA_PUERTA["doble"] = doble
    doble._al_parar.append(lambda: _ESPIA_PUERTA.update(doble=None) if _ESPIA_PUERTA["doble"] is doble else None)


class Tablas(dict):
    """Las tablas de un doble. La de `personas` es `STORE` (Postgres); las demás, listas de dicts. Asignar la de `personas` reemplaza
    sus filas en Postgres; copiar el dict da listas planas."""

    def __setitem__(self, clave, valor):
        # Asignar la propia tabla viva no cambia nada (si no, `reemplazar` vaciaría la tabla antes de leerla): se ignora.
        if clave == T_PERSONAS:
            if valor is not STORE:
                STORE.reemplazar(valor)
            dict.__setitem__(self, clave, STORE)
        elif clave in PROPIAS_POR_ID:
            if valor is not PROPIAS_POR_ID[clave]:
                PROPIAS_POR_ID[clave].reemplazar(valor)
            dict.__setitem__(self, clave, PROPIAS_POR_ID[clave])
        else:
            dict.__setitem__(self, clave, valor)

    def update(self, *args, **kwargs):
        for k, v in dict(*args, **kwargs).items():
            self[k] = v

    def __deepcopy__(self, memo):
        return {k: copy.deepcopy(v, memo) for k, v in self.items()}
