# -*- coding: utf-8 -*-
"""Pieza 1 del equipo en Personas: las cuatro columnas de la marca de miembro en la tabla `personas` (`base.EQUIPO_COLUMNAS`).

Por defecto SOLO CUENTA: un GET de metadatos de la tabla, y dice cuáles de las cuatro columnas existen y de qué tipo son.
Con `--crear` agrega las que faltan (escritura de ESQUEMA en NocoDB: permiso de Tiziano, se pide aparte). No copia datos: eso es la
pieza 2 (con conteo y permiso).

Uso:
  /usr/bin/python3 -B tools/equipo_columnas.py            # cuenta (GET)
  /usr/bin/python3 -B tools/equipo_columnas.py --crear    # crea las que faltan (POST de metadatos)

Lee `NOCODB_BASE` y `NOCODB_TOKEN` del entorno. No los imprime. Sale con 0 si la tabla responde y todas las columnas existen con su
tipo; con 1 si falta alguna (en modo cuenta) o si una creación falla; con 2 si NocoDB no contesta.
"""
import json
import os
import sys
import urllib.error
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

import base  # noqa: E402  (constantes: T_PERSONAS y EQUIPO_COLUMNAS; no abre red)

# Tipo que se crea para cada columna. Los perfiles son una lista (varios por persona), cerrada: base.EQUIPO_PERFILES.
FORMAS = {
    "marca": {"uidt": "Checkbox"},
    "perfiles": {"uidt": "MultiSelect", "opciones": list(base.EQUIPO_PERFILES)},
    "chat": {"uidt": "SingleLineText"},
    "activo": {"uidt": "Checkbox"},
}


def _pedir(metodo, ruta, cuerpo=None):
    base_url = os.environ.get("NOCODB_BASE", "").strip().rstrip("/")
    token = os.environ.get("NOCODB_TOKEN", "").strip()
    if not base_url or not token:
        raise SystemExit("faltan NOCODB_BASE o NOCODB_TOKEN en el entorno (no se imprimen)")
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    req = urllib.request.Request(base_url + ruta, data=datos, method=metodo,
                                 headers={"xc-token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def _columnas_actuales():
    meta = _pedir("GET", "/api/v2/meta/tables/%s" % base.T_PERSONAS)
    return {c.get("title"): c for c in meta.get("columns", []) if isinstance(c, dict)}


def _cuerpo_de_creacion(clave, titulo):
    forma = FORMAS[clave]
    cuerpo = {"title": titulo, "column_name": titulo, "uidt": forma["uidt"]}
    if "opciones" in forma:
        cuerpo["colOptions"] = {"options": [{"title": o} for o in forma["opciones"]]}
    return cuerpo


def main(argv):
    crear = "--crear" in argv
    try:
        actuales = _columnas_actuales()
    except (urllib.error.URLError, OSError, ValueError) as e:
        print("NocoDB no contestó la metadata de la tabla personas: %s" % type(e).__name__)
        return 2
    faltan = []
    for clave, titulo in base.EQUIPO_COLUMNAS.items():
        col = actuales.get(titulo)
        if col is None:
            print("%-8s %-16s FALTA (se crea con %s)" % (clave, titulo, FORMAS[clave]["uidt"]))
            faltan.append((clave, titulo))
        else:
            print("%-8s %-16s existe, uidt=%s" % (clave, titulo, col.get("uidt")))
    if not crear:
        print("modo cuenta: nada creado. Con --crear se agregan las que faltan (%d)." % len(faltan))
        return 1 if faltan else 0
    fallo = 0
    for clave, titulo in faltan:
        try:
            _pedir("POST", "/api/v2/meta/tables/%s/columns" % base.T_PERSONAS, _cuerpo_de_creacion(clave, titulo))
            print("creada %s" % titulo)
        except (urllib.error.URLError, OSError, ValueError) as e:
            print("NO se creó %s: %s" % (titulo, type(e).__name__))
            fallo = 1
    return fallo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
