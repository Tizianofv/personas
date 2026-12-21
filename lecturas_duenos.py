# -*- coding: utf-8 -*-
"""LO QUE PERSONAS LEE DE LOS DUEÑOS, POR SUS RUTAS (P7 de «Personas sin NocoDB», diseño aprobado 18-dic-2026: cada programa
lee lo suyo y los demás le piden al dueño; ningún dato de otro dueño se lee ya por NocoDB desde este módulo).

  · SESIONES (la App de registro): `POST /api/servicio/personas/sesiones`, cabecera `X-Personas-Lectura-Llave`
    (`base.PERSONAS_LECTURA_LLAVE`, la misma que abre `GET /api/asistencias?persona_id=`), cuerpo `{"telefonos": [...]}`
    (de 1 a 20 teléfonos en la forma canónica de Personas). Respuesta `{"sesiones": [filas completas], "conteo": {clave: n}}`.
    Dirección: `base.SESIONES_BASE`.
  · MERCADEO: `POST /api/servicio/mercadeo/personas/envios`, cabecera `X-Personas-Mercadeo-Llave` con la variable
    `base.MERCADEO_ENVIOS_PERSONAS_LLAVE` (no la de `PERSONAS_MERCADEO_LLAVE`, que es otra puerta de Personas), cuerpo
    `{"fichas": [...]}` (de 1 a 200 enteros). Respuesta `{"ok": true, "envios": [filas completas]}`. Dirección: `base.MERCADEO_URL`.
    Sin valor en la variable, la ruta nace cerrada.

Lo que sale de aquí: la lista (o el conteo) SOLO si la respuesta es la forma que dice el contrato. Cualquier otra cosa levanta
`LecturaNoSeSupo`: una caída, un corte, un tope pasado, un 401, un 503, una respuesta que no cuadra. Nunca una lista vacía ni un 0
por defecto: quien llama decide qué mostrar cuando no se pudo leer, y no puede confundir «no hay» con «no se pudo mirar».

Fallos (todos son `LecturaNoSeSupo`, que es un `RuntimeError`):
  · sin llave o sin dirección configurada: no se llama, se levanta.
  · caída, sin conexión, tope pasado o conexión cortada: se levanta (`OSError` dentro, con el tipo, nunca el texto del pedido).
  · código que no es 2xx (400, 401, 503...): se levanta con el código; nunca se toma como lista vacía.
"""
import http.client
import json
import urllib.error
import urllib.request

import base as _base

SESIONES_RUTA = "/api/servicio/personas/sesiones"
SESIONES_CABECERA = "X-Personas-Lectura-Llave"
SESIONES_TELEFONOS_MAX = 20

MERCADEO_RUTA = "/api/servicio/mercadeo/personas/envios"
MERCADEO_CABECERA = "X-Personas-Mercadeo-Llave"
MERCADEO_FICHAS_MAX = 200

# Tope de espera a cada dueño (número de diseño, no medido). Igual que el de Sesiones de las asistencias.
TOPE_SEG = 10


class LecturaNoSeSupo(RuntimeError):
    """No se pudo leer al dueño, o lo que contestó no es la forma que dice el contrato. Quien llama lo muestra como «no se pudo medir»."""

    def __init__(self, motivo, codigo=None):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo = codigo


def _pedir(dueno, direccion, ruta, cabecera, llave, cuerpo):
    """Una llamada POST con cuerpo JSON. Devuelve el cuerpo ya leído (dict) si el código es 2xx; si no, levanta `LecturaNoSeSupo`."""
    if not direccion:
        raise LecturaNoSeSupo(f"falta la dirección de {dueno}")
    if not llave:
        raise LecturaNoSeSupo(f"falta la llave de Personas para {dueno}")
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    cabeceras = {"Accept": "application/json", "Content-Type": "application/json; charset=utf-8", cabecera: llave}
    req = urllib.request.Request(direccion + ruta, data=datos, method="POST", headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=TOPE_SEG) as r:
            codigo, crudo = r.status, r.read()
    except urllib.error.HTTPError as e:
        raise LecturaNoSeSupo(f"{dueno} contestó {e.code}", codigo=e.code) from None
    except (OSError, http.client.HTTPException) as e:        # sin conexión, tope pasado, conexión cortada
        raise LecturaNoSeSupo(f"no hubo respuesta de {dueno} ({type(e).__name__})") from None
    if not (200 <= codigo < 300):
        raise LecturaNoSeSupo(f"{dueno} contestó {codigo}", codigo=codigo)
    try:
        cuerpo_leido = json.loads(crudo.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise LecturaNoSeSupo(f"{dueno} contestó algo que no se pudo leer") from None
    if not isinstance(cuerpo_leido, dict):
        raise LecturaNoSeSupo(f"{dueno} no mandó un objeto")
    return cuerpo_leido


def _filas_completas(lista, dueno):
    if not isinstance(lista, list) or not all(isinstance(f, dict) for f in lista):
        raise LecturaNoSeSupo(f"{dueno} no mandó una lista de filas")
    return lista


def sesiones_de_telefonos(claves):
    """`(filas, conteo)` de las sesiones de esos teléfonos. `claves`: teléfonos ya en la forma canónica de Personas
    (`clave_telefono`); se quitan los repetidos. Más de 20 se piden en trozos de 20. Una lista vacía no llama a Sesiones.
    `conteo` trae una entrada por cada clave pedida (un entero); una clave que falta en la respuesta levanta."""
    pedidas = list(dict.fromkeys(str(c) for c in claves))
    filas, conteo = [], {}
    for i in range(0, len(pedidas), SESIONES_TELEFONOS_MAX):
        trozo = pedidas[i:i + SESIONES_TELEFONOS_MAX]
        datos = _pedir("Sesiones", _base.SESIONES_BASE, SESIONES_RUTA, SESIONES_CABECERA,
                       _base.PERSONAS_LECTURA_LLAVE, {"telefonos": trozo})
        filas += _filas_completas(datos.get("sesiones"), "Sesiones")
        cuenta = datos.get("conteo")
        if not isinstance(cuenta, dict):
            raise LecturaNoSeSupo("Sesiones no mandó el conteo")
        for c in trozo:
            n = cuenta.get(c)
            if isinstance(n, bool) or not isinstance(n, int) or n < 0:
                raise LecturaNoSeSupo("Sesiones no mandó el conteo de un teléfono")
            conteo[c] = n
    return filas, conteo


def envios_de_fichas(ficha_ids):
    """Los envíos de Mercadeo que llevan alguna de esas fichas, TODOS (aceptados, no salió, quitados y los que siguen por salir):
    quien llama decide cuáles cuentan. De 1 a 200 fichas; lista vacía no llama. Levanta si Mercadeo no contesta o cuadra mal."""
    ids = list(dict.fromkeys(ficha_ids))
    if not ids:
        return []
    if len(ids) > MERCADEO_FICHAS_MAX or not all(isinstance(i, int) and not isinstance(i, bool) and 0 < i < 10 ** 9 for i in ids):
        raise LecturaNoSeSupo("fichas que no se pueden pedir a Mercadeo")
    datos = _pedir("Mercadeo", _base.MERCADEO_URL, MERCADEO_RUTA, MERCADEO_CABECERA,
                   _base.MERCADEO_ENVIOS_PERSONAS_LLAVE, {"fichas": ids})
    if datos.get("ok") is not True:
        raise LecturaNoSeSupo("Mercadeo no mandó ok")
    return _filas_completas(datos.get("envios"), "Mercadeo")
