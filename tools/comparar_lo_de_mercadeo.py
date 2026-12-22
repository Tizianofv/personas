# -*- coding: utf-8 -*-
"""SOLO LECTURA. Hace los mismos pedidos a la App de registro y a Personas y compara. Imprime conteos y nombres de campos, nunca valores.

Variables: COMPARAR_APP_URL, COMPARAR_PERSONAS_URL, PERSONAS_LECTURA_LLAVE, PERSONAS_REGISTRO_LLAVE, COMPRAS_LLAVE_SERVICIO y
COMPARAR_TECNICO_ID (Id en `tecnicos` de una persona que entra a Proveedores; sin las dos últimas, proveedores se salta y se dice).

    python3 -I tools/comparar_lo_de_mercadeo.py      (menos de un minuto si los dos contestan a tiempo)
"""
import base64
import hashlib
import hmac
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

E = os.environ.get
FALTAN = [n for n in ("COMPARAR_APP_URL", "COMPARAR_PERSONAS_URL", "PERSONAS_LECTURA_LLAVE", "PERSONAS_REGISTRO_LLAVE") if not E(n)]
if FALTAN:
    sys.exit("faltan variables: " + ", ".join(FALTAN))
APP, NUEVO = E("COMPARAR_APP_URL").rstrip("/"), E("COMPARAR_PERSONAS_URL").rstrip("/")
resumen = {"iguales": 0, "distintos": 0, "no_comparados": 0}


def pedir(base, metodo, ruta, cuerpo, cab):
    datos = None if cuerpo is None else json.dumps(cuerpo).encode()
    req = urllib.request.Request(base + ruta, data=datos, method=metodo, headers=dict(cab, **{"Content-Type": "application/json"}))
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:  # noqa: BLE001 — solo el tipo: el texto podría traer datos
        return type(e).__name__, None


def clave_de(fila, i):
    if isinstance(fila, dict):
        f = fila.get("publica", fila)
        if isinstance(f, dict) and f.get("Id") is not None:
            return f["Id"]
    return "pos%d" % i


def diferencias(a, b, camino, salida):
    """`salida`: {campo: cuántas veces difiere}. Las listas de fichas se emparejan por Id; las claves numéricas salen como `<id>`."""
    if type(a) is not type(b):
        salida[camino + " (tipo)"] = salida.get(camino + " (tipo)", 0) + 1
    elif isinstance(a, dict):
        for k in set(a) | set(b):
            # En estos tres la clave es un dato (un Id o un teléfono), no el nombre de un campo.
            nombre = camino + "." + ("<id>" if camino.endswith((".numeros", ".permisos", ".quitadas")) else k)
            if k not in a or k not in b:
                t = nombre + (" (solo en App)" if k in a else " (solo en Personas)")
                salida[t] = salida.get(t, 0) + 1
            else:
                diferencias(a[k], b[k], nombre, salida)
    elif isinstance(a, list):
        if len(a) != len(b):
            t = "%s (largo App %d, Personas %d)" % (camino, len(a), len(b))
            salida[t] = salida.get(t, 0) + 1
        if a and isinstance(a[0], dict):
            da = {clave_de(f, i): f for i, f in enumerate(a)}
            db = {clave_de(f, i): f for i, f in enumerate(b)}
            if list(da) != list(db) and set(da) == set(db):
                salida[camino + " (orden)"] = salida.get(camino + " (orden)", 0) + 1
            for k in set(da) & set(db):
                diferencias(da[k], db[k], camino + "[]", salida)
        elif a != b:
            salida[camino] = salida.get(camino, 0) + 1
    elif a != b:
        salida[camino] = salida.get(camino, 0) + 1


def comparar(etiqueta, metodo, ruta, cuerpo, cab):
    ca, a = pedir(APP, metodo, ruta, cuerpo, cab())
    cb, b = pedir(NUEVO, metodo, ruta, cuerpo, cab())
    if ca != 200 or cb != 200:
        resumen["no_comparados"] += 1
        print("%-28s NO COMPARADO: App %s, Personas %s" % (etiqueta, ca, cb))
        return a, b
    d = {}
    diferencias(a, b, "r", d)
    lote = a if isinstance(a, list) else next((a[k] for k in ("filas", "personas", "permisos", "claves") if k in a), None)
    resumen["distintos" if d else "iguales"] += 1
    print("%-28s %s%s" % (etiqueta, "DISTINTO" if d else "igual", "" if lote is None else " (%d elementos en App)" % len(lote)))
    for campo, n in sorted(d.items())[:25]:
        print("    %s: %d" % (campo, n))
    return a, b


lectura = lambda: {"X-Personas-Lectura-Llave": E("PERSONAS_LECTURA_LLAVE")}
registro = lambda: {"X-Personas-Registro-Llave": E("PERSONAS_REGISTRO_LLAVE")}
empezo = time.monotonic()

a, _ = comparar("con-actividad", "POST", "/api/servicio/personas/con-actividad", {}, lectura)
filas = (a or {}).get("filas") or []
ids = [f["publica"]["Id"] for f in filas]
tels = [str(f["publica"].get("telefono") or "")[:200] for f in filas]
for n in range(0, len(ids), 1000):
    comparar("permisos %d" % (n // 1000 + 1), "POST", "/api/servicio/personas/permisos", {"fichas": ids[n:n + 1000]}, lectura)
    comparar("reglas %d" % (n // 1000 + 1), "POST", "/api/servicio/personas/reglas",
             {"celdas": tels[n:n + 1000], "fichas": ids[n:n + 1000], "identidades": [t for t in tels[n:n + 1000] if t],
              "fechas": [{"valor": str(f["publica"].get("Cumpleanos") or "")[:200], "tipo": "cumple"} for f in filas[n:n + 1000]]},
             lectura)
for nombre, q in (("lista", {}), ("lista pag 2", {"desde": "50"}), ("lista tel+correo", {"tiene": "telefono,correo"}),
                  ("lista instagram", {"tiene": "instagram"}), ("lista q=a", {"q": "a", "limite": "100"})):
    comparar(nombre, "POST", "/api/servicio/mercadeo/personas", {"accion": "lista", "q": q}, lectura)
comparar("audiencia todo", "POST", "/api/servicio/mercadeo/personas", {"accion": "audiencia", "busqueda": "", "tiene": []}, lectura)
comparar("audiencia correo", "POST", "/api/servicio/mercadeo/personas", {"accion": "audiencia", "busqueda": "", "tiene": ["correo"]}, lectura)
muestra = [str(f["publica"].get("nombre") or "")[:30] for f in filas[::max(1, len(filas) // 5)]][:5] + [t for t in tels if t][:3]
for n, q in enumerate(x for x in muestra if len(x.strip()) >= 2):
    comparar("buscar %d" % (n + 1), "POST", "/api/servicio/personas/buscar", {"q": q, "limite": 12}, registro)

if E("COMPRAS_LLAVE_SERVICIO") and E("COMPARAR_TECNICO_ID"):
    def compras():
        llave = E("COMPRAS_LLAVE_SERVICIO").strip()
        datos = {"clase": "individual", "tecnico_id": int(E("COMPARAR_TECNICO_ID")), "nombre": "comparacion", "rol": "admin",
                 "rol_sesion": "admin", "al_dia": True, "t": int(time.time())}
        valor = base64.urlsafe_b64encode(json.dumps(datos, sort_keys=True, separators=(",", ":")).encode()).decode()
        return {"X-Compras-Llave": llave, "X-Registro-Caja-Identidad": valor,
                "X-Registro-Caja-Firma": hmac.new(llave.encode(), valor.encode(), hashlib.sha256).hexdigest()}
    comparar("proveedores", "GET", "/api/personas/proveedores", None, compras)
else:
    resumen["no_comparados"] += 1
    print("proveedores                  NO COMPARADO: falta COMPRAS_LLAVE_SERVICIO o COMPARAR_TECNICO_ID")

print("TOTAL iguales=%(iguales)d distintos=%(distintos)d no_comparados=%(no_comparados)d" % resumen,
      "en %d s" % (time.monotonic() - empezo))
sys.exit(1 if resumen["distintos"] or resumen["no_comparados"] else 0)
