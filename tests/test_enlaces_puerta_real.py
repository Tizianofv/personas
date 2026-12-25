# -*- coding: utf-8 -*-
"""UNIR Y DESHACER CONTRA LA PUERTA DE ENLACES DE VERDAD (`POST /api/asistencias/enlaces` de Sesiones).

Corre Sesiones (`server.main` del árbol de `PERSONAS_APP_RAMA`) y un Personas (`servidor.py` de este árbol, que le contesta las fichas)
sobre el mismo Postgres de prueba. El código de Personas que une entra a la base con un rol que puede leer el enlace persona↔sesión y
NO puede escribirlo: todo cambio del enlace que se ve aquí lo hizo Sesiones. Entre los dos va un paso intermedio que falla a propósito
solo en la ruta de los enlaces. Si el árbol de la App no trae la puerta, o no hay Postgres o el banco de Sesiones, se saltan.

  R1  unir y deshacer: el enlace pasa a la que queda y vuelve; las asistencias, también por Sesiones.
  R2  el rol de la prueba no puede escribir el enlace (control de que R1 no lo escribió Personas).
  R3  enlaces a una sesión inexistente y a una borrada: no traban, no se pierden y se dicen.
  R4  caída al ligar, a mitad de la unión: no se da por hecha; «Terminar la unión» la termina.
  R5  cortada justo después de guardar: no se da por hecha; repetir no duplica.
  R6  lenta (contesta más tarde que el tope): no se da por hecha; después se termina.
  R7  la misma unión 20 veces a la vez: una sola unión y ninguna fila de más.
  R8  una Sesiones sin la puerta: no se da por hecha.
  R9  deshacer con Sesiones caída: no se da por deshecha; al repetir, queda.

Con `PERSONAS_FALLAS=<archivo>`, cada falla apunta ahí qué código, qué texto y qué quedó guardado.
"""
import http.client
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asistencias_sesiones  # noqa: E402
import base  # noqa: E402
import doble_sesiones  # noqa: E402
import personas_portal_escritura  # noqa: E402
import pg_prueba  # noqa: E402
import corrida_union as f  # noqa: E402

APP = Path(os.environ.get("PERSONAS_APP_RAMA", "")) if os.environ.get("PERSONAS_APP_RAMA") else None
BANCO = Path("/Users/controlroom/Documents/IA CDS/herramientas/banco/registro")
ROL = "personas_sin_puente"
# Los topes entre Personas y Sesiones, sueltos para que el resultado no dependa de lo cargada que esté la máquina (Sesiones le da 5 s a
# Personas para decir qué fichas existen; con la máquina cargada se pasaba y la unión salía 503). Los topes no son lo que se prueba
# aquí; R6 baja el de Personas solo para el pedido de los enlaces.
ESPERA_DE_SESIONES_S, ESPERA_DE_PERSONAS_S = 90, 120
# El banco de Sesiones, con ese tope cambiado antes de atender. La red se cierra primero, como en el banco.
SESIONES_SIN_PRISA = (
    "import os, runpy, sys\n"
    "lanzador, arbol, puerto, carpeta, espera = sys.argv[1:]\n"
    "os.environ.setdefault('BANCO_LOG_RED', os.path.join(carpeta, 'red.txt'))\n"
    "sys.path.insert(0, os.path.dirname(lanzador))\n"
    "import cerrar_red\n"
    "os.environ['PORT'] = puerto\n"                      # `server` lo lee al importarse
    "sys.path.insert(0, arbol)\n"
    "import server\n"
    "assert hasattr(server, 'ENLACES_ESPERA_FICHAS_S'), 'la App ya no tiene ese tope: revisa esta prueba'\n"
    "server.ENLACES_ESPERA_FICHAS_S = int(espera)\n"
    "sys.argv = [lanzador, arbol, puerto, carpeta]\n"
    "runpy.run_path(lanzador, run_name='__main__')\n")
E = pg_prueba.ESQUEMA
QUEDA, SOBRA = 11, 12
S1, S2, BORRADA, NO_HAY = 3, 9, 5, 999
ANTES = [(QUEDA, S2), (SOBRA, S1), (SOBRA, S2)]
DESPUES = [(QUEDA, S1), (QUEDA, S2)]
# La unión mueve primero las asistencias: al borrar la de la ficha que sobra, Sesiones quita también ese enlace. Por eso, cortada en el
# paso de los enlaces, a la que sobra le falta ya el de S1; lo devuelve «Terminar la unión» (a la que queda) o deshacer (a la que sobró).
SIN_S1 = [(QUEDA, S2), (SOBRA, S2)]


def _motivo_para_saltar():
    if APP is None or not (APP / "server.py").is_file():
        return "PERSONAS_APP_RAMA no apunta a un árbol de la App"
    if "/api/asistencias/enlaces" not in (APP / "server.py").read_text(encoding="utf-8"):
        return "el árbol de la App no trae la puerta de enlaces"
    if not (BANCO / "arranque_sesiones.py").is_file():
        return "no está el banco de Sesiones"
    if pg_prueba.url() is None:
        return pg_prueba.motivo()
    return None


def _puerto():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _esperar(puerto, proceso, registro):
    for _ in range(1200):
        if proceso.poll() is not None:
            break
        try:
            socket.create_connection(("127.0.0.1", puerto), 0.2).close()
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("no arrancó: " + Path(registro).read_text(errors="replace")[-2000:])


class Intermedio:
    """Pasa los pedidos a Sesiones. `modo` falla solo la ruta de los enlaces: pasa · caida · corta_despues · lenta · sin_puerta."""

    def __init__(self, destino):
        self.destino, self.modo, self.pausa = destino, "pasa", 0
        self.enlaces = []                                    # el `modo` con que llegó cada pedido de enlaces
        intermedio = self

        class M(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _atender(self):
                cuerpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                modo = "pasa"
                if urllib.parse.urlsplit(self.path).path == "/api/asistencias/enlaces":
                    modo = intermedio.modo
                    intermedio.enlaces.append(modo)
                if modo == "caida":
                    self.close_connection = True
                    return
                if modo == "sin_puerta":
                    return self._enviar(404, b'{"error": "no encontrado"}')
                if modo == "lenta":
                    time.sleep(intermedio.pausa)
                c = http.client.HTTPConnection("127.0.0.1", intermedio.destino, timeout=60)
                c.request(self.command, self.path, body=cuerpo or None, headers=dict(self.headers.items()))
                r = c.getresponse()
                datos = r.read()
                c.close()
                if modo == "corta_despues":
                    self.close_connection = True
                    return
                try:
                    self._enviar(r.status, datos)
                except OSError:                              # quien preguntó ya se fue (lenta)
                    pass

            def _enviar(self, codigo, datos):
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            do_GET = do_POST = do_DELETE = _atender

        class ServidorDePrueba(http.server.ThreadingHTTPServer):
            request_queue_size = 64
            daemon_threads = True

        self.servidor = ServidorDePrueba(("127.0.0.1", 0), M)
        threading.Thread(target=self.servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.servidor.server_address[1]

    def parar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


class PuertaReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motivo = _motivo_para_saltar()
        if motivo:
            raise unittest.SkipTest(motivo)
        cls.dir = tempfile.mkdtemp(prefix="enlaces-reales-")
        cls.procesos = []
        cls.addClassCleanup(cls._apagar)
        cls.url_admin = pg_prueba.url()
        u = urllib.parse.urlparse(cls.url_admin)
        cls.url_rol = u._replace(netloc="%s@%s:%d" % (ROL, u.hostname, u.port)).geturl()
        cls._psql("DROP ROLE IF EXISTS %s" % ROL, ignorar=True)
        cls._psql("CREATE ROLE %s LOGIN" % ROL, ignorar=True)
        puerto_personas, puerto_sesiones = _puerto(), _puerto()
        comun = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", cls.dir), "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",
                 "PERSONAS_LECTURA_LLAVE": doble_sesiones.LLAVE_LECTURA,
                 "PERSONAS_REGISTRO_ESCRITURA_LLAVE": doble_sesiones.LLAVE_ESCRITURA}
        cls._lanzar("personas", [sys.executable, "-B", str(RAIZ / "servidor.py")],
                    dict(comun, HOST="127.0.0.1", PORT=str(puerto_personas), DATABASE_URL=cls.url_rol), puerto_personas)
        url_personas = "http://127.0.0.1:%d" % puerto_personas
        cls._lanzar("sesiones", [sys.executable, "-B", "-c", SESIONES_SIN_PRISA, str(BANCO / "arranque_sesiones.py"), str(APP),
                                 str(puerto_sesiones), cls.dir, str(ESPERA_DE_SESIONES_S)],
                    dict(comun, DESVIO_DATABASE_URL=cls.url_admin.split("?")[0], NOCODB_BASE="http://127.0.0.1:9",
                         NOCODB_TOKEN="no-real", PERSONAS_BASE=url_personas, PERSONAS_URL=url_personas), puerto_sesiones)
        cls.intermedio = Intermedio(puerto_sesiones)
        migracion = subprocess.run(
            [sys.executable, "-B", "-c", "import sys,json;sys.path[:0]=sys.argv[1:3];import migrar_sesiones_camara as m;print(json.dumps(m.sentencias()))",
             str(APP / "scripts"), str(APP)], capture_output=True, text=True, env=comun, check=True)
        cls.sql_de_la_camara = json.loads(migracion.stdout.strip().splitlines()[-1])

    @classmethod
    def _lanzar(cls, nombre, argv, entorno, puerto):
        registro = os.path.join(cls.dir, nombre + ".log")
        with open(registro, "a") as salida:
            p = subprocess.Popen(argv, env=entorno, stdout=salida, stderr=salida, stdin=subprocess.DEVNULL, cwd=cls.dir)
        cls.procesos.append(p)
        _esperar(puerto, p, registro)

    @classmethod
    def _apagar(cls):
        if getattr(cls, "intermedio", None):
            cls.intermedio.parar()
        for p in cls.procesos:
            p.terminate()
            p.wait(timeout=10)
        shutil.rmtree(cls.dir, ignore_errors=True)

    @classmethod
    def _psql(cls, sql, ignorar=False):
        import psycopg
        if getattr(cls, "admin", None) is None or cls.admin.closed:
            cls.admin = psycopg.connect(cls.url_admin, autocommit=True)      # una sola para toda la clase: abrirla cuesta más que cada orden
            cls.addClassCleanup(cls.admin.close)
        try:
            with cls.admin.cursor() as cur:
                cur.execute(sql)
                return cur.fetchall() if cur.description else None
        except psycopg.Error:
            if not ignorar:
                raise

    def setUp(self):
        enlaces = {(base.T_PERSONAS, base.L_PERSONA_SESIONES, p): [s for q, s in ANTES if q == p] for p in (QUEDA, SOBRA)}
        corrida = f.Corrida(enlaces=enlaces, tablas={base.T_ASISTENCIAS: []})
        corrida.__enter__()
        self.addCleanup(corrida.__exit__, None, None, None)
        self.c = corrida
        # Las tablas de Sesiones, con la forma del banco de Sesiones (`ddl.sql`), menos las que ya puso la prueba de Personas (su ficha
        # y el enlace). Las que ya quedaron de la prueba anterior dan error y se dejan.
        for tabla in ("sesiones", "asistencias"):
            self._psql("DROP TABLE IF EXISTS %s.%s CASCADE" % (E, tabla))
        ddl = re.sub(r"--[^\n]*", "", (BANCO / "ddl.sql").read_text(encoding="utf-8"))
        for sql in ddl.split(";\n"):
            if sql.strip() and not re.search(r"SCHEMA|\.personas\b|_nc_m2m_sesiones_personas", sql):
                self._psql(sql, ignorar=True)
        for sql in self.sql_de_la_camara:                    # las columnas de asistencias salen de la migración del propio árbol
            self._psql(sql)
        self._psql("INSERT INTO %s.sesiones (id, estado) VALUES (%d, 'CONFIRMADA'), (%d, 'CANCELADA'), (%d, 'CONFIRMADA')"
                   % (E, S1, S2, BORRADA))
        self._psql("UPDATE %s.sesiones SET __nc_deleted = true WHERE id = %d" % (E, BORRADA))
        self._psql("INSERT INTO %s.asistencias (titulo, checkin_at, registrado_por, persona_id, sesion_id, personas_id, sesiones_id) "
                   "VALUES ('Prueba', '2026-10-01 10:00', 'Prueba', %d, %d, %d, %d)" % (E, SOBRA, S1, SOBRA, S1))
        # El rol de Personas: todo en el esquema, menos escribir el enlace persona↔sesión.
        for sql in ("GRANT USAGE ON SCHEMA %s TO %s" % (E, ROL),
                    "GRANT ALL ON ALL TABLES IN SCHEMA %s TO %s" % (E, ROL),
                    "GRANT ALL ON ALL SEQUENCES IN SCHEMA %s TO %s" % (E, ROL),
                    "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON %s._nc_m2m_sesiones_personas FROM %s" % (E, ROL)):
            self._psql(sql)
        base._pg_hilo.conn = None
        self.intermedio.modo, self.intermedio.pausa = "pasa", 0
        self.intermedio.enlaces[:] = []
        for p in (mock.patch.object(base, "SESIONES_BASE", self.intermedio.url),
                  mock.patch.object(base, "SESIONES_TOPE_SEG", ESPERA_DE_PERSONAS_S),
                  mock.patch.dict(os.environ, {"DATABASE_URL": self.url_rol})):
            p.start()
            self.addCleanup(p.stop)

    # --- ayudas ---

    def unir(self, clave="union-real-0001"):
        return personas_portal_escritura.responder(
            "unir", f.RUTA, (str(QUEDA),), json.dumps({"otra": SOBRA, "clave": clave, "resoluciones": {}}).encode(), f.QUIEN)

    def seguir(self):
        return personas_portal_escritura.responder("continuar", f.RUTA + "/continuar", (str(QUEDA),), b"{}", f.QUIEN)

    def deshacer(self):
        return personas_portal_escritura.responder("deshacer", f.RUTA + "/deshacer", (str(QUEDA),), b"{}", f.QUIEN)

    def puente(self):
        return [(int(a), int(b)) for a, b in self._psql(
            "SELECT personas_id, sesiones_id FROM %s._nc_m2m_sesiones_personas ORDER BY 1, 2" % E)]

    def asistencias(self):
        return [(int(a), int(b)) for a, b in self._psql(
            "SELECT persona_id, sesion_id FROM %s.asistencias WHERE NOT coalesce(__nc_deleted, false) ORDER BY 1, 2" % E)]

    def estados(self):
        return [u["estado"] for u in self.c.doble.tablas[f.T_U]]

    def apuntar(self, falla, codigo, datos):
        ruta = os.environ.get("PERSONAS_FALLAS")
        if ruta:
            with open(ruta, "a", encoding="utf-8") as o:
                o.write("%s | %s %s | enlace=%s | asistencias=%s | union=%s | texto: %s\n" % (
                    falla, codigo, "sin_confirmar" if datos.get("sin_confirmar") else datos.get("estado", ""), self.puente(),
                    self.asistencias(), self.estados(), datos.get("error", "")))

    def sin_dar_por_hecha(self, codigo, datos, estado="en_curso"):
        self.assertEqual((codigo, datos.get("ok"), datos.get("sin_confirmar")), (502, False, True), datos)
        self.assertEqual(self.estados(), [estado])

    def terminada(self, codigo, datos):
        self.assertEqual((codigo, datos.get("estado")), (200, "unida"), datos)
        self.assertEqual(self.puente(), DESPUES)
        self.assertEqual(self.asistencias(), [(QUEDA, S1)])

    # --- las pruebas ---

    def test_R1_unir_y_deshacer(self):
        codigo, datos = self.unir()
        self.terminada(codigo, datos)
        self.assertNotIn("sesiones_que_no_existen", datos)
        codigo, datos = self.deshacer()
        self.assertEqual((codigo, datos.get("estado")), (200, "deshecha"), datos)
        self.assertEqual(self.puente(), ANTES)
        self.assertEqual(self.asistencias(), [(SOBRA, S1)])
        self.assertEqual(self.intermedio.enlaces, ["pasa", "pasa"], "un solo pedido de enlaces al unir y otro al deshacer")

    def test_R2_personas_no_puede_escribir_el_enlace(self):
        import psycopg
        with psycopg.connect(self.url_rol, autocommit=True) as c, c.cursor() as cur:
            cur.execute("SELECT count(*) FROM %s._nc_m2m_sesiones_personas" % E)
            self.assertEqual(cur.fetchone()[0], len(ANTES))
            for sql in ("INSERT INTO %s._nc_m2m_sesiones_personas (personas_id, sesiones_id) VALUES (1, 1)" % E,
                        "DELETE FROM %s._nc_m2m_sesiones_personas" % E):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(sql)

    def test_R3_sesiones_que_ya_no_existen(self):
        for s in (BORRADA, NO_HAY):
            self._psql("INSERT INTO %s._nc_m2m_sesiones_personas (personas_id, sesiones_id) VALUES (%d, %d)" % (E, SOBRA, s))
        con_viejos = self.puente()
        codigo, datos = self.unir()
        self.assertEqual((codigo, datos.get("estado")), (200, "unida"), datos)
        self.assertEqual(datos.get("sesiones_que_no_existen"), [BORRADA, NO_HAY])
        self.assertEqual(datos["movido"]["sesiones"], 2)
        self.assertEqual(self.puente(), sorted(DESPUES + [(SOBRA, BORRADA), (SOBRA, NO_HAY)]), "el enlace viejo se queda donde estaba")
        self.apuntar("sesiones que no existen", codigo, datos)
        codigo, datos = self.deshacer()
        self.assertEqual((codigo, datos.get("estado")), (200, "deshecha"), datos)
        self.assertEqual(datos.get("sesiones_que_no_existen"), [BORRADA, NO_HAY])
        self.assertEqual(self.puente(), con_viejos)

    def test_R4_caida_a_mitad_y_seguir(self):
        self.intermedio.modo = "caida"
        codigo, datos = self.unir()
        self.apuntar("caida al ligar", codigo, datos)
        self.sin_dar_por_hecha(codigo, datos)
        self.assertEqual(self.puente(), SIN_S1)
        self.assertEqual(self.asistencias(), [(QUEDA, S1)], "la asistencia ya se había movido: la unión quedó a medias")
        self.intermedio.modo = "pasa"
        codigo, datos = self.seguir()
        self.terminada(codigo, datos)
        self.apuntar("caida: despues de Terminar la union", codigo, datos)

    def test_R5_cortada_despues_de_guardar(self):
        self.intermedio.modo = "corta_despues"
        codigo, datos = self.unir()
        self.apuntar("cortada despues de guardar", codigo, datos)
        self.sin_dar_por_hecha(codigo, datos)
        self.assertEqual(self.puente(), DESPUES, "Sesiones sí guardó")
        self.intermedio.modo = "pasa"
        self.terminada(*self.seguir())

    def test_R6_lenta(self):
        self.intermedio.modo, self.intermedio.pausa = "lenta", 2.5
        real = asistencias_sesiones.cambiar_enlaces

        def con_tope_corto(cambios):                         # corto solo para los enlaces: los demás pedidos no dependen de la carga
            with mock.patch.object(base, "SESIONES_TOPE_SEG", 1.5):
                return real(cambios)

        with mock.patch.object(asistencias_sesiones, "cambiar_enlaces", con_tope_corto):
            codigo, datos = self.unir()
        self.apuntar("lenta", codigo, datos)
        self.sin_dar_por_hecha(codigo, datos)
        for _ in range(600):                                 # el pedido que Personas dejó de esperar llega a Sesiones
            if self.puente() == DESPUES:
                break
            time.sleep(0.1)
        self.assertEqual(self.puente(), DESPUES)
        self.intermedio.modo = "pasa"
        self.terminada(*self.seguir())

    def test_R7_veinte_a_la_vez(self):
        salidas = []
        hilos = [threading.Thread(target=lambda: salidas.append(self.unir())) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual([c for c, _ in salidas], [200] * 20, [d for c, d in salidas if c != 200][:2])
        self.assertEqual(self.estados(), ["unida"])
        self.assertEqual(self.puente(), DESPUES)
        self.assertEqual(self.asistencias(), [(QUEDA, S1)])
        self.apuntar("20 veces a la vez", *salidas[0])
        # Y el mismo pedido de enlaces 20 veces a la vez, sin el candado de la unión. Sesiones corta conexiones cuando le llegan de golpe
        # (su cola de escucha es de 5): el que se queda sin respuesta repite, como dice el contrato.
        errores, cortados = [], []

        def ligar():
            for _ in range(30):
                try:
                    asistencias_sesiones.cambiar_enlaces([("ligar", SOBRA, S1), ("desligar", QUEDA, S1)])
                    return
                except asistencias_sesiones.SesionesNoContesto:
                    cortados.append(1)
                    time.sleep(0.1)
                except asistencias_sesiones.SesionesRechazo as e:
                    if e.codigo != 503:
                        errores.append(str(e.codigo))
                        return
                    cortados.append(str((e.cuerpo or {}).get("error"))[:200])
                    time.sleep(0.1)
                except Exception as e:  # noqa: BLE001
                    errores.append(type(e).__name__)
                    return
            errores.append("nunca contestó")
        hilos = [threading.Thread(target=ligar) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(errores, [])
        self.assertEqual(self.puente(), [(QUEDA, S2), (SOBRA, S1)])
        if os.environ.get("PERSONAS_FALLAS"):
            with open(os.environ["PERSONAS_FALLAS"], "a", encoding="utf-8") as o:
                o.write("20 pedidos de enlaces a la vez | todos 200 al repetir | respuestas sin 200 antes de eso: %s | enlace=%s\n"
                        % (sorted(set(map(str, cortados)))[:3], self.puente()))

    def test_R8_sesiones_sin_la_puerta(self):
        self.intermedio.modo = "sin_puerta"
        codigo, datos = self.unir()
        self.apuntar("Sesiones sin la puerta", codigo, datos)
        self.sin_dar_por_hecha(codigo, datos)
        self.assertEqual(self.puente(), SIN_S1)

    def test_R9_deshacer_con_sesiones_caida(self):
        self.terminada(*self.unir())
        self.intermedio.modo = "caida"
        codigo, datos = self.deshacer()
        self.apuntar("deshacer con Sesiones caida", codigo, datos)
        self.sin_dar_por_hecha(codigo, datos, estado="deshaciendo")
        self.assertEqual(self.puente(), [(QUEDA, S2)], "el de S1 lo quitó Sesiones al borrar la asistencia de la que quedó")
        self.intermedio.modo = "pasa"
        codigo, datos = self.deshacer()
        self.assertEqual((codigo, datos.get("estado")), (200, "deshecha"), datos)
        self.assertEqual(self.puente(), ANTES)


if __name__ == "__main__":
    unittest.main()
