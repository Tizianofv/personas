# -*- coding: utf-8 -*-
"""Los datos «antes del sistema» de la ficha: lo que la lista vieja `Maestro Clientes` sabía de cada cliente.

Tres casillas de `personas`, solo de lectura en la pantalla. No se mezclan con lo que cuentan Caja (pagos) ni Sesiones
(visitas y última visita). Las llena `guiones/pasar_antes_del_sistema.py` y, al unir dos fichas, la unión. Los dos juntan
con `juntar`, para que den lo mismo se haga primero lo uno o lo otro.

El total es el `Total_RD` de la lista vieja, que es un ESTIMADO (ver la etiqueta en `personas.PORTAL_FICHA_GRUPOS`).
"""
from datetime import date
from decimal import Decimal, InvalidOperation

TOTAL = "antes_total_rd"
FECHAS = "antes_fechas_visita"
SERVICIOS = "antes_servicios"
# columna -> (tipo de Postgres, clase de unión)
COLUMNAS = {TOTAL: ("numeric", "antes_total"), FECHAS: ("text", "antes_fechas"), SERVICIOS: ("text", "antes_servicios")}
CLASES = {clase: col for col, (_, clase) in COLUMNAS.items()}

SEPARADOR = " | "


def _texto(v):
    return "" if v is None else str(v).strip()


def numero(v):
    """El total como `Decimal`, o `None` si la casilla está vacía. Lo que no es un número levanta: no se suma a ciegas."""
    t = _texto(v)
    if not t:
        return None
    try:
        n = Decimal(t)
    except InvalidOperation:
        raise ValueError("el total de antes del sistema no es un número")
    if not n.is_finite():
        raise ValueError("el total de antes del sistema no es un número")
    return n


def _trozos(v):
    return [t.strip() for t in _texto(v).split(SEPARADOR.strip()) if t.strip()]


def fechas_de(v):
    """`(días, textos)` de una celda de fechas. Un trozo que es entero una lista de fechas `AAAA-MM-DD` aporta sus días; el que
    no (la lista vieja trae una fila escrita a mano) se conserva entero, tal cual."""
    dias, textos = set(), set()
    for trozo in _trozos(v):
        partes = [p.strip() for p in trozo.split(",") if p.strip()]
        try:
            if not all(len(p) == 10 for p in partes):
                raise ValueError(trozo)
            for p in partes:
                date.fromisoformat(p)
            dias.update(partes)
        except ValueError:
            textos.add(trozo)
    return dias, textos


def servicios_de(v):
    return set(_trozos(v))


def juntar(columna, valores):
    """Lo que queda en la casilla `columna` cuando en ella caen `valores` (uno por historia distinta). El total se SUMA; las
    fechas y los servicios se juntan sin repetir, en un orden fijo. Sin nada que juntar: `None`."""
    if columna == TOTAL:
        numeros = [n for n in (numero(v) for v in valores) if n is not None]
        if not numeros:
            return None
        total = sum(numeros)
        return int(total) if total == total.to_integral_value() else float(total)
    if columna == FECHAS:
        dias, textos = set(), set()
        for v in valores:
            d, t = fechas_de(v)
            dias |= d
            textos |= t
        trozos = ([", ".join(sorted(dias))] if dias else []) + sorted(textos)
    elif columna == SERVICIOS:
        trozos = sorted(set().union(set(), *[servicios_de(v) for v in valores]), key=lambda t: (t.casefold(), t))
    else:
        raise ValueError("columna que no es de antes del sistema: " + str(columna))
    return SEPARADOR.join(trozos) or None


def cabe_en(columna, actual, nuevo):
    """¿Todo lo que dice `actual` sigue estando en `nuevo`? Si no, escribir `nuevo` perdería algo."""
    if columna == TOTAL:
        a = numero(actual)
        return a is None or (numero(nuevo) is not None and a <= numero(nuevo))
    if columna == FECHAS:
        (da, ta), (dn, tn) = fechas_de(actual), fechas_de(nuevo)
        return da <= dn and ta <= tn
    return servicios_de(actual) <= servicios_de(nuevo)


def dice_lo_mismo(columna, a, b):
    if columna == TOTAL:
        return numero(a) == numero(b)
    return _texto(a) == _texto(b)
