# -*- coding: utf-8 -*-
"""Las fotos de la App son de antes de las tres casillas de «antes del sistema» (`antes_del_sistema.py`). Se quitan del lado REAL, y
solo ellas: la clave en la ficha, su renglón en los grupos de la pantalla y su nombre en la lista de columnas que se pide. Las fichas
de las fotos no tienen historia: si una de las tres llega con algo, levanta.

Lo mismo con las ocho columnas de correo (E1, `tools/columnas_correo.sql`): la App no las tiene. Se quitan del lado REAL y solo ellas,
y vacías: la ficha, su renglón en los grupos, su forma de edición, su casilla en la revisión de la unión y su nombre en la lista de columnas."""
import re

import antes_del_sistema as A

CORREO = ("empresa", "cargo", "rnc", "direccion", "web", "idioma", "recomendado_por", "es_cliente")
_EN_LA_LISTA = re.compile(r"(,|%%2C)(%s)(?=,|%%2C|&|$)" % "|".join(CORREO))


def _sin_correo(x):
    if isinstance(x, dict):
        for k in CORREO:
            v = x.get(k)                      # un valor, o la forma de edición de la casilla (`{"tipo": …}`)
            assert v in (None, "") or (isinstance(v, dict) and "tipo" in v), "una ficha de la foto trae algo en %s" % k
        return {k: _sin_correo(v) for k, v in x.items() if k not in CORREO}
    if isinstance(x, (list, tuple)):
        salida = []
        for v in x:
            if isinstance(v, dict) and v.get("llave") in CORREO:
                assert v.get("valor") in (None, ""), "una ficha de la foto trae algo en %s" % v["llave"]
                continue
            if isinstance(v, dict) and v.get("casilla") in CORREO:
                assert v.get("por_que") == "vacias", "la unión de la foto trae algo en %s" % v["casilla"]
                continue
            if isinstance(v, str) and v in CORREO:
                continue
            salida.append(_sin_correo(v))
        return salida
    if isinstance(x, str):
        x = _EN_LA_LISTA.sub("", x)
    return x


def sin_antes(x):
    return _sin_antes(_sin_correo(x))


def _sin_antes(x):
    if isinstance(x, dict):
        for k in A.COLUMNAS:
            assert x.get(k) in (None, ""), "una ficha de la foto trae algo en %s" % k
        return {k: _sin_antes(v) for k, v in x.items() if k not in A.COLUMNAS}
    if isinstance(x, (list, tuple)):
        salida = []
        for v in x:
            if isinstance(v, dict) and v.get("llave") in A.COLUMNAS:
                assert v.get("valor") in (None, ""), "una ficha de la foto trae algo en %s" % v["llave"]
                continue
            salida.append(_sin_antes(v))
        return salida
    if isinstance(x, str):
        for k in A.COLUMNAS:
            x = x.replace("," + k, "").replace("%2C" + k, "")
    return x
