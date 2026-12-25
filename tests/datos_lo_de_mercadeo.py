# -*- coding: utf-8 -*-
"""Lo que comparten las pruebas de «lo de Mercadeo» y «lo de Compras»: filas inventadas, el servidor del repo y los pedidos."""
import copy
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

import pg_prueba  # noqa: E402
import doble_duenos  # noqa: E402
import doble_nocodb as doble_mod  # noqa: E402
import identidad_firmada  # noqa: E402

T_TECNICOS = "mni1pqiif7166xn"
LLAVE_REGISTRO = "llave-de-prueba-registro-mercadeo"
LLAVE_COMPRAS = "llave-de-prueba-compras-mercadeo"
LLAVES = {"PERSONAS_LECTURA_LLAVE": doble_mod.LLAVE_LECTURA, "PERSONAS_REGISTRO_LLAVE": LLAVE_REGISTRO,
          "COMPRAS_LLAVE_SERVICIO": LLAVE_COMPRAS}


def _ficha(i, nombre, **otros):
    base = {"Id": i, "nombre": nombre, "nombre_whatsapp": "", "telefono": "", "telefono_2": "", "bsuid": None, "email": "",
            "email_2": "", "instagram": "", "Cumpleanos": None, "credito": 0, "quitada_el": None, "unida_a": None,
            "instrumento": None, "genero": None, "Posible_proveedor": None, "Precio_referencia": None, "Visitas": None,
            "Ultima_visita": None, "CreatedAt": "2026-10-%02dT10:00:00Z" % i}
    base.update(otros)
    return base


FICHAS = [
    _ficha(1, "Ana Prueba", telefono="18095550001", email="ana@ejemplo.test", instagram="@ana", Cumpleanos="1990-03-14",
           bsuid="DO.0000000000000001"),
    _ficha(2, "Álvaro Ensayo", telefono="829-555-0002", telefono_2="18095550022", Posible_proveedor="Si",
           instrumento="Voz,Guitarra", genero="Salsa, Bachata", Precio_referencia=1500, Visitas=7, Ultima_visita="2026-09-01"),
    _ficha(3, "Quitada Prueba", telefono="18095550003", quitada_el="2026-10-05T00:00:00Z", Posible_proveedor="Si",
           bsuid="DO.0000000000000003"),
    _ficha(4, "Unida Prueba", telefono="18095550001", unida_a=1, Posible_proveedor="Si"),
    _ficha(5, "beto proveedor", instagram="@", email_2="beto@ejemplo.test", Posible_proveedor="Si", Precio_referencia=800.5),
    _ficha(6, "Carla Sin Nada"),
    _ficha(7, "", nombre_whatsapp="Perfil siete", telefono="18495550007", Posible_proveedor="Si"),
    _ficha(8, "Dani Baja", telefono="18095550008", email="dani@ejemplo.test"),
]
ANOTACIONES = [
    {"Id": 1, "ficha_id": 1, "clase": "permiso", "valor": "si", "canal": "whatsapp", "dicho_el": "2026-10-03", "quien": "p",
     "cuando": "2026-10-03T09:00:00Z"},
    {"Id": 2, "ficha_id": 4, "clase": "permiso", "valor": "baja", "canal": "", "dicho_el": "", "quien": "", "cuando": "2026-10-04T09:00:00Z"},
    {"Id": 3, "ficha_id": 2, "clase": "permiso", "valor": "si", "canal": "", "dicho_el": "", "quien": "", "cuando": "2026-10-03T09:00:00Z"},
    {"Id": 4, "ficha_id": 8, "clase": "origen", "valor": "instagram", "canal": "", "dicho_el": "", "quien": "", "cuando": "2026-10-02T09:00:00Z"},
]
ASISTENCIAS = [
    {"Id": 1, "persona_id": 1, "checkin_at": "2026-10-20T12:00:00Z"},
    {"Id": 2, "persona_id": 1, "checkin_at": "2026-10-22T12:00:00Z"},
    {"Id": 3, "persona_id": 8, "checkin_at": "2026-11-01T02:30:00Z"},
]
TECNICOS = [{"Id": 1, "nombre": "Persona de prueba quien", "rol": "admin", "activo": True}]


def puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Servidor:
    """El `servidor.py` del repo como proceso aparte, contra Postgres de prueba y los dobles, con las filas de arriba."""

    def __init__(self, extra=None, fichas=FICHAS, salida=None):
        self.antes = {t: dict.get(doble_mod.TABLAS, t) for t in (doble_mod.T_ASISTENCIAS, T_TECNICOS, doble_mod.TABLA_ANOTACIONES)}
        self.doble = doble_mod.Doble()
        self.url_doble = self.doble.arrancar()
        pg_prueba.STORE.reiniciar(copy.deepcopy(fichas))
        pg_prueba.PROPIAS_POR_NOMBRE["personas_anotaciones"].reemplazar(copy.deepcopy(ANOTACIONES))
        # La App lee las anotaciones por el doble (estas filas) y el servidor del repo por Postgres (las de arriba): son las mismas.
        dict.__setitem__(doble_mod.TABLAS, doble_mod.TABLA_ANOTACIONES, copy.deepcopy(ANOTACIONES))
        dict.__setitem__(doble_mod.TABLAS, doble_mod.T_ASISTENCIAS, copy.deepcopy(ASISTENCIAS))
        dict.__setitem__(doble_mod.TABLAS, T_TECNICOS, copy.deepcopy(TECNICOS))
        self.duenos = doble_duenos.DobleDuenos([], [], asistencias=doble_mod.TABLAS[doble_mod.T_ASISTENCIAS],
                                               llave_sesiones=doble_mod.LLAVE_LECTURA).start()
        puerto = puerto_libre()
        entorno = dict(LLAVES, PATH="/usr/bin:/bin", LANG="C.UTF-8", PYTHONDONTWRITEBYTECODE="1", HOME=os.path.expanduser("~"), PYTHONIOENCODING="utf-8",
                       HOST="127.0.0.1", PORT=str(puerto), NOCODB_BASE=self.url_doble, NOCODB_TOKEN="token-de-prueba",
                       SESIONES_BASE=self.duenos.direccion)
        entorno.update(extra or {})
        entorno = pg_prueba.con_url(entorno)
        if extra and "DATABASE_URL" in extra:
            entorno["DATABASE_URL"] = extra["DATABASE_URL"]
        entorno, comando = doble_mod.con_esquema_del_doble(entorno, [sys.executable, "-B", str(RAIZ / "servidor.py")])
        if extra and extra.get("PRUEBA_ESQUEMA_DE_VERDAD"):      # la estructura del archivo del programa, como en producción
            entorno.pop("PRUEBA_ESQUEMA_DEL_DOBLE", None)
        self.proceso = subprocess.Popen(comando, cwd=str(RAIZ), env=entorno, stdout=salida or subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.url = "http://127.0.0.1:%d" % puerto
        for _ in range(150):
            if self.proceso.poll() is not None:
                break
            try:
                urllib.request.urlopen(self.url + "/healthz", timeout=5).close()
                return
            except OSError:
                time.sleep(0.1)
        self.parar()
        raise RuntimeError("el servidor del repo no levantó")

    def parar(self):
        if self.proceso.poll() is None:
            self.proceso.terminate()
            self.proceso.wait(timeout=10)
        self.duenos.stop()
        self.doble.parar()
        for t, v in self.antes.items():
            if v is None:
                dict.pop(doble_mod.TABLAS, t, None)
            else:
                dict.__setitem__(doble_mod.TABLAS, t, v)


def pedir(url, metodo, ruta, cuerpo, cabeceras, tope=60):
    """(codigo, JSON). `cuerpo` None = sin cuerpo; texto = tal cual (para JSON roto)."""
    datos = None
    if cuerpo is not None:
        datos = (cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)).encode("utf-8")
    req = urllib.request.Request(url + ruta, data=datos, method=metodo, headers=dict(cabeceras, **{"Content-Type": "application/json"}))
    try:
        with urllib.request.urlopen(req, timeout=tope) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def lectura():
    return {"X-Personas-Lectura-Llave": doble_mod.LLAVE_LECTURA}


def registro():
    return {"X-Personas-Registro-Llave": LLAVE_REGISTRO}


def compras(llave=LLAVE_COMPRAS, firmada_con=LLAVE_COMPRAS, hace=0, identidad=True):
    """Las cabeceras que manda Compras. La firma se arma aquí con la regla de la App (`registro_caja_identidad.firmar`)."""
    import base64
    cab = {"X-Compras-Llave": llave}
    if identidad:
        datos = {"clase": "individual", "tecnico_id": 1, "nombre": "Persona de prueba quien", "rol": "admin", "rol_sesion": "admin",
                 "al_dia": True, "t": int(time.time()) - hace}
        valor = base64.urlsafe_b64encode(json.dumps(datos, sort_keys=True, separators=(",", ":")).encode("ascii")).decode("ascii")
        cab[identidad_firmada.IDENTIDAD_CABECERA] = valor
        cab[identidad_firmada.FIRMA_CABECERA] = identidad_firmada._firma(valor, firmada_con)
    return cab


REGLAS = "/api/servicio/personas/reglas"
PERMISOS = "/api/servicio/personas/permisos"
ACTIVIDAD = "/api/servicio/personas/con-actividad"
MERCADEO = "/api/servicio/mercadeo/personas"
BUSCAR = "/api/servicio/personas/buscar"
PROVEEDORES = "/api/personas/proveedores"
RUTAS = (REGLAS, PERMISOS, ACTIVIDAD, MERCADEO, BUSCAR, PROVEEDORES)


def pedidos_buenos():
    yield "POST", REGLAS, {"celdas": ["809-555-0001", None, "sin numero", "8495550007"], "fichas": [1, 3, 4, 999],
                           "identidades": ["18095550001", "DO.0000000000000001", "DO.0000000000000003", "hola"],
                           "fechas": [{"valor": "2026-10-20", "tipo": "fecha"}, {"valor": "14 de marzo", "tipo": "cumple"},
                                      {"valor": None, "tipo": "fecha"}, {"valor": "1990-03-14", "tipo": "cumple"}]}, lectura
    yield "POST", REGLAS, {}, lectura
    yield "POST", REGLAS, None, lectura
    yield "POST", PERMISOS, {"fichas": [1, 2, 4, 6, 8, 999, 1]}, lectura
    yield "POST", PERMISOS, {"fichas": []}, lectura
    yield "POST", ACTIVIDAD, {}, lectura
    yield "POST", ACTIVIDAD, None, lectura
    for q in ({}, {"q": "ana"}, {"q": "8095550001"}, {"tiene": "telefono,correo"}, {"tiene": "instagram"},
              {"desde": "2", "limite": "3"}, {"q": "prueba", "tiene": "telefono", "limite": "1"}, {"q": "nadie así"}):
        yield "POST", MERCADEO, {"accion": "lista", "q": q}, lectura
    for busqueda, tiene in (("", []), ("", ["correo", "telefono", "correo"]), ("prueba", ["instagram"])):
        yield "POST", MERCADEO, {"accion": "audiencia", "busqueda": busqueda, "tiene": tiene}, lectura
    for q in ("Ana", "8095550001", "perfil", "a", "zzzz"):
        yield "POST", BUSCAR, {"q": q, "limite": 12}, registro
    yield "GET", PROVEEDORES, None, compras


def pedidos_malos():
    for ruta, cuerpo in ((REGLAS, {"otra": []}), (REGLAS, {"celdas": "x"}), (REGLAS, {"fichas": [0]}), (REGLAS, "{roto"),
                         (REGLAS, {"celdas": ["x"] * 1001}), (PERMISOS, {}), (PERMISOS, {"fichas": [True]}),
                         (PERMISOS, {"fichas": list(range(1, 1002))}), (PERMISOS, None), (ACTIVIDAD, {"q": "x"}), (ACTIVIDAD, "{roto"),
                         (MERCADEO, {}), (MERCADEO, None), (MERCADEO, {"accion": "lista"}), (MERCADEO, {"accion": "lista", "q": {"x": "1"}}),
                         (MERCADEO, {"accion": "lista", "q": {"desde": "-1"}}), (MERCADEO, {"accion": "lista", "q": {"limite": "101"}}),
                         (MERCADEO, {"accion": "lista", "q": {"tiene": "fax"}}), (MERCADEO, {"accion": "lista", "q": {"q": "x" * 101}}),
                         (MERCADEO, {"accion": "audiencia", "busqueda": "", "tiene": ["fax"]}),
                         (MERCADEO, {"accion": "audiencia", "busqueda": "x" * 101, "tiene": []})):
        yield "POST", ruta, cuerpo, lectura
    for ruta in (REGLAS, PERMISOS, ACTIVIDAD, MERCADEO):
        for cab in ({}, {"X-Personas-Lectura-Llave": "otra"}, registro(), compras()):
            yield "POST", ruta, {}, (lambda c=cab: c)
    yield "GET", PROVEEDORES + "?q=x", None, compras
    for kw in ({"llave": "otra"}, {"llave": ""}, {"identidad": False}, {"firmada_con": "otra"}, {"hace": 4000}):
        yield "GET", PROVEEDORES, None, (lambda k=kw: compras(**k))
    yield "GET", PROVEEDORES, None, lectura
