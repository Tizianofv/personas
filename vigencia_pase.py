# -*- coding: utf-8 -*-
"""¿SIGUE VALIENDO esta entrada? Pregunta a Credenciales (`POST /api/pase/vigente`) con copia en memoria. Copiar TAL CUAL en cada
programa en Python con sesión propia (contrato `disenos/credenciales-casillas-de-verdad/CONTRATO-CORTE.md`, §2 y §3).

Cómo se usa (la cookie, los permisos y los avisos son de cada programa, no de aquí):
  1. Al entrar, el canje va con `"corte": true`. Antes de canjear se toma `desde = ahora()`; si el canje sale bien se guarda el entero
     `corte` en la sesión y se llama `recordar(persona, destino, corte, datos_del_canje, desde)`: el canje cuenta como la primera respuesta.
  2. En cada página o pedido de datos con sesión (nunca por archivos): `preguntar(persona, destino, corte)`. Una sesión sin marca manda 0.
     Devuelve `(estado, datos)`:
       VIGENTE    `datos` trae los campos que daría hoy el canje: la identidad de ESTE pedido se arma con ellos, no con la cookie.
       FUERA      `datos["motivo"]` (`cerrada`, `sin_acceso`): borrar la cookie y tratarlo como sin sesión.
       SIN_SABER  `datos` es None: no atender, no borrar la cookie, no redirigir solo.

Los plazos: una respuesta sirve 30 s; la pregunta espera 2 s como mucho; tras un fallo no se repite en 5 s; sin respuesta se sigue con la
última hasta que tenga 120 s. La edad se cuenta desde que SALIÓ la pregunta. Por cada (persona, destino, corte) hay una sola pregunta en
vuelo: los pedidos que lleguen mientras tanto esperan esa misma (nunca más de lo que le queda de sus 2 s). La pregunta va en un hilo
aparte: el tope es del reloj entero, aunque el otro lado conteste gota a gota, y nada se espera con el candado tomado.

Variables (solo nombres): CREDENCIALES_CANJE_URL (o CREDENCIALES_URL si no está) y CREDENCIALES_LLAVE_SERVICIO."""
import copy
import json
import os
import threading
import time
import urllib.request

VIGENTE, FUERA, SIN_SABER = "vigente", "fuera", "sin_saber"
SIRVE_SEG = 30         # hasta aquí no se vuelve a preguntar
TOPE_SEG = 2           # lo más que se espera una respuesta
RESPIRO_SEG = 5        # tras un fallo no se vuelve a preguntar
GRACIA_SEG = 120       # sin respuesta, hasta aquí vale la última
CABECERA_LLAVE = "X-Credenciales-Llave"
RUTA = "/api/pase/vigente"

_reloj = time.monotonic
_candado = threading.Lock()
_copias = {}           # (persona, destino, corte) -> (desde, estado, datos)
_vuelos = {}           # (persona, destino, corte) -> (desde, Event)
_fallos = {}           # (persona, destino, corte) -> cuando


class _SinRedirigir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):          # la llave no viaja a otra dirección
        return None


_abridor = urllib.request.build_opener(_SinRedirigir)


def ahora():
    """El reloj de las copias: lo que se pasa como `desde` a `recordar`."""
    return _reloj()


def olvidar_todo():
    with _candado:
        _copias.clear()
        _vuelos.clear()
        _fallos.clear()


def _guardar(clave, desde, estado, datos):
    """Con el candado tomado. Una respuesta que salió antes que la guardada no la pisa."""
    vieja = _copias.get(clave)
    if vieja is None or vieja[0] <= desde:
        _copias[clave] = (desde, estado, datos)
    _fallos.pop(clave, None)
    for otra in [k for k, v in _copias.items() if desde - v[0] > GRACIA_SEG]:      # lo que ya no sirve para nada
        del _copias[otra]


def recordar(persona, destino, corte, datos, desde):
    """La respuesta del canje, como primera respuesta buena de esa sesión."""
    with _candado:
        _guardar((persona, destino, corte), desde, VIGENTE, copy.deepcopy(datos))


def _leer(persona, destino, corte):
    """`(estado, datos)` de Credenciales. Levanta si no contesta un sí o un no con la forma del contrato."""
    base = (os.environ.get("CREDENCIALES_CANJE_URL") or os.environ.get("CREDENCIALES_URL") or "").strip().rstrip("/")
    llave = os.environ.get("CREDENCIALES_LLAVE_SERVICIO", "").strip()
    if not base.startswith(("http://", "https://")) or not llave:
        raise ValueError("sin configurar")
    pedido = urllib.request.Request(base + RUTA, data=json.dumps({"persona": persona, "destino": destino, "corte": corte}).encode("utf-8"),
                                    method="POST", headers={"Content-Type": "application/json", CABECERA_LLAVE: llave})
    with _abridor.open(pedido, timeout=TOPE_SEG) as r:
        if r.status != 200:
            raise ValueError("estado")
        d = json.loads(r.read(65536).decode("utf-8"))
    if d.get("vigente") is True and d.get("tecnico_id") == persona:
        return VIGENTE, d
    if d.get("vigente") is False:
        return FUERA, {"motivo": str(d.get("motivo") or "")}
    raise ValueError("forma")


def _pedir(clave, vuelo):
    try:
        estado, datos = _leer(*clave)
        with _candado:
            _guardar(clave, vuelo[0], estado, datos)
    except Exception as e:  # noqa: BLE001  (red, tiempo, estado, forma: todo es «no se sabe»)
        with _candado:
            _fallos[clave] = _reloj()
        print("[vigencia] no se pudo comprobar (%s)" % type(e).__name__, flush=True)
    finally:
        with _candado:
            if _vuelos.get(clave) is vuelo:
                del _vuelos[clave]
        vuelo[1].set()


def _de_reserva(copia, t):
    """Lo que vale cuando no se pudo preguntar."""
    if copia is not None and t - copia[0] <= GRACIA_SEG:
        return copia[1], copy.deepcopy(copia[2])
    return SIN_SABER, None


def preguntar(persona, destino, corte):
    clave = (persona, destino, corte)
    with _candado:
        t = _reloj()
        copia = _copias.get(clave)
        if copia is not None and t - copia[0] < SIRVE_SEG:
            return copia[1], copy.deepcopy(copia[2])
        vuelo = _vuelos.get(clave)
        if vuelo is None or t - vuelo[0] >= TOPE_SEG:        # no hay, o el que había ya se pasó de su tope
            if clave in _fallos and t - _fallos[clave] < RESPIRO_SEG:
                return _de_reserva(copia, t)
            vuelo = _vuelos[clave] = (t, threading.Event())
            try:
                threading.Thread(target=_pedir, args=(clave, vuelo), daemon=True).start()
            except RuntimeError:                              # no hay hilo que dar
                del _vuelos[clave]
                return _de_reserva(copia, t)
        falta = vuelo[0] + TOPE_SEG - t
    vuelo[1].wait(max(0, falta))
    with _candado:
        t = _reloj()
        copia = _copias.get(clave)
        if copia is not None and copia[0] >= vuelo[0]:
            return copia[1], copy.deepcopy(copia[2])
        if not vuelo[1].is_set():
            _fallos[clave] = t
        return _de_reserva(copia, t)
