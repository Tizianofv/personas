# -*- coding: utf-8 -*-
"""Pasa a la ficha de Personas lo que la lista vieja `Maestro Clientes` sabe y la ficha no tiene.

    python3 guiones/pasar_antes_del_sistema.py              solo enseña qué haría (conexión de solo lectura)
    python3 guiones/pasar_antes_del_sistema.py --escribir   crea las casillas que falten y escribe, en UNA transacción

Usa `DATABASE_URL` (dueño de la tabla `personas`). Imprime solo cantidades, números de ficha y números de fila.

A qué ficha va cada fila: a la que tiene su número en `Maestro_id`; si ninguna, a la que tiene su teléfono (`telefono` o
`telefono_2`, con `personas.clave_telefono`). Si la ficha se unió a otra, a la que quedó. No crea fichas. Una fila sin ficha, con
dos fichas distintas o con una ficha quitada se lista y no se escribe. Correrlo otra vez no duplica: los totales, las fechas y los
servicios se calculan enteros con todas las filas de la ficha, no se le suman a lo que hay, y los renglones de «otros datos» se juntan
sin repetir con los que ya estén. Si una ficha tiene algo que el cálculo perdería, no se escribe nada.

La ficha manda: ninguna de sus casillas de siempre se toca. Cada dato de cada fila cae en uno de estos (se cuentan por columna):
  ya en la ficha   la ficha dice lo mismo, o lo dice dentro de un texto más largo
  copia/relleno    sale de otro dato de la misma fila que sí queda (`RELLENO`, abajo)
  pasa             queda en una casilla de antes del sistema
Una columna de la lista que este guion no conozca detiene todo: no se decide a ciegas que no hace falta.
"""
import os
import re
import sys
import unicodedata

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

import antes_del_sistema as A          # noqa: E402
import base                            # noqa: E402
import personas                        # noqa: E402

LISTA = "Maestro Clientes"
ORIGEN = {A.TOTAL: "Total_RD", A.HOJAS: "Total_real_hojas", A.FECHAS: "Fechas_visita", A.SERVICIOS: "Servicios"}
# Lo que va como renglón a `antes_otros`, en el orden en que se leen las columnas: (columna de la lista, etiqueta, casillas de la ficha
# con las que se compara).
OTROS = (
    ("Cliente", "Nombre en la lista", ("nombre", "nombre_whatsapp")),
    ("Telefono", "Teléfono", ("telefono", "telefono_2")),
    ("Correos", "Correos", ("email", "email_2")),
    ("Instagram", "Instagram", ("instagram",)),
    ("Cumpleanos", "Cumpleaños", ("Cumpleanos",)),
    ("Cumpleanos_cf6lsetywmhapch_backup_v0328w", "Cumpleaños (copia)", ("Cumpleanos", "Cumpleanos_ca17mkpi82kc5er_backup_miwv1b")),
    ("Estado", "Estado", ()),
    ("Tipo", "Tipo", ()),
    ("Proyecto", "Proyecto", ()),
    ("Instrumento", "Instrumento", ("instrumento",)),
    ("Genero_musica", "Género", ("genero",)),
    ("Musicos", "Músicos", ()),
    ("Instrumentacion", "Instrumentación", ()),
    ("Equipamiento_extra", "Equipamiento extra", ()),
    ("Adicionales", "Adicionales", ()),
    ("Sala_preferida", "Sala preferida", ("Sala_preferida",)),
    ("Frecuencia", "Frecuencia", ()),
    ("Duracion_tipica", "Duración típica", ()),
    ("Horarios", "Horarios", ()),
    ("Comportamiento_reserva", "Comportamiento de reserva", ("Comportamiento_reserva",)),
    ("Preferencias_operativas", "Preferencias operativas", ("Preferencias_operativas",)),
    ("Sensibilidad_precio", "Sensibilidad al precio", ("Sensibilidad_precio",)),
    ("Riesgo_noshow", "Riesgo de no-show", ("Riesgo_noshow",)),
    ("Visitas", "Visitas", ("Visitas",)),
    ("Primera_visita", "Primera visita", ()),
    ("Ultima_visita", "Última visita", ("Ultima_visita",)),
    ("Sesiones_hojas", "Sesiones según las hojas", ("notas",)),
    ("Monto_tipico", "Monto típico", ("Monto_tipico",)),
    ("Deposito_tipico", "Depósito típico", ()),
    ("Forma_pago", "Forma de pago", ("Forma_pago",)),
    ("Banco", "Banco", ()),
    ("Consumo", "Consumo", ("Consumo",)),
    ("Tono", "Tono", ("Tono",)),
    ("Clave", "Clave", ("Clave",)),
    ("Proximo_paso", "Próximo paso", ()),
    ("Resumen", "Resumen", ("Resumen",)),
    ("Fuentes", "Fuentes", ("Fuentes",)),
    ("Agendo", "Agendó", ("Agendo",)),
    ("Notas", "Notas", ("notas",)),
    ("Revisar", "Por revisar", ("notas",)),
)
# Columnas de la tabla que no son datos del cliente: quedan solo en la copia que hace `borrar_maestro_clientes.py`.
SISTEMA = ("id", "created_at", "updated_at", "created_by", "updated_by", "nc_order", "__nc_deleted", "nc_row_meta")
DATOS = tuple(ORIGEN.values()) + tuple(c for c, _, _ in OTROS)
FICHA_COMPARA = tuple(sorted({f for _, _, fs in OTROS for f in fs}))
_VISITAS = re.compile(r"(\d+) visitas?(?:\(s\))?\.?", re.IGNORECASE)
_RESUMEN = re.compile(r"(\d+) visita(?:\(s\)|s)?(?: \((\d{4}-\d\d-\d\d) a (\d{4}-\d\d-\d\d)\))?(?:, Sala ([PR])(?: ppal)?)?\.?")
_SIN_CORREO = ("sin correo", "sin correo (identidad debil)")
RELLENO = "copia/relleno"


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


def texto(v):
    return "" if v is None else str(v).strip()


def llano(v):
    """Para comparar: sin mayúsculas, sin tildes (la ñ se queda), sin espacios de más y sin punto final."""
    t = unicodedata.normalize("NFD", texto(v)).replace("\u0301", "").replace("\u0308", "")
    return " ".join(unicodedata.normalize("NFC", t).casefold().split()).rstrip(" .")


def dentro(trozo, textos):
    """¿`trozo` (ya en llano) es uno de `textos` o está entero dentro de uno, sin partir palabras ni números?"""
    patron = re.compile(r"(?<!\w)" + re.escape(trozo) + r"(?!\w)")
    return any(trozo == t or patron.search(t) for t in textos)


def dato(columna, fila, ficha, casillas):
    """`(qué es, valor que pasa)` de una celda con algo: «ficha», `RELLENO` o «pasa»."""
    v = texto(fila[columna])
    suyos = [llano(ficha.get(c)) for c in casillas if texto(ficha.get(c))]
    dias = sorted(A.fechas_de(fila["Fechas_visita"])[0])
    if not llano(v):
        return RELLENO, None
    if columna == "Telefono":
        clave = personas.clave_telefono(v)
        if clave and clave in {personas.clave_telefono(ficha.get(c)) for c in casillas}:
            return "ficha", None
        return ("ficha", None) if llano(v) in suyos else ("pasa", v)
    if columna == "Cliente":
        clave = personas.clave_telefono(v)
        if clave and not any(x.isalpha() for x in v) and clave in {personas.clave_telefono(ficha.get(c)) for c in ("telefono", "telefono_2")}:
            return RELLENO, None
    if columna == "Correos":
        partes = [p for p in re.split(r"[,;/\s|]+", v) if p]
        if partes and all("@" in p for p in partes):
            faltan = [p for p in partes if llano(p) not in suyos]
            return ("pasa", ", ".join(faltan)) if faltan else ("ficha", None)
    if columna == "Instagram":
        return ("ficha", None) if llano(v).lstrip("@") in [s.lstrip("@") for s in suyos] else ("pasa", v)
    if columna == "Fuentes":
        tiene = {llano(x) for s in suyos for x in s.split(",")}
        return ("ficha", None) if {llano(x) for x in v.split(",") if llano(x)} <= tiene else ("pasa", v)
    if columna in ("Notas", "Revisar"):
        partes = [p.strip() for p in v.split("||") if llano(p)]
        sin_relleno = [p for p in partes if not (columna == "Revisar" and llano(p) in _SIN_CORREO and not texto(fila["Correos"]))]
        faltan = [p for p in sin_relleno if not dentro(llano(p), suyos)]
        if faltan:
            return "pasa", " || ".join(faltan)
        return ("ficha" if sin_relleno else RELLENO), None
    if columna in ("Visitas", "Ultima_visita", "Cumpleanos", "Cumpleanos_cf6lsetywmhapch_backup_v0328w"):
        if llano(v) in suyos:
            return "ficha", None
        if columna == "Visitas" and dias and v == str(len(dias)):
            return RELLENO, None
        if columna == "Ultima_visita" and dias and v == dias[-1]:
            return RELLENO, None
        return "pasa", v
    if columna == "Primera_visita":
        return (RELLENO, None) if dias and v == dias[0] else ("pasa", v)
    if columna == "Sesiones_hojas":
        return ("ficha", None) if any(re.search(r"(?<!\d)%s ses\b" % re.escape(v), s) for s in suyos) else ("pasa", v)
    if columna in ("Estado", "Frecuencia"):
        m = _VISITAS.fullmatch(v)
        return (RELLENO, None) if m and texto(fila["Visitas"]) == m[1] else ("pasa", v)
    if suyos and dentro(llano(v), suyos):
        return "ficha", None
    if columna == "Resumen":
        m = _RESUMEN.fullmatch(v)
        if (m and texto(fila["Visitas"]) == m[1] and (not m[2] or (dias and (m[2], m[3]) == (dias[0], dias[-1])))
                and (not m[4] or texto(fila["Sala_preferida"]).startswith("Sala " + m[4]))):
            return RELLENO, None
    return "pasa", v


def estado_de_tabla(cur, nombre):
    """«no_existe», «sin_permiso» (está, pero esta llave no la puede leer) o «ok». No se pregunta por `information_schema`, que
    esconde lo que la llave no alcanza a ver y lo haría pasar por borrado."""
    cur.execute("SELECT has_schema_privilege(n.oid, 'USAGE') AND has_table_privilege(c.oid, 'SELECT') FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND c.relname = %s", (base.PG_ESQUEMA, nombre))
    r = cur.fetchone()
    return "no_existe" if r is None else "ok" if r[0] else "sin_permiso"


SIN_PERMISO = ("la llave no alcanza: la tabla «%s» existe, pero el usuario de DATABASE_URL no la puede leer. "
               "Córrelo con la llave del dueño.")


def planear(cur):
    """Lee las dos tablas y calcula. No escribe."""
    for nombre in (LISTA, "personas"):
        if estado_de_tabla(cur, nombre) == "sin_permiso":
            raise NoSeEscribe(SIN_PERMISO % nombre)
    columnas = columnas_de(cur, LISTA)
    desconocidas = sorted(columnas - set(DATOS) - set(SISTEMA))
    faltan_en_la_lista = sorted(set(DATOS) - columnas)
    if desconocidas or faltan_en_la_lista:
        raise NoSeEscribe("la lista vieja no tiene las columnas que este guion conoce (de más: %s; de menos: %s)"
                          % (desconocidas, faltan_en_la_lista))
    lista = filas(cur, LISTA, ["id"] + list(DATOS))
    hay = [c for c in A.COLUMNAS if c in columnas_de(cur, "personas")]
    pedir = ["id", "Maestro_id", "telefono", "telefono_2", "unida_a", "quitada_el"] + hay
    fichas = {f["id"]: f for f in filas(cur, "personas", pedir + [c for c in FICHA_COMPARA if c not in pedir])}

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
            "con_dato": {c: 0 for c in A.COLUMNAS}, "faltan_casillas": [c for c in A.COLUMNAS if c not in hay],
            "columnas": {c: {"pasa": 0, "ficha": 0, RELLENO: 0, "sin_ficha": 0} for c in DATOS}, "tiene": {}}
    for r in lista:
        llenas = [c for c in DATOS if texto(r[c])]
        if not llenas:
            continue
        candidatas, via = por_numero.get(r["id"]), "por_numero"
        if not candidatas:
            clave = personas.clave_telefono(r["Telefono"])
            candidatas, via = por_telefono.get(clave) if clave else None, "por_telefono"
        if not candidatas or len(candidatas) > 1 or texto(fichas[next(iter(candidatas))]["quitada_el"]):
            plan["tiene"][r["id"]] = llenas
            for c in llenas:
                plan["columnas"][c]["sin_ficha"] += 1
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
        renglones = []
        for r in sus_filas:
            for c in ORIGEN.values():
                if texto(r[c]):
                    plan["columnas"][c]["pasa"] += 1
            for c, etiqueta, casillas in OTROS:
                if not texto(r[c]):
                    continue
                que, valor = dato(c, r, fichas[ficha], casillas)
                plan["columnas"][c][que] += 1
                if que == "pasa":
                    renglones.append(A.renglon(etiqueta, valor))
        plan["nuevo"][ficha] = {c: A.juntar(c, [r[o] for r in sus_filas]) for c, o in ORIGEN.items()}
        plan["nuevo"][ficha][A.OTROS] = A.juntar(A.OTROS, renglones + [fichas[ficha].get(A.OTROS)])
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
    for c in A.COLUMNAS:
        print("fichas con dato en %s: %d" % (c, plan["con_dato"][c]))
    print("por columna de la lista (celdas con algo): pasa / ya en la ficha / copia o relleno / en filas sin ficha")
    for c, n in plan["columnas"].items():
        print("  %s: %d / %d / %d / %d" % (c, n["pasa"], n["ficha"], n[RELLENO], n["sin_ficha"]))
    print("casillas que faltan por crear: %s" % (", ".join(plan["faltan_casillas"]) or "ninguna"))
    print("fichas que cambian: %d" % len(plan["cambia"]))
    for c in A.COLUMNAS:
        print("  cambian en %s: %d" % (c, sum(1 for x in plan["cambia"].values() if c in x)))
    print("filas SIN ficha (no se crean): %d -> filas %s" % (len(plan["sin_ficha"]), plan["sin_ficha"]))
    print("filas con dos fichas distintas (no se escriben): %d -> %s" % (len(plan["varias"]), plan["varias"]))
    print("filas cuya ficha está quitada (no se escriben): %d -> %s" % (len(plan["quitada"]), plan["quitada"]))
    for i, llenas in sorted(plan["tiene"].items()):
        print("  la fila %d, que no pasa, tiene: %s" % (i, ", ".join(llenas)))


def comparar(plan):
    """Lo que quedó contra lo que había en la lista: la suma de los totales, los días y los servicios."""
    lista_total, fichas_total = (
        [sum(A.numero(r[ORIGEN[c]]) or 0 for v in plan["destino"].values() for r in v) for c in A.NUMEROS],
        [sum(A.numero(plan["actual"][f][c]) or 0 for f in plan["destino"]) for c in A.NUMEROS])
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
                if estado_de_tabla(cur, LISTA) == "no_existe":
                    print("la tabla vieja ya no existe: no hay nada que pasar")
                    return 0
                plan = planear(cur)
        except (NoSeEscribe, ValueError) as e:
            print("NO se pudo calcular: %s" % e)
            return 1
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
                estado = estado_de_tabla(cur, LISTA)
                if estado == "no_existe":
                    print("la tabla vieja ya no existe: no hay nada que pasar")
                    return 0
                if estado == "sin_permiso":
                    raise NoSeEscribe(SIN_PERMISO % LISTA)
                if estado_de_tabla(cur, "personas") == "sin_permiso":
                    raise NoSeEscribe(SIN_PERMISO % "personas")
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
        except psycopg.errors.InsufficientPrivilege:
            print("NO se escribió nada: la llave no alcanza para escribir en las fichas. Córrelo con la llave del dueño.")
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
