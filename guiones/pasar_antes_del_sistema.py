# -*- coding: utf-8 -*-
"""Pasa `Total_RD`, `Fechas_visita` y `Servicios` de la lista vieja `Maestro Clientes` a la ficha de Personas.

    python3 guiones/pasar_antes_del_sistema.py              solo enseña qué haría (conexión de solo lectura)
    python3 guiones/pasar_antes_del_sistema.py --escribir   crea las tres casillas si faltan y escribe, en UNA transacción

Usa `DATABASE_URL` (dueño de la tabla `personas`). Imprime solo cantidades, números de ficha y números de fila.

A qué ficha va cada fila: a la que tiene su número en `Maestro_id`; si ninguna, a la que tiene su teléfono (`telefono` o
`telefono_2`, con `personas.clave_telefono`). Si la ficha se unió a otra, a la que quedó. No crea fichas. Una fila sin ficha, con
dos fichas distintas o con una ficha quitada se lista y no se escribe. Correrlo otra vez no duplica: cada casilla se calcula entera
con todas las filas de la ficha, no se le suma a lo que hay. Si una ficha tiene algo que el cálculo perdería, no se escribe nada.
"""
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

import antes_del_sistema as A          # noqa: E402
import base                            # noqa: E402
import personas                        # noqa: E402

LISTA = "Maestro Clientes"
ORIGEN = {A.TOTAL: "Total_RD", A.FECHAS: "Fechas_visita", A.SERVICIOS: "Servicios"}


class NoSeEscribe(Exception):
    """Algo no cuadra: la transacción se deshace entera."""


def tabla(nombre):
    from psycopg import sql
    return sql.Identifier(base.PG_ESQUEMA, nombre)


def columnas_de(cur, nombre):
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
                (base.PG_ESQUEMA, nombre))
    return {r[0] for r in cur.fetchall()}


def filas(cur, nombre, columnas):
    from psycopg import sql
    cur.execute(sql.SQL("SELECT {} FROM {} WHERE __nc_deleted IS NOT TRUE ORDER BY id").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in columnas), tabla(nombre)))
    return [dict(zip(columnas, r)) for r in cur.fetchall()]


def planear(cur):
    """Lee las dos tablas y calcula. No escribe."""
    lista = filas(cur, LISTA, ["id", "Telefono"] + list(ORIGEN.values()))
    hay = [c for c in A.COLUMNAS if c in columnas_de(cur, "personas")]
    fichas = {f["id"]: f for f in filas(cur, "personas", ["id", "Maestro_id", "telefono", "telefono_2", "unida_a", "quitada_el"] + hay)}

    def final(i):
        vistas = set()
        while fichas[i]["unida_a"]:
            if i in vistas or fichas[i]["unida_a"] not in fichas:
                raise NoSeEscribe("la ficha %d dice estar unida a una que no se puede seguir" % i)
            vistas.add(i)
            i = fichas[i]["unida_a"]
        return i

    por_numero, por_telefono = {}, {}
    for f in fichas.values():
        if f["Maestro_id"] is not None:
            por_numero.setdefault(int(f["Maestro_id"]), set()).add(final(f["id"]))
        for col in ("telefono", "telefono_2"):
            clave = personas.clave_telefono(f[col])
            if clave:
                por_telefono.setdefault(clave, set()).add(final(f["id"]))

    plan = {"filas": len(lista), "destino": {}, "por_numero": 0, "por_telefono": 0, "sin_ficha": [], "varias": [], "quitada": [],
            "con_dato": {c: 0 for c in A.COLUMNAS}, "faltan_casillas": [c for c in A.COLUMNAS if c not in hay]}
    for r in lista:
        if not any(str(r[o] if r[o] is not None else "").strip() for o in ORIGEN.values()):
            continue
        candidatas, via = por_numero.get(r["id"]), "por_numero"
        if not candidatas:
            clave = personas.clave_telefono(r["Telefono"])
            candidatas, via = por_telefono.get(clave) if clave else None, "por_telefono"
        if not candidatas:
            plan["sin_ficha"].append(r["id"])
        elif len(candidatas) > 1:
            plan["varias"].append((r["id"], sorted(candidatas)))
        else:
            ficha = next(iter(candidatas))
            if str(fichas[ficha]["quitada_el"] or "").strip():
                plan["quitada"].append((r["id"], ficha))
                continue
            plan[via] += 1
            plan["destino"].setdefault(ficha, []).append(r)

    plan["nuevo"], plan["cambia"], plan["perderia"] = {}, {}, []
    for ficha, sus_filas in sorted(plan["destino"].items()):
        plan["nuevo"][ficha] = {c: A.juntar(c, [r[o] for r in sus_filas]) for c, o in ORIGEN.items()}
        for c, v in plan["nuevo"][ficha].items():
            actual = fichas[ficha].get(c)
            if v is not None:
                plan["con_dato"][c] += 1
            if not A.cabe_en(c, actual, v):
                plan["perderia"].append((ficha, c))
            elif not A.dice_lo_mismo(c, actual, v):
                plan["cambia"].setdefault(ficha, {})[c] = v
    plan["actual"] = {i: {c: fichas[i].get(c) for c in A.COLUMNAS} for i in plan["destino"]}
    return plan


def faltantes(plan):
    """`[(ficha, casilla)]` de lo que las filas dicen y la ficha NO tiene."""
    return [(f, c) for f, nuevo in plan["nuevo"].items() for c, v in nuevo.items() if not A.cabe_en(c, v, plan["actual"][f][c])]


def enseñar(plan):
    n = sum(len(v) for v in plan["destino"].values())
    print("filas en la lista vieja: %d" % plan["filas"])
    print("van a una ficha: %d filas (por su número: %d, por teléfono: %d) a %d fichas"
          % (n, plan["por_numero"], plan["por_telefono"], len(plan["destino"])))
    print("fichas que reciben más de una fila: %s" % (sorted(f for f, v in plan["destino"].items() if len(v) > 1) or "ninguna"))
    for c, o in ORIGEN.items():
        print("fichas con dato en %s (de %s): %d" % (c, o, plan["con_dato"][c]))
    print("casillas que faltan por crear: %s" % (", ".join(plan["faltan_casillas"]) or "ninguna"))
    print("fichas que cambian: %d" % len(plan["cambia"]))
    print("filas SIN ficha (no se crean): %d -> filas %s" % (len(plan["sin_ficha"]), plan["sin_ficha"]))
    print("filas con dos fichas distintas (no se escriben): %d -> %s" % (len(plan["varias"]), plan["varias"]))
    print("filas cuya ficha está quitada (no se escriben): %d -> %s" % (len(plan["quitada"]), plan["quitada"]))


def comparar(plan):
    """Lo que quedó contra lo que había en la lista: la suma de los totales, los días y los servicios."""
    lista_total = sum(A.numero(r[ORIGEN[A.TOTAL]]) or 0 for v in plan["destino"].values() for r in v)
    fichas_total = sum(A.numero(plan["actual"][f][A.TOTAL]) or 0 for f in plan["destino"])
    mal = faltantes(plan)
    print("comparación con la lista: la suma de los totales %s; casillas a las que les falta algo: %d"
          % ("es la misma" if lista_total == fichas_total else "NO es la misma", len(mal)))
    if mal or lista_total != fichas_total:
        print("  no cuadran: %s" % mal[:50])
        return False
    return True


def escribir(cur, plan):
    from psycopg import sql
    for c, (tipo, _) in A.COLUMNAS.items():
        cur.execute(sql.SQL("ALTER TABLE {} ADD COLUMN IF NOT EXISTS {} {}").format(tabla("personas"), sql.Identifier(c), sql.SQL(tipo)))
    for ficha, cambios in plan["cambia"].items():
        cur.execute(sql.SQL("UPDATE {} SET {} WHERE id = %s").format(
            tabla("personas"), sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cambios)),
            tuple(cambios.values()) + (ficha,))
        if cur.rowcount != 1:
            raise NoSeEscribe("la ficha %d no se escribió" % ficha)


def main(argv):
    import psycopg
    if argv not in ([], ["--escribir"]):
        print("uso: pasar_antes_del_sistema.py [--escribir]")
        return 2
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        print("falta DATABASE_URL")
        return 2
    if not argv:
        con = psycopg.connect(url, connect_timeout=10, options="-c default_transaction_read_only=on")
        try:
            with con.cursor() as cur:
                if "id" not in columnas_de(cur, LISTA):
                    print("la tabla vieja ya no existe: no hay nada que pasar")
                    return 0
                plan = planear(cur)
        finally:
            con.close()
        enseñar(plan)
        if plan["perderia"]:
            print("NO se escribiría: %d casillas tienen algo que se perdería -> %s" % (len(plan["perderia"]), plan["perderia"][:50]))
            return 1
        print("No se escribió nada. Para escribir: --escribir")
        return 0

    con = psycopg.connect(url, connect_timeout=10)
    mandado = False
    try:
        try:
            with con.cursor() as cur:
                cur.execute("SET LOCAL lock_timeout = '10s'")
                if "id" not in columnas_de(cur, LISTA):
                    print("la tabla vieja ya no existe: no hay nada que pasar")
                    return 0
                # Nadie toca las fichas mientras se calcula y se escribe (son segundos). Con el candado entero desde el principio no
                # hay que subirlo a la mitad para crear las casillas.
                cur.execute(psycopg.sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(tabla("personas")))
                plan = planear(cur)
                enseñar(plan)
                if plan["perderia"]:
                    raise NoSeEscribe("%d casillas tienen algo que se perdería: %s" % (len(plan["perderia"]), plan["perderia"][:50]))
                escribir(cur, plan)
                despues = planear(cur)
                if despues["cambia"] or despues["perderia"] or not comparar(despues):
                    raise NoSeEscribe("lo releído no cuadra con la lista")
            mandado = True
            con.commit()
        except (NoSeEscribe, ValueError) as e:
            con.rollback()
            print("NO se escribió nada: %s" % e)
            return 1
        except psycopg.Error as e:
            if mandado:
                print("NO SE SABE si quedó escrito (%s al confirmar). Córrelo sin --escribir: si «fichas que cambian» es 0, quedó."
                      % type(e).__name__)
            else:
                print("NO se escribió nada: la base falló (%s)" % type(e).__name__)
            return 1
    finally:
        con.close()
    print("ESCRITO: %d fichas cambiadas." % len(plan["cambia"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
