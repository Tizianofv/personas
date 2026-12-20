# -*- coding: utf-8 -*-
"""Compara, solo leyendo, el conteo de `natalia_conversaciones` de NocoDB contra el de la ruta de Natalia que Personas usa.

Para cada identidad distinta que haya en la tabla: cuenta las filas por NocoDB (`(telefono,eq,<identidad>)`, el filtro que
usaba Personas hasta hoy) y pide el mismo conteo a `GET /personas/conversaciones/conteo` de Natalia (cabecera `X-Identidad`).

Solo GET. No escribe nada. Imprime SOLO cuántas identidades se compararon, cuántas coinciden, cuántas difieren y cuántos
errores de lectura hubo (por cada lado). Nunca imprime una identidad, un conteo ni la llave. Un error de lectura cuenta como
fallo, nunca como «igual». Sale con código 0 solo si no hubo diferencias ni errores.

Uso (la sala lo corre con las llaves en el entorno; no se pegan en el chat):
  NOCODB_BASE=... NOCODB_TOKEN=... NATALIA_BASE=... PERSONAS_CONVERSACIONES_LLAVE=... \\
      /usr/bin/python3 -I tools/comparar_conteo_conversaciones.py
Sin `NATALIA_BASE` usa la misma dirección pública que Personas. Sin `NOCODB_BASE`, `NOCODB_TOKEN` o la llave, sale con fallo.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

# La tabla `natalia_conversaciones` en NocoDB: el mismo id que tenía `base.T_CONVERSACIONES` hasta esta pieza.
T_CONVERSACIONES = "mtfpik394m8r7ih"
NATALIA_POR_OMISION = "https://natalia-py-production.up.railway.app"
RUTA_NATALIA = "/personas/conversaciones/conteo"
PLAZO = 15
PAGINA = 1000


def _nocodb_get(base, token, ruta, query):
    url = base.rstrip("/") + ruta + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, method="GET", headers={"xc-token": token})
    with urllib.request.urlopen(req, timeout=PLAZO) as r:
        return json.loads(r.read().decode("utf-8"))


def identidades_distintas(base, token):
    """Todas las identidades distintas de la tabla, leídas por páginas. Levanta si una página falla."""
    vistas, pagina = set(), 0
    while True:
        cuerpo = _nocodb_get(base, token, f"/api/v2/tables/{T_CONVERSACIONES}/records",
                             {"fields": "telefono", "limit": PAGINA, "offset": pagina * PAGINA})
        filas = cuerpo.get("list")
        if not isinstance(filas, list):
            raise ValueError("respuesta de NocoDB sin lista")
        for f in filas:
            t = str(f.get("telefono") or "").strip()
            if t:
                vistas.add(t)
        info = cuerpo.get("pageInfo") or {}
        if info.get("isLastPage") is True or not filas:
            return vistas
        pagina += 1
        if pagina > 10000:
            raise ValueError("demasiadas páginas")


def conteo_nocodb(base, token, identidad):
    cuerpo = _nocodb_get(base, token, f"/api/v2/tables/{T_CONVERSACIONES}/records",
                         {"where": f"(telefono,eq,{identidad})", "limit": 1, "fields": "id"})
    n = (cuerpo.get("pageInfo") or {}).get("totalRows")
    if not isinstance(n, int) or isinstance(n, bool):
        raise ValueError("NocoDB sin totalRows")
    return n


def conteo_natalia(base, llave, identidad):
    req = urllib.request.Request(base.rstrip("/") + RUTA_NATALIA, method="GET",
                                 headers={"X-Personas-Llave": llave, "X-Identidad": identidad})
    with urllib.request.urlopen(req, timeout=PLAZO) as r:
        cuerpo = json.loads(r.read().decode("utf-8"))
    n = cuerpo.get("total") if isinstance(cuerpo, dict) and cuerpo.get("ok") is True else None
    if not isinstance(n, int) or isinstance(n, bool):
        raise ValueError("Natalia sin total")
    return n


def main():
    nb, tok = os.environ.get("NOCODB_BASE", "").strip(), os.environ.get("NOCODB_TOKEN", "").strip()
    llave = os.environ.get("PERSONAS_CONVERSACIONES_LLAVE", "").strip()
    natalia = os.environ.get("NATALIA_BASE", NATALIA_POR_OMISION).strip() or NATALIA_POR_OMISION
    if not (nb and tok and llave):
        print("FALLO: faltan NOCODB_BASE, NOCODB_TOKEN o PERSONAS_CONVERSACIONES_LLAVE en el entorno.")
        return 1
    try:
        identidades = identidades_distintas(nb, tok)
    except Exception as e:  # noqa: BLE001 — solo el tipo: el mensaje puede traer datos de clientes
        print(f"FALLO: no se pudieron listar las identidades en NocoDB ({type(e).__name__}).")
        return 1
    comparadas = iguales = difieren = err_nocodb = err_natalia = 0
    for ident in sorted(identidades):
        comparadas += 1
        try:
            a = conteo_nocodb(nb, tok, ident)
        except Exception:  # noqa: BLE001
            err_nocodb += 1
            continue
        try:
            b = conteo_natalia(natalia, llave, ident)
        except Exception:  # noqa: BLE001
            err_natalia += 1
            continue
        if a == b:
            iguales += 1
        else:
            difieren += 1
    print(f"identidades distintas: {len(identidades)}")
    print(f"comparadas: {comparadas}")
    print(f"iguales: {iguales}")
    print(f"difieren: {difieren}")
    print(f"errores de lectura NocoDB: {err_nocodb}")
    print(f"errores de lectura Natalia: {err_natalia}")
    ok = difieren == 0 and err_nocodb == 0 and err_natalia == 0 and iguales == comparadas
    print("OK" if ok else "NO CUADRA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
