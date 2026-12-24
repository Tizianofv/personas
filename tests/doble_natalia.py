# -*- coding: utf-8 -*-
"""DOBLE DE NATALIA para las pruebas del conteo de conversaciones de Personas (pieza 7 de cerrar NocoDB).

Solo contesta la ruta que Personas usa, `GET /personas/conversaciones/conteo`, como la contesta Natalia
(natalia/natalia/main.py `personas_conteo_conversaciones_ruta` y natalia/natalia/conversaciones_lectura.py `conteo`):
llave en la cabecera `X-Personas-Llave` (401 si no cuadra), identidad en la cabecera `X-Identidad` (400 si no es una identidad),
respuesta `{"ok": true, "total": n}`. Responde solo en 127.0.0.1. No toca Natalia real.

`fallas` (se cambia con el atributo, antes de cada pedido):
  ""        contesta normal.
  "caida"   503 `base no contesta`, como Natalia cuando la base no contesta.
  "cortada" manda las cabeceras con un largo y corta la conexión a mitad del cuerpo.
  "lenta"   duerme `retardo` segundos antes de contestar (más que el plazo de Personas).

`pedidos` guarda, por cada pedido, solo lo que la prueba necesita: la ruta, si la dirección trae algo después de la ruta, si la
identidad va en la dirección (no debe), si la llave cuadró y la identidad recibida. Ni la llave ni el teléfono se imprimen.
"""
import http.server
import json
import re
import socket
import threading
import time
import urllib.parse

LLAVE = "llave-de-prueba-conteo-personas"
RUTA = "/personas/conversaciones/conteo"
CABECERA_LLAVE = "X-Personas-Llave"
CABECERA_IDENTIDAD = "X-Identidad"
_IDENTIDAD = re.compile(r"\A[0-9A-Za-z:@._\-]{1,80}\Z")   # la misma forma que Natalia acepta en `conversaciones_lectura`


class _Servidor(http.server.ThreadingHTTPServer):
    # Una cola de escucha como la de un servidor real (la de por omisión, 5, tira los pedidos de 20 a la vez antes de llegar).
    request_queue_size = 64
    daemon_threads = True


class DobleNatalia:
    def __init__(self, totales=None, fallas="", retardo=0.0):
        self.totales = dict(totales or {})
        self.fallas = fallas
        self.retardo = retardo
        self.pedidos = []
        self.servidor = None

    def arrancar(self):
        doble = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _responder(self, codigo, cuerpo):
                datos = json.dumps(cuerpo).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_GET(self):
                partes = urllib.parse.urlsplit(self.path)
                ident = self.headers.get(CABECERA_IDENTIDAD) or ""
                llave_ok = bool(LLAVE) and self.headers.get(CABECERA_LLAVE) == LLAVE
                doble.pedidos.append({
                    "ruta": partes.path, "con_query": bool(partes.query),
                    "identidad_en_url": bool(ident) and ident in self.path,
                    "llave_ok": llave_ok, "identidad": ident,
                })
                if partes.path != RUTA:
                    return self._responder(404, {"ok": False, "error": "ruta no existe"})
                if doble.fallas == "caida":
                    return self._responder(503, {"ok": False, "error": "base no contesta"})
                if not llave_ok:
                    return self._responder(401, {"ok": False, "error": "falta X-Personas-Llave o no es la de este programa"})
                if not _IDENTIDAD.match(ident):
                    return self._responder(400, {"ok": False, "error": "la cabecera `X-Identidad` no es una identidad válida"})
                if doble.fallas == "lenta":
                    time.sleep(doble.retardo)
                if doble.fallas == "cortada":
                    datos = b'{"ok": true, "total": 1}' * 10
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(datos)))
                    self.end_headers()
                    self.wfile.write(datos[:7])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                return self._responder(200, {"ok": True, "total": doble.totales.get(ident, 0)})

        self.servidor = _Servidor(("127.0.0.1", 0), Manejador)
        threading.Thread(target=self.servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.servidor.server_address[1]
        return self.url

    def parar(self):
        if self.servidor:
            self.servidor.shutdown()
            self.servidor.server_close()


def puerto_cerrado():
    """Una dirección donde nadie escucha: el puerto de un socket que se cerró ya."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
    s.close()
    return "http://127.0.0.1:%d" % puerto


def activar_en_personas(url):
    """Apunta Personas a un doble de Natalia en `url`, con la llave de prueba: el módulo `base` (para las pruebas en el mismo
    proceso) y las variables de entorno (para el servidor de Personas que las pruebas lanzan aparte). Devuelve la función que
    lo deshace. Lo usan los dobles de NocoDB: el conteo de conversaciones ya no pasa por NocoDB."""
    import os
    import base
    antes_mod = (base.NATALIA_BASE, base.PERSONAS_CONVERSACIONES_LLAVE)
    antes_env = {k: os.environ.get(k) for k in ("NATALIA_BASE", "PERSONAS_CONVERSACIONES_LLAVE")}
    base.NATALIA_BASE, base.PERSONAS_CONVERSACIONES_LLAVE = url, LLAVE
    os.environ["NATALIA_BASE"], os.environ["PERSONAS_CONVERSACIONES_LLAVE"] = url, LLAVE

    def deshacer():
        base.NATALIA_BASE, base.PERSONAS_CONVERSACIONES_LLAVE = antes_mod
        for k, v in antes_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return deshacer
