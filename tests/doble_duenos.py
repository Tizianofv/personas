# -*- coding: utf-8 -*-
"""DOBLE DE LOS DUEÑOS PARA LO QUE PERSONAS LEE POR RUTA (P7): Sesiones (`/api/servicio/personas/sesiones`, y `GET /api/asistencias`,
con o sin `persona_id`) y Mercadeo
(`/api/servicio/mercadeo/personas/envios`). Solo en 127.0.0.1.

Contrato que imita (el de las notas de cada programa: `scratchpad/sesiones-para-personas/notas.txt` y
`scratchpad/envios-para-personas/notas.txt`):
  · Sesiones: cabecera `X-Personas-Lectura-Llave`; cuerpo `{"telefonos": [...]}` (1 a 20). 200 `{"sesiones": [filas], "conteo": {clave: n}}`
    (una entrada por clave pedida, la clave es el teléfono en dígitos con el 1). 400 pedido malo. 401 llave mala. 503 si la base cae.
  · Mercadeo: cabecera `X-Personas-Mercadeo-Llave`; cuerpo `{"fichas": [...]}` (1 a 200 enteros). 200 `{"ok": true, "envios": [filas]}`.
    401 llave mala. 400 pedido malo. 503 base caída, o `{"ok": false, "sin_tabla": true}` si la tabla no está configurada.

Modos de falla (uno por dueño, en `modo_sesiones` y `modo_envios`):
  · `ok`: contesta como el contrato.
  · `503`: base caída (el dueño contesta 503, y no da lista).
  · `401`: la llave que manda Personas no es la del dueño.
  · `cortada`: lee el pedido y corta la conexión sin contestar.
  · `lenta`: contesta después de `pausa` segundos (más que el tope del cliente en la prueba).
  · `forma_mala`: 200 con algo que no es la forma del contrato (la lista como texto, o el conteo sin una clave).
  · `like` (solo Mercadeo): devuelve también las filas cuyo `ficha_ids` CONTIENE el número (8 trae el 18): el fallo que Personas debe filtrar.
Caída (nadie escucha) no es un modo: la prueba apunta la dirección a un puerto cerrado (`puerto_cerrado()`).
`pedidos` anota cada pedido que llegó: `(ruta, cabecera_llave_ok, cuerpo)`, para que la prueba vea qué se pidió y que no iba el teléfono en la URL.
"""
import http.server
import json
import socket
import threading
import time

LLAVE_SESIONES = "llave-lectura-p7-prueba"
LLAVE_MERCADEO = "llave-envios-p7-prueba"
RUTA_SESIONES = "/api/servicio/personas/sesiones"
RUTA_ENVIOS = "/api/servicio/mercadeo/personas/envios"
CABECERA_SESIONES = "X-Personas-Lectura-Llave"
CABECERA_MERCADEO = "X-Personas-Mercadeo-Llave"


def clave(celda):
    """La forma que ve el doble: dígitos, con el 1 de país si son 10. (Lo mismo que la regla de Personas para teléfonos dominicanos.)"""
    d = "".join(ch for ch in str(celda or "") if ch.isdigit())
    return "1" + d if len(d) == 10 else d


def puerto_cerrado():
    """Un puerto en el que nadie escucha (lo sacó el sistema y lo cerró): conectar da «conexión rechazada»."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
    s.close()
    return puerto


class _Servidor(http.server.ThreadingHTTPServer):
    request_queue_size = 64        # cola de conexiones: con 20 pedidos a la vez, la del sistema (5) las resetea


class DobleDuenos:
    def __init__(self, sesiones=(), envios=(), pausa=1.0, asistencias=(), llave_sesiones=LLAVE_SESIONES):
        # Las listas se guardan POR REFERENCIA: quien arma el doble de NocoDB (`tablas[...]`) puede agregar filas después y el
        # doble de los dueños las ve, igual que NocoDB.
        self.sesiones = sesiones
        self.envios = envios
        self.asistencias = asistencias
        self.llave_sesiones = llave_sesiones       # la misma variable que Personas manda: el que la monta la pasa
        self.modo_sesiones = "ok"
        self.modo_envios = "ok"
        self.modo_asistencias = "ok"   # ok | 503 | cortada | lenta | forma_mala (la lectura de TODAS las asistencias, P7)
        self.pausa = pausa
        self.pedidos = []
        self._candado = threading.Lock()
        self._servidor = None
        self._hilo = None

    @property
    def direccion(self):
        return "http://127.0.0.1:%d" % self._servidor.server_address[1]

    def anotar(self, ruta, llave_ok, cuerpo):
        with self._candado:
            self.pedidos.append((ruta, llave_ok, cuerpo))

    def start(self):
        doble = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):          # sin ruido en la salida de las pruebas
                return

            def _enviar(self, codigo, cuerpo):
                datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(datos)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(datos)
                self.close_connection = True

            def do_GET(self):
                ruta, _, q = self.path.partition("?")
                if ruta == "/api/asistencias":
                    return doble._asistencias_get(self, q)
                self._enviar(404, {"error": "no existe"})

            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)
                crudo = self.rfile.read(largo) if largo else b""
                try:
                    cuerpo = json.loads(crudo.decode("utf-8")) if crudo else None
                except ValueError:
                    cuerpo = None
                if self.path == RUTA_SESIONES:
                    return doble._sesiones(self, cuerpo)
                if self.path == RUTA_ENVIOS:
                    return doble._envios(self, cuerpo)
                self._enviar(404, {"error": "no existe"})

        self._servidor = _Servidor(("127.0.0.1", 0), Manejador)
        self._servidor.daemon_threads = True
        self._hilo = threading.Thread(target=self._servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self._hilo.start()
        return self

    def stop(self):
        if self._servidor is not None:
            self._servidor.shutdown()
            self._servidor.server_close()
            self._servidor = None

    # ----- Asistencias (GET por persona, Sesiones) -----
    def _asistencias_get(self, h, q):
        import urllib.parse as _up
        llave_ok = h.headers.get(CABECERA_SESIONES) == self.llave_sesiones
        self.anotar("/api/asistencias", llave_ok, None)
        if not llave_ok:
            return h._enviar(401, {"error": "llave de servicio inválida"})
        modo = self.modo_asistencias
        if modo == "cortada":
            h.close_connection = True
            return                                   # sin respuesta: la conexión se corta
        if modo == "lenta":
            time.sleep(self.pausa)
        if modo == "503":
            return h._enviar(503, {"error": "No se pudieron leer las asistencias ahora.", "lectura_fallida": True})
        if "persona_id" not in _up.parse_qs(q):      # P7: TODAS, en una sola respuesta (sin persona_id)
            todas = sorted((dict(a) for a in self.asistencias), key=lambda a: int(a["Id"]))
            if modo == "forma_mala":
                return h._enviar(200, {"asistencias": todas})
            return h._enviar(200, todas)
        try:
            persona = int(_up.parse_qs(q).get("persona_id", [""])[0])
        except ValueError:
            return h._enviar(400, {"error": "falta persona_id (un número)"})
        filas = sorted((dict(a) for a in self.asistencias if str(a.get("persona_id")) == str(persona)), key=lambda a: int(a["Id"]))
        return h._enviar(200, filas)

    def despachar(self, h, ruta, cuerpo):
        """Lo llama el doble de Sesiones (`doble_sesiones`) cuando llega una ruta `/api/servicio/...`: el mismo servidor sirve las dos."""
        if ruta == RUTA_SESIONES:
            return self._sesiones(h, cuerpo)
        if ruta == RUTA_ENVIOS:
            return self._envios(h, cuerpo)
        return h._enviar(404, {"error": "no existe"})

    # ----- Sesiones -----
    def _sesiones(self, h, cuerpo):
        llave_ok = h.headers.get(CABECERA_SESIONES) == self.llave_sesiones
        self.anotar(RUTA_SESIONES, llave_ok, cuerpo)
        if not llave_ok:
            return h._enviar(401, {"error": "llave de servicio inválida"})
        modo = self.modo_sesiones
        if modo == "cortada":
            h.close_connection = True
            return                                   # sin respuesta: la conexión se corta
        if modo == "lenta":
            time.sleep(self.pausa)
        if modo == "503":
            return h._enviar(503, {"ok": False, "error": "No se pudo leer la base de datos. Intenta de nuevo en un rato."})
        if modo == "401":
            return h._enviar(401, {"error": "llave de servicio inválida"})
        if not isinstance(cuerpo, dict) or not isinstance(cuerpo.get("telefonos"), list) or not (0 <= len(cuerpo["telefonos"]) <= 20):
            return h._enviar(400, {"ok": False, "error": "pedido: {\"telefonos\": [teléfono, …]} con no más de 20 teléfonos"})
        pedidos = []
        for t in cuerpo["telefonos"]:
            c = clave(t)
            if isinstance(t, bool) or not c:
                return h._enviar(400, {"ok": False, "error": "telefono_invalido"})
            if c not in pedidos:
                pedidos.append(c)
        filas = [dict(f) for f in self.sesiones if clave(f.get("telefono_cliente")) in pedidos]
        conteo = {c: sum(1 for f in self.sesiones if clave(f.get("telefono_cliente")) == c) for c in pedidos}
        if modo == "forma_mala":
            return h._enviar(200, {"sesiones": "no es una lista", "conteo": conteo})
        if modo == "conteo_falta":
            conteo.pop(pedidos[0], None)
        return h._enviar(200, {"sesiones": filas, "conteo": conteo})

    # ----- Mercadeo -----
    def _envios(self, h, cuerpo):
        llave_ok = h.headers.get(CABECERA_MERCADEO) == LLAVE_MERCADEO
        self.anotar(RUTA_ENVIOS, llave_ok, cuerpo)
        if not llave_ok:
            return h._enviar(401, {"error": "llave de Personas invalida"})
        modo = self.modo_envios
        if modo == "cortada":
            h.close_connection = True
            return
        if modo == "lenta":
            time.sleep(self.pausa)
        if modo == "503":
            return h._enviar(503, {"ok": False, "error": "No se pudo leer los envios: la base de datos no respondio."})
        if modo == "sin_tabla":
            return h._enviar(503, {"ok": False, "sin_tabla": True, "error": "tabla sin configurar"})
        if modo == "forma_mala":
            return h._enviar(200, {"ok": False, "error": "algo raro"})
        fichas = cuerpo.get("fichas") if isinstance(cuerpo, dict) else None
        if not isinstance(fichas, list) or not (1 <= len(fichas) <= 200) or not all(
                isinstance(i, int) and not isinstance(i, bool) and 0 < i < 10 ** 9 for i in fichas):
            return h._enviar(400, {"ok": False, "error": "El pedido es {\"fichas\": [enteros]}"})
        pedidas = set(fichas)
        salida = []
        if modo == "like":                        # falla a propósito: devuelve también las que contienen el número (8 trae 18)
            for e in sorted(self.envios, key=lambda x: int(x["Id"])):
                if any(str(i) in str(e.get("ficha_ids") or "") for i in pedidas):
                    salida.append(dict(e))
            return h._enviar(200, {"ok": True, "envios": salida})
        for e in sorted(self.envios, key=lambda x: int(x["Id"])):
            ids = {int(x) for x in str(e.get("ficha_ids") or "").replace(" ", ",").split(",") if x.strip().isdigit()}
            if ids & pedidas:
                salida.append(dict(e))
        return h._enviar(200, {"ok": True, "envios": salida})
