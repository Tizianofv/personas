#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""COMPARA, LEYENDO, LO QUE PERSONAS LEÍA POR NOCODB CONTRA LO QUE LEE AHORA POR LA RUTA DEL DUEÑO (P7 de «Personas sin NocoDB»).

Lo que compara (cada uno con los mismos teléfonos, fichas o personas que le pases):
  · sesiones por teléfono: NocoDB (`sesiones`, el `where` que usaba Personas) contra `POST /api/servicio/personas/sesiones` (Sesiones);
    compara las filas (por `Id` y campo por campo) y el conteo por teléfono (`totalRows` contra `conteo`).
  · envíos de Mercadeo por ficha: NocoDB (`mercadeo_envios`, `like` y filtro exacto por valor) contra
    `POST /api/servicio/mercadeo/personas/envios` (Mercadeo); filas por `Id` y campo por campo.
  · asistencias por ficha: NocoDB (`asistencias`, `persona_id` eq, todas las páginas) contra `GET /api/asistencias?persona_id=` (Sesiones).
  · TODAS las asistencias: NocoDB (`asistencias`, la tabla entera, todas las páginas) contra `GET /api/asistencias` sin `persona_id`
    (Sesiones, `asistencias_sesiones.leer_todas`, una sola respuesta): filas por `Id` y campo por campo, y el número de filas.

Solo LEE: GET a NocoDB y las llamadas de lectura a las rutas. No escribe nada. No imprime teléfonos, nombres ni valores de campos:
imprime ids, nombres de campo, cifras y un veredicto por lectura. Sale con 0 si todo IGUAL, con 1 si hay diferencias o un
error de lectura, con 2 si faltan variables.

Uso (la sala lo corre con las variables de producción):
  python3 tools/comparar_lecturas_p7.py --telefonos 8095550001,8095550002 --fichas 8,9 --personas 5,6

Variables que lee (nombres, no valores): NOCODB_BASE, NOCODB_TOKEN, (la tabla de NocoDB de envíos es fija: `ms0wvvkwwjjmabu`, para la lectura vieja),
SESIONES_BASE (por omisión la de producción), PERSONAS_LECTURA_LLAVE, MERCADEO_URL, MERCADEO_ENVIOS_PERSONAS_LLAVE.

Frontera: compara lo que le pasas (teléfonos, fichas y personas); la lista de TODAS las asistencias se compara entera, siempre.
Un «IGUAL» vale para esos teléfonos, fichas y personas, y para la lista completa de asistencias en ese momento.
"""
import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
T_MERCADEO_ENVIOS_NOCODB = "ms0wvvkwwjjmabu"   # envíos de Mercadeo en NocoDB (id fijo; ya no sale de una variable)

VARIABLES_NECESARIAS = ("NOCODB_BASE", "NOCODB_TOKEN", "PERSONAS_LECTURA_LLAVE",
                        "MERCADEO_URL", "MERCADEO_ENVIOS_PERSONAS_LLAVE")


def _norm(valor):
    """Un valor para comparar: vacío y None son lo mismo; los números se comparan por su texto."""
    if valor is None:
        return ""
    return str(valor).strip()


def comparar(nombre, nocodb, ruta):
    """Compara dos listas de filas (dicts con `Id`). Devuelve `(igual, lineas)`: `lineas` son las cifras y las diferencias, sin valores.
    Las filas de NocoDB traen todos sus campos; la ruta puede traer más (se lo dice). Un `Id` que falta de un lado es diferencia."""
    lineas = []
    por_id_n = {}
    for f in nocodb:
        por_id_n[str(f.get("Id"))] = f
    por_id_r = {}
    for f in ruta:
        por_id_r[str(f.get("Id"))] = f
    faltan = sorted(set(por_id_n) - set(por_id_r))
    sobran = sorted(set(por_id_r) - set(por_id_n))
    igual = not faltan and not sobran
    if faltan:
        lineas.append(f"  {nombre}: en NocoDB y no en la ruta: Id {', '.join(faltan)}")
    if sobran:
        lineas.append(f"  {nombre}: en la ruta y no en NocoDB: Id {', '.join(sobran)}")
    campos_distintos = {}
    solo_ruta = set()
    for id_ in sorted(set(por_id_n) & set(por_id_r)):
        fn, fr = por_id_n[id_], por_id_r[id_]
        solo_ruta |= set(fr) - set(fn)
        for campo in fn:
            if campo not in fr:
                campos_distintos.setdefault(campo, set()).add(id_)
            elif _norm(fn[campo]) != _norm(fr[campo]):
                campos_distintos.setdefault(campo, set()).add(id_)
    for campo in sorted(campos_distintos):
        igual = False
        lineas.append(f"  {nombre}: el campo «{campo}» difiere en Id {', '.join(sorted(campos_distintos[campo]))}")
    if solo_ruta:
        lineas.append(f"  {nombre}: la ruta trae campos que NocoDB no da: {', '.join(sorted(solo_ruta))} (no cuenta como diferencia)")
    cabecera = f"{'IGUAL' if igual else 'DIFERENCIA'}  {nombre}: NocoDB {len(por_id_n)} filas, ruta {len(por_id_r)} filas"
    return igual, [cabecera] + lineas


def comparar_todas_asistencias(nocodb, ruta):
    """La lista COMPLETA de asistencias: NocoDB (la tabla entera) contra la ruta de Sesiones sin `persona_id`. `nocodb` y `ruta`
    son listas de filas. Si la ruta trae un número de filas distinto, es diferencia aunque las filas coincidan en lo que se ve.
    Devuelve `(igual, lineas)`."""
    igual, lineas = comparar("asistencias (todas)", nocodb, ruta)
    if len(nocodb) != len(ruta):
        igual = False
        lineas.append("  asistencias (todas): el número de filas difiere: NocoDB %d, ruta %d" % (len(nocodb), len(ruta)))
    return igual, lineas


def comparar_conteo(nombre, nocodb_n, ruta_n):
    """Compara un conteo (NocoDB `totalRows` contra el conteo de la ruta). Devuelve `(igual, linea)`."""
    igual = nocodb_n == ruta_n
    return igual, f"{'IGUAL' if igual else 'DIFERENCIA'}  {nombre}: NocoDB {nocodb_n}, ruta {ruta_n}"


def _faltan_variables():
    return [v for v in VARIABLES_NECESARIAS if not os.environ.get(v, "").strip()]


def correr(telefonos, fichas, personas_ids, todas_asistencias=True):
    """Corre las lecturas de los dos lados y devuelve `(codigo, lineas)`. Errores de lectura cuentan como diferencia, con su tipo.
    `todas_asistencias`: compara también la lista completa de asistencias (por defecto, siempre)."""
    import base as _base
    import lecturas_duenos
    import asistencias_sesiones
    import personas

    lineas, todo_igual = [], True

    # ----- sesiones por teléfono -----
    claves = list(dict.fromkeys(personas.clave_telefono(t) for t in telefonos))
    claves = [c for c in claves if c]
    if claves:
        try:
            where = "~or".join(f"(telefono_cliente,eq,{c})" for c in claves)
            nocodb = [f for f in _base.nc_list_all(_base.T_SESIONES, {"where": where})
                      if personas.clave_telefono(f.get("telefono_cliente")) in claves]
        except Exception as e:  # noqa: BLE001
            nocodb = None
            lineas.append(f"ERROR  sesiones NocoDB: {type(e).__name__}")
            todo_igual = False
        try:
            filas_ruta, conteo_ruta = lecturas_duenos.sesiones_de_telefonos(claves)
        except Exception as e:  # noqa: BLE001
            filas_ruta = conteo_ruta = None
            lineas.append(f"ERROR  sesiones ruta: {type(e).__name__}")
            todo_igual = False
        if nocodb is not None and filas_ruta is not None:
            igual, ls = comparar("sesiones (filas)", nocodb, filas_ruta)
            todo_igual &= igual
            lineas += ls
            for c in claves:
                n_nocodb = (_base.nc("GET", f"/api/v2/tables/{_base.T_SESIONES}/records",
                                     query={"where": f"(telefono_cliente,eq,{c})", "limit": 1}).get("pageInfo") or {}).get("totalRows")
                igual, ls = comparar_conteo(f"sesiones (conteo, teléfono {claves.index(c) + 1})", n_nocodb, conteo_ruta.get(c))
                todo_igual &= igual
                lineas.append(ls)
    else:
        lineas.append("OMITIDO  sesiones: no se dieron teléfonos")

    # ----- envíos de Mercadeo por ficha -----
    for ficha in fichas:
        try:
            nocodb = [e for e in _base.nc_list_all(T_MERCADEO_ENVIOS_NOCODB, {"where": f"(ficha_ids,like,%{int(ficha)}%)"})
                      if int(ficha) in {int(x) for x in str(e.get("ficha_ids") or "").replace(",", " ").split() if x.isdigit()}]
        except Exception as e:  # noqa: BLE001
            nocodb = None
            lineas.append(f"ERROR  envios NocoDB (ficha {ficha}): {type(e).__name__}")
            todo_igual = False
        try:
            ruta = lecturas_duenos.envios_de_fichas([int(ficha)])
        except Exception as e:  # noqa: BLE001
            ruta = None
            lineas.append(f"ERROR  envios ruta (ficha {ficha}): {type(e).__name__}")
            todo_igual = False
        if nocodb is not None and ruta is not None:
            # La ruta trae TODAS las filas que llevan la ficha; NocoDB se compara con el mismo filtro exacto.
            igual, ls = comparar(f"envios (ficha {ficha})", nocodb, ruta)
            todo_igual &= igual
            lineas += ls

    # ----- TODAS las asistencias -----
    if todas_asistencias:
        try:
            nocodb = _base.nc_list_all(_base.T_ASISTENCIAS, {})
        except Exception as e:  # noqa: BLE001
            nocodb = None
            lineas.append(f"ERROR  asistencias NocoDB (todas): {type(e).__name__}")
            todo_igual = False
        try:
            ruta = asistencias_sesiones.leer_todas()
        except Exception as e:  # noqa: BLE001
            ruta = None
            lineas.append(f"ERROR  asistencias ruta (todas): {type(e).__name__}")
            todo_igual = False
        if nocodb is not None and ruta is not None:
            igual, ls = comparar_todas_asistencias(nocodb, ruta)
            todo_igual &= igual
            lineas += ls

    # ----- asistencias por ficha -----
    for persona in personas_ids:
        try:
            nocodb = _base.nc_list_all(_base.T_ASISTENCIAS, {"where": f"(persona_id,eq,{int(persona)})"})
        except Exception as e:  # noqa: BLE001
            nocodb = None
            lineas.append(f"ERROR  asistencias NocoDB (persona {persona}): {type(e).__name__}")
            todo_igual = False
        try:
            ruta = asistencias_sesiones.leer_de_persona(int(persona))
        except Exception as e:  # noqa: BLE001
            ruta = None
            lineas.append(f"ERROR  asistencias ruta (persona {persona}): {type(e).__name__}")
            todo_igual = False
        if nocodb is not None and ruta is not None:
            igual, ls = comparar(f"asistencias (persona {persona})", nocodb, ruta)
            todo_igual &= igual
            lineas += ls

    lineas.append("VEREDICTO: IGUAL" if todo_igual else "VEREDICTO: HAY DIFERENCIAS O ERRORES")
    return (0 if todo_igual else 1), lineas


def main(argv=None):
    p = argparse.ArgumentParser(description="Compara NocoDB contra las rutas de los dueños para Personas (P7). Solo lee.")
    p.add_argument("--telefonos", default="", help="teléfonos separados por coma")
    p.add_argument("--fichas", default="", help="ids de fichas de Mercadeo (envíos), separados por coma")
    p.add_argument("--personas", default="", help="ids de fichas de Personas (asistencias), separados por coma")
    a = p.parse_args(argv)
    faltan = _faltan_variables()
    if faltan:
        print("Faltan variables (solo sus nombres): " + ", ".join(faltan))
        return 2
    partir = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    codigo, lineas = correr(partir(a.telefonos), [int(x) for x in partir(a.fichas)], [int(x) for x in partir(a.personas)])
    print("\n".join(lineas))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
