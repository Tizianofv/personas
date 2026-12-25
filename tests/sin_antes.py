# -*- coding: utf-8 -*-
"""Las fotos de la App son de antes de las tres casillas de «antes del sistema» (`antes_del_sistema.py`). Se quitan del lado REAL, y
solo ellas: la clave en la ficha, su renglón en los grupos de la pantalla y su nombre en la lista de columnas que se pide. Las fichas
de las fotos no tienen historia: si una de las tres llega con algo, levanta."""
import antes_del_sistema as A


def sin_antes(x):
    if isinstance(x, dict):
        for k in A.COLUMNAS:
            assert x.get(k) in (None, ""), "una ficha de la foto trae algo en %s" % k
        return {k: sin_antes(v) for k, v in x.items() if k not in A.COLUMNAS}
    if isinstance(x, (list, tuple)):
        salida = []
        for v in x:
            if isinstance(v, dict) and v.get("llave") in A.COLUMNAS:
                assert v.get("valor") in (None, ""), "una ficha de la foto trae algo en %s" % v["llave"]
                continue
            salida.append(sin_antes(v))
        return salida
    if isinstance(x, str):
        for k in A.COLUMNAS:
            x = x.replace("," + k, "").replace("%2C" + k, "")
    return x
