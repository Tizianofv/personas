# -*- coding: utf-8 -*-
"""Contactos de Google y las fichas de Personas (`disenos/registro-contactos-google/DISENO.md`).

`conteo` (la ruta del portal) solo lee y cuenta. `sincronizar` deja las dos partes con lo mismo:

  1. Lee la libreta entera, TODAS las fichas (unidas y quitadas incluidas), el registro de borrados y de uniones y qué fichas
     nacieron de Google.
  2. `planificar` (pura: no llama a nada) decide qué se enlaza, qué se crea, qué se cambia en cada lado y qué queda para una
     persona. Sus cifras son el conteo sin escribir; lo que se ejecuta es ese mismo plan.
  3. Solo con `CONTACTOS_GOOGLE_MODO` = `escribir` y las dos columnas (`tools/columna_google_id.sql`), ejecuta el plan.

El enlace es `personas.google_id` (el `resourceName` del contacto) y se guarda desde la primera vez que una ficha y un contacto
casan o nacen, también si no hay nada que cambiar. `personas.google_visto` guarda, de cada lado, la huella (no el dato) de lo que
tenía la última vez: así se sabe CUÁL lado se corrigió.
  · Teléfono y correo: el lado que se corrigió o sumó un valor lo pasa al otro. Si los dos cambiaron distinto, si se quitó un
    valor sin poner otro, si no cabe o si es de otra ficha, no se cambia nada y lo decide una persona.
  · Nombre: el que está vacío se llena. Si en UN solo lado alguien lo corrigió desde la última vuelta y lo escrito es el mismo
    nombre (`nombres.es_correccion`), pasa al otro lado, y el anterior queda en las notas de la ficha. Si el nuevo parece de
    otra persona, o los dos cambiaron distinto, no se cambia ninguno y queda un aviso en «Por resolver». Dos nombres que ya
    eran distintos y nadie tocó se quedan como están. Si pueden ser de PERSONAS DISTINTAS (`_otra_persona`), aunque compartan
    el número o el correo, no se enlazan y, si ya lo estaban, nada pasa de un lado al otro. El mismo nombre escrito distinto
    (la regla 1 de `nombres.relacion`) sigue solo.
  · Lo que se resuelve en «Por resolver» (`personas_resolver`) deja en `google_visto` una ORDEN (`poner`): la vuelta la cumple
    (enlaza si hace falta y escribe el nombre en Google, guardando antes el que había) y la repite hasta que Google confirme.
  · La primera vez (sin huella) solo se llenan casillas vacías y se agregan a Google los correos que le faltan.
  · Una ficha quitada no renace y una unida lleva a la que quedó. No se borra nada: ni un contacto por una ficha quitada, ni una
    ficha por un contacto borrado.

La ficha se escribe POR LA PUERTA (`personas.recibir`): el alta como un dato de sistema, la corrección como una pantalla (que
reemplaza, y rechaza un teléfono o correo que es de otra ficha).

El reloj (al final) corre `sincronizar` cada hora dentro del proceso de Personas; apagado por defecto.

Forma de la respuesta de Google (de la documentación oficial, ver `tests/doble_google.py`): `connections[]`, `nextPageToken`; y
dentro de cada persona `resourceName`, `names[].displayName`, `phoneNumbers[].value`, `emailAddresses[].value`, `metadata`
(`sources[].type`, `id` y `etag`; `previousResourceNames`). `updateContact` pide la fuente con su `id` además del `etag`: sin él
contesta 400 (visto contra Google real, 26-dic-2026). `createContact` no se ha probado contra Google real. Las pruebas usan dobles.
"""

import hashlib
import itertools
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import base
import nombres
import personas
import personas_resolver

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CONTACTOS_URL = "https://people.googleapis.com/v1/people/me/connections"
# Las tres variables de Railway (servicio `personas`). Los valores nunca se imprimen ni se devuelven.
VARIABLE_ID = "GOOGLE_CONTACTOS_CLIENT_ID"
VARIABLE_SECRETO = "GOOGLE_CONTACTOS_CLIENT_SECRET"
VARIABLE_REFRESCO = "GOOGLE_CONTACTOS_REFRESH_TOKEN"
VARIABLES = (VARIABLE_ID, VARIABLE_SECRETO, VARIABLE_REFRESCO)
# Solo estos campos: lo demás de la libreta no se pide y no se guarda.
CAMPOS_PERSONA = "names,phoneNumbers,emailAddresses,metadata"   # `metadata` trae el etag de cada contacto (P4 lo necesita)
# Lo que `updateContact` acepta escribir de un nombre (`displayName` lo calcula Google).
_CAMPOS_DE_NOMBRE = ("honorificPrefix", "givenName", "middleName", "familyName", "honorificSuffix", "phoneticGivenName",
                     "phoneticMiddleName", "phoneticFamilyName", "unstructuredName")
TAMANO_PAGINA = 1000        # máximo que acepta la People API para `pageSize`
MAX_PAGINAS = 1000          # frontera de seguridad: una libreta de más de 1 000 000 de contactos no es esta


class SinCredencial(Exception):
    """Falta una de las variables de Google. `faltan` trae solo sus NOMBRES."""

    def __init__(self, faltan):
        super().__init__("falta la credencial de Google")
        self.faltan = tuple(faltan)


class ErrorGoogle(Exception):
    """Google (o la red) no contestó como se esperaba. Lleva la etapa y el código HTTP, nunca el cuerpo
    de la respuesta ni el token."""

    def __init__(self, etapa, codigo):
        super().__init__(f"Google: {etapa} ({codigo})")
        self.etapa = etapa
        self.codigo = codigo


def _pedir(url, datos=None, cabeceras=None, timeout=30):
    """Una llamada HTTP con la librería estándar (la App no tiene dependencias). Con `datos` (un dict)
    es un POST de formulario; sin `datos`, un GET. Devuelve el JSON. Un error se levanta como
    `ErrorGoogle` con solo el código: el cuerpo no sale de aquí."""
    cab = dict(cabeceras or {})
    cuerpo = None
    metodo = "GET"
    if datos is not None:
        cuerpo = urllib.parse.urlencode(datos).encode()
        cab["Content-Type"] = "application/x-www-form-urlencoded"
        metodo = "POST"
    req = urllib.request.Request(url, data=cuerpo, headers=cab, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ErrorGoogle("pedido", e.code) from None
    except (urllib.error.URLError, OSError, ValueError):
        raise ErrorGoogle("red", 0) from None


def configuracion(env):
    """Las tres credenciales, de `env` (el dict de la App). Sin alguna, `SinCredencial` con sus nombres."""
    faltan = [v for v in VARIABLES if not str(env.get(v, "") or "").strip()]
    if faltan:
        raise SinCredencial(faltan)
    return {"client_id": str(env[VARIABLE_ID]).strip(),
            "client_secret": str(env[VARIABLE_SECRETO]).strip(),
            "refresh_token": str(env[VARIABLE_REFRESCO]).strip()}


def token_de_acceso(cfg, pedir=_pedir):
    """Canjea el token de refresco por uno de acceso (vale una hora). Sin `access_token` en la respuesta,
    `ErrorGoogle`."""
    r = pedir(GOOGLE_TOKEN_URL, datos={"client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
                                       "refresh_token": cfg["refresh_token"], "grant_type": "refresh_token"})
    tok = r.get("access_token") if isinstance(r, dict) else None
    if not isinstance(tok, str) or not tok:
        raise ErrorGoogle("token", "sin_token")
    return tok


def _fuente_de_contacto(p):
    """La fuente de tipo CONTACT de una persona de Google (con su `id` y su `etag`), tal como la dio Google; o `None`."""
    md = p.get("metadata") if isinstance(p, dict) else None
    fuentes = md.get("sources") if isinstance(md, dict) else None
    for s in (fuentes or []):
        if isinstance(s, dict) and s.get("type") == "CONTACT" and all(isinstance(s.get(k), str) and s[k] for k in ("id", "etag")):
            return s
    return None


def _persona(p):
    """Una persona de Google, reducida a lo que se cuenta: el nombre, los teléfonos normalizados (con
    `personas.normalizar_telefono`) y los correos validados (con `personas.clave_correo`, en minúsculas). Para P4 guarda
    además el `resourceName` (`rn`, o `None`), los que tuvo antes (`antes`, si Google unió contactos), la fuente CONTACT con su
    `id` y su etag (`fuente`) y los teléfonos y correos tal como vienen (`*_crudos`), porque `updateContact` reemplaza la lista entera."""
    if not isinstance(p, dict):
        p = {}
    rn = p.get("resourceName")
    rn = rn if isinstance(rn, str) and rn.startswith("people/") else None
    crudos = [c for c in (p.get("emailAddresses") or []) if isinstance(c, dict)]
    nombre = ""
    for n in (p.get("names") or []):
        if isinstance(n, dict) and str(n.get("displayName") or "").strip():
            nombre = str(n["displayName"]).strip()
            break
    telefonos = []
    for t in (p.get("phoneNumbers") or []):
        d = personas.normalizar_telefono(t.get("value")) if isinstance(t, dict) else None
        if d:
            telefonos.append(d)
    correos = []
    for c in (p.get("emailAddresses") or []):
        k = personas.clave_correo(c.get("value")) if isinstance(c, dict) else None
        if k:
            correos.append(k)
    nombres_crudos = []
    for n in (p.get("names") or []):
        if not isinstance(n, dict):
            continue
        d = {k: v for k, v in n.items() if k in _CAMPOS_DE_NOMBRE and v}
        if not d and str(n.get("displayName") or "").strip():
            d = {"givenName": str(n["displayName"]).strip()}
        if d:
            nombres_crudos.append(d)
    md = p.get("metadata") if isinstance(p.get("metadata"), dict) else {}
    antes = [a for a in (md.get("previousResourceNames") or []) if isinstance(a, str)]
    return {"nombre": nombre, "telefonos": telefonos, "correos": correos, "rn": rn, "antes": antes,
            "fuente": _fuente_de_contacto(p), "correos_crudos": crudos, "nombres_crudos": nombres_crudos,
            "telefonos_crudos": [t for t in (p.get("phoneNumbers") or []) if isinstance(t, dict)]}


def leer_contactos(token, pedir=_pedir, pagina=TAMANO_PAGINA, max_paginas=MAX_PAGINAS):
    """TODA la libreta: sigue `nextPageToken` hasta que no venga. Un token repetido o más páginas que
    `max_paginas` levantan `ErrorGoogle` (no se cuenta a medias en silencio)."""
    contactos, sig_pagina, vistos = [], None, set()
    cab = {"Authorization": "Bearer " + token}
    for _ in range(max_paginas):
        q = {"personFields": CAMPOS_PERSONA, "pageSize": str(pagina)}
        if sig_pagina:
            q["pageToken"] = sig_pagina
        r = pedir(GOOGLE_CONTACTOS_URL + "?" + urllib.parse.urlencode(q), cabeceras=cab)
        if not isinstance(r, dict):
            raise ErrorGoogle("contactos", "forma")
        for p in (r.get("connections") or []):
            contactos.append(_persona(p))
        sig = r.get("nextPageToken")
        if not sig:
            return contactos
        if not isinstance(sig, str) or sig in vistos:
            raise ErrorGoogle("paginado", "repetido")
        vistos.add(sig)
        sig_pagina = sig
    raise ErrorGoogle("paginado", "demasiadas_paginas")


def _claves_de_ficha(f):
    """Las claves con que una ficha puede casar, las mismas reglas de la puerta (comprobado en la prueba de arriba):
      · `fuerte`: el teléfono de cada casilla con `personas._telefono_de_ficha` (los de forma de teléfono).
      · `cruda`: los dígitos de cada casilla con `personas.normalizar_telefono` (para un número que no tiene
        forma de teléfono, como lo compara `personas._celda_es_el_numero`).
      · `correo`: el correo de cada casilla con `personas.clave_correo`."""
    fuerte, cruda, correo = set(), set(), set()
    for c in ("telefono", "telefono_2"):
        t = personas._telefono_de_ficha(f.get(c))
        if t is not None:
            fuerte.add(t)
        r = personas.normalizar_telefono(f.get(c))
        if r is not None:
            cruda.add(r)
    for c in ("email", "email_2"):
        k = personas.clave_correo(f.get(c))
        if k:
            correo.add(k)
    return fuerte, cruda, correo


def _indices(fichas):
    """Para cada clave, el conjunto de fichas (por `Id`) que la tienen. Índice de las mismas claves que
    `personas._celda_es_el_numero` y `personas.clave_correo` comparan (ver `_claves_de_ficha`), para no hacer
    una comparación por cada par contacto–ficha."""
    fuerte, cruda, correo = {}, {}, {}
    for f in fichas:
        fid = f.get("Id")
        t_f, t_r, c = _claves_de_ficha(f)
        for k in t_f:
            fuerte.setdefault(k, set()).add(fid)
        for k in t_r:
            cruda.setdefault(k, set()).add(fid)
        for k in c:
            correo.setdefault(k, set()).add(fid)
    return fuerte, cruda, correo


def _fichas_por_telefono(v, fuerte, cruda):
    """Lo mismo que `personas._celda_es_el_numero`, en índice: con forma de teléfono se compara con la
    forma fuerte; sin ella, con los dígitos crudos."""
    tabla = fuerte if personas._telefono_de_ficha(v) is not None else cruda
    return tabla.get(v, set())


def _nombre_distinto(nombre_google, ficha):
    """Dos nombres distintos, comparados con `personas.clave_nombre` (sin tildes, mayúsculas ni espacios
    dobles). Si uno de los dos está vacío, no hay choque de nombre."""
    if ficha is None:
        return False
    a = personas.clave_nombre(nombre_google)
    b = personas.clave_nombre(ficha.get("nombre"))
    return bool(a and b and a != b)


def _otra_persona(a, b):
    """¿El nombre `a` (el de Google) y `b` (el de la ficha) pueden ser de personas distintas? Con uno vacío no hay dos nombres que
    comparar. La comparación es la de «Por resolver» (`nombres`): sin emojis, símbolos, tildes ni mayúsculas, y las palabras de uno
    dentro del otro. Más estricta en la duda, como antes: el corto y el completo tienen además que empezar por la misma palabra, así
    «Carlos» no es «Mamá de Carlos» ni «Díaz» es «Rosa Díaz» (por aquí pasan teléfonos y correos)."""
    pa, pb = nombres.palabras(a), nombres.palabras(b)
    if not pa or not pb or pa == pb:
        return False
    return not ((pa <= pb or pb <= pa) and nombres.clave(a).split()[0] == nombres.clave(b).split()[0])


def _de_otra_persona(nombre_google, nombres_de_la_ficha):
    """`nombres_de_la_ficha`: el que tiene y los que juntó una unión. De otra persona solo si es distinto de TODOS; sin
    ningún nombre en la ficha no hay con qué compararlo."""
    nombres = [n for n in nombres_de_la_ficha if personas.clave_nombre(n)]
    return bool(nombres) and all(_otra_persona(nombre_google, n) for n in nombres)


def _solo_nombre(c):
    """El contacto de otra persona, como va al aviso: solo su nombre. Así el aviso es uno por ficha y nombre, y que después le
    cambien el número o el correo a cualquiera de los dos no deja otro."""
    return dict(c, telefonos=[], correos=[])


def _tiene_dato(f):
    """¿La ficha tiene algún teléfono o correo con el que una persona de Google pueda casar?"""
    t_f, t_r, c = _claves_de_ficha(f)
    return bool(t_f or t_r or c)


CLAVES_CONTEO = (
    "contactos_en_google", "con_telefono", "con_correo", "sin_telefono_ni_correo",
    "casan_por_telefono", "casan_por_correo", "casan_por_los_dos_con_la_misma_ficha",
    "casan_solo_por_telefono", "casan_solo_por_correo",
    "chocan", "chocan_fichas_distintas", "chocan_mismo_telefono_nombre_distinto",
    "sin_ficha",
    "fichas_en_nocodb", "fichas_con_dato_de_casar", "fichas_no_en_google", "fichas_no_en_google_sin_dato",
)


def contar(contactos, fichas):
    """Cuenta, sin escribir nada, cómo casa cada contacto de Google con las fichas. Cada contacto cae en UNA
    de estas cuentas (mutuamente excluyentes, salvo `casan_por_*`, que son vistas que se pueden solapar):
      · sin ficha: ni su teléfono ni su correo casan con ninguna ficha.
      · chocan: casan con dos o más fichas distintas, o su teléfono casa con una ficha cuyo nombre es distinto
        (con `personas.clave_nombre`; un nombre vacío no cuenta como distinto).
      · casan por los dos con la misma ficha: teléfono y correo casan con la misma ficha, sin choque.
      · casan solo por teléfono / solo por correo: una sola vía, sin choque.
    Y de las fichas: cuántas hay en la base, cuántas tienen algo con qué casar, y cuántas no casan con
    ningún contacto de Google (de ellas, cuántas no tienen nada con qué casar)."""
    fuerte, cruda, correo = _indices(fichas)
    por_id = {f.get("Id"): f for f in fichas if f.get("Id") is not None}
    out = dict.fromkeys(CLAVES_CONTEO, 0)
    casadas = set()
    for c in contactos:
        out["contactos_en_google"] += 1
        tels, mails = c["telefonos"], c["correos"]
        if tels:
            out["con_telefono"] += 1
        if mails:
            out["con_correo"] += 1
        if not tels and not mails:
            out["sin_telefono_ni_correo"] += 1
        ft = set()
        for v in tels:
            ft |= _fichas_por_telefono(v, fuerte, cruda)
        fc = set()
        for m in mails:
            fc |= correo.get(m, set())
        if ft:
            out["casan_por_telefono"] += 1
        if fc:
            out["casan_por_correo"] += 1
        u = ft | fc
        casadas |= u
        if not u:
            out["sin_ficha"] += 1
        elif len(u) > 1:
            out["chocan"] += 1
            out["chocan_fichas_distintas"] += 1
        elif len(ft) == 1 and _nombre_distinto(c["nombre"], por_id.get(next(iter(ft)))):
            out["chocan"] += 1
            out["chocan_mismo_telefono_nombre_distinto"] += 1
        elif ft and fc:
            out["casan_por_los_dos_con_la_misma_ficha"] += 1
        elif ft:
            out["casan_solo_por_telefono"] += 1
        else:
            out["casan_solo_por_correo"] += 1
    out["fichas_en_nocodb"] = len(por_id)
    for fid, f in por_id.items():
        con_dato = _tiene_dato(f)
        if con_dato:
            out["fichas_con_dato_de_casar"] += 1
        if fid not in casadas:
            out["fichas_no_en_google"] += 1
            if not con_dato:
                out["fichas_no_en_google_sin_dato"] += 1
    return out


def conteo(env, leer_fichas, pedir=_pedir):
    """Todo el conteo de P1: credenciales (sin ellas, `SinCredencial` antes de tocar Google), token, la
    libreta entera, las fichas con `leer_fichas()` (la misma lectura que usa la puerta) y `contar`.
    Solo lectura: ningún POST ni PATCH sale de aquí, salvo el canje de token que Google exige."""
    cfg = configuracion(env)
    token = token_de_acceso(cfg, pedir)
    contactos = leer_contactos(token, pedir)
    return contar(contactos, leer_fichas())


# ---------------------------------------------------------------------------------------------------------------
# Lo que la puerta recibe de un contacto, y el modo (contar o escribir).
# ---------------------------------------------------------------------------------------------------------------

ORIGEN = "google"                       # el `origen` que la puerta acepta para esto (`personas.PUERTA_ORIGENES`)
VARIABLE_MODO = "CONTACTOS_GOOGLE_MODO"
MODO_ESCRIBIR = "escribir"              # el valor EXACTO. Sin quitar espacios ni pasar a minúsculas (como `entrada_modo`).


def modo(env):
    """`escribir` solo si la variable vale exactamente `escribir`. Ausente, vacía, con espacios, en mayúsculas o
    cualquier otra cosa: `contar`."""
    valor = env.get(VARIABLE_MODO)
    return MODO_ESCRIBIR if isinstance(valor, str) and valor == MODO_ESCRIBIR else "contar"


def _es_telefono(v):
    return personas._telefono_de_ficha(v) is not None


def dato_de_contacto(c, indices=None):
    """Lo que la puerta recibe de un contacto (ya reducido por `_persona`) como dato de un sistema: origen `google`, su nombre, un
    teléfono como `telefono_dicho` y un correo como `correo`. Con `indices` (de `_indices(fichas)`), va primero el que CASA con una
    ficha; un número sin forma de teléfono va al final. El resto no entra: un sistema no trae casillas secundarias."""
    tels, mails = list(c["telefonos"]), list(c["correos"])
    if indices is not None:
        fuerte, cruda, correo = indices
        tels = sorted(tels, key=lambda v: (not _es_telefono(v), not _fichas_por_telefono(v, fuerte, cruda)))   # estable
        mails = sorted(mails, key=lambda m: 0 if correo.get(m) else 1)
    d = {"origen": ORIGEN}
    if c["nombre"]:
        d["nombre"] = c["nombre"]
    if tels:
        d["telefono_dicho"] = tels[0]
    if mails:
        d["correo"] = mails[0]
    return d


def _vacia(celda):
    return str(celda or "").strip() == ""


def _clave_telefono(celda):
    """La clave con que una casilla de la ficha casa con un teléfono de Google, o `None` si no se puede enviar. Es la misma
    regla que `personas._celda_es_el_numero`, en forma de clave: con forma de teléfono (`personas._telefono_de_ficha`), el
    número; sin ella, los dígitos, pero solo si esos dígitos tampoco tienen forma de teléfono. Una casilla con letras y forma
    de teléfono (p. ej. con «x») no casa con nada y no se envía."""
    t = personas._telefono_de_ficha(celda)
    if t is not None:
        return t
    n = personas.normalizar_telefono(celda)
    if n is not None and personas._telefono_de_ficha(n) is None:
        return n
    return None


def contacto_de_ficha(f):
    """Lo que la ficha le daría a Google, en la forma de `_persona` (nombre, teléfonos y correos ya en clave). Teléfonos: las
    casillas `telefono` y `telefono_2` por `_clave_telefono`, sin repetir. Correos: `email` y `email_2` por
    `personas.clave_correo`, sin repetir. Una casilla que no se puede enviar no entra."""
    tels, mails = [], []
    for c in ("telefono", "telefono_2"):
        k = _clave_telefono(f.get(c))
        if k and k not in tels:
            tels.append(k)
    for c in ("email", "email_2"):
        k = personas.clave_correo(f.get(c))
        if k and k not in mails:
            mails.append(k)
    return {"nombre": str(f.get("nombre") or "").strip(), "telefonos": tels, "correos": mails}


# ---------------------------------------------------------------------------------------------------------------
# El plan: qué se enlaza, qué se crea, qué se cambia en cada lado y qué queda para una persona. Puro: no llama a nada.
# ---------------------------------------------------------------------------------------------------------------

_CLASES = (("t", "telefono", ("telefono", "telefono_2")), ("c", "correo", ("email", "email_2")))
_ENTRADA_DE_CASILLA = {col: entrada for col, entrada in personas.CASILLAS_DE_PANTALLA}


def _huella(valor):
    """Lo que se guarda de un valor visto: una huella corta, no el dato. Vacío = `""`."""
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()[:16] if valor else ""


def _huellas(lado):
    return {"n": _huella(personas.clave_nombre(lado["nombre"])), "x": _huella(nombres.visible(lado["nombre"])),
            "t": sorted({_huella(v) for v in lado["telefonos"]}),
            "c": sorted({_huella(v) for v in lado["correos"]})}


def _nombre_cambio(actual, visto):
    """¿Alguien cambió este nombre desde la última vuelta? Con la huella exacta (`x`: tildes y mayúsculas cuentan, los emojis no);
    un par visto antes de guardarla se compara con la de siempre (`n`)."""
    if "x" in visto:
        return _huella(nombres.visible(actual)) != visto["x"]
    return bool(visto.get("n")) and _huella(personas.clave_nombre(actual)) != visto["n"]


def _lado(x, clase):
    return x["telefonos" if clase == "t" else "correos"]


def _clave_de_celda(clase, celda):
    return _clave_telefono(celda) if clase == "t" else personas.clave_correo(celda)


def leer_visto(texto):
    """`google_visto` como dict; uno vacío o ilegible es `{}` (se trata como la primera vez)."""
    try:
        d = json.loads(texto or "{}")
    except (TypeError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _texto_de_visto(visto):
    return json.dumps(visto, sort_keys=True, separators=(",", ":"))


def _cambiar_lista(crudos, clase, quitar, agregar):
    """La lista de Google con lo que se corrigió: se quitan las entradas cuya clave está en `quitar` (las demás quedan tal cual,
    con su tipo) y se agregan las de `agregar`."""
    norma = personas.normalizar_telefono if clase == "t" else personas.clave_correo
    return [e for e in crudos if norma(e.get("value")) not in quitar] + [{"value": v} for v in agregar]


def _deshacer_en_google(accion, orden, visto, F, c):
    """La orden de deshacer: en Google se devuelve el nombre de antes (si nadie lo cambió después) y se quitan SOLO los teléfonos y
    correos que esa resolución puso; lo demás queda como está. En la ficha no se toca nada. `visto` queda de modo que lo agregado
    después siga pasando como siempre, y que lo que el deshacer quitó de la ficha no se vaya a quitar de Google."""
    bf, bg = visto.get("f") or {}, visto.get("g") or {}
    despues = {"nombre": c["nombre"], "telefonos": list(c["telefonos"]), "correos": list(c["correos"])}
    if orden.get("names") is not None:
        if _huella(nombres.visible(c["nombre"])) != orden.get("puesto"):
            accion["no_se_toco"] = True
        else:
            accion["google"]["names"], despues["nombre"] = orden["names"], orden.get("nombre") or ""
    idos = {"t": set(), "c": set()}
    for clase, campo, lado, crudos in (("t", "phoneNumbers", "telefonos", "telefonos_crudos"),
                                       ("c", "emailAddresses", "correos", "correos_crudos")):
        fuera = {_clave_de_celda(clase, v) for v in (orden.get("quitar") or {}).get(clase) or []} - {None}
        quedan = [e for e in c[crudos] if _clave_de_celda(clase, e.get("value")) not in fuera]
        if len(quedan) != len(c[crudos]):
            accion["google"][campo] = quedan
            idos[clase] = {_huella(v) for v in despues[lado] if _clave_de_celda(clase, v) in fuera}
            despues[lado] = [v for v in despues[lado] if _clave_de_celda(clase, v) not in fuera]
    f, g = _huellas(F), _huellas(despues)
    for clase in ("t", "c"):
        f[clase] = sorted(set(bf.get(clase) or []) & set(f[clase]))
        g[clase] = sorted(set(bg.get(clase) or []) - idos[clase])
    accion["visto"] = dict({k: v for k, v in visto.items() if k != "poner"}, id=c["rn"], f=f, g=g)
    return accion


def _par(f, c, visto, nuevo_enlace, indices, por_clave_g, ids_aviso, viejas, nombres_de_la_ficha):
    """Lo que hay que hacer con una ficha viva `f` y su contacto `c`. `viejas` = claves que la ficha tuvo y una persona quitó
    (no se le vuelven a poner). `por_clave_g` = `{(clase, clave): {rn}}` de la libreta. `nombres_de_la_ficha` = el suyo y los que juntó una unión."""
    fuerte, cruda, correo = indices
    fid, F, G = f["Id"], contacto_de_ficha(f), c
    primera = visto.get("id") not in [c["rn"], *c["antes"]]          # Google pudo cambiarle el id al unir contactos
    accion = {"fid": fid, "rn": c["rn"], "enlazar": nuevo_enlace, "celdas": {}, "google": {}, "quita": {"t": set(), "c": set()},
              "suma": {"t": [], "c": []}, "motivos": [], "avisos": [], "contacto": c, "antes_celdas": dict(f), "en_espera": []}
    # «No toca fichas con aviso abierto» (diseño): sumarle a Google un correo espera; no entra en la huella, así sale después.
    en_por_resolver = ids_aviso is None or fid in ids_aviso
    celdas, motivos = accion["celdas"], accion["motivos"]

    def celda(col):
        return celdas[col] if col in celdas else str(f.get(col) or "").strip()

    def de_otra(clase, v):
        duenas = _fichas_por_telefono(v, fuerte, cruda) if clase == "t" else correo.get(v, set())
        return bool(duenas - {fid})

    nf, ng = personas.clave_nombre(F["nombre"]), personas.clave_nombre(G["nombre"])
    bf, bg = (visto.get("f") or {}), (visto.get("g") or {})
    vf, vg = nombres.visible(F["nombre"]), nombres.visible(G["nombre"])
    # La orden de «Por resolver». Si después de darla alguien cambió el nombre de la ficha, ya no vale.
    orden = visto.get("poner") if isinstance(visto.get("poner"), dict) else None
    accion["orden_vista"] = visto.get("poner")
    if orden and not orden.get("deshacer") and orden.get("h") != _huella(vf):
        orden = None
        visto = {k: v for k, v in visto.items() if k != "poner"}       # descartada: no queda pegada
    accion["orden"], accion["primera"] = orden, primera
    if orden and orden.get("deshacer"):
        return _deshacer_en_google(accion, orden, visto, F, c)
    direccion, sin_pasar = None, False
    if not primera and not orden and vf and vg and vf != vg:
        cf, cg = _nombre_cambio(F["nombre"], bf), _nombre_cambio(G["nombre"], bg)
        if cf and not cg and nombres.es_correccion(F["nombre"], G["nombre"]):
            direccion = "g"
        elif cg and not cf and (nombres.clave(vg) == nombres.clave(vf) or nombres.pocas_letras(vg, vf)):
            direccion = "f"                        # las mismas palabras, o una o dos letras: la ficha no pierde ninguna
        elif cg and not cf and nombres.palabras(vg) < nombres.palabras(vf):
            direccion = "g"                        # en Google quedó más corto: la ficha no se recorta, Google vuelve al completo
        else:
            sin_pasar = cf or cg                   # con palabras de más (o cambiado en los dos) lo juzga alguien: no se pisa ninguno
    if not orden and not direccion and _de_otra_persona(G["nombre"], nombres_de_la_ficha):
        # Ya estaban enlazados y ahora los nombres son de personas distintas: nada pasa de un lado al otro. `visto` no se
        # toca: cuando una persona los deje con el mismo nombre, se compara con lo que había antes.
        motivos.append("nombre_distinto")
        accion["avisos"].append("google_distinto")
        accion["visto"] = dict(visto)
        accion["contacto_del_aviso"] = _solo_nombre(c)
        return accion
    if sin_pasar:
        motivos.append("nombre_distinto")
        accion["avisos"].append("google_distinto")
    if orden or direccion == "g":
        if F["nombre"] and F["nombre"] != G["nombre"]:
            accion["google"]["names"] = [{"givenName": F["nombre"]}]
        if direccion == "g":
            accion["google_decia"] = G["nombre"]
    elif direccion == "f":
        celdas["nombre"] = vg
    elif nf != ng and not sin_pasar:
        if not nf and (primera or not bf.get("n")):
            celdas["nombre"] = G["nombre"]
        elif not ng and (primera or not bg.get("n")):
            accion["google"]["names"] = [{"givenName": F["nombre"]}]
        elif (not nf or not ng) and (_huella(nf) != bf.get("n") or _huella(ng) != bg.get("n")):
            motivos.append("nombre_distinto")
            accion["avisos"].append("google_distinto")

    for clase, texto, columnas in _CLASES:
        lf, lg = _lado(F, clase), _lado(G, clase)
        if primera:
            nuevos = [v for v in lg if v not in lf and (clase, v) not in viejas and (clase == "c" or _es_telefono(v))]
            if nuevos and not celda(columnas[0]):
                if de_otra(clase, nuevos[0]):
                    motivos.append(texto + "_de_otra_ficha")
                    accion["avisos"].append("google_distinto")
                else:
                    celdas[columnas[0]] = nuevos[0]
            elif lf and nuevos and not set(lf) & set(lg):
                motivos.append(texto + "_distinto")
                accion["avisos"].append("otro_valor")
            if clase == "c":
                faltan = [v for v in lf if v not in lg and not (por_clave_g.get(("c", v), set()) - {c["rn"]})]
                if en_por_resolver:
                    accion["en_espera"] = faltan
                else:
                    accion["suma"]["c"] = faltan
            continue
        vf, vg = set(bf.get(clase) or []), set(bg.get(clase) or [])
        mas_f, menos_f = [v for v in lf if _huella(v) not in vf], vf - {_huella(v) for v in lf}
        mas_g, menos_g = [v for v in lg if _huella(v) not in vg], vg - {_huella(v) for v in lg}
        a_g_suma = [v for v in mas_f if v not in lg]
        a_g_quita = {v for v in lg if _huella(v) in menos_f}
        a_f_suma = [v for v in mas_g if v not in lf and (clase == "c" or _es_telefono(v))]
        a_f_quita = {v for v in lf if _huella(v) in menos_g}
        if not (a_g_suma or a_g_quita or a_f_suma or a_f_quita):
            continue
        if (a_g_suma or a_g_quita) and (a_f_suma or a_f_quita) and (menos_f or menos_g):
            motivos.append(texto + "_distinto_en_los_dos")
            accion["avisos"].append("google_distinto")
            continue
        if (a_g_quita and len(menos_f) > len(mas_f)) or (a_f_quita and len(menos_g) > len(mas_g)):
            motivos.append(texto + "_quitado_en_un_lado")
            accion["avisos"].append("google_distinto")
            continue
        if clase == "c" and a_g_suma and not a_g_quita and en_por_resolver:
            accion["en_espera"], a_g_suma = a_g_suma, []
        accion["quita"][clase], accion["suma"][clase] = a_g_quita, a_g_suma
        if a_f_suma:
            if any(de_otra(clase, v) for v in a_f_suma):
                motivos.append(texto + "_de_otra_ficha")
                accion["avisos"].append("google_distinto")
                continue
            libres = [col for col in columnas if not celda(col) or _clave_de_celda(clase, celda(col)) in a_f_quita]
            libres.sort(key=lambda col: not celda(col))          # primero la casilla del valor corregido
            if len(libres) < len(a_f_suma):
                motivos.append(texto + "_no_cabe")
                accion["avisos"].append("google_distinto")
                continue
            for col, v in zip(libres, a_f_suma):
                celdas[col] = v
    for clase, nombre_campo, crudos in (("t", "phoneNumbers", c["telefonos_crudos"]), ("c", "emailAddresses", c["correos_crudos"])):
        if accion["quita"][clase] or accion["suma"][clase]:
            accion["google"][nombre_campo] = _cambiar_lista(crudos, clase, accion["quita"][clase], accion["suma"][clase])

    # Cómo quedan los dos lados si todo se hace: esas huellas se guardan.
    despues_f = contacto_de_ficha(dict(f, **celdas))
    despues_g = {"nombre": F["nombre"] if "names" in accion["google"] else G["nombre"]}
    for clase, campo in (("t", "telefonos"), ("c", "correos")):
        despues_g[campo] = [v for v in G[campo] if v not in accion["quita"][clase]] + accion["suma"][clase]
    visto_f = _huellas(despues_f)
    visto_f["c"] = sorted(set(visto_f["c"]) - {_huella(v) for v in accion["en_espera"]})
    accion["visto"] = dict({k: v for k, v in visto.items() if k != "poner"}, id=c["rn"], f=visto_f, g=_huellas(despues_g))
    return accion


def planificar(contactos, fichas, historia, ids_aviso):
    """El plan de una corrida. `contactos` (de `_persona`), `fichas` (TODAS, de `personas.leer_fichas_para_google`), `historia`
    (de `personas.historia_para_google`, o `None` si no se pudo leer: entonces no se crea nada) e `ids_aviso` (fichas con aviso
    abierto o en «Por resolver», o `None` si no se pudo leer: entonces no se crea en Google)."""
    contactos = [c for c in contactos if c.get("rn")]
    por_rn = {c["rn"]: c for c in contactos}
    alias = {a: c["rn"] for c in contactos for a in c["antes"]}

    def actual(rn):
        return rn if rn in por_rn else alias.get(rn)

    por_id = {f["Id"]: f for f in fichas if isinstance(f.get("Id"), int)}

    def raiz(fid):
        vistos = set()
        while fid in por_id and personas.ficha_unida(por_id[fid]) and fid not in vistos:
            vistos.add(fid)
            fid = int(por_id[fid]["unida_a"])
        return fid

    vivas = {i: f for i, f in por_id.items() if not personas.ficha_fuera(f)}
    indices = _indices(vivas.values())
    fuerte, cruda, correo = indices
    hist = historia or {"quitadas": [], "uniones": [], "nacidas": set()}
    nada, personas_dec, avisos_sueltos = {}, {}, []

    def contar_en(donde, motivo, n=1):
        donde[motivo] = donde.get(motivo, 0) + n

    def claves(x):
        return [("t", v) for v in x["telefonos"]] + [("c", v) for v in x["correos"]]

    por_clave_g = {}
    for c in contactos:
        for k in claves(c):
            por_clave_g.setdefault(k, set()).add(c["rn"])

    # Claves que las fichas tuvieron: de las borradas, y de las uniones (hacia la que quedó).
    de_quitadas, de_unidas, viejas, nombres_juntados = set(), {}, {}, {}
    for _fid, antes in hist["quitadas"]:
        de_quitadas.update(claves(contacto_de_ficha(antes)))
    for queda, a_queda, a_sobra in hist["uniones"]:
        for antes in (a_queda, a_sobra):
            nombres_juntados.setdefault(raiz(queda), []).append(contacto_de_ficha(antes)["nombre"])
            for k in claves(contacto_de_ficha(antes)):
                de_unidas.setdefault(k, raiz(queda))
                viejas.setdefault(raiz(queda), set()).add(k)

    vistos = {}                                    # ficha -> contactos que ya casaron con ella sin ser su enlace
    ya_vistos = set()
    for i, f in por_id.items():
        for rn in leer_visto(f.get(personas.CAMPO_GOOGLE_VISTO)).get("o") or []:
            ya_vistos.add(actual(rn))
            vistos.setdefault(raiz(i), set()).add(rn)

    # Los enlaces guardados.
    propio, heredado, de_papelera, borrado = {}, {}, set(), set()
    for i in sorted(por_id):
        f, gid = por_id[i], str(por_id[i].get(personas.CAMPO_GOOGLE_ID) or "").strip()
        if not gid:
            continue
        r, rn = raiz(i), actual(gid)
        if r not in vivas:
            if rn:
                de_papelera.add(rn)
        elif not rn:
            borrado.add(r)
        elif r == i:
            propio[r] = rn
        else:
            heredado.setdefault(r, []).append(rn)
    primario, secundarios = dict(propio), set()
    for r, lista in heredado.items():
        primario.setdefault(r, lista[0])
        secundarios.update(rn for rn in lista if rn != primario[r])
    duenos = {}
    for r, rn in primario.items():
        duenos.setdefault(rn, []).append(r)
    en_dos = {rn for rn, l in duenos.items() if len(l) > 1}
    for rn in en_dos:
        contar_en(personas_dec, "un_contacto_en_dos_fichas")
    if secundarios - set(duenos):
        contar_en(nada, "contacto_de_ficha_unida", len(secundarios - set(duenos)))
    if de_papelera:
        contar_en(nada, "contacto_de_ficha_borrada", len(de_papelera))
    enlazados = set(duenos) | secundarios | de_papelera

    # Los contactos sin enlace.
    pretendientes, casadas, sueltos = {}, set(), []

    def anotar_visto(fid, rn):
        vistos.setdefault(fid, set()).add(rn)

    for c in contactos:
        if c["rn"] in enlazados:
            continue
        cand = set()
        for t in c["telefonos"]:
            cand |= _fichas_por_telefono(t, fuerte, cruda)
        for m in c["correos"]:
            cand |= correo.get(m, set())
        casadas |= cand
        if len(cand) == 1:
            fid = next(iter(cand))
            if fid in primario:
                anotar_visto(fid, c["rn"])
                contar_en(nada, "contacto_repetido")
            else:
                pretendientes.setdefault(fid, []).append(c)
        elif cand:
            a, b = sorted(cand)[:2]
            for fid in cand:
                anotar_visto(fid, c["rn"])
            contar_en(personas_dec, "contacto_casa_con_varias_fichas")
            avisos_sueltos.append(("llave_repetida", a, b, c))
        else:
            sueltos.append(c)

    nuevos = []
    for c in sueltos:
        k = claves(c)
        unida = next((de_unidas[x] for x in k if x in de_unidas), None)
        if not c["correos"] and not any(_es_telefono(t) for t in c["telefonos"]):
            contar_en(nada, "contacto_sin_telefono_ni_correo")
        elif c["rn"] in ya_vistos:
            contar_en(nada, "contacto_repetido")
        elif any(x in de_quitadas for x in k):
            contar_en(nada, "contacto_de_ficha_borrada")
        elif unida is not None:
            if unida in vivas and unida not in primario:
                pretendientes.setdefault(unida, []).append(c)
            else:
                contar_en(nada, "contacto_de_ficha_unida")
        else:
            nuevos.append(c)

    def nombres_de(fid):
        return [vivas[fid].get("nombre")] + nombres_juntados.get(fid, [])

    ganados = {}
    for fid, lista in pretendientes.items():
        nf = personas.clave_nombre(vivas[fid].get("nombre"))
        lista.sort(key=lambda c: (personas.clave_nombre(c["nombre"]) != nf, c["rn"]))
        mios = [c for c in lista if not _de_otra_persona(c["nombre"], nombres_de(fid))]
        orden = leer_visto(vivas[fid].get(personas.CAMPO_GOOGLE_VISTO)).get("poner")
        if not mios and isinstance(orden, dict) and orden.get("h") == _huella(nombres.visible(vivas[fid].get("nombre"))):     # alguien resolvió que sí es esta ficha
            mios = [c for c in lista if _huella(nombres.clave(c["nombre"])) == orden.get("con")] or (lista if len(lista) == 1 else [])
        if not mios:                               # comparten número o correo y el nombre es de otra persona: no se enlaza
            contar_en(personas_dec, "nombre_distinto")
            avisos_sueltos.append(("google_distinto", fid, None, _solo_nombre(lista[0])))
            for c in lista:
                anotar_visto(fid, c["rn"])
            continue
        ganados[fid] = mios[0]["rn"]
        for c in [c for c in lista if c is not mios[0]]:
            anotar_visto(fid, c["rn"])
            contar_en(nada, "contacto_repetido")

    # Los pares (enlazados de antes y de ahora).
    pares = []
    todos = {r: rn for r, rn in primario.items() if rn not in en_dos}
    todos.update(ganados)
    for fid in sorted(todos):
        f, c = vivas[fid], por_rn[todos[fid]]
        visto = leer_visto(f.get(personas.CAMPO_GOOGLE_VISTO))
        p = _par(f, c, visto, fid in ganados, indices, por_clave_g, ids_aviso, viejas.get(fid, set()), nombres_de(fid))
        p["reemplaza"] = str(f.get(personas.CAMPO_GOOGLE_ID) or "") or None
        # El enlace heredado de una unida no se escribe en la columna de la que quedó: si la unión se deshace, vuelve solo.
        p["columna"] = fid in ganados or fid in propio
        for m in p["motivos"]:
            contar_en(personas_dec, m)
        if p["en_espera"]:
            contar_en(nada, "correo_en_espera_de_por_resolver", len(p["en_espera"]))
        pares.append(p)

    # Las fichas sin contacto, y los contactos que nacerían ficha.
    libres = {i: f for i, f in vivas.items() if i not in todos and i not in primario}
    nombres_libres = {}
    for i, f in libres.items():
        g = contacto_de_ficha(f)
        n = personas.clave_nombre(f.get("nombre"))
        if n and i not in casadas and (g["telefonos"] or g["correos"] or i in hist["nacidas"]):
            nombres_libres.setdefault(n, i)
    crear_fichas, tomadas, retenidos = [], {}, set()
    for c in sorted(nuevos, key=lambda c: c["rn"]):
        n = personas.clave_nombre(c["nombre"])
        if historia is None:
            contar_en(personas_dec, "no_se_pudo_leer_el_historial")
        elif n in nombres_libres:                  # puede ser el mismo con el número o el correo corregido: no se crea otro
            retenidos.add(n)
            contar_en(personas_dec, "contacto_con_el_nombre_de_una_ficha_sin_contacto")
            avisos_sueltos.append(("google_distinto", nombres_libres[n], None, c))
        else:
            igual = next((tomadas[k] for k in claves(c) if k in tomadas), None)
            if igual is not None:
                igual["tambien"].append(c["rn"])
                contar_en(nada, "contacto_repetido")
                continue
            x = {"contacto": c, "tambien": []}
            crear_fichas.append(x)
            for k in claves(c):
                tomadas[k] = x

    crear_contactos = []
    for i in sorted(libres):
        f = libres[i]
        g = contacto_de_ficha(f)
        if i in borrado:
            contar_en(nada, "ficha_cuyo_contacto_se_borro_en_google")
        elif not g["telefonos"] and not g["correos"]:
            if i in hist["nacidas"]:
                contar_en(nada, "ficha_sin_telefono_ni_correo")
            continue
        elif i in casadas or vistos.get(i):
            contar_en(nada, "ficha_que_ya_esta_en_google")
        elif i in hist["nacidas"]:
            contar_en(personas_dec, "ficha_nacida_de_google_sin_contacto")
        elif leer_visto(f.get(personas.CAMPO_GOOGLE_VISTO)).get("inc"):
            contar_en(personas_dec, "alta_en_google_sin_confirmar")
        elif historia is None:
            contar_en(personas_dec, "no_se_pudo_leer_el_historial")
        elif personas.clave_nombre(f.get("nombre")) in retenidos:
            contar_en(personas_dec, "ficha_con_el_nombre_de_un_contacto_sin_ficha")
        elif ids_aviso is None:
            contar_en(personas_dec, "no_se_pudo_leer_por_resolver")
        elif i in ids_aviso:
            contar_en(personas_dec, "ficha_en_por_resolver")
        else:
            crear_contactos.append(dict(g, ficha_id=i))
    usos = {}
    for x in crear_contactos:
        for k in claves(x):
            usos.setdefault(k, set()).add(x["ficha_id"])
    compartidas = {i for s in usos.values() if len(s) > 1 for i in s}
    if compartidas:
        contar_en(personas_dec, "dos_fichas_con_el_mismo_dato", len(compartidas))
    crear_contactos = [x for x in crear_contactos if x["ficha_id"] not in compartidas]

    # Contactos vistos que no son el enlace: se recuerdan para que, corregidos, no nazcan otra ficha.
    notas = {}
    for fid, rns in vistos.items():
        if fid not in vivas:
            continue
        previo = leer_visto(vivas[fid].get(personas.CAMPO_GOOGLE_VISTO))
        juntos = sorted(set(previo.get("o") or []) | rns)
        if juntos != (previo.get("o") or []):
            notas[fid] = juntos
    for p in pares:
        if p["fid"] in notas:
            p["visto"]["o"] = notas.pop(p["fid"])

    cuentas = {"leidos": {"contactos": len(contactos), "fichas": len(vivas)},
               "enlazar": sum(1 for p in pares if p["enlazar"]),
               "en_personas": {"crear": len(crear_fichas), "cambiar": sum(1 for p in pares if p["celdas"])},
               "en_google": {"crear": len(crear_contactos), "cambiar": sum(1 for p in pares if p["google"])},
               "para_una_persona": personas_dec, "sin_tocar": nada}
    # Órdenes que ya no valen: el nombre de la ficha cambió después de darlas.
    descartadas = []
    for fid, f in vivas.items():
        o = leer_visto(f.get(personas.CAMPO_GOOGLE_VISTO)).get("poner")
        if isinstance(o, dict) and not o.get("deshacer") and o.get("h") != _huella(nombres.visible(f.get("nombre"))):
            descartadas.append((fid, o))

    return {"cuentas": cuentas, "pares": pares, "descartadas": descartadas, "crear_fichas": crear_fichas, "crear_contactos": crear_contactos,
            "avisos": avisos_sueltos, "notas": notas, "indices": indices,
            "vistos": {i: leer_visto(f.get(personas.CAMPO_GOOGLE_VISTO)) for i, f in vivas.items()}}


def libreta_sospechosa(contactos, fichas):
    """¿La libreta vino vacía, o faltan más de la mitad de los contactos enlazados? Entonces no se escribe nada."""
    enlaces = [str(f.get(personas.CAMPO_GOOGLE_ID) or "") for f in fichas if f.get(personas.CAMPO_GOOGLE_ID)]
    if not contactos:
        return True
    presentes = {c["rn"] for c in contactos} | {a for c in contactos for a in c["antes"]}
    return len(enlaces) >= 10 and sum(1 for e in enlaces if e not in presentes) * 2 > len(enlaces)


# ---------------------------------------------------------------------------------------------------------------
# Ejecutar el plan. Escrituras en serie, con tope por corrida. Solo si `sincronizar` lo pide (modo `escribir`).
# ---------------------------------------------------------------------------------------------------------------

NADA_SE_ESCRIBIO = "No se escribió nada en Google ni en Personas: no se pudo leer lo necesario."
NADA_SE_ESCRIBIO_SIN_COLUMNA = ("Faltan las columnas google_id y google_visto en personas: no se escribió nada en Google ni "
                                "en Personas.")
NADA_SE_ESCRIBIO_LIBRETA = "La libreta de Google vino vacía o le falta la mayoría de lo enlazado: no se escribió nada."
GOOGLE_CREAR_URL = "https://people.googleapis.com/v1/people:createContact"
GOOGLE_ACTUALIZAR_URL = "https://people.googleapis.com/v1/{rn}:updateContact"
CAMPOS_ESCRITURA = "names,phoneNumbers,emailAddresses,metadata"
TOPE_ESCRITURAS = 500      # altas y cambios (en los dos lados) por corrida; lo que sobra queda para la siguiente
REINTENTOS = 3             # en 429 o 5xx de un cambio: hasta tres reintentos, con espera fija y corta
ESPERAS = (5, 15, 30)      # segundos antes de cada reintento
ERRORES_SEGUIDOS_MAX = 20  # tantos rechazos de Google seguidos paran la corrida


def _pedir_json(url, cuerpo, metodo, cabeceras=None, timeout=30):
    """Una escritura con cuerpo JSON (la People API lo pide así). Devuelve el JSON de la respuesta. Un error sale como
    `ErrorGoogle` con solo el código, nunca el cuerpo ni el token."""
    cab = dict(cabeceras or {})
    cab["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=json.dumps(cuerpo).encode("utf-8"), headers=cab, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ErrorGoogle("pedido", e.code) from None
    except (urllib.error.URLError, OSError, ValueError):
        raise ErrorGoogle("red", 0) from None


def _reintentable(codigo):
    return codigo == 429 or (isinstance(codigo, int) and 500 <= codigo <= 599)


def _con_reintentos(hacer, esperar):
    """Llama `hacer()`; en 429 o 5xx espera y vuelve a intentar, como mucho `REINTENTOS` veces. Lo demás sale enseguida."""
    for intento in range(REINTENTOS + 1):
        try:
            return hacer()
        except ErrorGoogle as e:
            if not _reintentable(e.codigo) or intento == REINTENTOS:
                raise
            esperar(ESPERAS[min(intento, len(ESPERAS) - 1)])
    raise ErrorGoogle("reintentos", "agotados")   # no se llega: el bucle siempre devuelve o levanta


def _escribir_ficha(recibir, p):
    """La corrección de una ficha, por la puerta, como una pantalla. Dentro del candado se relee: si alguien la cambió después
    de planear, no se escribe. True solo si la puerta la confirmó releyendo."""
    antes = p["antes_celdas"]

    def sigue_igual(_plan):
        ahora = personas._puerta_leer_la_ficha(p["fid"])
        cambio = any(str(ahora.get(c) or "").strip() != str(antes.get(c) or "").strip()
                     for c in ("nombre", "telefono", "telefono_2", "email", "email_2"))
        return "cambio_mientras_tanto" if cambio else None

    dato = {"origen": ORIGEN, "pantalla": True, "ficha_id": p["fid"]}
    dato.update({_ENTRADA_DE_CASILLA[col]: v for col, v in p["celdas"].items()})
    nombre_antes = str(antes.get("nombre") or "").strip()
    if "nombre" in p["celdas"] and nombre_antes:            # nada se borra: el nombre anterior queda en las notas
        notas = personas_resolver.notas_de(p["fid"])
        dato["otros"] = {"notas": personas_resolver.con_linea(notas, "nombre corregido en Google Contactos; antes: «%s»." % nombre_antes)}
    return recibir(dato, antes_de_escribir=sigue_igual).get("estado") == "aplicado"


def _crear_ficha(recibir, contacto, indices):
    """El alta de un contacto sin ficha, por la puerta, como dato de un sistema. Devuelve el `Id` nuevo, o `None`."""
    r = recibir(dato_de_contacto(contacto, indices))
    return r.get("ficha_id") if r.get("accion") == "creada" else None


def _enlazar_nueva(enlazar, fid, contacto_rn, ficha, contacto, otros=()):
    visto = {"id": contacto_rn, "f": _huellas(ficha), "g": _huellas(contacto)}
    if otros:
        visto["o"] = sorted(otros)
    return enlazar(fid, contacto_rn, visto=_texto_de_visto(visto))


def _anotar_lo_de_google(recibir, p):
    """Antes de pisar en Google un nombre que una persona había puesto, se deja en las notas de la ficha. True si quedó."""
    try:
        notas = personas_resolver.notas_de(p["fid"])
    except Exception:  # noqa: BLE001
        return False
    linea = "nombre de la ficha pasado a Google Contactos; Google decía: «%s»." % p["google_decia"]
    if linea in notas:
        return True
    dato = {"origen": ORIGEN, "pantalla": True, "ficha_id": p["fid"], "otros": {"notas": personas_resolver.con_linea(notas, linea)}}
    return recibir(dato).get("estado") == "aplicado"


def _orden(vista):
    """La orden que el plan vio, para que `enlazar` no pise una dada después."""
    return {} if vista is None else {"orden_vista": vista}


def ejecutar(plan, token, recibir, pedir_json, enlazar, esperar, tope=TOPE_ESCRITURAS):
    """Escribe el plan, en serie. Algo cuenta como hecho solo si el otro lado lo confirmó. La huella de un par se guarda solo si
    TODO lo del par quedó: lo que falló se vuelve a intentar en la corrida siguiente. Un alta en Google que no contesta o
    contesta 5xx no se repite (pudo haberse guardado): la ficha queda marcada, la corrida no escribe más en Google y, si el
    contacto existe, la siguiente los enlaza. Solo cifras."""
    cab = {"Authorization": "Bearer " + token}
    out = {"enlazadas": 0, "fichas_creadas": 0, "fichas_cambiadas": 0, "contactos_creados": 0, "contactos_cambiados": 0,
           "avisos": 0, "sin_hacer": 0, "parada": None}
    escrituras, seguidos = [0], [0]

    def cupo():
        if escrituras[0] >= tope:
            out["parada"] = out["parada"] or "tope"
            return False
        escrituras[0] += 1
        return True

    def aviso(tipo, fid, otra, contacto):
        ok = personas.apuntar_aviso_de_google(tipo, fid, otra, dato_de_contacto(contacto, plan["indices"]))
        out["avisos"] += ok
        return ok

    def fallo_google(e):
        """Un 400 es de ese contacto y la corrida sigue (hasta `ERRORES_SEGUIDOS_MAX` seguidos); cualquier otro la para."""
        seguidos[0] += 1
        if e.codigo != 400 or seguidos[0] >= ERRORES_SEGUIDOS_MAX:
            out["parada"] = "%s:%s" % (e.etapa, e.codigo)

    def cambiar_contacto(p):
        """El cambio del contacto de un par. True solo si Google lo confirmó."""
        fuente = p["contacto"].get("fuente") or {}
        if not fuente or out["parada"] not in (None, "tope") or not cupo():
            return False
        cuerpo = dict(p["google"], metadata={"sources": [{k: fuente[k] for k in ("type", "id", "etag")}]})
        url = GOOGLE_ACTUALIZAR_URL.format(rn=p["rn"]) + "?" + urllib.parse.urlencode(
            {"updatePersonFields": ",".join(sorted(p["google"])), "personFields": CAMPOS_ESCRITURA})
        try:
            r = _con_reintentos(lambda: pedir_json(url, cuerpo, "PATCH", cab), esperar)
        except ErrorGoogle as e:
            fallo_google(e)
            return False
        ok = isinstance(r, dict) and r.get("resourceName") == p["rn"]
        out["contactos_cambiados"] += ok
        seguidos[0] = 0
        return ok

    def cumplir_orden(p):
        """La orden de «Por resolver»: con el candado de «Por resolver», se mira que siga vigente y se guarda en el caso lo que
        Google tenía; Google se llama SIN el candado (una respuesta lenta no detiene el panel; un deshacer dado mientras tanto
        deja su propia orden, que no se pisa), y el resultado se apunta otra vez con él."""
        try:
            with personas._POR_RESOLVER_LOCK:
                if not personas_resolver.orden_vigente(p["fid"], p["orden"]):
                    return False
                llenado = {col: v for col, v in p["celdas"].items() if not str(p["antes_celdas"].get(col) or "").strip()}
                if not personas_resolver.antes_de_google(p["orden"], p["contacto"], p["google"], llenado, p["primera"]):
                    return False
        except Exception as e:  # noqa: BLE001
            print(f"[warn] contactos de Google: no se pudo leer o guardar el caso ({type(e).__name__})")
            return False
        if p["google"] and not cambiar_contacto(p):
            return False
        try:
            with personas._POR_RESOLVER_LOCK:
                return personas_resolver.google_cumplido(p["orden"], p.get("no_se_toco", False))
        except Exception as e:  # noqa: BLE001
            print(f"[warn] contactos de Google: no se pudo apuntar en el caso ({type(e).__name__})")
            return False

    for fid, orden in plan["descartadas"]:
        try:
            with personas._POR_RESOLVER_LOCK:
                personas_resolver.google_descartado(fid, orden)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] contactos de Google: no se pudo apuntar en el caso ({type(e).__name__})")

    for p in plan["pares"]:
        ok = all([aviso(t, p["fid"], None, p.get("contacto_del_aviso") or p["contacto"]) for t in dict.fromkeys(p["avisos"])])
        if p["celdas"]:
            if not cupo():
                ok = False
            elif _escribir_ficha(recibir, p):
                out["fichas_cambiadas"] += 1
            else:
                ok = False
        if p.get("orden"):
            ok = ok and cumplir_orden(p)
        elif p["google"] and ok:
            ok = (not p.get("google_decia") or _anotar_lo_de_google(recibir, p)) and cambiar_contacto(p)
        if not ok:
            out["sin_hacer"] += 1
        # El enlace se guarda aunque algo haya fallado (sin él, corregir después duplicaría); la huella, solo con todo hecho.
        previo = plan["vistos"].get(p["fid"], {})
        visto = p["visto"] if ok else None
        texto = _texto_de_visto(visto) if visto is not None else None
        nuevo = p["rn"] if p["columna"] else None
        if nuevo is not None or texto is not None:
            if enlazar(p["fid"], nuevo, visto=texto, reemplaza=p["reemplaza"], **_orden(p.get("orden_vista"))):
                out["enlazadas"] += p["enlazar"]
            else:
                out["sin_hacer"] += 1

    for tipo, fid, otra, contacto in plan["avisos"]:
        aviso(tipo, fid, otra, contacto)
    for fid, otros in plan["notas"].items():
        previo = plan["vistos"].get(fid, {})
        enlazar(fid, None, visto=_texto_de_visto(dict(previo, o=otros)), **_orden(previo.get("poner")))

    for x in plan["crear_fichas"]:
        if not cupo():
            out["sin_hacer"] += 1
            continue
        c = x["contacto"]
        fid = _crear_ficha(recibir, c, plan["indices"])
        if fid is None:
            out["sin_hacer"] += 1
            continue
        out["fichas_creadas"] += 1
        d = dato_de_contacto(c, plan["indices"])
        ficha = contacto_de_ficha({"nombre": d.get("nombre"), "telefono": d.get("telefono_dicho"), "email": d.get("correo")})
        if _enlazar_nueva(enlazar, fid, c["rn"], ficha, c, x["tambien"]):
            out["enlazadas"] += 1

    seguidos[0] = 0
    for x in plan["crear_contactos"]:
        if out["parada"] not in (None, "tope") or not cupo():
            out["sin_hacer"] += 1
            continue
        cuerpo = {}
        if x["nombre"]:
            cuerpo["names"] = [{"givenName": x["nombre"]}]
        if x["telefonos"]:
            cuerpo["phoneNumbers"] = [{"value": t} for t in x["telefonos"]]
        if x["correos"]:
            cuerpo["emailAddresses"] = [{"value": m} for m in x["correos"]]
        url = GOOGLE_CREAR_URL + "?" + urllib.parse.urlencode({"personFields": CAMPOS_ESCRITURA})
        fid = x["ficha_id"]
        try:
            r = pedir_json(url, cuerpo, "POST", cab)          # el alta NO se reintenta
            rn = r.get("resourceName") if isinstance(r, dict) else None
        except ErrorGoogle as e:
            out["sin_hacer"] += 1
            if e.codigo == 0 or (isinstance(e.codigo, int) and 500 <= e.codigo <= 599):
                enlazar(fid, None, visto=_texto_de_visto(dict(plan["vistos"].get(fid, {}), inc=1)))
            fallo_google(e)
            continue
        seguidos[0] = 0
        if not isinstance(rn, str) or not rn.startswith("people/"):
            out["sin_hacer"] += 1
            enlazar(fid, None, visto=_texto_de_visto(dict(plan["vistos"].get(fid, {}), inc=1)))
            continue
        out["contactos_creados"] += 1
        if _enlazar_nueva(enlazar, fid, rn, x, x):
            out["enlazadas"] += 1
    return out


def _lugar_en_por_resolver(plan):
    """¿Caben en «Por resolver» los avisos de esta corrida? Solo cifras. `de_esta_corrida` son los que el plan pide dejar: uno
    igual que ya esté no se repite, así que después de la primera corrida puede sobrar. Sin poder contar, `None`."""
    pedidos = len(plan["avisos"]) + sum(len(dict.fromkeys(p["avisos"])) for p in plan["pares"])
    try:
        estado, hay, tope = personas.filas_en_por_resolver()
    except Exception:  # noqa: BLE001
        estado, hay, tope = "no_se_pudo_leer", None, None
    if estado not in ("ok", "incompleto"):
        hay = None
    pasa = None if hay is None else (estado == "incompleto" or hay + pedidos > tope)
    return {"de_esta_corrida": pedidos, "filas_hoy": hay, "tope_de_filas": tope, "pasa_el_tope": pasa}


def sincronizar(env, recibir, pedir=_pedir, pedir_json=None, enlazar=None, esperar=None, tope=TOPE_ESCRITURAS):
    """Una sincronización: lee, planea y, solo si `modo(env)` es `escribir`, ejecuta. `recibir` es `personas.recibir` (la
    puerta real). Devuelve `{"modo", "estado", "cuentas", "escrito"}` (y `aviso` si no se pudo escribir): solo cifras.
    `escrito` es `None` si no escribió. Sin credenciales, `SinCredencial` antes de tocar Google; un error de Google al leer,
    `ErrorGoogle`."""
    cfg = configuracion(env)
    token = token_de_acceso(cfg, pedir)
    contactos = leer_contactos(token, pedir)
    out = {"modo": modo(env), "estado": "ok", "cuentas": None, "escrito": None}
    try:
        columnas = personas.columna_google_id_existe()
        fichas = personas.leer_fichas_para_google(columnas)
    except Exception as e:  # noqa: BLE001
        return dict(out, estado="no_se_pudo_leer:" + type(e).__name__, aviso=NADA_SE_ESCRIBIO)
    try:
        historia = personas.historia_para_google()
    except Exception as e:  # noqa: BLE001
        print(f"[warn] contactos de Google: no se pudo leer el historial ({type(e).__name__}); no se crea nada")
        historia = None
    try:
        estado_av, ids_av = personas.ids_por_resolver()
    except Exception as e:  # noqa: BLE001
        estado_av, ids_av = type(e).__name__, None
    if estado_av != "ok":
        ids_av = None
    plan = planificar(contactos, fichas, historia, ids_av)
    out["cuentas"] = plan["cuentas"]
    out["por_resolver"] = _lugar_en_por_resolver(plan)
    if libreta_sospechosa(contactos, fichas):
        return dict(out, estado="libreta_incompleta", aviso=NADA_SE_ESCRIBIO_LIBRETA)
    if out["modo"] != MODO_ESCRIBIR:
        return out
    if not columnas:
        return dict(out, estado="sin_columnas", aviso=NADA_SE_ESCRIBIO_SIN_COLUMNA)
    out["escrito"] = ejecutar(plan, token, recibir, pedir_json or _pedir_json, enlazar or personas.enlazar_ficha_con_google,
                              esperar or time.sleep, tope)
    return out


# ---------------------------------------------------------------------------------------------------------------
VARIABLE_RELOJ = "CONTACTOS_GOOGLE_RELOJ"
RELOJ_ENCENDIDO = "encendido"     # el valor EXACTO, como `modo` con `escribir`
INTERVALO_SEG = 3600              # cada hora. Fijo: no hay variable de frecuencia (Tiziano, 2-nov-2026: «Bueno pues dale»)
ETIQUETA_LINEA = "[CONTACTOS-RELOJ]"
_CANDADO_CORRIDA = threading.Lock()   # una corrida a la vez dentro del proceso (`correr_una_vez`)
CANDADO_DE_BASE = "contactos-google"   # y una sola entre todos los procesos (`base.candado_entre_procesos`)
_CORRIDAS = itertools.count(1)        # número de cada intento, para leerlos en el registro


def reloj_encendido(env):
    """`True` solo si `CONTACTOS_GOOGLE_RELOJ` vale exactamente `encendido`. Ausente, vacía, con espacios o en otras
    mayúsculas: apagado."""
    valor = env.get(VARIABLE_RELOJ)
    return isinstance(valor, str) and valor == RELOJ_ENCENDIDO


def _cifras(r):
    """Las cifras de una corrida, como pares (clave, valor). Solo números y códigos: ni nombres, ni teléfonos, ni correos,
    ni Ids de fichas, ni el texto de ningún aviso."""
    c = r.get("cuentas") or {}
    e = r.get("escrito") or {}
    personas_c, google_c = c.get("en_personas") or {}, c.get("en_google") or {}
    return [
        ("modo", r.get("modo")),
        ("corrida_estado", r.get("estado")),
        ("contactos", (c.get("leidos") or {}).get("contactos", "-")),
        ("enlazar", c.get("enlazar", "-")),
        ("personas_crear", personas_c.get("crear", "-")),
        ("personas_cambiar", personas_c.get("cambiar", "-")),
        ("google_crear", google_c.get("crear", "-")),
        ("google_cambiar", google_c.get("cambiar", "-")),
        ("para_una_persona", sum((c.get("para_una_persona") or {}).values()) if c else "-"),
        ("enlazadas", e.get("enlazadas", "-")),
        ("fichas_creadas", e.get("fichas_creadas", "-")),
        ("fichas_cambiadas", e.get("fichas_cambiadas", "-")),
        ("contactos_creados", e.get("contactos_creados", "-")),
        ("contactos_cambiados", e.get("contactos_cambiados", "-")),
        ("sin_hacer", e.get("sin_hacer", "-")),
        ("parada", e.get("parada") or "-"),
        ("aviso", "si" if r.get("aviso") else "no"),
    ]


def _escribir_linea(numero, estado, resultado=None, motivo=None, segundos=None):
    """Una línea de resumen en el registro de la App por corrida del reloj: `[CONTACTOS-RELOJ] corrida=N estado=… motivo=… <cifras>
    segundos=N`. Durante esa corrida la puerta calla sus líneas de registro `[PUERTA-FICHAS]` y `[PUERTA-FICHAS-ORIGEN]`
    (flag `personas.SILENCIO_PUERTA_REGISTRO`). Los `[warn] puerta de fichas` de un fallo de la base (por ejemplo, un rechazo
    al crear una ficha) NO se callan: salen aparte, uno por fallo, junto a la línea de resumen. Sin fallo de la base, el
    resumen es la única línea de la corrida. El `motivo` es un código (nombre de una clase de excepción, `etapa:codigo` de
    Google, o nombres de variables), nunca el texto de un error."""
    partes = ["corrida=%d" % numero, "estado=%s" % estado]
    if motivo is not None:
        partes.append("motivo=%s" % motivo)
    if resultado is not None:
        partes += ["%s=%s" % (k, v) for k, v in _cifras(resultado)]
    if segundos is not None:
        partes.append("segundos=%d" % segundos)
    print(ETIQUETA_LINEA + " " + " ".join(partes), flush=True)


def correr_una_vez(env, recibir=None, **dobles):
    """Una corrida del reloj: `sincronizar` con `personas.recibir` (la puerta) y `personas.enlazar_ficha_con_google`.
    `recibir` y `dobles` (`pedir`, `pedir_json`, `enlazar`, `esperar`, `tope`) existen para las
    pruebas; el reloj no los pasa.

    Apagado: no hace nada y devuelve `None` (no toca Google ni la base). Si otra corrida sigue (en este proceso o en otro),
    esta no arranca: deja su línea con `estado=ya_corriendo` y devuelve `ya_corriendo`. Si no, devuelve el estado de la corrida:
    `ok`, `sin_credencial`, `error_google` o `error`. NUNCA levanta una excepción: un fallo queda en su línea y el hilo sigue."""
    if not reloj_encendido(env):
        return None
    numero = next(_CORRIDAS)
    if not _CANDADO_CORRIDA.acquire(blocking=False):
        _escribir_linea(numero, "ya_corriendo", motivo="la corrida anterior sigue")
        return "ya_corriendo"
    inicio = time.monotonic()
    resultado, motivo = None, None
    try:
        personas.SILENCIO_PUERTA_REGISTRO.activo = True    # solo este hilo: la puerta calla su línea por contacto
        try:
            with base.candado_entre_procesos(CANDADO_DE_BASE) as tomado:   # sin base, levanta antes de tocar Google
                if tomado:
                    resultado = sincronizar(env, recibir or personas.recibir, **dobles)
                    estado = "ok"
                else:
                    estado, motivo = "ya_corriendo", "otro proceso esta corriendo"
        except SinCredencial as e:
            estado, motivo = "sin_credencial", ",".join(e.faltan)      # solo los NOMBRES de las variables
        except ErrorGoogle as e:
            estado, motivo = "error_google", "%s:%s" % (e.etapa, e.codigo)   # sin el cuerpo de Google ni el token
        except Exception as e:  # noqa: BLE001  (cualquier otro fallo: se dice con el nombre de su clase, no con su texto)
            estado, motivo = "error", type(e).__name__
    finally:
        personas.SILENCIO_PUERTA_REGISTRO.activo = False
        _CANDADO_CORRIDA.release()
    _escribir_linea(numero, estado, resultado, motivo, round(time.monotonic() - inicio))
    return estado


def reloj(env, recibir=None, pausa=None, intervalo=INTERVALO_SEG, vueltas=None, **dobles):
    """El hilo: una corrida, una pausa de `intervalo` segundos y otra vez. En producción no tiene tope (`vueltas` es None).
    `vueltas` y `pausa` existen para las pruebas: no se espera de verdad. Una corrida que falla no lo para
    (`correr_una_vez` no levanta excepciones)."""
    pausa = pausa or time.sleep
    n = 0
    while vueltas is None or n < vueltas:
        n += 1
        correr_una_vez(env, recibir, **dobles)
        pausa(intervalo)


def arrancar_reloj(env):
    """Lo llama `servidor.py` al arrancar como programa (NO al importarlo). Apagado: ningún hilo y ninguna línea (el registro
    de Personas trae solo líneas de pedidos). Encendido: un hilo daemon con `reloj`. Devuelve el hilo, o `None`."""
    if not reloj_encendido(env):
        return None
    hilo = threading.Thread(target=reloj, args=(env,), daemon=True, name="contactos-google-reloj")
    hilo.start()
    print(ETIQUETA_LINEA + " encendido: corre cada %d segundos." % INTERVALO_SEG, flush=True)
    return hilo
