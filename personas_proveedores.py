# -*- coding: utf-8 -*-
"""LA LISTA DE PROVEEDORES para Compras (`GET /api/personas/proveedores`), la misma respuesta que da la App de registro
(`proveedores.proveedores_lista`, main 5666692e). Solo lee.

Y EL PRECIO DE REFERENCIA (`POST /api/personas/<id>/precio-referencia`), el mismo camino, pedido y respuestas que da la App
(`Handler.personas_precio_referencia` y `proveedores_editar`): la única escritura de aquí es la puerta de fichas del portal
(`personas.editar_persona_portal`), la que la App usa hoy al reenviar. Compras no escribe la ficha: la escribe Personas.

Puerta de las dos, en este orden: la llave de Compras (`X-Compras-Llave` contra `COMPRAS_LLAVE_SERVICIO`; sin ella, con otra o vacía: 401) y la
identidad firmada con esa llave que Compras ya manda (sin ella 401, mal firmada o vencida 403). El permiso de la persona no se mira
aquí: lo decide el programa que muestra (PRINCIPIOS 2).
"""
import hmac
import re
import threading

import identidad_firmada
import personas
import personas_portal_escritura

RUTA = "/api/personas/proveedores"
CABECERA_LLAVE = "X-Compras-Llave"
MARCA = "Si"
CAMPOS = "Id,nombre,telefono,instrumento,genero,Precio_referencia,Posible_proveedor,unida_a,quitada_el"
MENSAJE_502 = "No se pudo leer la lista de proveedores. Inténtalo en un momento."
ERROR_SIN_LLAVE = {"error": "llave de servicio inválida"}
ERROR_SIN_IDENTIDAD = {"error": "no autorizado", "puerta": True}
ERROR_IDENTIDAD = {"error": "identidad no firmada por la App, o vencida"}
ERROR_SIN_FILTROS = {"ok": False, "error": "Esta lista no tiene filtros ni páginas."}

RUTA_PRECIO = r"/api/personas/(\d{1,9})/precio-referencia"
EDITABLES_DE_PRECIO = {"Precio_referencia": "Precio de referencia"}     # lo ÚNICO que esta ruta escribe
ERROR_SIN_CLAVE_DE_ENVIO = {"ok": False, "error": "falta la llave de envío (clave_envio): sin ella un doble toque guardaría dos veces"}
ERROR_SIN_COLUMNA = ("La base todavía no tiene la columna «Precio de referencia» en personas, o no es un número: "
                     "no se guardó nada. Avisa a Tiziano antes de repetirlo.")
TOPE_CUERPO = 1_048_576                                  # el de la App (`TOPE_CUERPO_BYTES`)
ERROR_LARGO = {"error": "El largo del pedido no es válido. No se guardó nada."}
ERROR_GRANDE = {"error": "El pedido es demasiado grande. No se guardó nada."}
SIN_NOMBRE = "alguien que no se identificó"              # `FIRMA_ANONIMA` de la App
# Un candado por ficha para esta ruta: dos precios a la vez sobre la misma ficha entran uno tras otro, y el segundo ve lo que dejó el
# primero (409 si partía del valor de antes). No cubre al portal editando la misma ficha a la vez (usa la puerta sin este candado).
_CANDADOS = {}
_CANDADOS_LOCK = threading.Lock()


def puerta(cabeceras, llave):
    """`None` si puede pasar, o `(codigo, cuerpo)` del rechazo."""
    return _entrar(cabeceras, llave)[0]


def _entrar(cabeceras, llave):
    """`(rechazo, None)` o `(None, datos de la identidad firmada)`."""
    pedida = str(cabeceras.get(CABECERA_LLAVE) or "")
    if not llave or not hmac.compare_digest(pedida.encode("utf-8", "replace"), llave.encode("utf-8")):
        return (401, ERROR_SIN_LLAVE), None
    valor = cabeceras.get(identidad_firmada.IDENTIDAD_CABECERA)
    firma = cabeceras.get(identidad_firmada.FIRMA_CABECERA)
    if valor is None and firma is None:
        return (401, ERROR_SIN_IDENTIDAD), None
    try:
        datos = identidad_firmada.verificar(valor, firma, llave)
    except identidad_firmada.IdentidadNoValida:
        return (403, ERROR_IDENTIDAD), None
    return None, datos


def largo_del_cuerpo(valor):
    """`(largo, None)` del `Content-Length`, o `(None, (codigo, cuerpo))`: la misma regla que `largo_declarado` de la App."""
    if valor is None:
        return 0, None
    if not re.fullmatch(r"[0-9]{1,18}", str(valor).strip()):
        return None, (400, ERROR_LARGO)
    n = int(str(valor).strip())
    if n > TOPE_CUERPO:
        return None, (413, ERROR_GRANDE)
    return n, None


def precio_de_referencia(ruta, persona_id, cabeceras, crudo, llave):
    """`POST /api/personas/<id>/precio-referencia` -> `(codigo, cuerpo)`. Cuerpo: `{id, cambios: {Precio_referencia: texto},
    base: {Precio_referencia: texto de antes}, clave_envio}`. Solo dice «guardado» si la puerta releyó lo escrito."""
    rechazo, datos = _entrar(cabeceras, llave)
    if rechazo:
        return rechazo
    try:
        cuerpo = personas_portal_escritura.leer_cuerpo(crudo)
    except ValueError as e:
        return 400, {"error": str(e)}
    if not isinstance(cuerpo, dict) or not personas_portal_escritura.llave_de_envio(cuerpo):
        return 400, dict(ERROR_SIN_CLAVE_DE_ENVIO)
    # Quién escribe sale SOLO de la identidad firmada (la regla de `firma_escrita` de la App), nunca del cuerpo.
    quien = " ".join(datos["nombre"].replace("·", "-").split())[:80] or SIN_NOMBRE
    try:
        (codigo, salida), repetido = personas_portal_escritura.una_vez(
            "proveedor-editar", ruta, cuerpo, lambda: _guardar_precio(persona_id, cuerpo, quien),
            exito=lambda r: r[0] == 200 and r[1].get("estado") == "guardado")
    except Exception as e:  # noqa: BLE001 — si ya salió una escritura, no se sabe si quedó; si no, no se guardó nada
        print("[proveedores] precio: %s" % type(e).__name__)
        return personas_portal_escritura._error_inesperado()
    return codigo, (dict(salida, ya_guardado=True) if repetido else salida)


def _guardar_precio(persona_id, cuerpo, quien):
    """Las guardas de `proveedores_validar` de la App (antes de escribir) y la puerta de fichas."""
    sin_escribir = personas.FICHA_ERROR_SIN_ESCRIBIR
    cambios = cuerpo.get("cambios")
    if not isinstance(cambios, dict) or not cambios:
        return 400, {"error": "no hay nada que guardar. " + sin_escribir}
    fuera = sorted(str(c) for c in cambios if c not in EDITABLES_DE_PRECIO)
    if fuera:
        return 400, {"error": "esos campos no se pueden escribir desde aquí: %s. %s" % (", ".join(fuera), sin_escribir),
                     "campos_rechazados": fuera}
    ident = cuerpo.get("id")
    if isinstance(ident, bool) or not isinstance(ident, int) or ident != persona_id:
        return 400, {"error": "el número de la ficha no coincide con el de la dirección. " + sin_escribir}
    try:
        formas, _ = personas.formas_de_ficha(EDITABLES_DE_PRECIO, multiples=False)
    except Exception as e:  # noqa: BLE001
        print("[proveedores] editar: no se pudo leer las columnas (%s)" % type(e).__name__)
        return 502, {"error": "No se pudo leer cómo es la tabla de personas. " + sin_escribir}
    if formas.get("Precio_referencia", {}).get("tipo") != "numero":
        return 502, {"error": ERROR_SIN_COLUMNA, "estado": "no_guardado"}
    with _CANDADOS_LOCK:
        candado = _CANDADOS.setdefault(persona_id, threading.Lock())
    with candado:
        codigo, datos = personas.editar_persona_portal(persona_id, cuerpo, quien)
    if codigo == 200 and datos.get("estado") in ("guardado", "sin_cambios"):
        datos["precio_referencia"] = _precio((datos.get("base") or {}).get("Precio_referencia"))
    return codigo, datos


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
