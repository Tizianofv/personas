# -*- coding: utf-8 -*-
"""DOBLE DE LA PUERTA DE CAJA PARA LOS PAGOS DE UNA FICHA: las dos rutas de `caja_puerta_personas.py` (repo `caja`) y `credito/separar`, solo en 127.0.0.1.
`separar` queda aparte (`separaciones`, no cuenta en `pedidos` ni en `falla_en`): contesta «no hacía falta» salvo que la prueba
ponga `al_separar(cuerpo) -> (código, respuesta)`.
Los pagos ligados viven en el diccionario `enlaces` del doble de NocoDB, bajo `(T_PERSONAS, L_PERSONA_PAGOS, ficha)`, que es donde las
pruebas los siembran y los miran. Un pago de `borrados` no sale al leer, no se toca al cambiar y sale en `no_existen`, como en Caja.
Caja de verdad contra Postgres se prueba fuera del repo (necesita el árbol de `caja`).

Fallas: `caida` (503 a todo), `falla_en=(metodo, cuál vez)` (503 sin guardar), `corte_tras_guardar` (el cambio entra y la conexión se
corta sin respuesta).
"""
import http.server
import json
import os
import sys
import threading
import urllib.parse

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import base  # noqa: E402

LLAVE = "llave-caja-personas-prueba"
CLAVE_ENLACE = (base.T_PERSONAS, base.L_PERSONA_PAGOS)


class DobleCaja:
    def __init__(self, enlaces, anotar=None):
        self.enlaces, self.anotar = enlaces, anotar
        self.borrados, self.pedidos = set(), []
        self.separaciones, self.al_separar = [], None
        self.caida, self.falla_en, self.corte_tras_guardar = False, None, False
        self._veces, self._candado, self.servidor = {}, threading.Lock(), None

    def _de(self, persona):
        return self.enlaces.setdefault(CLAVE_ENLACE + (persona,), set())

    def atender(self, metodo, ruta, consulta, llave, cuerpo):
        with self._candado:
            if ruta == "/api/servicio/credito/separar":
                self.separaciones.append(cuerpo)
                if llave != LLAVE:
                    return 403, {"ok": False, "motivo": "llave"}
                if self.caida:
                    return 503, {"ok": False, "guardado": False, "motivo": "sin_base"}
                if self.al_separar:
                    return self.al_separar(cuerpo)
                return 200, {"ok": True, "guardado": False, "movido": 0.0, "saldo_queda": 0.0, "saldo_vuelve": 0.0, "ya": False}
            self.pedidos.append((metodo, ruta, cuerpo))
            self._veces[metodo] = self._veces.get(metodo, 0) + 1
            if llave != LLAVE:
                return 403, {"ok": False}
            if self.caida or self.falla_en == (metodo, self._veces[metodo]):
                return 503, {"ok": False, "guardado": False, "leido": False}
            if metodo == "GET" and ruta == "/api/servicio/personas/pagos":
                persona = int(urllib.parse.parse_qs(consulta)["persona"][0])
                ids = sorted(self.enlaces.get(CLAVE_ENLACE + (persona,), set()) - self.borrados)
                return 200, {"ok": True, "leido": True, "persona": persona, "cuantos": len(ids), "pagos": [dict({"Id": i, "estado_pagos": "confirmado"}, **getattr(self, "filas", {}).get(i, {})) for i in ids]}
            if metodo == "POST" and ruta == "/api/servicio/personas/pagos/enlaces":
                no_existen = set()
                for c in cuerpo["cambios"]:
                    for que in ("quitar", "agregar"):
                        ids = set(c.get(que, []))
                        no_existen |= ids & self.borrados
                        if que == "quitar":
                            self._de(c["persona_id"]).difference_update(ids - self.borrados)
                        else:
                            self._de(c["persona_id"]).update(ids - self.borrados)
                if self.anotar:
                    self.anotar(cuerpo["cambios"])
                return 200, {"ok": True, "guardado": True, "cambios": [], "no_existen": sorted(no_existen)}
            return 404, {"ok": False}

    def arrancar(self):
        doble = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _atender(self):
                url = urllib.parse.urlsplit(self.path)
                largo = int(self.headers.get("Content-Length") or 0)
                cuerpo = json.loads(self.rfile.read(largo)) if largo else None
                codigo, respuesta = doble.atender(self.command, url.path, url.query, self.headers.get("X-Personas-Caja-Llave"), cuerpo)
                if doble.corte_tras_guardar and self.command == "POST" and codigo == 200:
                    self.close_connection = True
                    return
                datos = json.dumps(respuesta).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            do_GET = do_POST = _atender

        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        return "http://127.0.0.1:%d" % self.servidor.server_address[1]

    def parar(self):
        if self.servidor:
            self.servidor.shutdown()
            self.servidor.server_close()


def activar_en_personas(doble):
    """Arranca el doble y apunta Personas a él: el módulo `base` y las variables de entorno (servidores que las pruebas lanzan aparte).
    Devuelve la función que lo deshace (y lo para). Lo usan los dobles de NocoDB: los pagos ya no pasan por NocoDB."""
    url = doble.arrancar()
    antes_mod = (base.CAJA_URL, base.PERSONAS_CAJA_LLAVE)
    antes_env = {k: os.environ.get(k) for k in ("CAJA_URL", "PERSONAS_CAJA_LLAVE")}
    base.CAJA_URL, base.PERSONAS_CAJA_LLAVE = url, LLAVE
    os.environ["CAJA_URL"], os.environ["PERSONAS_CAJA_LLAVE"] = url, LLAVE

    def deshacer():
        base.CAJA_URL, base.PERSONAS_CAJA_LLAVE = antes_mod
        for k, v in antes_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        doble.parar()
    return deshacer
