# -*- coding: utf-8 -*-
"""Postgres de prueba para las pruebas de Personas (mudanza de NocoDB a Postgres, `disenos/cerrar-nocodb`).

Qué hace:
  * Un solo cluster de Postgres por corrida (el primero que lo pide), en su propia carpeta temporal y en su propio puerto. Se apaga
    solo al salir del proceso (`pg_ctl stop`). Si `PERSONAS_PG_PRUEBA_URL` está puesta, usa ese Postgres en vez de levantar uno.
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
 unida_a bigint, "Posible_proveedor" text, "Precio_referencia" numeric, quitada_el text, equipo_miembro boolean,
 equipo_perfiles text, equipo_chat text, equipo_activo boolean, igsid text
"""
_BASE = ("id serial PRIMARY KEY, created_at timestamp, updated_at timestamp, created_by varchar, updated_by varchar, "
         "nc_order numeric, __nc_deleted boolean, nc_row_meta jsonb")
_TIPOS = {"credito": "numeric", "unida_a": "bigint", "Visitas": "bigint", "Ultima_visita": "date", "Maestro_id": "bigint",
          "Precio_referencia": "numeric", "equipo_miembro": "boolean", "equipo_activo": "boolean"}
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
        subprocess.run([os.path.join(bindir, "pg_ctl"), "-D", d, "-o", "-p %d -h 127.0.0.1 -k %s" % (puerto, d),
                        "-l", os.path.join(d, "log.txt"), "-w", "-t", "90", "start"],
                       env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=180)
    except (subprocess.SubprocessError, OSError) as e:
        _estado["motivo"] = "no se pudo levantar el Postgres de prueba (%s)" % type(e).__name__
        _parar()
        return
    _estado["url"] = "postgresql://postgres@127.0.0.1:%d/postgres?connect_timeout=10" % puerto


def url():
    """La URL del Postgres de prueba de esta corrida, o None si no hay (ver `motivo()`). NO toca DATABASE_URL: quien arma el
    entorno de un proceso (un doble, `con_url`) decide si la base es esta o una caída; si no, cada llamada pisaba la caída."""
    with _candado:
        if _estado["url"] is None and _estado["motivo"] is None:
            _arrancar()
        return _estado["url"]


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
    if _espia["url"]:
        salida["PERSONAS_ESPIA_URL"] = _espia["url"]
        salida["PYTHONPATH"] = ESPIA_DIR
        if _espia.get("caida_fila"):
            salida["PERSONAS_ESPIA_CAIDA_FILA"] = "1"
    return salida


def _conexion(u):
    import psycopg
    return psycopg.connect(u, autocommit=True, connect_timeout=10)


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


class FichasPG:
    """La tabla `personas` de prueba, con la forma de una lista de dicts (la que usan los dobles y sus pruebas)."""

    def __init__(self):
        self._candado = threading.RLock()
        self._conn = None
        self._conn_url = None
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
        if self._conn is None or self._conn_url != u or self._conn.closed:
            self._conn = _conexion(u)
            self._conn_url = u
        return self._conn

    def _tabla(self):
        from psycopg import sql
        return sql.SQL("{}.{}").format(sql.Identifier(ESQUEMA), sql.Identifier(TABLA))

    def _invalidar_base(self):
        import base
        if hasattr(base, "_pg_meta"):          # código sin puerta de Postgres (la copia de la versión anterior): nada que borrar
            base._pg_meta["columnas"] = None
            base._pg_hilo.conn = None

    def reiniciar(self, filas):
        """Esquema limpio: borra la tabla de prueba, la crea con las columnas de partida y pone `filas`."""
        from psycopg import sql
        with self._candado:
            c = self._con()
            with c.cursor() as cur:
                cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(ESQUEMA)))
                cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(ESQUEMA)))
                cur.execute(sql.SQL("CREATE TABLE {} (" + _BASE + "," + DDL_COLUMNAS + ")").format(self._tabla()))
                cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
                            (ESQUEMA, TABLA))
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
        """Para la prueba que borra el esquema por su cuenta: la próxima vez se vuelve a crear."""
        self._listo = False
        self._invalidar_base()

    def _asegurar_columna(self, col, cur):
        from psycopg import sql
        if col in self._columnas:
            return
        tipo = _TIPOS.get(col, "text")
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
                    self._asegurar_columna(col, cur)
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
                        sql.Literal("%s.%s" % (ESQUEMA, TABLA)), self._tabla()))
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


class Tablas(dict):
    """Las tablas de un doble. La de `personas` es `STORE` (Postgres); las demás, listas de dicts. Asignar la de `personas` reemplaza
    sus filas en Postgres; copiar el dict da listas planas."""

    def __setitem__(self, clave, valor):
        if clave == T_PERSONAS:
            STORE.reemplazar(valor)
            dict.__setitem__(self, clave, STORE)
        else:
            dict.__setitem__(self, clave, valor)

    def update(self, *args, **kwargs):
        for k, v in dict(*args, **kwargs).items():
            self[k] = v

    def __deepcopy__(self, memo):
        return {k: copy.deepcopy(v, memo) for k, v in self.items()}
