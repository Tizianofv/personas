# -*- coding: utf-8 -*-
"""LA comparación de nombres (regla 1 de `disenos/fichas-por-resolver-lucy/DISENO.md`). La usan «Por resolver» (las rutas de Lucy) y
Contactos de Google: un caso que una da por el mismo nombre no puede volver a salir por la otra.

  `visible`    lo que se escribe en una ficha: sin emojis ni símbolos, con sus tildes, mayúsculas y puntuación.
  `clave`      lo que se compara: solo letras y números, sin tildes ni mayúsculas.
  `relacion`   `igual`, `cubierto` (las palabras del dato están todas en la ficha), `completa` (las de la ficha están todas en el dato, que tiene
               más, y empiezan por la misma palabra) o `None`.
"""
import hashlib
import unicodedata

_SELECTORES = range(0xFE00, 0xFE10)


def visible(nombre):
    """El nombre sin emojis, símbolos ni caracteres invisibles, con los espacios juntos."""
    t = unicodedata.normalize("NFC", str(nombre or ""))
    t = "".join(" " if (unicodedata.category(c)[0] in "SCZ" or ord(c) in _SELECTORES or c == "\u20e3") else c for c in t)
    return " ".join(t.split())


def clave(nombre):
    """Las letras y números del nombre, sin tildes ni mayúsculas, separados por un espacio."""
    t = unicodedata.normalize("NFKD", visible(nombre)).casefold()
    t = "".join(c if unicodedata.category(c)[0] in "LN" else ("" if unicodedata.category(c)[0] == "M" else " ") for c in t)
    return " ".join(t.split())


def palabras(nombre):
    return frozenset(clave(nombre).split())


def relacion(dato, ficha):
    """Cómo es el nombre `dato` frente al de la ficha; `None` si no es el mismo nombre o falta uno."""
    a, b = palabras(dato), palabras(ficha)
    if not a or not b:
        return None
    if a == b:
        return "igual"
    if a <= b:
        return "cubierto"
    if b <= a and clave(dato).split()[0] == clave(ficha).split()[0]:
        return "completa"
    return None


def _distancia(a, b):
    fila = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nueva = [i]
        for j, y in enumerate(b, 1):
            nueva.append(min(fila[j] + 1, nueva[j - 1] + 1, fila[j - 1] + (x != y)))
        fila = nueva
    return fila[-1]


def pocas_letras(a, b):
    """¿Son el mismo nombre con una o dos letras cambiadas? Las mismas palabras en el mismo orden; una palabra de hasta 2 letras no cambia,
    una de 3 a 5 cambia como mucho una, y en total no más de dos."""
    x, y = clave(a).split(), clave(b).split()
    if not x or len(x) != len(y):
        return False
    total = 0
    for p, q in zip(x, y):
        d = _distancia(p, q)
        largo = max(len(p), len(q))
        if d > (0 if largo <= 2 else 1 if largo <= 5 else 2):
            return False
        total += d
    return 1 <= total <= 2


def es_correccion(nuevo, otro):
    """¿Un nombre que una persona acaba de escribir puede pasar solo al otro lado, donde dice `otro`? El mismo nombre (contenido, y
    empezando por la misma palabra) o con una o dos letras cambiadas. Lo demás parece de otra persona y lo decide alguien."""
    a, b = palabras(nuevo), palabras(otro)
    if not a or not b:
        return False
    if (a <= b or b <= a) and clave(nuevo).split()[0] == clave(otro).split()[0]:
        return True
    return pocas_letras(nuevo, otro)


def huella(valor):
    """Una huella corta, no el dato. Vacío = `""`."""
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()[:16] if valor else ""
