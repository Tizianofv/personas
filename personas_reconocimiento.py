# -*- coding: utf-8 -*-
"""LAS PUERTAS DEL PROGRAMA RECONOCIMIENTO (contrato 2.3, P1 a P3, de `disenos/identificador-facial/programa/CONTRATOS.md`).

Cabecera `X-Personas-Reconocimiento-Llave`, variable `PERSONAS_RECONOCIMIENTO_LLAVE` (no abre nada más; vacía = puerta cerrada, 401).
La llave la mira `servidor.py` antes de leer el cuerpo y antes de la base.
  POST /api/servicio/personas/reconocimiento/buscar         (P1) la búsqueda de Lucy (`buscar_para_lucy`)
  POST /api/servicio/personas/reconocimiento/fichas-por-id  (P2) como `proyectos/nombres` (`nombres_por_id`), y cada ficha viva con `unidas`
  POST /api/servicio/personas/reconocimiento/crear          (P3) «No está: registrar»

P3 pide `{"envio": "<id del intento>", "datos": {…}, "quien": {"tecnico_id", "nombre"}}`. La ficha nace por el mismo camino que
`/nueva` (`personas_escrituras.crear_persona`, la puerta). Respuestas:
  200 {"ok": true, "persona": <ficha entera, con "avisos" si la puerta los da>}
  409 telefono_repetido | correo_repetido (con `de`) | mismo_valor; 400 forma_invalida: no se creó.
  502 sin `sin_confirmar`: no se creó. 502 `creada_sin_confirmar` con `id`: la ficha nació. 502 con `sin_confirmar` y sin `id`: la
  escritura salió y no se sabe si quedó.
Repetir el mismo `envio` con el mismo cuerpo no crea otra: devuelve lo mismo (200, o el «no se sabe»). Esa memoria dura 10 minutos y
es de este proceso (`_una_sola_ficha`; la del portal es copia de la App y solo la usan sus acciones). `quien` se exige y no se guarda:
la ficha no tiene dónde.
"""
import copy
import threading
import time

import base
import personas
import personas_escrituras
import personas_servicio_rutas

CABECERA_LLAVE = "X-Personas-Reconocimiento-Llave"
LLAVE_ENV = "PERSONAS_RECONOCIMIENTO_LLAVE"
RUTA_BUSCAR = "/api/servicio/personas/reconocimiento/buscar"
RUTA_FICHAS = "/api/servicio/personas/reconocimiento/fichas-por-id"
RUTA_CREAR = "/api/servicio/personas/reconocimiento/crear"

# Los campos de `datos`: los de `/nueva` que nombra el contrato. Todos texto.
CAMPOS_DE_CREAR = ("nombre", "telefono", "telefono_2", "email", "email_2", "instagram", "notas", "instrumento", "genero", "cumpleanos")
ENVIO_LARGO_MAX = 100

ERROR_PEDIDO = ("El pedido de crear es {\"envio\": \"…\", \"datos\": {nombre y, si se quiere, %s}, "
                "\"quien\": {\"tecnico_id\": entero, \"nombre\": \"…\"}}, con los datos en texto." % ", ".join(CAMPOS_DE_CREAR[1:]))
ERROR_NO_SE_CREO = "No se creó nada. Personas no responde. Inténtalo en un momento."
ERROR_NO_SE_SABE = ("No se sabe si la ficha quedó creada. No la des por creada ni por perdida: búscala antes de volver a registrarla.")
ERROR_NACIO = ("La persona se creó (ficha n.º %s), pero no se pudo confirmar que sus datos quedaron bien guardados. NO la crees otra "
               "vez: búscala y mira cómo quedó.")


def buscar(cuerpo):
    return personas_servicio_rutas.buscar_para_lucy(base, cuerpo)


def fichas_por_id(cuerpo):
    return personas_servicio_rutas.nombres_por_id(base, cuerpo, con_unidas=True)


def _pedido_valido(cuerpo):
    if not isinstance(cuerpo, dict) or set(cuerpo) != {"envio", "datos", "quien"}:
        return False
    envio, datos, quien = cuerpo["envio"], cuerpo["datos"], cuerpo["quien"]
    return (isinstance(envio, str) and 0 < len(envio.strip()) <= ENVIO_LARGO_MAX
            and isinstance(datos, dict) and set(datos) <= set(CAMPOS_DE_CREAR) and all(isinstance(v, str) for v in datos.values())
            and bool(datos.get("nombre", "").strip())
            and isinstance(quien, dict) and set(quien) == {"tecnico_id", "nombre"}
            and type(quien["tecnico_id"]) is int and quien["tecnico_id"] > 0
            and isinstance(quien["nombre"], str) and bool(quien["nombre"].strip()))


def _nacio(ficha_id):
    return 502, {"ok": False, "motivo": "creada_sin_confirmar", "sin_confirmar": True, "id": ficha_id, "error": ERROR_NACIO % ficha_id}


def _crear(datos):
    """La creación, una sola vez. Nunca levanta: siempre `(código, cuerpo)`."""
    # Un teléfono sin un solo dígito se perdería callado (`normalizar_telefono` lo vuelve vacío): se rechaza.
    if any(datos.get(c, "").strip() and not personas.normalizar_telefono(datos[c]) for c in ("telefono", "telefono_2")):
        return 400, {"ok": False, "motivo": "forma_invalida", "error": "El teléfono no tiene dígitos. No se creó nada."}
    try:
        personas_escrituras.sonda_de_tabla()     # como `/nueva`: si Personas no se puede leer, no sale ninguna escritura
        rec = personas_escrituras.crear_persona(datos)
    except personas_escrituras.PersonaRechazada as e:
        return e.codigo, dict(e.datos, ok=False)
    except ValueError as e:                      # p. ej. el cumpleaños que no es DD/MM
        return 400, {"ok": False, "motivo": "forma_invalida", "error": "%s. No se creó nada." % e}
    except Exception as e:                       # noqa: BLE001
        print("[warn] reconocimiento: no se pudo crear (%s)" % type(e).__name__)
        if base.escrituras_mandadas_en_este_pedido() > 0:
            return 502, {"ok": False, "sin_confirmar": True, "error": ERROR_NO_SE_SABE}
        return 502, {"ok": False, "error": ERROR_NO_SE_CREO}
    ficha_id = rec["Id"]
    if rec.get("_sin_confirmar"):
        return _nacio(ficha_id)
    try:                                         # la ficha ENTERA, releída: es lo que se contesta
        ficha = base.nc("GET", "/api/v2/tables/%s/records/%d" % (base.T_PERSONAS, ficha_id))
        if not isinstance(ficha, dict) or ficha.get("Id") != ficha_id:
            raise ValueError("la relectura no es la ficha")
    except Exception as e:                       # noqa: BLE001
        print("[warn] reconocimiento: la ficha nació y no se pudo releer (%s)" % type(e).__name__)
        return _nacio(ficha_id)
    if rec.get("avisos"):
        ficha = dict(ficha, avisos=rec["avisos"])
    return 200, {"ok": True, "persona": ficha}


MEMORIA_S = 600                  # los 10 minutos del contrato
MEMORIA_MAX = 2000
_MEMORIA = {}                    # envío -> {datos, lock, respuesta, t, usos}
_MEMORIA_LOCK = threading.Lock()


def _una_sola_ficha(envio, datos):
    """`_crear(datos)` una sola vez por `envio` y datos: dos a la vez se esperan, y repetir lo recordado no vuelve a escribir. Se recuerda
    lo que creó y lo que no se sabe si creó; un rechazo o un «no se creó» no, y el mismo envío puede volver a intentarse."""
    with _MEMORIA_LOCK:
        ahora = time.monotonic()
        for k in [k for k, e in _MEMORIA.items() if not e["usos"] and ahora - e["t"] > MEMORIA_S]:
            del _MEMORIA[k]
        e = _MEMORIA.get(envio)
        if e is None or e["datos"] != datos:
            while len(_MEMORIA) >= MEMORIA_MAX:
                libre = next((k for k, x in _MEMORIA.items() if not x["usos"]), None)
                if libre is None:
                    break
                del _MEMORIA[libre]
            e = _MEMORIA[envio] = {"datos": dict(datos), "lock": threading.Lock(), "respuesta": None, "t": ahora, "usos": 0}
        e["usos"] += 1
    try:
        with e["lock"]:
            if e["respuesta"] is not None:
                return copy.deepcopy(e["respuesta"])
            codigo, cuerpo = _crear(datos)
            if codigo == 200 or cuerpo.get("sin_confirmar"):
                e["respuesta"], e["t"] = copy.deepcopy((codigo, cuerpo)), time.monotonic()
            return codigo, cuerpo
    finally:
        with _MEMORIA_LOCK:
            e["usos"] -= 1


def crear(cuerpo):
    if not _pedido_valido(cuerpo):
        return 400, {"ok": False, "motivo": "forma_invalida", "error": ERROR_PEDIDO}
    return _una_sola_ficha(cuerpo["envio"].strip(), cuerpo["datos"])


RUTAS = {RUTA_BUSCAR: buscar, RUTA_FICHAS: fichas_por_id, RUTA_CREAR: crear}
