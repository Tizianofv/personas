# -*- coding: utf-8 -*-
"""Guarda la tabla vieja `Maestro Clientes` entera en un archivo y la borra. Se corre DESPUÉS de `pasar_antes_del_sistema.py --escribir`.

    python3 guiones/borrar_maestro_clientes.py              solo comprueba (conexión de solo lectura): no escribe archivo ni borra
    python3 guiones/borrar_maestro_clientes.py --borrar     guarda la copia, la comprueba y borra la tabla, en UNA transacción

Opciones: `--filas N` (cuántas filas tiene que tener; 561), `--archivo CARPETA` (dónde queda la copia) y `--solo-en-la-copia 1,2,3`:
las filas que no tienen ficha a la que pasar y que se acepta que queden solo en la copia; tienen que ser exactamente esas.
No borra si la tabla no tiene esas filas, si la copia releída del disco no es igual a la tabla, si a alguna ficha le falta algo de
lo que la lista dice de ella o si queda una fila sin pasar que no esté nombrada en `--solo-en-la-copia`. Usa `DATABASE_URL` (dueño
de la tabla vieja).
"""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "guiones"))

import pasar_antes_del_sistema as P    # noqa: E402

CARPETA = "/Users/controlroom/Documents/IA CDS/archivo/2026-12-25-tablas-viejas"
ARCHIVO = "Maestro_Clientes.json"
FILAS = 561


class NoSeBorra(Exception):
    pass


def leer_tabla(cur):
    """Todas las filas y todas las columnas (también las borradas a lo NocoDB), como texto JSON de Postgres."""
    from psycopg import sql
    cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
                "ORDER BY ordinal_position", (P.base.PG_ESQUEMA, P.LISTA))
    columnas = [list(r) for r in cur.fetchall()]
    cur.execute(sql.SQL("SELECT to_jsonb(t)::text FROM {} t ORDER BY id").format(P.tabla(P.LISTA)))
    return {"tabla": P.base.PG_ESQUEMA + "." + P.LISTA, "columnas": columnas, "filas": [json.loads(r[0]) for r in cur.fetchall()]}


def leer_copia(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def guardar(contenido, carpeta):
    """Escribe la copia con permisos 600 y la deja en su nombre solo cuando está entera. No pisa una copia distinta que ya esté."""
    os.makedirs(carpeta, mode=0o700, exist_ok=True)
    ruta, n = os.path.join(carpeta, ARCHIVO), 1
    while os.path.exists(ruta) and leer_copia(ruta) != contenido:
        n += 1
        ruta = os.path.join(carpeta, "%d-%s" % (n, ARCHIVO))
    if not os.path.exists(ruta):
        parcial = ruta + ".parcial"
        if os.path.exists(parcial):
            os.remove(parcial)          # lo dejó una corrida cortada a la mitad
        fd = os.open(parcial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(contenido, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(parcial, ruta)
    os.chmod(ruta, 0o600)
    d = os.open(carpeta, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)
    if leer_copia(ruta) != contenido:
        raise NoSeBorra("la copia releída del disco no es igual a la tabla")
    return ruta


def comprobar(cur, contenido, filas, solo_en_la_copia):
    if len(contenido["filas"]) != filas:
        raise NoSeBorra("la tabla tiene %d filas y se esperaban %d" % (len(contenido["filas"]), filas))
    plan = P.planear(cur)
    if plan["faltan_casillas"]:
        raise NoSeBorra("las casillas no existen: no se ha pasado nada")
    mal = P.faltantes(plan)
    if mal:
        raise NoSeBorra("a %d casillas de fichas les falta lo de la lista (corre pasar_antes_del_sistema.py): %s" % (len(mal), mal[:50]))
    sin_pasar = sorted(plan["sin_ficha"] + [f for f, _ in plan["varias"]] + [f for f, _ in plan["quitada"]])
    if sin_pasar != sorted(solo_en_la_copia):
        raise NoSeBorra("quedan %d filas sin pasar a ninguna ficha: %s. Si se acepta que queden solo en la copia: --solo-en-la-copia %s"
                        % (len(sin_pasar), sin_pasar, ",".join(map(str, sin_pasar)) or "(ninguna: quita la opción)"))
    print("lo pasado llegó: %d fichas; quedan solo en la copia las filas %s" % (len(plan["destino"]), sin_pasar))


def opciones(argv):
    borrar, filas, carpeta, solo = False, FILAS, CARPETA, []
    resto = list(argv)
    while resto:
        a = resto.pop(0)
        if a == "--borrar":
            borrar = True
        elif a == "--filas" and resto:
            filas = int(resto.pop(0))
        elif a == "--archivo" and resto:
            carpeta = resto.pop(0)
        elif a == "--solo-en-la-copia" and resto:
            solo = [int(x) for x in resto.pop(0).split(",")]
        else:
            raise ValueError(a)
    return borrar, filas, carpeta, solo


def main(argv):
    import psycopg
    try:
        borrar, filas, carpeta, solo = opciones(argv)
    except ValueError:
        print("uso: borrar_maestro_clientes.py [--borrar] [--filas N] [--archivo CARPETA] [--solo-en-la-copia 1,2]")
        return 2
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        print("falta DATABASE_URL")
        return 2
    con = psycopg.connect(url, connect_timeout=10, **({} if borrar else {"options": "-c default_transaction_read_only=on"}))
    mandado = False
    try:
        try:
            with con.cursor() as cur:
                cur.execute("SET LOCAL lock_timeout = '10s'")
                estado = P.estado_de_tabla(cur, P.LISTA)
                if estado == "sin_permiso":
                    raise NoSeBorra(P.SIN_PERMISO % P.LISTA)
                if estado == "no_existe":
                    copia = leer_copia(os.path.join(carpeta, ARCHIVO))
                    print("la tabla vieja ya no existe; copia en %s: %s" % (
                        carpeta, "%d filas" % len(copia["filas"]) if copia else "NO ESTÁ ahí"))
                    return 0 if copia else 1
                if borrar:
                    cur.execute(psycopg.sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(P.tabla(P.LISTA)))
                    cur.execute(psycopg.sql.SQL("LOCK TABLE {} IN SHARE MODE").format(P.tabla("personas")))
                contenido = leer_tabla(cur)
                comprobar(cur, contenido, filas, solo)
                if not borrar:
                    print("No se guardó ni se borró nada. Para hacerlo: --borrar")
                    return 0
                ruta = guardar(contenido, carpeta)
                print("copia guardada y releída: %d filas en %s" % (len(contenido["filas"]), ruta))
                cur.execute(psycopg.sql.SQL("DROP TABLE {}").format(P.tabla(P.LISTA)))
            mandado = True
            con.commit()
        except (NoSeBorra, P.NoSeEscribe, ValueError, OSError) as e:
            con.rollback()
            print("NO se borró la tabla: %s" % e)
            return 1
        except psycopg.errors.InsufficientPrivilege:
            print("NO se borró la tabla: la llave no alcanza. Córrelo con la llave del dueño.")
            return 1
        except psycopg.Error as e:
            if mandado:
                print("NO SE SABE si la tabla quedó borrada (%s al confirmar). Córrelo sin --borrar para verlo." % type(e).__name__)
            else:
                print("NO se borró la tabla: la base falló (%s)" % type(e).__name__)
            return 1
    finally:
        con.close()
    print("BORRADA la tabla vieja.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
