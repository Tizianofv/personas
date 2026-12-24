# -*- coding: utf-8 -*-
"""DOBLE DE SESIONES PARA LAS ASISTENCIAS (P6 de `cerrar-nocodb`): contesta las rutas `/api/asistencias` como las contesta la App de
registro (`server.py` → `asistencias_servicio`, commit `abcbc2aa`). Solo en 127.0.0.1.

Contrato que imita (lo comprueba `tests/test_doble_sesiones.py` contra el texto de la App, y el banco de Sesiones lo mide contra la
App de verdad):
  · GET  /api/asistencias?persona_id=N  cabecera X-Personas-Lectura-Llave       → 200 lista (de menor a mayor Id) | 401 | 400 sin N | 503 si la base cae
  · GET  /api/asistencias (SIN persona_id) misma cabecera → 200 lista de TODAS las vivas, en una respuesta (P7) | 401 | 503 si la base cae
  · POST /api/asistencias  cabecera X-Personas-Registro-Escritura-Llave            → 201 {ok, Id, ya_estaba: false} | 200 {ok, Id, ya_estaba: true} | 401 | 400
  · DELETE /api/asistencias/<Id> (sin cuerpo) cabecera X-Personas-Registro-Escritura-Llave SIEMPRE → 200 {ok: true} | 404 {error:
    "Esa asistencia ya no existe."} | 401 | 503 solo_lectura. Borra la fila (y su enlace, que aquí no existe).
  · POST /api/asistencias/enlaces  la misma llave de escritura, {cambios: [{accion, persona_id, sesion_id}]} → 200 {ok, ligados, desligados}
    | 400 | 401 | 404 {personas_no_existen, sesiones_no_existen} | 503. Todos o ninguno, en el puente del Postgres de prueba (`pg_prueba`),
    que es donde Personas lo lee. La puerta de verdad la prueba `tests/test_enlaces_puerta_real.py`.
  · la llave se mira ANTES de leer el cuerpo; sin llave o con otra, nada se lee ni se escribe.

Las filas viven en `filas`, la MISMA lista que el doble de NocoDB usa para `asistencias` (`tablas[T_ASISTENCIAS]`): lo que escribe
Sesiones lo ve NocoDB y al revés. Cada pedido se anota con `anotar(metodo, ruta, cuerpo, codigo)` en la corrida (la ruta lleva su query), para que `escrituras()` lo cuente.

Fallas (lo que pide el encargo):
  · `caida=True`: el puerto no escucha (conexión rechazada) → el cliente levanta `SesionesNoContesto`.
  · `corte_tras_guardar=True`: el POST o el PATCH SÍ se guarda, y la conexión se corta antes de la respuesta.
  · `lenta=True`: la respuesta a una ESCRITURA llega después del tope (`base.SESIONES_TOPE_SEG`, bajado en la prueba); ya quedó guardada.
  · `caidas=("GET",)`: la lectura contesta 503 `lectura_fallida`.
  · `lectura_cortada=True`: la lectura (GET) se lee y la conexión se corta sin respuesta (nada se guarda: no hay escritura).
  · `lectura_lenta=True`: la lectura (GET) contesta después de `pausa_lenta` segundos (más que `base.SESIONES_TOPE_SEG` en la prueba).
  · `forma_mala=True`: la lectura de TODAS contesta 200 con algo que no es una lista (un objeto), para probar que no se toma como lista vacía.
"""
import http.server
import json
import threading
import time
import urllib.parse

LLAVE_LECTURA = "llave-lectura-personas-prueba"
LLAVE_ESCRITURA = "llave-escritura-personas-prueba"
RUTA = "/api/asistencias"
T_ASISTENCIAS = "mt5snh0plx7z0ga"
CAMPOS_CAMARA = ("participacion", "origen", "confirmada_por", "confirmada_el", "enlaces_camara")


def _fecha_valida(texto):
    """Lo que acepta Sesiones (`sesiones_asistencias._fecha_utc`): ISO con o sin zona, con «Z» o con espacio."""
    import datetime as _dt
    t = texto.strip()
    if not t:
        return False
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    try:
        _dt.datetime.fromisoformat(t.replace(" ", "T"))
    except ValueError:
        return False
    return True


class DobleSesiones:
    def __init__(self, filas, anotar, caidas=(), corte_tras_guardar=False, lenta=False, pausa_lenta=1.5,
                 lectura_cortada=False, lectura_lenta=False, forma_mala=False):
        """`anotar(metodo, ruta, cuerpo, codigo)` recibe cada pedido que se contesta (no los cortados antes de guardar)."""
        self.filas = filas
        self.anotar = anotar
        self.caidas = set(caidas)
        self.corte_tras_guardar = corte_tras_guardar
        self.lenta = lenta
        self.lectura_cortada = lectura_cortada
        self.lectura_lenta = lectura_lenta
        self.forma_mala = forma_mala
        self.pausa_lenta = pausa_lenta
        self.servidor = None
        self.hilo = None
        self.pedidos_servidos = 0
        self.peticiones = []         # el método de cada pedido que llegó (también los rechazados por llave)
        self.cortes = 0
        self.falla_en = None         # (metodo, cuál vez): esa vez responde 500 SIN guardar (la base no contesta), como `_con_falla`
        self.sesiones_muertas = set()      # sesiones que ya no existen: ligarlas da 404 con la lista
        self.personas_que_no_existen = set()
        self.falla_enlaces = None          # [accion, cuál vez, veces vistas]: ese pedido de enlaces contesta 503 sin guardar nada
        self.sin_puerta_de_enlaces = False     # una Sesiones sin la puerta: 404 sin listas
        self.falla_escritura_503 = False   # las escrituras contestan 503 «no se guardó nada» (la base de Sesiones cae): como el real
        self._cuenta = 0
        self.duenos = None           # el doble de los dueños (P7): las rutas /api/servicio/ las contesta él, en este mismo servidor

    # --- lo que contesta ---

    def _siguiente_id(self):
        return max([int(f["Id"]) for f in self.filas] + [0]) + 1

    def _todas(self):
        return sorted([dict(f) for f in self.filas], key=lambda f: f["Id"])

    def _leer(self, persona_id):
        return sorted([dict(f) for f in self.filas if str(f.get("persona_id")) == str(persona_id)], key=lambda f: f["Id"])

    def _alta(self, cuerpo):
        titulo = cuerpo["titulo"]
        for f in self.filas:
            if str(f.get("persona_id")) == str(cuerpo["persona_id"]) and str(f.get("sesion_id")) == str(cuerpo["sesion_id"]):
                self._juntar(f, cuerpo)
                return 200, {"ok": True, "Id": f["Id"], "ya_estaba": True}
        nueva = {"Id": self._siguiente_id(), "titulo": titulo, "checkin_at": cuerpo["checkin_at"],
                 "registrado_por": cuerpo.get("registrado_por") or "", "persona_id": cuerpo["persona_id"],
                 "sesion_id": cuerpo["sesion_id"]}
        nueva.update({k: cuerpo[k] for k in CAMPOS_CAMARA if k in cuerpo})
        self.filas.append(nueva)
        return 201, {"ok": True, "Id": nueva["Id"], "ya_estaba": False}

    def _juntar(self, f, cuerpo):
        """CONTRATOS.md 2.4, A2 con `ya_estaba` (Sesiones todavía no lo tiene publicada): suma los enlaces; si la que llega es de una
        persona o viene confirmada y la que está es de cámara sin confirmar, queda confirmada; `participacion` no se toca."""
        for k in ("enlaces_camara",):
            if cuerpo.get(k):
                f[k] = list(f.get(k) or []) + [x for x in cuerpo[k] if x not in (f.get(k) or [])]
        if f.get("origen") == "camara" and not f.get("confirmada_por"):
            if cuerpo.get("confirmada_por"):
                f["confirmada_por"], f["confirmada_el"] = cuerpo["confirmada_por"], cuerpo.get("confirmada_el")
            elif cuerpo.get("origen", "persona") == "persona":
                f["confirmada_por"] = cuerpo.get("registrado_por") or "una persona"

    def _enlaces(self, cuerpo):
        import pg_prueba
        import psycopg
        cambios = cuerpo.get("cambios") if isinstance(cuerpo, dict) else None
        if not isinstance(cambios, list) or not cambios or len(cambios) > 2000 or not all(
                isinstance(c, dict) and c.get("accion") in ("ligar", "desligar")
                and all(type(c.get(k)) is int and 0 < c[k] < 2 ** 31 for k in ("persona_id", "sesion_id")) for c in cambios):
            return 400, {"error": "cambios mal armados"}
        parejas = {}
        for c in cambios:
            if parejas.setdefault((c["persona_id"], c["sesion_id"]), c["accion"]) != c["accion"]:
                return 400, {"error": "la misma pareja para ligar y para desligar"}
        if self.falla_enlaces and any(c["accion"] == self.falla_enlaces[0] for c in cambios):
            self.falla_enlaces[2] += 1
            if self.falla_enlaces[2] == self.falla_enlaces[1]:
                return 503, {"error": "doble: la base no contesta", "solo_lectura": True, "sin_confirmar": False}
        personas = sorted({p for (p, _s), a in parejas.items() if a == "ligar" and p in self.personas_que_no_existen})
        sesiones = sorted({s for (_p, s), a in parejas.items() if a == "ligar" and s in self.sesiones_muertas})
        if personas or sesiones:
            return 404, {"error": "no existen", "personas_no_existen": personas, "sesiones_no_existen": sesiones}
        tabla = '"%s"."%s"' % (pg_prueba.ESQUEMA, pg_prueba.PUENTE_SESIONES)
        ligados = desligados = 0
        with psycopg.connect(pg_prueba.url(), connect_timeout=10) as con, con.cursor() as cur:
            for (p, s), a in parejas.items():
                if a == "ligar":
                    cur.execute("INSERT INTO " + tabla + " (personas_id, sesiones_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (p, s))
                    ligados += cur.rowcount
                else:
                    cur.execute("DELETE FROM " + tabla + " WHERE personas_id = %s AND sesiones_id = %s", (p, s))
                    desligados += cur.rowcount
        return 200, {"ok": True, "ligados": ligados, "desligados": desligados}

    def _borrar(self, id_asistencia):
        for f in self.filas:
            if str(f.get("Id")) == str(id_asistencia):
                self.filas[:] = [g for g in self.filas if g is not f]
                return 200, {"ok": True}
        return 404, {"error": "Esa asistencia ya no existe."}

    def responder(self, metodo, query, cabeceras, cuerpo_crudo, id_ruta=None):
        """(código, cuerpo, cortar). `cortar` = se guarda pero no se contesta. `id_ruta`: el `<Id>` de `DELETE /api/asistencias/<Id>`."""
        if metodo == "GET":
            llave, cabecera = LLAVE_LECTURA, "X-Personas-Lectura-Llave"
        else:
            llave, cabecera = LLAVE_ESCRITURA, "X-Personas-Registro-Escritura-Llave"
        if cabeceras.get(cabecera) != llave:
            if metodo != "GET":
                cuerpo_crudo()   # como la App: la llave se mira antes, y el cuerpo se lee igual para no descuadrar la conexión
            return 401, {"error": "llave de servicio inválida"}, False
        if metodo == "GET":
            if "GET" in self.caidas:
                return 503, {"error": "No se pudieron leer las asistencias ahora.", "lectura_fallida": True}, False
            if "persona_id" not in query:                       # P7: TODAS las asistencias, en una respuesta
                if self.forma_mala:
                    return 200, {"asistencias": self._todas()}, False
                return 200, self._todas(), False
            try:
                persona = int(query.get("persona_id", [""])[0])
            except ValueError:
                return 400, {"error": "falta persona_id (un número)"}, False
            return 200, self._leer(persona), False
        cuerpo = cuerpo_crudo()
        if id_ruta == "enlaces" and metodo == "POST":
            if self.sin_puerta_de_enlaces:
                return 404, {"error": "no encontrado"}, False
            if self.falla_escritura_503:
                return 503, {"error": "no se pudo guardar", "solo_lectura": True, "sin_confirmar": False}, False
            codigo, datos = self._enlaces(cuerpo)
            return codigo, datos, self.corte_tras_guardar and codigo == 200
        if metodo == "DELETE" and id_ruta is None:
            return 405, {"error": "doble: DELETE sin Id"}, False
        if self.falla_en and self.falla_en[0] == metodo:
            self._cuenta += 1
            if self._cuenta == self.falla_en[1]:
                return 500, {"error": "doble: la base no contesta"}, False
        if metodo == "POST":
            if not isinstance(cuerpo, dict):
                return 400, {"error": "El cuerpo tiene que ser un objeto JSON"}, False
            if not isinstance(cuerpo.get("titulo"), str):
                return 400, {"error": "titulo tiene que ser texto"}, False
            for que in ("persona_id", "sesion_id"):
                v = cuerpo.get(que)
                if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
                    return 400, {"error": "%s tiene que ser un número entero positivo" % que}, False
            if not isinstance(cuerpo.get("checkin_at"), str):
                return 400, {"error": "checkin_at tiene que ser una fecha-hora"}, False
            if not _fecha_valida(cuerpo["checkin_at"]):
                return 400, {"error": "checkin_at no es una fecha-hora"}, False
            if self.falla_escritura_503:
                return 503, {"error": "Ahora mismo NO se puede guardar: la base de datos de Sesiones no está respondiendo.",
                             "solo_lectura": True, "sin_confirmar": False}, False
            codigo, datos = self._alta(cuerpo)
            return codigo, datos, self.corte_tras_guardar
        if metodo == "DELETE":
            if self.falla_escritura_503:
                return 503, {"error": "Ahora mismo NO se puede guardar: la base de datos de Sesiones no está respondiendo.",
                             "solo_lectura": True, "sin_confirmar": False}, False
            codigo, datos = self._borrar(id_ruta)
            return codigo, datos, self.corte_tras_guardar and codigo == 200
        return 405, {"error": "doble: PATCH no lo usa Personas en P6"}, False

    # --- el servidor ---

    def arrancar(self):
        doble = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _cuerpo(self):
                """El cuerpo JSON, leído una sola vez (la llave se mira antes, y el cuerpo se anota igual)."""
                if not hasattr(self, "_leido"):
                    largo = int(self.headers.get("Content-Length") or 0)
                    crudo = self.rfile.read(largo) if largo else b""
                    try:
                        self._leido = json.loads(crudo.decode("utf-8")) if crudo else None
                    except ValueError:
                        self._leido = None
                return self._leido

            def _atender(self, metodo):
                ruta = urllib.parse.urlsplit(self.path)
                if ruta.path.startswith("/api/servicio/") and doble.duenos is not None:
                    doble.pedidos_servidos += 1
                    return doble.duenos.despachar(self, ruta.path, self._cuerpo())
                id_ruta = None
                if ruta.path.startswith(RUTA + "/"):
                    id_ruta = ruta.path[len(RUTA) + 1:]
                elif ruta.path != RUTA:
                    return self._enviar(404, {"error": "doble: ruta no es de asistencias"})
                doble.pedidos_servidos += 1
                doble.peticiones.append(metodo)
                if metodo in doble.caidas and metodo != "GET":
                    self.close_connection = True      # se corta antes de guardar: nada queda escrito
                    return
                query = urllib.parse.parse_qs(ruta.query)
                cabeceras = {k: v for k, v in self.headers.items()}
                codigo, cuerpo, cortar = doble.responder(metodo, query, cabeceras, self._cuerpo, id_ruta)
                doble.anotar(metodo, self.path, self._leido if hasattr(self, "_leido") else None, codigo)   # lecturas y escrituras, con su query
                if doble.lenta and metodo != "GET":   # lenta: la escritura ya se guardó, y la respuesta llega tarde
                    time.sleep(doble.pausa_lenta)
                if metodo == "GET" and doble.lectura_lenta:
                    time.sleep(doble.pausa_lenta)
                if metodo == "GET" and doble.lectura_cortada:
                    self.close_connection = True      # se leyó, y la respuesta no llega
                    return
                if cortar:
                    doble.cortes += 1                 # guardado, y la respuesta no llega
                    self.close_connection = True
                    return
                return self._enviar(codigo, cuerpo)

            def _enviar(self, codigo, cuerpo):
                datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_GET(self):
                self._atender("GET")

            def do_POST(self):
                self._atender("POST")

            def do_PATCH(self):
                self._atender("PATCH")

            def do_DELETE(self):
                self._atender("DELETE")

        class _Servidor(http.server.ThreadingHTTPServer):
            request_queue_size = 64      # cola de conexiones: con 20 pedidos a la vez, la del sistema (5) las resetea (como en doble_duenos)

        self.servidor = _Servidor(("127.0.0.1", 0), Manejador)
        self.servidor.daemon_threads = True
        self.hilo = threading.Thread(target=self.servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.hilo.start()
        return "http://127.0.0.1:%d" % self.servidor.server_address[1]

    def parar(self):
        if self.servidor:
            self.servidor.shutdown()
            self.servidor.server_close()
            self.servidor = None
