# -*- coding: utf-8 -*-
"""LA LISTA DE PROVEEDORES para Compras (`GET /api/personas/proveedores`), la misma respuesta que da la App de registro
(`proveedores.proveedores_lista`, main 5666692e). Solo lee.

Puerta, en este orden: la llave de Compras (`X-Compras-Llave` contra `COMPRAS_LLAVE_SERVICIO`; sin ella, con otra o vacía: 401) y la
identidad firmada con esa llave que Compras ya manda (sin ella 401, mal firmada o vencida 403). El permiso de la persona no se mira
aquí: lo decide el programa que muestra (PRINCIPIOS 2).
"""
import hmac
import re

import identidad_firmada
import personas

RUTA = "/api/personas/proveedores"
CABECERA_LLAVE = "X-Compras-Llave"
MARCA = "Si"
CAMPOS = "Id,nombre,telefono,instrumento,genero,Precio_referencia,Posible_proveedor,unida_a,quitada_el"
MENSAJE_502 = "No se pudo leer la lista de proveedores. Inténtalo en un momento."
ERROR_SIN_LLAVE = {"error": "llave de servicio inválida"}
ERROR_SIN_IDENTIDAD = {"error": "no autorizado", "puerta": True}
ERROR_IDENTIDAD = {"error": "identidad no firmada por la App, o vencida"}
ERROR_SIN_FILTROS = {"ok": False, "error": "Esta lista no tiene filtros ni páginas."}


def puerta(cabeceras, llave):
    """`None` si puede pasar, o `(codigo, cuerpo)` del rechazo."""
    pedida = str(cabeceras.get(CABECERA_LLAVE) or "")
    if not llave or not hmac.compare_digest(pedida.encode("utf-8", "replace"), llave.encode("utf-8")):
        return 401, ERROR_SIN_LLAVE
    valor = cabeceras.get(identidad_firmada.IDENTIDAD_CABECERA)
    firma = cabeceras.get(identidad_firmada.FIRMA_CABECERA)
    if valor is None and firma is None:
        return 401, ERROR_SIN_IDENTIDAD
    try:
        identidad_firmada.verificar(valor, firma, llave)
    except identidad_firmada.IdentidadNoValida:
        return 403, ERROR_IDENTIDAD
    return None


def _texto_de_lista(v):
    """Una celda de selección múltiple (`instrumento`, `genero`) -> `Voz,Guitarra`; lo que no es eso, vacío."""
    if isinstance(v, list):
        v = ",".join(x for x in v if isinstance(x, str))
    if not isinstance(v, str):
        return ""
    return ",".join(x for x in (" ".join(p.split()) for p in v.split(",")) if x)


def _precio(v):
    """El precio de referencia como número, o `None` si está vacío o no es un número usable."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        t = v.strip()
        if not re.fullmatch(r"\d+(\.\d+)?", t):
            return None
        v = float(t)
    if not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")) or v < 0:
        return None
    return int(v) if float(v).is_integer() else float(v)


def lista(s, con_parametros):
    """`(codigo, cuerpo)`: `{ok, total, filas}` ordenadas por nombre y `Id`; 400 si la dirección trae `?`; 502 sin `filas` ni
    `total` si no se puede leer completa."""
    if con_parametros:
        return 400, dict(ERROR_SIN_FILTROS)
    try:
        filas = []
        for f in personas._anotaciones_leer_tabla(s.T_PERSONAS, CAMPOS, "(Posible_proveedor,eq,%s)" % MARCA):
            if f.get("Posible_proveedor") != MARCA or personas.ficha_fuera(f):
                continue                     # la garantía es ESTA comprobación, no el `where`
            ident = f.get("Id")
            if isinstance(ident, bool) or not isinstance(ident, int):
                raise personas.PortalNoCargo("Una ficha marcada llegó sin número.")
            filas.append({"Id": ident, "nombre": personas._celda_texto(f.get("nombre")),
                          "telefono": personas._celda_texto(f.get("telefono")),
                          "instrumento": _texto_de_lista(f.get("instrumento")), "genero": _texto_de_lista(f.get("genero")),
                          "precio_referencia": _precio(f.get("Precio_referencia"))})
        filas.sort(key=lambda x: (personas.clave_nombre(x["nombre"]) or "", x["Id"]))
    except Exception as e:  # noqa: BLE001 — se dice que falló; nunca una lista corta ni un cero
        print("[proveedores] %s" % type(e).__name__)
        return 502, {"ok": False, "error": MENSAJE_502}
    return 200, {"ok": True, "total": len(filas), "filas": filas}
