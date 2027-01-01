# -*- coding: utf-8 -*-
"""EL RELOJ DE CLIENTES (E28b, `disenos/correos-de-clientes-flujo/CONSTRUIR-PRECISO-3.md`): una ficha que dice «no» en `es_cliente`
y tiene una reserva a su teléfono, un pago en Caja o un proyecto de Proyectos pasa a «si». Un «no» que una persona puso en la pantalla
(`personas.es_cliente_puesto_a_mano`) no se toca. Corre siempre: no tiene apagador.

Cada vuelta mira las fichas vivas (no unidas, no quitadas, no del equipo) con `es_cliente` = «no», y pregunta a tres dueños:
  · reserva: Sesiones, por teléfono (`base._sesiones_por_telefono`, la misma lectura que el borrado). La asistencia a una sesión no cuenta.
  · pago: Caja (`pagos_caja.leer_que_cuentan`: confirmados o por verificar; los anulados y los duplicados no).
  · proyecto: Proyectos, `GET /lectura/clientes/{id}/proyectos` (cabecera `X-Proyectos-Llave`, `base.PERSONAS_PROYECTOS_LECTURA_LLAVE`,
    dirección `base.PROYECTOS_URL`). Sin esas dos variables no se pregunta (no cuenta como falla).

Una respuesta «si» de cualquiera basta, aunque otra falle. Sin «si»: «no» solo si todas las fuentes que se preguntaron dijeron que no;
si alguna no contestó, la ficha queda como está y la vuelta siguiente la mira otra vez. Si Sesiones y Caja caen en la misma vuelta,
la vuelta termina ahí (no sigue con las demás fichas).

Lo que escribe: solo `es_cliente` de «no» a «si», por `personas_lucy_correo._subir_a_cliente` (que relee, sigue una unión y nunca crea).
Ninguna transacción ni candado de ficha queda abierto mientras se espera a los dueños. Un candado de Postgres entre procesos y otro de
proceso impiden dos vueltas a la vez. Cada vuelta deja una línea con cuentas, sin nombres, teléfonos, correos ni Ids.
"""
import http.client
import itertools
import json
import threading
import time
import urllib.error
import urllib.request

import base as _base
import pagos_caja
import personas
import personas_lucy_correo

ETIQUETA = "[CLIENTES-RELOJ]"
INTERVALO_SEG = 900                     # cada 15 minutos (número de la sala, no medido)
TOPE_PROYECTOS_SEG = 10                 # tope de espera a Proyectos (número de diseño, no medido)
PROYECTOS_RUTA = "/lectura/clientes/%d/proyectos"
PROYECTOS_CABECERA = "X-Proyectos-Llave"
CANDADO_DE_BASE = "personas-clientes-reloj"
FUENTES = ("reserva", "pago", "proyecto")
PAGINA = 200

_CANDADO_CORRIDA = threading.Lock()     # una vuelta a la vez dentro del proceso
_CORRIDAS = itertools.count(1)


class ProyectosSinConfigurar(RuntimeError):
    """Falta `PROYECTOS_URL` o `PERSONAS_PROYECTOS_LECTURA_LLAVE`: Proyectos no se pregunta."""


class ProyectosNoContesto(OSError):
    """Proyectos no contestó a tiempo, no se pudo conectar, cortó, redirigió, o contestó algo que no es una lista."""


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_ABRIR = urllib.request.build_opener(_SinRedireccion)


def proyectos_de(ficha_id):
    """La lista de proyectos del cliente, como la manda Proyectos. Solo lee. Lo que no se pudo leer levanta: nunca una lista vacía."""
    if not _base.PROYECTOS_URL or not _base.PERSONAS_PROYECTOS_LECTURA_LLAVE:
        raise ProyectosSinConfigurar("faltan PROYECTOS_URL o PERSONAS_PROYECTOS_LECTURA_LLAVE")
    cabeceras = {"Accept": "application/json", PROYECTOS_CABECERA: _base.PERSONAS_PROYECTOS_LECTURA_LLAVE}
    req = urllib.request.Request(_base.PROYECTOS_URL + PROYECTOS_RUTA % int(ficha_id), method="GET", headers=cabeceras)
    try:
        with _ABRIR.open(req, timeout=TOPE_PROYECTOS_SEG) as r:
            codigo, crudo = r.status, r.read()
    except urllib.error.HTTPError:
        raise ProyectosNoContesto("Proyectos contestó un código de error") from None
    except (OSError, http.client.HTTPException) as e:          # sin conexión, tiempo agotado, conexión cortada
        raise ProyectosNoContesto("no hubo respuesta de Proyectos (%s)" % type(e).__name__) from None
    try:
        lista = json.loads(crudo.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        lista = None
    if codigo != 200 or not isinstance(lista, list) or not all(isinstance(p, dict) for p in lista):
        raise ProyectosNoContesto("Proyectos contestó algo que no se entiende")
    return lista


def _preguntar(fuente, ficha_id, fila):
    """Una fuente: `True` si dice que hay algo, `False` si dice que no. Cualquier falla levanta."""
    if fuente == "reserva":
        return bool(_base._sesiones_por_telefono(personas._borrar_telefonos(fila)))
    if fuente == "pago":
        return bool(pagos_caja.leer_que_cuentan(ficha_id))
    return bool(proyectos_de(ficha_id))


def revisar_una(ficha_id, fila, caidas=None):
    """`(estado, respondieron)` de una ficha «no». `estado` es `si`, `no` o `no_se_supo`. `caidas` es el conjunto de fuentes que ya
    cayeron en esta vuelta: no se les pregunta otra vez y cuentan como «no se supo». Una fuente que falla se agrega a `caidas`.
    `respondieron` dice qué pasó con cada fuente: `si`, `no`, `caida`, `sin_preguntar` o `ya_caida`."""
    caidas = set() if caidas is None else caidas
    respondieron = {}
    for fuente in FUENTES:
        if fuente in caidas:
            respondieron[fuente] = "ya_caida"
            continue
        try:
            respondieron[fuente] = "si" if _preguntar(fuente, ficha_id, fila) else "no"
        except ProyectosSinConfigurar:
            respondieron[fuente] = "sin_preguntar"
        except Exception:  # noqa: BLE001 — cualquier falla de la fuente: no se sabe. El tipo va en la línea, no el texto.
            caidas.add(fuente)
            respondieron[fuente] = "caida"
    if "si" in respondieron.values():
        return "si", respondieron
    sin_saber = [f for f in FUENTES if respondieron[f] in ("caida", "ya_caida")]
    if sin_saber:
        return "no_se_supo", respondieron
    return "no", respondieron


def _fichas_en_no():
    """Todas las fichas con `es_cliente` = «no», en páginas. Solo lee. Lo que no se pudo leer levanta."""
    filas, desde = [], 0
    while True:
        r = _base.leer_personas_pg("/api/v2/tables/%s/records" % _base.T_PERSONAS,
                                   {"where": "(es_cliente,eq,no)", "limit": PAGINA, "offset": desde,
                                    "fields": "Id,telefono,telefono_2,unida_a,quitada_el,equipo_miembro"})
        lista = r.get("list") or []
        filas += lista
        desde += len(lista)
        if (r.get("pageInfo") or {}).get("isLastPage", True) or not lista:
            return filas


def _fuera_del_reloj(fila):
    """Unida, quitada o del equipo: el reloj no la toca."""
    return personas.ficha_fuera(fila) or personas_lucy_correo._es_del_equipo(fila)


def _con_no_a_mano():
    """Las fichas cuyo «no» puso una persona: la marcada y, si se unió a otra, aquella donde terminó. Solo lee; si no se pudo, levanta."""
    marcadas = personas.es_cliente_puesto_a_mano()
    for fid in list(marcadas):
        for _ in range(_base.SALTOS_DE_UNION):
            try:
                fila = personas_lucy_correo._ficha_actual(fid)
            except _base.ErrorDeNocodb as e:
                if e.status == 404:
                    break
                raise
            if not personas.ficha_unida(fila):
                break
            fid = int(float(fila.get("unida_a")))
            marcadas.add(fid)
    return marcadas


def _vuelta():
    """Una pasada por las fichas «no». Devuelve las cuentas (solo números y nombres de fuentes)."""
    cuentas = {"fichas": 0, "si": 0, "no": 0, "no_se_supo": 0, "subidas": 0, "fallas": 0, "fuera": 0, "a_mano": 0, "parada": None}
    caidas = set()
    filas = _fichas_en_no()
    a_mano = _con_no_a_mano() if filas else set()     # DESPUÉS de las fichas: la marca se escribe antes que el «no»
    for fila in filas:
        if _fuera_del_reloj(fila):
            cuentas["fuera"] += 1
            continue
        ficha_id = int(fila["Id"])
        if ficha_id in a_mano:
            cuentas["a_mano"] += 1
            continue
        cuentas["fichas"] += 1
        estado, _ = revisar_una(ficha_id, fila, caidas)
        cuentas[estado] += 1
        if estado == "si":
            try:
                personas_lucy_correo._subir_a_cliente(ficha_id)
                cuentas["subidas"] += 1
            except Exception as e:  # noqa: BLE001 — una ficha que falla no frena las demás. Solo el tipo.
                cuentas["fallas"] += 1
                print("%s ficha no subida (%s)" % (ETIQUETA, type(e).__name__), flush=True)
        if {"reserva", "pago"} <= caidas:
            cuentas["parada"] = "sesiones_y_caja_caidas"
            break
    cuentas["caidas"] = sorted(caidas)
    return cuentas


def _linea(numero, estado, cuentas=None, motivo=None, segundos=None):
    partes = ["%s corrida=%d estado=%s" % (ETIQUETA, numero, estado)]
    for k, v in (cuentas or {}).items():
        if k == "caidas":
            partes.append("caidas=%s" % (",".join(v) or "-"))
        else:
            partes.append("%s=%s" % (k, "-" if v is None else v))
    if motivo:
        partes.append("motivo=%s" % motivo)
    if segundos is not None:
        partes.append("segundos=%s" % segundos)
    print(" ".join(partes), flush=True)


def correr_una_vez():
    """Una vuelta. Nunca levanta: un fallo queda en su línea y el reloj sigue. Si otra vuelta sigue (en este proceso o en otro), no arranca."""
    numero = next(_CORRIDAS)
    if not _CANDADO_CORRIDA.acquire(blocking=False):
        _linea(numero, "ya_corriendo", motivo="la vuelta anterior sigue")
        return "ya_corriendo"
    inicio = time.monotonic()
    cuentas, motivo = None, None
    try:
        with _base.candado_entre_procesos(CANDADO_DE_BASE) as tomado:
            if tomado:
                cuentas = _vuelta()
                estado = "ok"
            else:
                estado, motivo = "ya_corriendo", "otra vuelta corre"
    except Exception as e:  # noqa: BLE001 — el tipo solo
        estado, motivo = "error", type(e).__name__
    finally:
        _CANDADO_CORRIDA.release()
    _linea(numero, estado, cuentas, motivo, round(time.monotonic() - inicio))
    return estado


def reloj(pausa=None, intervalo=INTERVALO_SEG, vueltas=None):
    """El hilo: una pausa de `intervalo` segundos, una vuelta y otra vez. La primera vuelta NO corre al arrancar (el arranque no lee
    nada). `vueltas` y `pausa` existen para las pruebas."""
    pausa = pausa or time.sleep
    n = 0
    while vueltas is None or n < vueltas:
        n += 1
        pausa(intervalo)
        if n == 1:
            _decir_lo_que_falta()
        correr_una_vez()


def _decir_lo_que_falta():
    """Sin Proyectos configurado se dice una sola vez, con la primera vuelta."""
    faltan = [n for n, v in (("PROYECTOS_URL", _base.PROYECTOS_URL),
                             ("PERSONAS_PROYECTOS_LECTURA_LLAVE", _base.PERSONAS_PROYECTOS_LECTURA_LLAVE)) if not v]
    if faltan:
        print("%s Proyectos no se pregunta: faltan %s (reserva y pago siguen)" % (ETIQUETA, ", ".join(faltan)), flush=True)


def arrancar_reloj():
    """Lo llama `servidor.py` al arrancar como programa (NO al importarlo). Un hilo daemon, siempre. No lee ni imprime nada al
    arrancar. Devuelve el hilo."""
    hilo = threading.Thread(target=reloj, daemon=True, name="personas-clientes-reloj")
    hilo.start()
    return hilo
