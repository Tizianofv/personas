# -*- coding: utf-8 -*-
"""SOLO LECTURA. Para cada ficha con pagos, compara los pagos que da NocoDB (lo que Personas leía) con los que da la puerta de Caja
(lo que Personas lee ahora). No escribe nada en ningún lado. Imprime solo cuentas y, de las fichas que no cuadran, su número y cuántos
pagos hay de más en cada lado: ni nombres ni montos ni números de pago.

Variables (por nombre): DATABASE_URL, NOCODB_BASE, NOCODB_TOKEN, CAJA_URL, PERSONAS_CAJA_LLAVE.

    python3 -B tools/comparar_pagos_caja.py

Las fichas salen de dos listas juntas: las de la tabla puente (`_nc_m2m_pagos_personas`, en Postgres) y las que NocoDB lista con pagos.
Sale con 0 si todo se leyó y cuadra; 1 si algo no cuadra o no se pudo leer.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import base  # noqa: E402
import pagos_caja  # noqa: E402
import personas  # noqa: E402

PUENTE = "_nc_m2m_pagos_personas"
HILOS = 6


def _fichas_del_puente():
    with base._pg_conexion().cursor() as cur:          # la conexión de base.py es de solo lectura
        cur.execute('SELECT DISTINCT personas_id FROM "%s"."%s"' % (base.PG_ESQUEMA, PUENTE))
        return {int(r[0]) for r in cur.fetchall()}


def _fichas_de_nocodb():
    fichas, desde = set(), 0
    while True:
        r = base._nc_directo("GET", "/api/v2/tables/%s/records" % base.T_PERSONAS,
                             query={"fields": "Id,pagos", "limit": 200, "offset": desde})
        lista = r["list"]
        for f in lista:
            v = f.get("pagos")
            if (isinstance(v, int) and v > 0) or (isinstance(v, (list, dict)) and v):
                fichas.add(int(f["Id"]))
        if not lista or r.get("pageInfo", {}).get("isLastPage", True):
            return fichas
        desde += len(lista)


def _comparar(ficha):
    try:
        antes = set(personas._union_leer_enlace(base.T_PERSONAS, base.L_PERSONA_PAGOS, ficha))
    except Exception as e:  # noqa: BLE001 — solo el tipo: el texto puede traer datos
        return ficha, "nocodb " + type(e).__name__, None, None
    try:
        ahora = set(pagos_caja.leer(ficha))
    except Exception as e:  # noqa: BLE001
        return ficha, "caja %s %s" % (type(e).__name__, getattr(e, "codigo", "")), None, None
    return ficha, None, antes, ahora


def main():
    faltan = [v for v in ("NOCODB_BASE", "NOCODB_TOKEN", "CAJA_URL", "PERSONAS_CAJA_LLAVE") if not getattr(base, v)]
    if faltan:
        print("faltan variables: " + ", ".join(faltan))
        return 1
    try:
        puente, nocodb = _fichas_del_puente(), _fichas_de_nocodb()
    except Exception as e:  # noqa: BLE001
        print("no se pudo armar la lista de fichas: " + type(e).__name__)
        return 1
    fichas = sorted(puente | nocodb)
    print("fichas: %d (en el puente %d, listadas por NocoDB %d)" % (len(fichas), len(puente), len(nocodb)))
    with ThreadPoolExecutor(HILOS) as ex:
        res = list(ex.map(_comparar, fichas))
    fallos = [(f, e) for f, e, _, _ in res if e]
    distintas = [(f, len(a - b), len(b - a)) for f, e, a, b in res if not e and a != b]
    buenas = [r for r in res if not r[1]]
    print("comparadas: %d; iguales: %d; distintas: %d; sin leer: %d" % (len(buenas), len(buenas) - len(distintas), len(distintas), len(fallos)))
    print("pagos según NocoDB: %d; según Caja: %d" % (sum(len(r[2]) for r in buenas), sum(len(r[3]) for r in buenas)))
    for f, solo_n, solo_c in distintas[:30]:
        print("  ficha %d: %d solo en NocoDB, %d solo en Caja" % (f, solo_n, solo_c))
    for f, e in fallos[:10]:
        print("  ficha %d: no se leyó (%s)" % (f, e))
    return 1 if distintas or fallos or not buenas else 0


if __name__ == "__main__":
    sys.exit(main())
