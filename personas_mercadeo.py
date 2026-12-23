# -*- coding: utf-8 -*-
"""LAS DOS RUTAS DE MERCADEO QUE ANOTAN EN LAS PERSONAS (P7, F5 de `disenos/personas-programa-aparte/UNA-SOLA-PUERTA.md`).

  POST /api/servicio/personas/mercadeo/baja   -> `personas.baja_de_natalia`   (la App: POST /api/servicio/mercadeo/baja, `Handler.mercadeo_baja`)
  POST /api/servicio/personas/mercadeo/foto   -> `personas.foto_de_natalia`    (la App: POST /api/servicio/mercadeo/foto, `Handler.mercadeo_foto`)

Cada función devuelve `(codigo, cuerpo)`, igual que la de la App, y las dos escriben solo la tabla de anotaciones, con `anotar_permiso`
(baja) y `anotar_foto` (foto). La llave (`PERSONAS_MERCADEO_LLAVE`, cabecera `X-Personas-Mercadeo-Llave`) la mira `servidor.py` ANTES de
leer el cuerpo. No es la llave que la App usa con Natalia (`MERCADEO_LLAVE_SERVICIO`). Desde el 22-dic-2026 Natalia tiene
`PERSONAS_MERCADEO_LLAVE` y pide la baja directo a este programa.

Además, las tres rutas POR FICHA del programa Mercadeo (llave `MERCADEO_ENVIOS_PERSONAS_LLAVE`, no la de arriba; misma cabecera, más
X-Personas-Mercadeo-Quien): `.../mercadeo/ficha/baja`,
`.../mercadeo/ficha/quitar-baja` y `.../mercadeo/ficha/foto`.

Que el código de las funciones es el de la App (`8c9d21a`) se comprobó el 9-nov-2026 por `ast.unparse` (sin docstrings, con `S.` y `_base.`
normalizados a los nombres del programa): `baja_de_natalia`, `foto_de_natalia`, `anotar_permiso`, `anotar_foto`, `anotar_origen_al_nacer`
y `_puerta_recibir` quedaban ese día iguales salvo el prefijo `S.` (y `_candado_de_ficha` sin prefijo en el programa). Las respuestas y los pedidos a NocoDB están en `contrato_dorado/mercadeo.json` (ver `tests/test_mercadeo_servicio.py`).

Lo que NO está aquí: `anotar_origen_al_nacer` NO tiene ruta: la llama solo `_puerta_recibir`
(`personas.py`), con las altas, así que no hace falta una ruta para él.
"""
import personas


# ---------- LO QUE PIDE EL PROGRAMA MERCADEO DESDE SU PANTALLA: por ficha y con la persona que aprieta el botón ----------
# Otra llave (`MERCADEO_ENVIOS_PERSONAS_LLAVE`) y la misma escritura (`anotar_permiso`, `anotar_foto`); aquí solo se valida la forma del pedido. `quien` llega de la cabecera
# X-Personas-Mercadeo-Quien (lo pone Mercadeo, no el cuerpo), `cuando` lo pone el servidor y el «desde dónde» va en la `nota` del renglón.
NOTA_DESDE_MERCADEO = "Anotado desde Mercadeo"
_SIN = "No se anotó nada."


def _ficha_y_claves(pedido, obligatorias, opcionales=()):
    """`(ficha, None)` o `(None, respuesta 400)`, sin leer ni escribir nada."""
    claves = set(pedido) if isinstance(pedido, dict) else None
    if claves is None or not set(obligatorias) <= claves <= set(obligatorias) | set(opcionales):
        return None, _malo("El pedido tiene que traer: %s%s." % (", ".join(obligatorias), "; puede traer: " + ", ".join(opcionales) if opcionales else ""))
    ficha = pedido["ficha"]
    if isinstance(ficha, bool) or not isinstance(ficha, int) or not 0 < ficha < 10 ** 9:
        return None, _malo("`ficha` tiene que ser el número de la ficha.")
    return ficha, None


def _malo(frase):
    return 400, {"ok": False, "estado": "pedido_malo", "error": frase + " " + _SIN}


def baja_de_ficha(pedido, quien):
    """`{ficha, canal?, dicho_el?}`: anota la baja. Anotar una baja no pide `visto` ni `confirmo`."""
    ficha, no = _ficha_y_claves(pedido, ("ficha",), ("canal", "dicho_el"))
    if no:
        return no
    cuerpo = {"valor": "baja", "canal": pedido.get("canal"), "dicho_el": pedido.get("dicho_el"), "nota": NOTA_DESDE_MERCADEO}
    return personas.anotar_permiso_sin_visto(ficha, cuerpo, quien)


def quitar_baja_de_ficha(pedido, quien):
    """`{ficha}` pregunta: sin escribir, 409 `pide_confirmar` con quién, por dónde y desde cuándo está la baja y su `renglon_visto`.
    `{ficha, confirmo: true, visto: <renglon_visto>}` la quita: queda «sin preguntar», nunca «sí»."""
    ficha, no = _ficha_y_claves(pedido, ("ficha",), ("confirmo", "visto"))
    if no:
        return no
    confirmo = pedido.get("confirmo", False)
    if confirmo is not True and confirmo is not False:
        return _malo("`confirmo` tiene que ser verdadero o falso.")
    cuerpo = {"valor": "sin_preguntar", "nota": NOTA_DESDE_MERCADEO, "confirmo": confirmo}
    if not confirmo:
        return personas.anotar_permiso_sin_visto(ficha, cuerpo, quien, solo_quitar_baja=True)
    if "visto" not in pedido:
        return _malo("Para confirmar falta `visto`: el `renglon_visto` de la baja que se le mostró a la persona.")
    return personas.anotar_permiso(ficha, dict(cuerpo, visto=pedido["visto"]), quien, solo_quitar_baja=True)


def foto_de_ficha(pedido, quien):
    """`{ficha, valor}` (`si` | `no`): el permiso de fotos. Gana lo último; no pide `visto` ni `confirmo`."""
    ficha, no = _ficha_y_claves(pedido, ("ficha", "valor"))
    if no:
        return no
    return personas.anotar_foto(ficha, pedido["valor"], quien, nota=NOTA_DESDE_MERCADEO)


def baja(pedido):
    """`POST .../mercadeo/baja` -> `(codigo, cuerpo)`. Ya pasó la llave. El pedido sin parsear (`None`) lo rechaza `baja_de_natalia` con 400."""
    return personas.baja_de_natalia(pedido)


def foto(pedido):
    """`POST .../mercadeo/foto` -> `(codigo, cuerpo)`. Ya pasó la llave."""
    return personas.foto_de_natalia(pedido)
