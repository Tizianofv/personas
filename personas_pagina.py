# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas (pieza 1 de `disenos/personas-interfaz/NOTAS.md`): la entrada por pase, la lista y la ficha (ver y cambiar).

Cómo entra una persona: Sesiones emite un boleto de un solo uso (`registro/credencial.py`, clase Boletos) y manda al navegador a
`GET /entrar-personas?c=<boleto>`. Este programa lo canjea de servidor a servidor con Credenciales (`POST <CREDENCIALES_CANJE_URL>/api/pase/canjear`,
con la cabecera `X-Credenciales-Llave` = `CREDENCIALES_LLAVE_SERVICIO`: 200 con JSON, o 404 por cualquier motivo). Es la única puerta de canje. Si la respuesta no trae el permiso `personas` en
`permisos`, 403; si el boleto no sirve, 401. Con boleto bueno, Personas pone su propia cookie `personas_sesion` firmada (HMAC con
`PERSONAS_LLAVE_SESION`, 8 h) y manda a la página pedida.

ABRIR LO DE DENTRO (`disenos/pantallas-y-enlaces/ABRIR-LO-DE-DENTRO.md`): la entrada acepta `a` (`ficha` con `id`, `por-resolver`,
`borradas`; lista cerrada `PAGINAS_DE_DENTRO`) y va a esa página; cualquier otra cosa cae en la lista. La dirección a la que manda se arma
solo con textos de aquí y con un número validado, nunca con algo copiado del pedido. Una página pedida sin sesión redirige a la entrada de
Credenciales (`<RAILWAY_SERVICE_CREDENCIALES_URL>/entrar-personas`) con su `a` e `id`; si viene de volver de la entrada
(`MARCA_DE_VUELTA`) y sigue sin sesión, no redirige: enseña el aviso. Todo aviso a una persona es `pagina/aviso.html` (la barra, o el
logo dentro de la caja; un título, una frase si hace falta y un botón; `disenos/avisos-interfaz`). Cada frase se dice solo en el caso
en que es cierta.

🔴 LO QUE LE TOCA A SESIONES (no se toca aquí; ver el reporte): emitir el boleto (`POST /api/pase/personas`, destino `personas`) y que
`/api/pase/canjear` conteste, para ese destino, `permisos` con `personas` (la regla `entra_personas` de hoy, mirada AL CANJEAR) y
`borrar_fichas` (la casilla `puede_borrar_fichas` de hoy), más `nombre` (el nombre verificado, el de `firma_escrita()`). Sin `nombre`
la cookie sirve para VER pero no para escribir: una firma vacía no se acepta.

Las pantallas (`pagina/`) llaman a `/ui/api/portal-personas…`, que es la MISMA lógica de las rutas del portal (`personas_portal_lectura`
y `personas_portal_escritura`) detrás de la cookie en vez de la llave del portal. Solo las rutas de `UI_LECTURAS` y `UI_ESCRITURAS`;
las demás (por resolver, qué habría hecho…) todavía no existen aquí: 404, no una puerta a medias. Pieza 3: «Nueva persona» (`nueva` y `crear`). Pieza 2: unir (revisar, unir,
terminar, deshacer), borrar (revisar, borrar, devolver) y Borradas. Borrar, devolver y revisar el borrado piden además el permiso
`borrar_fichas` de la cookie (403 antes de leer el cuerpo y antes de la base), igual que la App. Las escrituras piden además la
cabecera `X-Personas-Ui: 1` (un formulario de otro sitio no puede ponerla sin permiso del navegador) y firman con `nombre` de la cookie,
nunca con el `quien` del cuerpo. `GET /ui/api/yo` dice qué permisos trae la cookie (sin la base), para que la pantalla no ofrezca lo
que el servidor va a negar.

Variables (solo nombres): CREDENCIALES_CANJE_URL, CREDENCIALES_LLAVE_SERVICIO (la llave del canje), PERSONAS_LLAVE_SESION (la que firma
la cookie). Si falta una de las tres: 503 y un aviso en los registros con el nombre de la variable que falta; no se llama a nadie.
Nada de lo que llega (boleto, cookie, cuerpo) va a registros.

EL CORTE AL MOMENTO (`disenos/credenciales-casillas-de-verdad/CONTRATO-CORTE.md`): el canje pide `corte` y la cookie guarda esa marca.
Cada página y cada pedido de datos con sesión pasan por `sesion_de`, que le pregunta a Credenciales (`vigencia_pase.py`, con sus
plazos) si la sesión sigue y qué permisos tiene HOY: con esos se decide, no con los de la cookie. Cerrada o sin acceso: se borra la
cookie. Sin poder preguntar: no se atiende («No se pudo comprobar tu acceso») y la cookie se queda. Solo «Salir» no pregunta.

SOLO VER (`disenos/solo-ver/CONTRATO.md`, §3.1): el canje puede traer `personas_ver` en vez de `personas`. Con él se entra y se lee lo
mismo; `puede_cambiar` es falso, `puede_borrar` también (aunque llegara `borrar_fichas`), `servidor.Manejador.parse_request` contesta 403
a todo pedido con esa cookie que no sea GET, y `app.html` lleva el aviso «Solo ver», por el que el JS no pinta los botones de cambiar.
Entre los dos permisos manda el estricto: si llegaran juntos, es solo ver.

LA BARRA DE ARRIBA (`disenos/barra-interfaz/CONTRATO.md`): `barra_cliente.py` (copia de la pieza común) le pide a Credenciales
`POST /barra` los programas de la persona de la cookie; `barra` la arma en `app.html`. Si no se saben, salen «Inicio» y «Personas».
«Salir» es `GET /personas/salir?t=`. Las direcciones que abre el navegador salen de `RAILWAY_SERVICE_CREDENCIALES_URL`.

LUCY AL LADO (`disenos/lucy-al-lado/CONTRATO.md`): a quien Credenciales dice que puede hablarle, las páginas con barra le suman al final
del `<head>` el `<script>` de `pagina/lucy-al-lado.js` (copia de la pieza común; `barra_cliente.etiqueta_lucy`). El chat es de Lucy:
Personas no le pide nada ni guarda nada suyo.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

import barra_cliente
import vigencia_pase

registro = logging.getLogger(__name__)

PERMISO = "personas"
DESTINO = "personas"                                     # con qué nombre se le pregunta a Credenciales si la sesión sigue valiendo
PERMISO_VER = "personas_ver"                             # «Solo ver»: entra y lee; no cambia nada
PERMISOS_CONOCIDOS = ("personas", "personas_ver", "borrar_fichas")      # lo único que pasa del canje a la cookie; lo demás se descarta
AVISO_SOLO_VER = '<p id="solo-ver" class="aviso" role="status">Solo ver: puedes mirar las fichas, pero no cambiar nada.</p>'
NOMBRE_COOKIE = "personas_sesion"
VIDA_COOKIE_S = 8 * 3600
TOPE_CANJE_S = 5
VARIABLE_CANJE = "CREDENCIALES_CANJE_URL"
VARIABLE_LLAVE_CANJE = "CREDENCIALES_LLAVE_SERVICIO"
VARIABLE_LLAVE = "PERSONAS_LLAVE_SESION"
CABECERA_LLAVE_CANJE = "X-Credenciales-Llave"
RUTA_ENTRADA = "/entrar-personas"
RUTA_LISTA = "/personas"
RUTA_SALIR = "/personas/salir"       # el «Salir» de la barra de arriba (`disenos/barra-interfaz/CONTRATO.md`)
RUTA_LOGO = "/ui/logo.png"
RUTA_GUION_LUCY = "/ui/lucy-al-lado.js"
MARCA_DE_VUELTA = "de_entrada"       # va en la dirección al salir de la entrada: si ahí no hay sesión, no se vuelve a redirigir
# `a` -> (la página de Personas, ¿lleva `id`?). Lista cerrada: nada de fuera de aquí se vuelve una dirección.
PAGINAS_DE_DENTRO = {
    "ficha": (RUTA_LISTA + "/%s", True),
    "por-resolver": (RUTA_LISTA + "/por-resolver", False),
    "borradas": (RUTA_LISTA + "/borradas", False),
}
_NUMERO = re.compile(r"[1-9][0-9]{0,9}")
CABECERA_UI = "X-Personas-Ui"
CARPETA_PAGINA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pagina")

# Las páginas: patrón de la ruta -> nada más que el armazón (`app.html`); el JS mira la ruta y pinta lista o ficha.
RUTAS_DE_PAGINA = (r"/", RUTA_LISTA, r"/personas/(\d{1,9})", r"/personas/borradas", r"/personas/nueva", r"/personas/por-resolver",
                   r"/personas/que-habria-hecho")
# Archivos estáticos (sin datos de nadie): ruta -> (archivo, tipo).
ESTATICOS = {
    "/ui/personas.css": ("personas.css", "text/css; charset=utf-8"),
    "/ui/personas.js": ("personas.js", "application/javascript; charset=utf-8"),
    RUTA_LOGO: ("logo.png", "image/png"),
    RUTA_GUION_LUCY: ("lucy-al-lado.js", "application/javascript; charset=utf-8"),
    # El símbolo de GAL para la pestaña y el icono al guardar en el celular: copias tal cual de `disenos/gal-marca/final/png/`.
    "/ui/pestana-16.png": ("pestana-16.png", "image/png"),
    "/ui/pestana-32.png": ("pestana-32.png", "image/png"),
    "/ui/pestana-48.png": ("pestana-48.png", "image/png"),
    "/ui/icono-celular-180.png": ("icono-celular-180.png", "image/png"),
}
# Lo que las pantallas pueden pedir al programa. Son NOMBRES de `servidor.PORTAL_LECTURA` / `PORTAL_ESCRITURA`; una prueba exige que existan allí.
UI_PREFIJO = "/ui"                 # se quita para llegar a la ruta del portal: `/ui/api/portal-personas/2` -> `/api/portal-personas/2`
UI_API = "/ui/api/"
UI_LECTURAS = ("lista", "ficha", "nueva", "por_resolver", "unir_revisar", "borradas", "borrar_revisar", "cuadro")
UI_ESCRITURAS = ("crear", "editar", "permiso", "resolver", "reabrir", "unir", "continuar", "deshacer", "borrar", "devolver")
# Lo que además pide la casilla `borrar_fichas` de la cookie (la App lo pide igual antes de reenviar): 403 si no la trae.
UI_PIDEN_BORRAR = ("borrar", "devolver", "borrar_revisar")
UI_YO = UI_PREFIJO + "/api/yo"     # quién y con qué permisos: solo lo que trae la cookie, sin la base
PERMISO_BORRAR = "borrar_fichas"


def puede_entrar(permisos) -> bool:
    """¿Esos permisos dejan entrar a Personas? El completo o «Solo ver»."""
    return PERMISO in permisos or PERMISO_VER in permisos


def puede_cambiar(yo) -> bool:
    """¿Puede cambiar algo? Solo con `personas` y sin `personas_ver`: cualquier otra cosa es no. `yo` es lo de `persona_de_cookie`."""
    permisos = (yo or {}).get("permisos") or []
    return PERMISO in permisos and PERMISO_VER not in permisos


def puede_borrar(yo) -> bool:
    """¿La cookie trae el permiso de borrar, y puede cambiar? `yo` es lo que devuelve `persona_de_cookie`."""
    return puede_cambiar(yo) and PERMISO_BORRAR in yo["permisos"]


class Respuesta(NamedTuple):
    codigo: int
    tipo: str
    cuerpo: bytes
    cabeceras: dict


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).decode("ascii").rstrip("=")


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _firma(payload: str, llave: str) -> str:
    return hmac.new(llave.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).hexdigest()


def emitir_cookie(datos: dict, llave: str, ahora: float | None = None) -> str:
    ahora = time.time() if ahora is None else ahora
    cuerpo = dict(datos, vence=ahora + VIDA_COOKIE_S)
    payload = _b64(json.dumps(cuerpo, separators=(",", ":")).encode("utf-8"))
    return payload + "." + _firma(payload, llave)


def leer_cookie(valor: str | None, llave: str, ahora: float | None = None) -> dict | None:
    """Los datos de la cookie, o None si falta, no está firmada con esta llave, venció o no tiene `personas` ni `personas_ver`.
    Solo dice lo que la cookie trae: si todavía vale lo dice `sesion_de`."""
    ahora = time.time() if ahora is None else ahora
    if not valor or "." not in valor or not llave:
        return None
    payload, _, firma = valor.rpartition(".")
    if not hmac.compare_digest(firma, _firma(payload, llave)):
        return None
    try:
        datos = json.loads(_de_b64(payload))
        vence = float(datos.get("vence", 0))
    except (ValueError, UnicodeDecodeError, AttributeError, TypeError):
        return None
    if not isinstance(datos, dict) or ahora >= vence:
        return None
    if not puede_entrar(datos.get("permisos") or []):
        return None
    return datos


SIN_RESPUESTA = "sin_respuesta"      # no se pudo preguntar: no es lo mismo que un boleto que no sirve


def canjear(codigo: str, base: str, llave: str) -> dict | str | None:
    """El boleto canjeado en Credenciales; None si Credenciales dice que no sirve (404, sin razón) o no hay boleto; `SIN_RESPUESTA`
    si no se le pudo preguntar o contestó otra cosa. Con cualquiera de las dos no se deja entrar."""
    if not codigo:
        return None
    if not base.startswith(("http://", "https://")):
        return SIN_RESPUESTA
    pedido = urllib.request.Request(
        base.rstrip("/") + "/api/pase/canjear",
        data=json.dumps({"codigo": codigo, "corte": True}).encode("utf-8"),
        headers={"Content-Type": "application/json", CABECERA_LLAVE_CANJE: llave},
        method="POST")
    try:
        with urllib.request.urlopen(pedido, timeout=TOPE_CANJE_S) as r:
            if r.status != 200:
                return SIN_RESPUESTA
            datos = json.loads(r.read(65536).decode("utf-8"))
    except urllib.error.HTTPError as e:
        return None if e.code == 404 else SIN_RESPUESTA
    except (urllib.error.URLError, OSError, ValueError):
        return SIN_RESPUESTA
    return datos if isinstance(datos, dict) else SIN_RESPUESTA


def dentro_del_programa(a, numero=None) -> dict:
    """El destino pedido, ya validado: `{}` (la lista) si `a` no es de `PAGINAS_DE_DENTRO` o le falta su número."""
    if a not in PAGINAS_DE_DENTRO:
        return {}
    if not PAGINAS_DE_DENTRO[a][1]:
        return {"a": a}
    if not isinstance(numero, str) or not _NUMERO.fullmatch(numero):
        return {}
    return {"a": a, "id": numero}


def ruta_de_dentro(dentro: dict) -> str:
    """La página de Personas de un destino ya validado por `dentro_del_programa`."""
    if not dentro:
        return RUTA_LISTA
    ruta, con_id = PAGINAS_DE_DENTRO[dentro["a"]]
    return ruta % dentro["id"] if con_id else ruta


def dentro_de_la_ruta(ruta: str) -> dict:
    """El camino de vuelta: qué `a` e `id` piden la página `ruta`. Las que no están en la lista vuelven a la lista."""
    for a, (patron, con_id) in PAGINAS_DE_DENTRO.items():
        if con_id:
            trozo = re.fullmatch(re.escape(patron).replace("%s", "([0-9]+)"), ruta)
            if trozo:
                return dentro_del_programa(a, trozo.group(1))
        elif ruta == patron:
            return dentro_del_programa(a)
    return {}


def url_entrada(dentro: dict) -> str:
    """La entrada única de Credenciales pidiendo ese destino. "" si no se sabe la dirección pública de Credenciales."""
    publica = barra_cliente.direccion_publica()
    if not publica:
        return ""
    return publica + RUTA_ENTRADA + ("?" + urllib.parse.urlencode(dentro) if dentro else "")


def aviso(codigo: int, titulo: str, frase: str, boton: str, href: str, tid=None, otro: str = "") -> Respuesta:
    """La página que ve una persona cuando no se le puede dar lo que pidió: la barra si se sabe quién es (`tid`), si no el logo dentro
    de la caja; un título, una frase (puede ser "") y un botón. Sin `href` no hay botón. `otro` es la dirección de un segundo botón,
    «Ir a Inicio»."""
    cabeza, lucy = ("", "") if tid is None else barra_y_lucy(tid)
    logo = ""
    if tid is None:                                                      # el logo lleva a Inicio, si se sabe la dirección
        casa = ' href="%s"' % html.escape(_inicio()) if _inicio() else ""
        logo = '<a class="casa-aviso"%s><img class="logo-aviso" src="%s" alt="Caribbean Dream Studios"></a>' % (casa, RUTA_LOGO)
    enlaces = '<a class="btn prim" href="%s">%s</a>' % (html.escape(href), html.escape(boton)) if href else ""
    if otro:
        enlaces += '<a class="btn" href="%s">Ir a Inicio</a>' % html.escape(otro)
    cuerpo = (_plantilla("aviso.html").replace("{{barra}}", cabeza).replace("{{logo}}", logo)
              .replace("{{titulo}}", html.escape(titulo)).replace("{{frase}}", "<p>%s</p>" % html.escape(frase) if frase else "")
              .replace("{{boton}}", '<div class="bot">%s</div>' % enlaces if enlaces else "")
              .replace("{{lucy}}", lucy, 1))          # al final y una vez (la del head): nada de lo que ya entró se vuelve a sustituir
    return Respuesta(codigo, "text/html; charset=utf-8", cuerpo.encode("utf-8"), {"Cache-Control": "no-store"})


def _inicio() -> str:
    publica = barra_cliente.direccion_publica()
    return publica + "/" if publica else ""


def _sin_configurar() -> Respuesta:
    return aviso(503, "No se puede entrar a Personas ahora", "Inténtalo en un rato.", "Ir a Inicio", _inicio())


def no_existe(cabeceras) -> Respuesta:
    """Una dirección que no es de ninguna página, abierta por una persona."""
    sesion = sesion_de(cabeceras)
    r = aviso(404, "Esa página no existe", "", "Ir a Personas", RUTA_LISTA, sesion.tid if sesion.estado == DENTRO else None)
    return _sin_la_cookie(r, sesion)


def _sin_la_cookie(r: Respuesta, sesion: Sesion) -> Respuesta:
    """Si Credenciales dijo que ya no, la respuesta además borra la cookie."""
    return r._replace(cabeceras=dict(r.cabeceras, **{"Set-Cookie": COOKIE_BORRADA})) if sesion.estado == CERRADA else r


def _no_se_pudo_comprobar(codigo: int, dentro: dict) -> Respuesta:
    return aviso(codigo, "No se pudo comprobar tu acceso", "No quiere decir que no lo tengas. Inténtalo otra vez en un momento.",
                 "Volver a intentar", url_entrada(dentro), otro=_inicio())


def _firma_limpia(nombre) -> str:
    """El nombre que queda escrito en los rastros: el separador `·` se neutraliza (como `sin_separador` de la App) y se corta a 80."""
    return " ".join(str(nombre or "").replace("·", " ").split())[:80]


def identidad_de(datos: dict) -> dict | None:
    """La identidad que sale de una respuesta de Credenciales (la del canje o la de `vigente`): permisos, nombre y número. None si no
    trae la lista de permisos o con ella no se entra. Es el único sitio que decide qué pasa de Credenciales a Personas."""
    permisos = datos.get("permisos")
    if not isinstance(permisos, list) or not puede_entrar(permisos):
        return None
    identidad = {"permisos": [p for p in PERMISOS_CONOCIDOS if p in permisos]}
    if PERMISO_VER in permisos:
        identidad["permisos"] = [PERMISO_VER]          # de «Solo ver» no pasa nada que permita cambiar
    nombre = _firma_limpia(datos.get("nombre"))
    if nombre:
        identidad["nombre"] = nombre
    if "tecnico_id" in datos:
        identidad["tecnico_id"] = datos["tecnico_id"]
    return identidad


def entrar(codigo: str, ahora: float | None = None, a: tuple | list = (), numero: tuple | list = ()) -> Respuesta:
    """Respuesta de `GET /entrar-personas?c=…`: 302 con cookie si el boleto da `personas` o `personas_ver`; si no, un aviso con 401 o 403.
    `a` y `numero` son los valores de `a` e `id` de la dirección; repetidos no valen (no se sabe cuál es)."""
    dentro = dentro_del_programa(a[0], numero[0] if len(numero) == 1 else None) if len(a) == 1 else {}
    base = os.environ.get(VARIABLE_CANJE, "")
    llave_canje = os.environ.get(VARIABLE_LLAVE_CANJE, "")
    llave = os.environ.get(VARIABLE_LLAVE, "")
    faltan = [v for v, valor in ((VARIABLE_CANJE, base), (VARIABLE_LLAVE_CANJE, llave_canje), (VARIABLE_LLAVE, llave)) if not valor]
    if faltan:
        registro.error("entrada de Personas sin configurar: falta %s; no se deja entrar", ", ".join(faltan))
        return _sin_configurar()
    desde = vigencia_pase.ahora()
    datos = canjear(codigo, base, llave_canje)
    if datos == SIN_RESPUESTA:
        return _no_se_pudo_comprobar(401, dentro)
    if datos is None:
        if not codigo:
            return aviso(401, "No se pudo entrar con ese enlace", "", "Entrar otra vez", url_entrada(dentro))
        # «La misma página» solo si el pedido no traía destino (la lista) o traía uno que la entrada sabe volver a pedir.
        frase = "Entra otra vez y llegas a la misma página." if dentro or not a else "Entra otra vez para seguir."
        return aviso(401, "Ese enlace ya venció", frase, "Entrar otra vez", url_entrada(dentro))
    permisos = datos.get("permisos")
    if not isinstance(permisos, list):
        return _no_se_pudo_comprobar(403, dentro)
    if not puede_entrar(permisos):
        return aviso(403, "Tu acceso no incluye Personas", "Si lo necesitas, pídeselo a Rosi o a Tiziano.", "Ir a Inicio", _inicio(),
                     datos.get("tecnico_id"))
    tid, corte = datos.get("tecnico_id"), datos.get("corte")
    if type(tid) is not int or type(corte) is not int or corte < 0:      # sin ellos no habría cómo preguntar después si sigue valiendo
        return _no_se_pudo_comprobar(403, dentro)
    identidad = identidad_de(datos)
    vigencia_pase.recordar(tid, DESTINO, corte, datos, desde)
    cookie = emitir_cookie(dict(identidad, corte=corte), llave, ahora)
    return Respuesta(302, "text/plain; charset=utf-8", b"", {
        "Location": ruta_de_dentro(dentro) + "?" + MARCA_DE_VUELTA + "=1",
        "Set-Cookie": f"{NOMBRE_COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age={VIDA_COOKIE_S}",
    })


COOKIE_BORRADA = f"{NOMBRE_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"


def cookie_de(cabecera_cookie: str | None) -> str | None:
    """El valor de la cookie `personas_sesion` dentro de una cabecera `Cookie`."""
    for trozo in (cabecera_cookie or "").split(";"):
        nombre, _, valor = trozo.strip().partition("=")
        if nombre == NOMBRE_COOKIE:
            return valor
    return None


# Cómo está la sesión de un pedido (`sesion_de`)
DENTRO = "dentro"                      # sigue valiendo: `yo` es quien es HOY
SIN_SESION = "sin_sesion"              # no trae una cookie nuestra que valga
CERRADA = "cerrada"                    # Credenciales dice que ya no: se borra la cookie
SIN_PERMISO = "sin_permiso"            # sigue dentro, pero hoy no le toca Personas
SIN_COMPROBAR = "sin_comprobar"        # no se pudo preguntar: no se atiende y la cookie se queda


class Sesion(NamedTuple):
    estado: str
    yo: dict | None = None
    tid: int | None = None


def _cookie_firmada(cabeceras) -> dict | None:
    """Lo que trae la cookie, sin preguntar si todavía vale. Sin `PERSONAS_LLAVE_SESION` no hay con qué verificar: None."""
    llave = os.environ.get(VARIABLE_LLAVE, "")
    if not llave:
        return None
    return leer_cookie(cookie_de(cabeceras.get("Cookie")), llave)


def sesion_de(cabeceras) -> Sesion:
    """LA PUERTA ÚNICA DE LA SESIÓN: la cookie firmada y, además, lo que Credenciales dice hoy de esa persona (`vigencia_pase`).
    La identidad (`yo`) sale de esa respuesta, no de la cookie: de la cookie solo se usan el número y la marca de cierre."""
    datos = _cookie_firmada(cabeceras)
    if datos is None:
        return Sesion(SIN_SESION)
    tid, corte = datos.get("tecnico_id"), datos.get("corte", 0)      # una cookie de antes del corte no trae marca: 0
    if type(tid) is not int or type(corte) is not int:
        return Sesion(SIN_SESION)
    estado, respuesta = vigencia_pase.preguntar(tid, DESTINO, corte)
    if estado == vigencia_pase.FUERA:
        return Sesion(CERRADA, tid=tid)
    if estado != vigencia_pase.VIGENTE or not isinstance(respuesta.get("permisos"), list):
        return Sesion(SIN_COMPROBAR, tid=tid)
    yo = identidad_de(respuesta)
    return Sesion(SIN_PERMISO, tid=tid) if yo is None else Sesion(DENTRO, yo, tid)


def persona_de_cookie(cabeceras) -> dict | None:
    """Quien está dentro ahora mismo, o None."""
    return sesion_de(cabeceras).yo


def _plantilla(nombre: str) -> str:
    with open(os.path.join(CARPETA_PAGINA, nombre), encoding="utf-8") as f:
        return f.read()


def _enlaces(programas) -> str:
    return "".join('<a href="%s"%s>%s</a>' % (html.escape(p["url"]), ' aria-current="page"' if p["id"] == PERMISO else "",
                                             html.escape(p["nombre"])) for p in programas)


def barra_y_lucy(tid) -> tuple[str, str]:
    """La barra y lo que va al final del `<head>` para Lucy (con su salto de línea, o ""), de una sola respuesta de Credenciales."""
    datos = barra_cliente.lista(tid)
    etiqueta = barra_cliente.etiqueta_lucy(tid, datos, RUTA_GUION_LUCY)
    return barra(tid, datos), "\n" + etiqueta if etiqueta else ""


def barra(tid, datos) -> str:
    """La barra de arriba, con la forma de `disenos/barra-interfaz/pieza/barra.html`. Los programas y las iniciales son los que da
    Credenciales (`datos`, lo de `barra_cliente.lista`); si no se saben, solo «Inicio» y «Personas». No decide permisos."""
    inicio = barra_cliente.direccion_publica() + "/"
    datos = datos or {"nombre": "", "iniciales": "", "programas": []}
    programas = datos["programas"] or [{"id": "inicio", "nombre": "Inicio", "url": inicio}]
    if not any(p["id"] == PERMISO for p in programas):
        programas.append({"id": PERMISO, "nombre": "Personas", "url": RUTA_LISTA})
    enlaces = _enlaces(programas)
    salir_a = html.escape(barra_cliente.enlace_salir(tid, RUTA_SALIR))
    quien, ini = html.escape(datos["nombre"]), html.escape(datos["iniciales"])
    if ini:
        derecha = ('<span class="gsb-ini gsb-com" title="%s">%s</span><a class="gsb-btn gsb-com" href="%s">Salir</a>'
                   '<details class="gsb-cuenta"><summary aria-label="Tu cuenta"><span class="gsb-ini">%s</span></summary>'
                   '<div class="gsb-menu gsb-menu--der"><span class="gsb-quien">%s</span><a href="%s">Salir</a></div></details>'
                   % (quien, ini, salir_a, ini, quien, salir_a))
    else:
        derecha = '<a class="gsb-btn" href="%s">Salir</a>' % salir_a
    return ('<header class="gsb">'
            '<a class="gsb-casa" href="%s"><img class="gsb-logo" src="%s" alt="Caribbean Dream Studios"></a>'
            '<nav class="gsb-links" aria-label="Programas">%s</nav>'
            '<details class="gsb-prog"><summary class="gsb-btn" aria-label="Estás en Personas. Cambiar de programa">Personas ▾</summary>'
            '<nav class="gsb-menu" aria-label="Programas">%s</nav></details>'
            '<div class="gsb-der">%s</div></header>' % (html.escape(inicio), RUTA_LOGO, enlaces, enlaces, derecha))


def salir(t: str, cabeceras) -> Respuesta:
    """`GET /personas/salir?t=`: borra la cookie de Personas solo si `t` es el de la persona de esa cookie, y manda al «Salir» de
    Credenciales (que cierra la sesión de la entrada única)."""
    yo = _cookie_firmada(cabeceras)          # salir no pregunta: solo borra la cookie propia, y tiene que poder aunque Credenciales no conteste
    borrar, destino = barra_cliente.al_salir(yo.get("tecnico_id") if yo else None, t)
    extra = {"Location": destino, "Cache-Control": "no-store"}
    if borrar:
        extra["Set-Cookie"] = COOKIE_BORRADA
    return Respuesta(302, "text/plain; charset=utf-8", b"", extra)


def es_ruta_de_pagina(ruta: str) -> bool:
    return any(re.fullmatch(p, ruta) for p in RUTAS_DE_PAGINA)


def pagina(ruta: str, cabeceras, vuelve: bool = False) -> Respuesta:
    """`GET /`, `/personas` o `/personas/<id>`: el armazón si la cookie es buena. Sin ella, 302 a la entrada pidiendo esta misma página;
    con `vuelve` (ya se venía de la entrada) o sin dirección pública, el aviso con 401, sin redirigir. Sin llave, 503."""
    if not os.environ.get(VARIABLE_LLAVE, ""):
        return _sin_configurar()
    sesion = sesion_de(cabeceras)
    if sesion.estado == SIN_COMPROBAR:          # ni se borra la cookie ni se redirige sola: «Volver a intentar» pide esta misma página
        return aviso(503, "No se pudo comprobar tu acceso", "No quiere decir que no lo tengas. Inténtalo otra vez en un momento.",
                     "Volver a intentar", ruta, otro=_inicio())
    if sesion.estado == SIN_PERMISO:
        return aviso(403, "Tu acceso no incluye Personas", "Si lo necesitas, pídeselo a Rosi o a Tiziano.", "Ir a Inicio", _inicio(),
                     sesion.tid)
    return _sin_la_cookie(_pagina_de(ruta, cabeceras, vuelve, sesion.yo), sesion)


def _pagina_de(ruta: str, cabeceras, vuelve: bool, yo: dict | None) -> Respuesta:
    entrada = url_entrada(dentro_de_la_ruta(ruta))
    if yo is None:
        if entrada and not vuelve:
            return Respuesta(302, "text/plain; charset=utf-8", b"", {"Location": entrada, "Cache-Control": "no-store"})
        # De vuelta de la entrada y sin ninguna cookie nuestra: el navegador no la guardó. Con una que ya no vale, sí la guardó.
        if vuelve and cookie_de(cabeceras.get("Cookie")) is None:
            return aviso(401, "Este navegador no guardó tu entrada", "Revisa que acepte cookies y entra otra vez.", "Entrar otra vez", entrada)
        sabe_volver = entrada and (dentro_de_la_ruta(ruta) or ruta in ("/", RUTA_LISTA))
        return aviso(401, "Tu sesión se cerró", "Entra otra vez y sigues donde estabas." if sabe_volver else "Entra otra vez para seguir.",
                     "Entrar otra vez", entrada)
    solo_ver = "" if puede_cambiar(yo) else AVISO_SOLO_VER
    cabeza, lucy = barra_y_lucy(yo.get("tecnico_id"))
    cuerpo = (_plantilla("app.html").replace("{{entrar}}", html.escape(entrada)).replace("{{solo_ver}}", solo_ver)
              .replace("{{barra}}", cabeza).replace("{{lucy}}", lucy, 1))
    return Respuesta(200, "text/html; charset=utf-8", cuerpo.encode("utf-8"), {"Cache-Control": "no-store"})


def estatico(ruta: str) -> Respuesta | None:
    """Un archivo del armazón (CSS o JS). No lleva datos de nadie: no pide cookie."""
    entrada = ESTATICOS.get(ruta)
    if entrada is None:
        return None
    archivo, tipo = entrada
    with open(os.path.join(CARPETA_PAGINA, archivo), "rb") as f:
        return Respuesta(200, tipo, f.read(), {"Cache-Control": "no-cache"})
