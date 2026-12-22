# -*- coding: utf-8 -*-
"""LA LISTA Y LA AUDIENCIA DE MERCADEO sobre las personas (`POST /api/servicio/mercadeo/personas`, `personas_lectura.mercadeo_personas`).

Copiado de `mercadeo.py` de la App de registro (main 5666692e): el filtro `tiene`, los totales, los textos y los códigos. La lista y la
búsqueda son las de Personas (`personas.portal_personas_pagina`). Solo lee.
"""
import re

import personas


def _texto(valor):
    return "" if valor is None else str(valor)


def _hay_digito(valor):
    """Teléfono: la casilla trae al menos un dígito."""
    return re.search(r"\d", _texto(valor)) is not None


def _hay_texto(valor):
    """Correo: la casilla trae algo que no sean espacios."""
    return _texto(valor).strip() != ""


def _hay_usuario(valor):
    """Instagram: la casilla trae algo después de quitar los «@» y los espacios."""
    return _texto(valor).replace("@", "").strip() != ""


# canal -> (las casillas de la ficha donde puede estar, y la regla de cada casilla). Lo «tiene» quien cumple la regla en alguna.
CASILLAS = {
    "telefono": (("telefono", "telefono_2"), _hay_digito),
    "correo": (("email", "email_2"), _hay_texto),
    "instagram": (("instagram",), _hay_usuario),
}
TIENE = tuple(CASILLAS)


def canales_de(fila):
    """Los canales que tiene esta persona (la fila pública de la lista)."""
    return frozenset(canal for canal, (casillas, regla) in CASILLAS.items() if any(regla(fila.get(c)) for c in casillas))


def tiene_pedido(texto):
    """`"telefono,correo"` -> `(canales, None)` en el orden canónico y sin repetir, o `(None, error)`. Vacío = sin filtro."""
    if texto is None or texto == "":
        return (), None
    mal = "tiene solo puede traer: " + ", ".join(TIENE) + " (separados por comas)"
    if not isinstance(texto, str):
        return None, mal
    pedidos = texto.split(",")
    if any(p not in CASILLAS for p in pedidos):
        return None, mal
    return tuple(c for c in TIENE if c in pedidos), None


def filtro_valido(busqueda, tiene):
    """El validador único de `q` y `tiene`: `((busqueda, canales), None)` o `(None, error)`. No lee la base."""
    if busqueda is None:
        busqueda = ""
    if not isinstance(busqueda, str):
        return None, "la búsqueda tiene que ser texto"
    if len(busqueda) > personas.PORTAL_BUSQUEDA_MAX:
        return None, "la búsqueda es demasiado larga (a lo sumo %d letras)" % personas.PORTAL_BUSQUEDA_MAX
    canales, error = tiene_pedido(tiene)
    if error:
        return None, error
    return (busqueda, canales), None


def pedido_de_la_lista(q):
    """Valida el pedido de la lista. `(pedido, None)` o `(None, error)`. No lee la base."""
    filtro, error = filtro_valido(q.get("q") or "", q.get("tiene"))
    if error:
        return None, error
    busqueda, tiene = filtro
    for nombre in ("desde", "limite"):
        if q.get(nombre) and not re.fullmatch(r"[0-9]{1,9}", q[nombre]):
            return None, "desde y limite tienen que ser números"
    desde = int(q.get("desde") or 0)
    limite = int(q.get("limite") or personas.PORTAL_PAGINA)
    if not 1 <= limite <= personas.PORTAL_PAGINA_MAX:
        return None, "desde o limite fuera de rango"
    return {"q": busqueda, "tiene": tiene, "desde": desde, "limite": limite}, None


def lista_de_personas(q):
    """`(codigo, cuerpo)` de la lista. El filtro `tiene` (se exigen todos los canales) va antes de recortar; `resumen` (solo en la
    primera página) cuenta sobre todas las que quedan. Si la lista no se puede leer: 502 con texto, nunca una lista corta."""
    pedido, error = pedido_de_la_lista(q)
    if error:
        return 400, {"ok": False, "error": error}
    exigidos = frozenset(pedido["tiene"])
    resumen = {"personas": 0, **{c: 0 for c in TIENE}}

    def se_queda(fila):
        canales = canales_de(fila)
        if not exigidos <= canales:
            return False
        resumen["personas"] += 1
        for c in canales:
            resumen[c] += 1
        return True

    try:
        pagina = personas.portal_personas_pagina(pedido["q"], "asc", pedido["desde"], pedido["limite"], None,
                                                 personas.PORTAL_ORDEN_POR_OMISION, se_queda)
    except personas.PortalNoCargo as e:
        print("[mercadeo-personas] %s" % e)
        return 502, {"ok": False, "error": str(e) + " Inténtalo otra vez."}
    except Exception as e:  # noqa: BLE001 — nunca una lista corta ni un cero
        print("[mercadeo-personas] %s" % type(e).__name__)
        return 502, {"ok": False, "error": "No se pudo leer la base de personas. Inténtalo en un momento."}
    return 200, dict({"ok": True, "total": pagina["total"], "coincidencias": pagina["coincidencias"], "desde": pagina["desde"],
                      "hay_mas": pagina["hay_mas"], "filas": pagina["filas"], "tiene": list(pedido["tiene"]),
                      "filtros_posibles": list(TIENE), "resumen": resumen if pedido["desde"] == 0 else None},
                     **({"actividad_vieja": True} if pagina.get("actividad_vieja") else {}))


def audiencia(busqueda, tiene):
    """Todas las filas que cumplen `q` y `tiene`. Levanta si el filtro no vale o la lista no se puede leer."""
    filtro, error = filtro_valido(busqueda, tiene)
    if error:
        raise ValueError(error)
    exigidos = frozenset(filtro[1])
    return personas.portal_personas_pagina(filtro[0], "asc", 0, 10 ** 9, None, personas.PORTAL_ORDEN_POR_OMISION,
                                           lambda fila: exigidos <= canales_de(fila))["filas"]
