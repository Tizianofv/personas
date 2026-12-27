#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CONTAR, SIN ESCRIBIR, LO QUE HARÍA LA SINCRONIZACIÓN DE CONTACTOS DE GOOGLE. Lo corre la sala:

    railway run -s personas python3 tools/sincronizar_contactos_google.py

`DATABASE_URL` del servicio es la dirección interna de Railway: desde esta Mac hay que darle la pública.

Este guion NO escribe nunca, aunque `CONTACTOS_GOOGLE_MODO` valga `escribir`: fuerza `contar` en su copia del entorno. Lee la
libreta de Google y las fichas, y arma el mismo plan que ejecutaría el reloj (`google_contactos.planificar`). Lo único que
escribe es el reloj de Personas, y solo con `CONTACTOS_GOOGLE_RELOJ` = `encendido` y `CONTACTOS_GOOGLE_MODO` = `escribir`.

SALIDA: un JSON de cifras (sin nombres, teléfonos ni correos): `cuentas.leidos`, `cuentas.enlazar`, `cuentas.en_personas`
(`crear`, `cambiar`), `cuentas.en_google` (`crear`, `cambiar`), `cuentas.para_una_persona` (por motivo) y `cuentas.sin_tocar`; y `por_resolver`: los avisos que dejaría
(`de_esta_corrida`), las filas que ya hay, el tope de filas con que «Por resolver» las lee y `pasa_el_tope`.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import google_contactos  # noqa: E402
import personas  # noqa: E402


def main():
    # SOLO CUENTA (decisión de la sala): la copia del entorno que recibe `sincronizar` fuerza `contar`, aunque
    # `CONTACTOS_GOOGLE_MODO` valga `escribir`. Así este guion no llega a ninguna escritura de la base ni de Google.
    entorno = dict(os.environ)
    entorno[google_contactos.VARIABLE_MODO] = "contar"
    try:
        resultado = google_contactos.sincronizar(entorno, personas.recibir)
    except google_contactos.SinCredencial as e:
        print("Faltan credenciales de Google (solo sus nombres): " + ", ".join(e.faltan))
        return 2
    except google_contactos.ErrorGoogle as e:
        print(f"Google no contestó como se esperaba: {e.etapa} ({e.codigo})")
        return 1
    print(json.dumps(resultado, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
