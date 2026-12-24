# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas (pieza 1 de `disenos/personas-interfaz/NOTAS.md`): la entrada por pase, la lista y la ficha (ver y cambiar).

Cómo entra una persona: Sesiones emite un boleto de un solo uso (`registro/credencial.py`, clase Boletos) y manda al navegador a
`GET /entrar-personas?c=<boleto>`. Este programa lo canjea de servidor a servidor con Credenciales (`POST <CREDENCIALES_CANJE_URL>/api/pase/canjear`,
con la cabecera `X-Credenciales-Llave` = `CREDENCIALES_LLAVE_SERVICIO`: 200 con JSON, o 404 por cualquier motivo). Es la única puerta de canje. Si la respuesta no trae el permiso `personas` en
`permisos`, 403; si el boleto no sirve, 401. Con boleto bueno, Personas pone su propia cookie `personas_sesion` firmada (HMAC con
`PERSONAS_LLAVE_SESION`, 8 h) y manda a `/personas`.

🔴 LO QUE LE TOCA A SESIONES (no se toca aquí; ver el reporte): emitir el boleto (`POST /api/pase/personas`, destino `personas`) y que
`/api/pase/canjear` conteste, para ese destino, `permisos` con `personas` (la regla `entra_personas` de hoy, mirada AL CANJEAR) y
`borrar_fichas` (la casilla `puede_borrar_fichas` de hoy), más `nombre` (el nombre verificado, el de `firma_escrita()`). Sin `nombre`
la cookie sirve para VER pero no para escribir: una firma vacía no se acepta.

Las pantallas (`pagina/`) llaman a `/ui/api/portal-personas…`, que es la MISMA lógica de las rutas del portal (`personas_portal_lectura`
y `personas_portal_escritura`) detrás de la cookie en vez de la llave del portal. Solo las rutas de `UI_LECTURAS` y `UI_ESCRITURAS`;
las demás (por resolver, qué habría hecho…) todavía no existen aquí: 404, no una puerta a medias. Pieza 3: «Nueva persona» (`nueva` y `crear`). Pieza 2: unir (revisar, unir,
terminar, deshacer), borrar (revisar, borrar, devolver) y Borradas. Borrar, devolver y revisar el borrado piden además el permiso
`borrar_fichas` de la cookie (403 antes de leer el cuerpo y antes de NocoDB), igual que la App. Las escrituras piden además la
cabecera `X-Personas-Ui: 1` (un formulario de otro sitio no puede ponerla sin permiso del navegador) y firman con `nombre` de la cookie,
nunca con el `quien` del cuerpo. `GET /ui/api/yo` dice qué permisos trae la cookie (sin NocoDB), para que la pantalla no ofrezca lo
que el servidor va a negar.

Variables (solo nombres): CREDENCIALES_CANJE_URL, CREDENCIALES_LLAVE_SERVICIO (la llave del canje), PERSONAS_LLAVE_SESION (la que firma
la cookie). Si falta una de las tres: 503 y un aviso en los registros con el nombre de la variable que falta; no se llama a nadie.
Nada de lo que llega (boleto, cookie, cuerpo) va a registros.

SOLO VER (`disenos/solo-ver/CONTRATO.md`, §3.1): el canje puede traer `personas_ver` en vez de `personas`. Con él se entra y se lee lo
mismo; `puede_cambiar` es falso, `puede_borrar` también (aunque llegara `borrar_fichas`), `servidor.Manejador.parse_request` contesta 403
a todo pedido con esa cookie que no sea GET, y `app.html` lleva el aviso «Solo ver», por el que el JS no pinta los botones de cambiar.
Entre los dos permisos manda el estricto: si llegaran juntos, es solo ver.

LA BARRA DE ARRIBA (`disenos/barra-interfaz/CONTRATO.md`): `barra_cliente.py` (copia de la pieza común) le pide a Credenciales
`POST /barra` los programas de la persona de la cookie; `barra` la arma en `app.html`. Si no se saben, salen «Inicio» y «Personas».
«Salir» es `GET /personas/salir?t=`. Las direcciones que abre el navegador salen de `RAILWAY_SERVICE_CREDENCIALES_URL`.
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
import urllib.request
from typing import NamedTuple

import barra_cliente

registro = logging.getLogger(__name__)

PERMISO = "personas"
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
}
# Lo que las pantallas pueden pedir al programa. Son NOMBRES de `servidor.PORTAL_LECTURA` / `PORTAL_ESCRITURA`; una prueba exige que existan allí.
UI_PREFIJO = "/ui"                 # se quita para llegar a la ruta del portal: `/ui/api/portal-personas/2` -> `/api/portal-personas/2`
UI_API = "/ui/api/"
UI_LECTURAS = ("lista", "ficha", "nueva", "por_resolver", "unir_revisar", "borradas", "borrar_revisar", "cuadro")
UI_ESCRITURAS = ("crear", "editar", "permiso", "resolver", "reabrir", "unir", "continuar", "deshacer", "borrar", "devolver")
# Lo que además pide la casilla `borrar_fichas` de la cookie (la App lo pide igual antes de reenviar): 403 si no la trae.
UI_PIDEN_BORRAR = ("borrar", "devolver", "borrar_revisar")
UI_YO = UI_PREFIJO + "/api/yo"     # quién y con qué permisos: solo lo que trae la cookie, sin NocoDB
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
    """Los datos de la cookie, o None si falta, no está firmada con esta llave, venció o no tiene `personas` ni `personas_ver`."""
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


def canjear(codigo: str, base: str, llave: str) -> dict | None:
    """El boleto canjeado en Credenciales, o None si no sirve por cualquier motivo (sin razón)."""
    if not codigo or not base.startswith(("http://", "https://")):
        return None
    pedido = urllib.request.Request(
        base.rstrip("/") + "/api/pase/canjear",
        data=json.dumps({"codigo": codigo}).encode("utf-8"),
        headers={"Content-Type": "application/json", CABECERA_LLAVE_CANJE: llave},
        method="POST")
    try:
        with urllib.request.urlopen(pedido, timeout=TOPE_CANJE_S) as r:
            if r.status != 200:
                return None
            datos = json.loads(r.read(65536).decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None


def _solo_texto(codigo: int, mensaje: str) -> Respuesta:
    return Respuesta(codigo, "text/plain; charset=utf-8", mensaje.encode("utf-8"), {})


def _firma_limpia(nombre) -> str:
    """El nombre que queda escrito en los rastros: el separador `·` se neutraliza (como `sin_separador` de la App) y se corta a 80."""
    return " ".join(str(nombre or "").replace("·", " ").split())[:80]


def entrar(codigo: str, ahora: float | None = None) -> Respuesta:
    """Respuesta de `GET /entrar-personas?c=…`: 302 con cookie si el boleto da `personas` o `personas_ver`; si no, 401 o 403."""
    base = os.environ.get(VARIABLE_CANJE, "")
    llave_canje = os.environ.get(VARIABLE_LLAVE_CANJE, "")
    llave = os.environ.get(VARIABLE_LLAVE, "")
    faltan = [v for v, valor in ((VARIABLE_CANJE, base), (VARIABLE_LLAVE_CANJE, llave_canje), (VARIABLE_LLAVE, llave)) if not valor]
    if faltan:
        registro.error("entrada de Personas sin configurar: falta %s; no se deja entrar", ", ".join(faltan))
        return _solo_texto(503, "la entrada de Personas no está configurada")
    datos = canjear(codigo, base, llave_canje)
    if datos is None:
        return _solo_texto(401, "el boleto no sirve")
    permisos = datos.get("permisos")
    if not isinstance(permisos, list) or not puede_entrar(permisos):
        return _solo_texto(403, "tu acceso no incluye Personas")
    identidad = {"permisos": [p for p in PERMISOS_CONOCIDOS if p in permisos]}
    if PERMISO_VER in permisos:
        identidad["permisos"] = [PERMISO_VER]          # a la cookie de «Solo ver» no pasa nada que permita cambiar
    nombre = _firma_limpia(datos.get("nombre"))
    if nombre:
        identidad["nombre"] = nombre
    if "tecnico_id" in datos:
        identidad["tecnico_id"] = datos["tecnico_id"]
    cookie = emitir_cookie(identidad, llave, ahora)
    return Respuesta(302, "text/plain; charset=utf-8", b"", {
        "Location": RUTA_LISTA,
        "Set-Cookie": f"{NOMBRE_COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age={VIDA_COOKIE_S}",
    })


def cookie_de(cabecera_cookie: str | None) -> str | None:
    """El valor de la cookie `personas_sesion` dentro de una cabecera `Cookie`."""
    for trozo in (cabecera_cookie or "").split(";"):
        nombre, _, valor = trozo.strip().partition("=")
        if nombre == NOMBRE_COOKIE:
            return valor
    return None


def persona_de_cookie(cabeceras) -> dict | None:
    """Quien entró (lo que dio el canje), o None. Sin `PERSONAS_LLAVE_SESION` no hay con qué verificar: None."""
    llave = os.environ.get(VARIABLE_LLAVE, "")
    if not llave:
        return None
    return leer_cookie(cookie_de(cabeceras.get("Cookie")), llave)


def _plantilla(nombre: str) -> str:
    with open(os.path.join(CARPETA_PAGINA, nombre), encoding="utf-8") as f:
        return f.read()


def _enlaces(programas) -> str:
    return "".join('<a href="%s"%s>%s</a>' % (html.escape(p["url"]), ' aria-current="page"' if p["id"] == PERMISO else "",
                                             html.escape(p["nombre"])) for p in programas)


def barra(tid) -> str:
    """La barra de arriba, con la forma de `disenos/barra-interfaz/pieza/barra.html`. Los programas y las iniciales son los que da
    Credenciales (`barra_cliente.lista`); si no se saben, solo «Inicio» y «Personas». No decide permisos."""
    inicio = barra_cliente.direccion_publica() + "/"
    datos = barra_cliente.lista(tid) or {"nombre": "", "iniciales": "", "programas": []}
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
    yo = persona_de_cookie(cabeceras)
    borrar, destino = barra_cliente.al_salir(yo.get("tecnico_id") if yo else None, t)
    extra = {"Location": destino, "Cache-Control": "no-store"}
    if borrar:
        extra["Set-Cookie"] = f"{NOMBRE_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
    return Respuesta(302, "text/plain; charset=utf-8", b"", extra)


def es_ruta_de_pagina(ruta: str) -> bool:
    return any(re.fullmatch(p, ruta) for p in RUTAS_DE_PAGINA)


def pagina(ruta: str, cabeceras) -> Respuesta:
    """`GET /`, `/personas` o `/personas/<id>`: el armazón si la cookie es buena; si no, 401 con «entra desde Inicio»; 503 sin llave."""
    if not os.environ.get(VARIABLE_LLAVE, ""):
        return _solo_texto(503, "la entrada de Personas no está configurada")
    yo = persona_de_cookie(cabeceras)
    if yo is None:
        publica = barra_cliente.direccion_publica()
        cuerpo = _plantilla("sin_entrada.html").replace("{{sesiones}}", html.escape(publica + "/") if publica else "")
        return Respuesta(401, "text/html; charset=utf-8", cuerpo.encode("utf-8"), {})
    aviso = "" if puede_cambiar(yo) else AVISO_SOLO_VER
    cuerpo = _plantilla("app.html").replace("{{solo_ver}}", aviso).replace("{{barra}}", barra(yo.get("tecnico_id")))
    return Respuesta(200, "text/html; charset=utf-8", cuerpo.encode("utf-8"), {"Cache-Control": "no-store"})


def estatico(ruta: str) -> Respuesta | None:
    """Un archivo del armazón (CSS o JS). No lleva datos de nadie: no pide cookie."""
    entrada = ESTATICOS.get(ruta)
    if entrada is None:
        return None
    archivo, tipo = entrada
    with open(os.path.join(CARPETA_PAGINA, archivo), "rb") as f:
        return Respuesta(200, tipo, f.read(), {"Cache-Control": "no-cache"})
