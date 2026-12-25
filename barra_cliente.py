# -*- coding: utf-8 -*-
"""La lista de la barra, pedida a Credenciales (`POST /barra`) con copia en memoria. Copiar TAL CUAL en cada programa en Python.
`lista(tecnico_id)` devuelve `{"nombre", "iniciales", "programas": [{"id","nombre","url"}]}` o None (no se sabe). Nunca lanza.
LUCY AL LADO (`disenos/lucy-al-lado/CONTRATO.md`): si Credenciales manda la clave `lucy`, el resultado la trae como
`{"url", "habla": bool, "config": "si"|"ver"|None}` (o None: no la tiene) y `programas` ya no trae el enlace «Lucy» (su sitio lo ocupa el botón). Sin la
clave (Credenciales de antes) todo queda como estaba.
No decide permisos: cada enlace pasa por la entrada de Credenciales. Variables (solo nombres): CREDENCIALES_CANJE_URL (o
CREDENCIALES_URL si no está), CREDENCIALES_LLAVE_SERVICIO, RAILWAY_SERVICE_CREDENCIALES_URL (para Inicio y Salir).

EL «SALIR». El enlace de la barra es `enlace_salir(tecnico_id, "<mi programa>/salir")`; la ruta `GET <mi programa>/salir` llama a
`al_salir(tecnico_id_de_su_galleta, t)`, borra su galleta solo si se lo dice y redirige a donde le diga. La `t` impide que un enlace
puesto en otra página saque a alguien. Un programa sin galleta propia usa `enlace_salir(tecnico_id)`."""
import copy
import hashlib
import hmac
import html
import json
import os
import threading
import time
import urllib.parse
import urllib.request

FRESCA_SEG = 60        # hasta aquí no se vuelve a preguntar
VIEJA_SEG = 900        # hasta aquí se enseña la copia mientras se pide otra por detrás; después ya no se enseña
ESPERA_FRIA_SEG = 0.6  # lo más que una página espera cuando no hay copia
TOPE_RED_SEG = 1.5
RESPIRO_SEG = 10       # tras una falla nadie pregunta ni espera

_candado = threading.Lock()
_copias = {}           # tecnico_id -> (cuando, datos)
_pidiendo = {}         # tecnico_id -> hilo
_fallo = [None]


def direccion_publica():
    """`https://…` de Credenciales para el NAVEGADOR (Inicio es esto + "/"; Salir, esto + "/salir"). "" si no está."""
    v = os.environ.get("RAILWAY_SERVICE_CREDENCIALES_URL", "").strip().rstrip("/")
    return v if not v or v.startswith(("https://", "http://")) else "https://" + v


def _token_de_salir(tid):
    """El mismo cálculo que `pagina.token_de_salir` de Credenciales. "" sin llave o sin número."""
    llave = os.environ.get("CREDENCIALES_LLAVE_SERVICIO", "").strip()
    if not llave or not isinstance(tid, int) or isinstance(tid, bool):
        return ""
    return hmac.new(llave.encode("utf-8"), ("salir:%d" % tid).encode("utf-8"), hashlib.sha256).hexdigest()


def enlace_salir(tid, ruta=""):
    """El `href` de «Salir». `ruta`: la de salir del propio programa; vacía = la de Credenciales. No pregunta nada a la red."""
    base = ruta or direccion_publica() + "/salir"
    t = _token_de_salir(tid)
    return base + "?t=" + t if t else base


def al_salir(tid, t):
    """`(borrar_mi_galleta, destino)` para `GET <programa>/salir?t=`. `tid`: el de la galleta del programa (None si ya no vale).
    Sin la `t` de esa persona no se borra nada. A Credenciales se le pasa la `t` que llegó: ella la vuelve a comprobar."""
    bueno = _token_de_salir(tid)
    llego = str(t or "")
    mio = bool(bueno) and hmac.compare_digest(llego.encode("utf-8", "replace"), bueno.encode("utf-8"))
    destino = direccion_publica() + "/salir"
    return mio, destino + "?" + urllib.parse.urlencode({"t": llego}) if llego else destino


def _pedir(tid):
    try:
        base = (os.environ.get("CREDENCIALES_CANJE_URL") or os.environ.get("CREDENCIALES_URL") or "").strip().rstrip("/")
        llave = os.environ.get("CREDENCIALES_LLAVE_SERVICIO", "").strip()
        if not base or not llave:
            raise ValueError("sin configurar")
        pedido = urllib.request.Request(base + "/barra", data=json.dumps({"persona": tid}).encode("utf-8"), method="POST",
                                        headers={"Content-Type": "application/json", "X-Credenciales-Llave": llave})
        with urllib.request.urlopen(pedido, timeout=TOPE_RED_SEG) as r:
            d = json.loads(r.read(65536).decode("utf-8"))
        if d["v"] != 1:
            raise ValueError("forma")
        datos = {"nombre": str(d["nombre"]), "iniciales": str(d["iniciales"]),
                 "programas": [{k: str(p[k]) for k in ("id", "nombre", "url")} for p in d["programas"]]}
        if "lucy" in d:
            lucy = d["lucy"]
            datos["lucy"] = None if lucy is None else {          # null: no tiene a Lucy (no es «no se sabe»)
                "url": str(lucy["url"]), "habla": lucy["habla"] is True,
                "config": lucy["config"] if lucy["config"] in ("si", "ver") else None}
            datos["programas"] = [p for p in datos["programas"] if p["id"] != "lucy"]
        with _candado:
            _copias[tid] = (time.monotonic(), datos)
            _fallo[0] = None
    except Exception as e:  # noqa: BLE001  (red, tiempo, estado, forma: todo es «no se sabe»)
        with _candado:
            _fallo[0] = time.monotonic()
        print("[barra] no se pudo leer la lista (%s)" % type(e).__name__, flush=True)
    finally:
        with _candado:
            _pidiendo.pop(tid, None)


def etiqueta_lucy(tid, datos, guion="/lucy-al-lado.js"):
    """La línea que va al final del <head> de cada página, o "" si esa persona no tiene a Lucy (o no se sabe)."""
    lucy = (datos or {}).get("lucy")
    if not lucy or not lucy["habla"] or not lucy["url"].startswith("https://") or not isinstance(tid, int):
        return ""
    return '<script src="%s" data-lucy="%s" data-p="%d"></script>' % (guion, html.escape(lucy["url"], quote=True), tid)


def lista(tid):
    """Devuelve una copia propia: quien llama puede agregarle el programa actual sin tocar la guardada."""
    return copy.deepcopy(_lista(tid))


def _lista(tid):
    if not isinstance(tid, int) or isinstance(tid, bool):
        return None
    ahora = time.monotonic()
    with _candado:
        copia = _copias.get(tid)
        edad = None if copia is None else ahora - copia[0]
        if edad is not None and edad < FRESCA_SEG:
            return copia[1]
        util = copia[1] if edad is not None and edad < VIEJA_SEG else None
        if _fallo[0] is not None and ahora - _fallo[0] < RESPIRO_SEG:
            return util
        hilo = _pidiendo.get(tid)
        if hilo is None:
            hilo = _pidiendo[tid] = threading.Thread(target=_pedir, args=(tid,), daemon=True)
            hilo.start()
    if util is not None:
        return util
    hilo.join(ESPERA_FRIA_SEG)
    with _candado:
        copia = _copias.get(tid)
    return copia[1] if copia and time.monotonic() - copia[0] < VIEJA_SEG else None
