# -*- coding: utf-8 -*-
"""CUÁNTAS FILAS `por_resolver` CERRARÍAN LAS REGLAS `cubierto` Y `completar`, Y EN QUÉ ESTADO. Modo que solo cuenta, solo lectura.

Uso (con `DATABASE_URL` puesta):
    /usr/bin/python3 -B tools/contar_por_resolver.py

Qué hace: pide las decisiones (`personas_por_resolver.calcular`) y, por cada una de clase `cubierto` o `completar`, llama a `cerrar` con
`contar: true`. Ninguna llamada escribe: `completar` mira la ficha por la puerta de edición en modo que solo cuenta.
Antes de empezar pone TODAS las conexiones del guion en solo lectura (`PGOPTIONS`): una escritura la rechaza Postgres.

Imprime SOLO números y códigos: ningún nombre, teléfono, correo ni Id de ficha. Termina con 0 si todo fue bien, 2 si algo no se pudo
leer o `cerrar` no contestó 200 en alguna decisión.
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# libpq lee `PGOPTIONS` al abrir cada conexión: con esto ninguna conexión de este proceso puede escribir.
os.environ["PGOPTIONS"] = (os.environ.get("PGOPTIONS", "") + " -c default_transaction_read_only=on").strip()

import personas_por_resolver as por_resolver  # noqa: E402


def main():
    if not os.environ.get("DATABASE_URL", "").strip():
        print("falta DATABASE_URL")
        return 2
    try:
        lista, marcas = por_resolver.calcular()
    except por_resolver._Incompleta:
        print("la bandeja o las fichas no se pudieron leer enteras: no se cuenta nada")
        return 2
    total_filas = sum(d["filas"] for d in lista)
    print("filas por_resolver de dato: %d, en %d decisiones (marcas de «Por resolver», fuera: %d)" % (total_filas, len(lista), marcas))
    por_clase = por_resolver._cuenta_por_clase(lista)
    for clase in por_resolver.CLASES:
        c = por_clase[clase]
        print("  clase %-14s decisiones=%d filas=%d avisos=%d" % (clase, c["decisiones"], c["filas"], c["avisos"]))
    filas = avisos = fallos = escribiria = 0
    for clase, accion in (("cubierto", "cubierto"), ("completar", "completar")):
        f_c = a_c = e_c = f_fallos = 0
        for d in (x for x in lista if x["clase"] == clase):
            codigo, r = por_resolver.cerrar({"decision": d["decision"], "version": d["version"], "accion": accion, "quien_pidio": "regla", "contar": True})
            if codigo != 200 or r.get("estado") != "contado":
                fallos += 1
                f_fallos += 1
                print("  decisión %s que no contó: código %s" % (clase, codigo))
                continue
            f_c += r["filas_de_dato"]
            a_c += r["avisos"]
            e_c += r["escribiria"]
        filas += f_c
        avisos += a_c
        escribiria += e_c
        print("%s, modo que solo cuenta: cerraría %d de %d filas de dato y %d avisos; escribiría %d escrituras; %d decisiones sin contar"
              % (clase, f_c, por_clase[clase]["filas"], a_c, e_c, f_fallos))
    print("total: cerraría %d filas de dato (estado aplicado) y %d avisos (estado resuelto); escribiría %d escrituras; %d decisiones sin contar"
          % (filas, avisos, escribiria, fallos))
    return 2 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
