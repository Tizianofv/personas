# -*- coding: utf-8 -*-
"""Pieza 2 del equipo en Personas (`disenos/equipo-en-personas/DISENO.md`, aprobado por Tiziano el 3-dic-2026): copia ÚNICA de las
filas de `tecnicos` (Registro) a fichas de Personas, con la marca de miembro, el puesto, el chat y si está activo.

Por defecto SOLO CUENTA: lee `tecnicos` y las fichas (GET), decide para cada miembro (marcar una ficha que existe, crear una nueva,
o dudosa: no se decide), y escribe un .txt con conteos y SIN nombres, teléfonos ni chats. No escribe nada en NocoDB.

Reglas de decisión (cada una con su prueba en `tests/test_equipo_copia.py`):
  · puesto: `tecnicos.rol` admin → administrativo, tecnico → tecnico. Otra cosa o vacío → dudosa.
  · con teléfono: la ficha con ese teléfono (principal o secundario, normalizado). Una → marcar. Ninguna → nueva, salvo que haya
    una ficha con el mismo nombre exacto: entonces dudosa. Más de una → dudosa.
  · sin teléfono: por nombre exacto. Una → marcar; ninguna → nueva; más de una → dudosa. Sin nombre → dudosa.
  · dos miembros que caen en la misma clave (la misma ficha, o el mismo teléfono, o el mismo nombre) → los dos dudosa: no se juntan.
  · las fichas unidas o guardadas aparte no cuentan (`personas.ficha_fuera`).

Uso:
  railway run -s personas -- /usr/bin/python3 -B tools/equipo_copia.py --salida <txt>             # cuenta (GET)
  ... --de-verdad --salida <txt> --equivalencias <json>    # escribe: crea columnas, crea fichas, marca. NO SE CORRE en esta pieza.

Lee `NOCODB_BASE` y `NOCODB_TOKEN` del entorno (no los imprime). Sale con 0 si cuenta bien, 1 si una lectura o escritura falla,
2 si no hay salida o el modo es inválido.
"""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "tools"))

import base  # noqa: E402  (constantes y cliente de NocoDB; no abre red al importar)
import equipo_columnas  # noqa: E402  (las cuatro columnas de la marca y su GET de metadatos)
import personas  # noqa: E402  (teléfono normalizado, ficha_fuera, la puerta `recibir`)

TECNICOS_TABLA = "mni1pqiif7166xn"          # `tecnicos` en Registro (el-equipo.md; registro/mercadeo_avisos.py:48)
PUESTO_DE_ROL = {"admin": "administrativo", "tecnico": "tecnico"}
CAMPOS_TELEFONO_FICHA = ("telefono", "telefono_2")
CHAT_COLUMNAS_TECNICOS = ("chat_id", "telegram_chat")   # el nombre real no está medido (el-equipo.md, discrepancia)
MARCAS = ("marcar", "nueva", "dudosa")


def _si(valor):
    return valor is True or valor == 1 or str(valor or "").strip().lower() in ("true", "1", "si", "sí")


def _texto(valor):
    return str(valor or "").strip()


def _tel(valor):
    """El teléfono normalizado (wa_id) o `None` si no es un teléfono."""
    if personas._telefono_de_ficha(valor) is None:
        return None
    return personas.normalizar_telefono(valor)


def telefonos_de_ficha(ficha):
    return {t for t in (_tel(ficha.get(c)) for c in CAMPOS_TELEFONO_FICHA) if t}


def _chat_de_tecnico(t):
    for c in CHAT_COLUMNAS_TECNICOS:
        if _texto(t.get(c)):
            return True
    return False


def clasificar(tecnicos, fichas):
    """Una fila por miembro de `tecnicos`: `{tecnicos_id, ficha_id, accion, puesto, activo, chat}`.
    `accion` es «marcar» (la ficha existente recibe la marca), «nueva» (se crea) o «dudosa» (no se toca).
    No toca la red ni escribe: solo decide con lo que le dan."""
    vivas = [f for f in fichas if not personas.ficha_fuera(f)]
    filas = []
    for t in tecnicos:
        nombre = _texto(t.get("nombre"))
        tel = _tel(t.get("telefono"))
        ficha_id, clave = None, None
        if tel:
            cands = [f for f in vivas if tel in telefonos_de_ficha(f)]
            clave = ("tel", tel)
            if len(cands) == 1:
                accion, ficha_id = "marcar", cands[0].get("Id")
            elif len(cands) > 1:
                accion = "dudosa"
            elif nombre and any(_texto(f.get("nombre")) == nombre for f in vivas):
                accion = "dudosa"       # sin teléfono coincidente, pero hay una ficha con el mismo nombre: no se decide
            else:
                accion = "nueva"
        elif nombre:
            cands = [f for f in vivas if _texto(f.get("nombre")) == nombre]
            clave = ("nom", nombre)
            if len(cands) == 1:
                accion, ficha_id = "marcar", cands[0].get("Id")
            elif len(cands) > 1:
                accion = "dudosa"
            else:
                accion = "nueva"
        else:
            accion = "dudosa"
        puesto = PUESTO_DE_ROL.get(_texto(t.get("rol")))
        if puesto is None:
            accion = "dudosa"
        filas.append({"tecnicos_id": t.get("Id"), "ficha_id": ficha_id, "accion": accion,
                      "puesto": puesto, "activo": _si(t.get("activo")), "chat": _chat_de_tecnico(t),
                      "_clave": clave})
    # Dos miembros con la misma clave: no se sabe cuál es cuál. Los dos quedan dudosos.
    cuenta = {}
    for f in filas:
        if f["_clave"] is not None:
            cuenta[f["_clave"]] = cuenta.get(f["_clave"], 0) + 1
    for f in filas:
        if f["_clave"] is not None and cuenta[f["_clave"]] > 1:
            f["accion"], f["ficha_id"] = "dudosa", None
    for f in filas:
        del f["_clave"]
    return filas


def columnas_que_faltan(titulos_existentes):
    return [titulo for titulo in base.EQUIPO_COLUMNAS.values() if titulo not in titulos_existentes]


def resumen(filas, faltan):
    """Las cifras del .txt. Sin nombres, teléfonos ni chats."""
    lineas = ["Miembros en tecnicos: %d" % len(filas)]
    for marca in MARCAS:
        lineas.append("%s: %d" % (marca, sum(1 for f in filas if f["accion"] == marca)))
    lineas.append("columnas que faltan por crear en personas: %s" % (", ".join(faltan) if faltan else "ninguna"))
    lineas.append("")
    lineas.append("Por miembro (Id de tecnicos | Id de ficha | puesto | activo | chat | accion):")
    for f in filas:
        lineas.append("%s | %s | %s | %s | %s | %s" % (
            f["tecnicos_id"], f["ficha_id"] if f["ficha_id"] is not None else "nueva", f["puesto"] or "dudosa",
            "sí" if f["activo"] else "no", "sí" if f["chat"] else "no", f["accion"]))
    return "\n".join(lineas) + "\n"


def _leer():
    tecnicos = base.nc_list_all(TECNICOS_TABLA)
    fichas = base.nc_list_all(base.T_PERSONAS)
    return tecnicos, fichas


def escribir(filas, tecnicos, equivalencias):
    """Modo de escribir. NO SE CORRE en esta pieza. Crea las columnas que faltan (`equipo_columnas --crear`), crea las fichas
    «nueva» con la puerta `personas.recibir` (solo nombre y teléfono) y marca las «marcar» con un PATCH de las cuatro columnas.
    Guarda el Id de cada ficha por Id de tecnicos en `equivalencias` (archivo JSON): `tecnicos` no tiene columna para ese Id.
    Sin probar contra NocoDB: la marca por PATCH no pasa por la puerta, y `recibir` con origen «reserva» no está probado para estas filas."""
    if equipo_columnas.main(["--crear"]) != 0:
        return 1
    nombres = {t.get("Id"): t for t in tecnicos}
    mapa = {}
    for f in filas:
        if f["accion"] == "dudosa":
            continue
        t = nombres.get(f["tecnicos_id"], {})
        if f["accion"] == "nueva":
            r = personas.recibir({"origen": "reserva", "nombre": _texto(t.get("nombre")) or None,
                                  "telefono_dicho": _texto(t.get("telefono")) or None})
            if r.get("estado") != "aplicado" or not r.get("ficha_id"):
                print("no se creó la ficha de un miembro: estado=%s motivo=%s" % (r.get("estado"), r.get("motivo")))
                return 1
            ficha_id = r["ficha_id"]
        else:
            ficha_id = f["ficha_id"]
        col = base.EQUIPO_COLUMNAS
        base.nc("PATCH", "/api/v2/tables/%s/records" % base.T_PERSONAS, body=[{
            "Id": ficha_id, col["marca"]: True, col["puesto"]: f["puesto"],
            col["chat"]: _texto(t.get("chat_id") or t.get("telegram_chat")) or None, col["activo"]: f["activo"]}])
        mapa[str(f["tecnicos_id"])] = ficha_id
    with open(equivalencias, "w", encoding="utf-8") as salida:
        json.dump(mapa, salida, indent=2)
    print("escrito: %d fichas; equivalencias en %s" % (len(mapa), equivalencias))
    return 0


def main(argv):
    de_verdad = "--de-verdad" in argv
    salida = _valor(argv, "--salida")
    equivalencias = _valor(argv, "--equivalencias")
    if not salida or (de_verdad and not equivalencias):
        print("faltan --salida (y --equivalencias con --de-verdad)")
        return 2
    try:
        tecnicos, fichas = _leer()
        actuales = equipo_columnas._columnas_actuales()
    except (OSError, ValueError, base.ErrorDeNocodb) as e:
        print("NocoDB no contestó la lectura: %s" % type(e).__name__)
        return 1
    print("columnas de tecnicos (nombres): %s" % ", ".join(sorted({k for t in tecnicos for k in t})))
    faltan = columnas_que_faltan(set(actuales))
    filas = clasificar(tecnicos, fichas)
    with open(salida, "w", encoding="utf-8") as f:
        f.write(resumen(filas, faltan))
    for marca in MARCAS:
        print("%s: %d" % (marca, sum(1 for x in filas if x["accion"] == marca)))
    print("columnas que faltan: %d" % len(faltan))
    if de_verdad:
        return escribir(filas, tecnicos, equivalencias)
    return 0


def _valor(argv, nombre):
    if nombre in argv:
        i = argv.index(nombre)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
