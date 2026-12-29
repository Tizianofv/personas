# -*- coding: utf-8 -*-
"""Las PANTALLAS de Personas, pieza 1 (`personas_pagina.py`, `pagina/`): la entrada por pase, la lista y la ficha (ver y cambiar).

Camino real: el servidor de Personas corre como proceso aparte (`servidor.py`) contra el doble de NocoDB que escribe
(`tests/doble_escrituras.py`) y contra un SESIONES FALSO que imita el canje del boleto (`POST /api/pase/canjear`: 200 con JSON o 404
`{"error": "no"}`, el contrato que fija `registro/server.py` `canjear_pase` y que Mercadeo y Finanzas ya usan). Todo por HTTP, con la
cookie que el programa pone al canjear: nada de la cookie se arma a mano salvo en las pruebas de firma y de vencimiento.

  E1  boleto bueno: 302 a `/personas` con la cookie `personas_sesion` (HttpOnly, SameSite=Lax); con ella abren `/`, `/personas` y
      `/personas/<id>` (200, sin guardar en caché); el HTML no lleva datos de nadie.
  E2  boleto que no sirve (desconocido, ya usado, vacío, sin `c`, Sesiones caído): 401 y SIN cookie. Boleto sin el permiso: 403 y SIN cookie.
  E3  sin cookie, con cookie de firma ajena o con cookie rota: la página manda a la entrada (302) o, sin su dirección, da 401 con el aviso y `/ui/api` da 401, con cero
      pedidos a NocoDB. La llave del portal NO abre `/ui/api` y la cookie NO abre las rutas del portal (`/api/portal-personas`).
  (El corte al momento, con `/api/pase/vigente`, está en `test_corte.py`; el Sesiones falso de aquí también lo contesta.)
  E4  sin las dos variables: 503 en la entrada y en la página; con la de la llave de sesión vacía, también en `/ui/api`.
  E5  (en proceso) la cookie vencida y la que no trae el permiso no valen; el nombre de la firma pierde el «·».
  L1  la lista y la ficha por `/ui/api` dan EXACTAMENTE lo que da el portal con su llave (`/api/portal-personas`), y la lista respeta
      búsqueda, orden y columna (400 con lo mismo que el portal ante `col` mala).
  L2  lo que las pantallas pueden pedir es lo de la pieza (lista, ficha, editar; desde la pieza 2, unir, borrar, devolver y Borradas,
      en `test_pantallas_p2.py`) y NADA MÁS: cada ruta de las tablas del portal
      (lecturas y escrituras, sacadas de `servidor.PORTAL_LECTURA` y `PORTAL_ESCRITURA`) que no sea de la pieza da 404 bajo `/ui/api`, y
      ninguna escritura llega a NocoDB. Los nombres permitidos existen en las tablas.
  C1  cambiar: con cookie y cabecera `X-Personas-Ui`, un cambio se guarda (200 `guardado`, el doble recibe el PATCH) y la ficha releída trae el valor.
  C2  sin la cabecera `X-Personas-Ui`: 403 y cero escrituras. Cookie sin nombre: 403 y cero escrituras. Sin cookie: 401, cero escrituras.
      Cuerpo de más de un millón de bytes: 413 sin escribir. El mismo `clave_envio` dos veces escribe una vez.
  C3  la persona que firma sale de la cookie: lo que viaja en `quien` del cuerpo no cambia nada (no hay otra entrada).
  W1  el JS de la pantalla: no usa `innerHTML` ni `eval`, y solo llama a `/ui/api/portal-personas`.

Lo que NO ve (declarado): el JS no se ejecuta aquí (esta máquina no tiene node); se mira en un navegador en `fichas-ui/` del scratchpad. La
fuente de las fichas es el doble (nombres inventados). Que Sesiones emita de verdad el boleto `personas` no se prueba: es de Sesiones.
"""
import http.client
import http.server
import json
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba
import doble_duenos  # noqa: E402
import doble_escrituras  # noqa: E402
import doble_nocodb  # noqa: E402
import doble_sesiones  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import personas_pagina  # noqa: E402
import servidor  # noqa: E402

LLAVE_SESION = "llave-de-sesion-de-prueba-personas"
LLAVE_CANJE = "llave-de-canje-de-prueba-personas"
BOLETO_BUENO = "boleto-bueno-0001"
BOLETO_SIN_NOMBRE = "boleto-sin-nombre-0002"
BOLETO_OTRO_MODULO = "boleto-otro-modulo-0003"
NOMBRE = "Ana · Pérez"           # con el separador `·`, que la firma neutraliza


class SesionesFalso:
    """El canje de Sesiones: cada boleto vale una vez (se borra al leerlo, sirva o no), como `Boletos.canjear`."""
    def __init__(self):
        self.boletos = {
            BOLETO_BUENO: {"nivel": "total", "chat": 1, "tecnico_id": 7, "nombre": NOMBRE, "permisos": ["personas", "borrar_fichas", "otra_cosa"]},
            BOLETO_SIN_NOMBRE: {"nivel": "total", "chat": 1, "tecnico_id": 8, "permisos": ["personas"]},
            BOLETO_OTRO_MODULO: {"nivel": "total", "chat": 1, "tecnico_id": 9, "nombre": "Sin Personas", "permisos": ["mercadeo"]},
        }
        self.canjes = 0
        self.cuerpos_de_canje = []
        # `/api/pase/vigente`, como `credenciales_servicio.pase_vigente`: lo que hoy daría el canje de cada persona, su marca de cierre,
        # y cómo contesta (`modo`: "" bien; "503", "404", "basura", "colgado", "cortado").
        self.hoy = {}              # tecnico_id -> lo que dio su último canje; una prueba lo cambia o lo borra (persona de baja)
        self.marcas = {}           # tecnico_id -> marca del último cierre de sus sesiones
        self.vigentes = []         # los pedidos que llegaron
        self.modo = ""
        self.demora = 0
        self.soltar = threading.Event()
        self.barra = None          # a dónde reenviar `POST /barra` (`tests/test_barra.py`); sin ello, 404: la barra sale sin lista
        dueno = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                if self.path == "/barra":          # la barra de arriba de las pantallas: no es un canje
                    largo = int(self.headers.get("Content-Length") or 0)
                    cuerpo = self.rfile.read(largo)
                    codigo, datos = 404, b"{}"
                    if dueno.barra:
                        pedido = urllib.request.Request(dueno.barra + "/barra", data=cuerpo, method="POST",
                                                        headers={"X-Credenciales-Llave": self.headers.get("X-Credenciales-Llave") or ""})
                        try:
                            with urllib.request.urlopen(pedido, timeout=10) as r:
                                codigo, datos = r.status, r.read()
                        except urllib.error.HTTPError as e:
                            codigo, datos = e.code, e.read()
                        except OSError:
                            return
                    self.send_response(codigo)
                    self.send_header("Content-Length", str(len(datos)))
                    self.end_headers()
                    try:
                        self.wfile.write(datos)
                    except OSError:
                        pass
                    return
                if self.path == "/api/pase/vigente":
                    return self._vigente()
                dueno.canjes += 1
                largo = int(self.headers.get("Content-Length") or 0)
                try:
                    pedido = json.loads(self.rfile.read(largo))
                    codigo = pedido.get("codigo")
                except ValueError:
                    pedido, codigo = None, None
                dueno.cuerpos_de_canje.append(pedido)
                if self.headers.get("X-Credenciales-Llave") != LLAVE_CANJE:      # el canje exige la llave de servicio, antes de leer el boleto
                    datos = json.dumps({"error": "no_autorizado"}).encode()
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(datos)))
                    self.end_headers()
                    self.wfile.write(datos)
                    return
                b = dueno.boletos.pop(codigo, None) if isinstance(codigo, str) else None
                if b is not None and "tecnico_id" in b:
                    dueno.hoy[b["tecnico_id"]] = dict(b)
                    if pedido.get("corte") is True:
                        b = dict(b, corte=dueno.marcas.get(b["tecnico_id"], 0))
                datos = json.dumps(b if b is not None else {"error": "no"}).encode()
                self.send_response(200 if b is not None else 404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

        def vigente(self):
            largo = int(self.headers.get("Content-Length") or 0)
            pedido = json.loads(self.rfile.read(largo))
            llave = self.headers.get("X-Credenciales-Llave")
            dueno.vigentes.append(pedido)
            if dueno.demora:
                dueno.soltar.wait(dueno.demora)
            if dueno.modo == "cortado":
                self.close_connection = True
                return
            if dueno.modo == "colgado":
                dueno.soltar.wait(30)
                self.close_connection = True
                return
            tid, corte = pedido.get("persona"), pedido.get("corte")
            if llave != LLAVE_CANJE:
                codigo, salida = 401, {"error": "no_autorizado"}
            elif dueno.modo in ("503", "404"):
                codigo, salida = int(dueno.modo), {"error": "no"}
            elif tid not in dueno.hoy:
                codigo, salida = 200, {"vigente": False, "motivo": "sin_acceso"}
            elif dueno.marcas.get(tid, 0) > corte:
                codigo, salida = 200, {"vigente": False, "motivo": "cerrada"}
            else:
                codigo, salida = 200, dict(dueno.hoy[tid], vigente=True, corte=dueno.marcas.get(tid, 0))
            datos = b"<html>" if dueno.modo == "basura" else json.dumps(salida).encode()
            self.send_response(codigo)
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            try:
                self.wfile.write(datos)
            except OSError:
                pass

        H._vigente = vigente
        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.servidor.server_address[1]
        threading.Thread(target=self.servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()

    def parar(self):
        self.soltar.set()
        self.servidor.shutdown()
        self.servidor.server_close()


def _libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SinRedirigir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_ABRIDOR = urllib.request.build_opener(SinRedirigir)


def pedir(puerto, metodo, ruta, cuerpo=None, cabeceras=None, crudo=None):
    """(código, cabeceras, cuerpo en bytes). No sigue redirecciones."""
    datos = crudo if crudo is not None else (None if cuerpo is None else json.dumps(cuerpo).encode("utf-8"))
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=datos, method=metodo, headers=cabeceras or {})
    try:
        with _ABRIDOR.open(req, timeout=60) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def json_de(bruto):
    try:
        return json.loads(bruto.decode("utf-8"))
    except ValueError:
        return None


class Mundo:
    """Un servidor de Personas, un doble de NocoDB que escribe y un Sesiones falso."""
    def __init__(self, entorno_extra=None, con_sesiones=True, doble_kwargs=None, plazos=None):
        self.doble = doble_escrituras.DobleEscrituras(**(doble_kwargs or {}))     # `doble_kwargs`: p. ej. {"union": True} (pieza 3c)
        url_doble = self.doble.arrancar()
        self.sesiones = SesionesFalso()
        # Las asistencias son de Sesiones (P6): su doble guarda en la lista que el doble de NocoDB usa para `asistencias`.
        self.doble.tablas.setdefault(doble_sesiones.T_ASISTENCIAS, [])
        self.sesiones_asistencias = doble_sesiones.DobleSesiones(self.doble.tablas[doble_sesiones.T_ASISTENCIAS], self._anotar_asistencias)
        url_sesiones_asistencias = self.sesiones_asistencias.arrancar()
        # Los dueños (P7): sesiones y envíos de Mercadeo (`revisar_borrado`) salen de sus rutas. Van en el mismo servidor que las asistencias
        # (el doble de Sesiones reenvía `/api/servicio/…` a los dueños), y comparten las tablas del doble de NocoDB por referencia.
        self.doble.tablas.setdefault(doble_nocodb.T_SESIONES, [])
        self.doble.tablas.setdefault(doble_nocodb.T_MERCADEO_ENVIOS, [])
        self.duenos = doble_duenos.DobleDuenos(self.doble.tablas[doble_nocodb.T_SESIONES], self.doble.tablas[doble_nocodb.T_MERCADEO_ENVIOS],
                                               asistencias=self.doble.tablas[doble_sesiones.T_ASISTENCIAS],
                                               llave_sesiones=doble_sesiones.LLAVE_LECTURA)
        self.sesiones_asistencias.duenos = self.duenos
        self.puerto = _libre()
        entorno = dict(esc.ENTORNO_MINIMO)
        entorno.update(esc.ENTORNO_BASE)
        entorno.update({"HOST": "127.0.0.1", "PORT": str(self.puerto), "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba",
                        "APP_PIN": "pin-de-prueba", "PYTHONUNBUFFERED": "1", "CREDENCIALES_CANJE_URL": self.sesiones.url if con_sesiones else "",
                        "CREDENCIALES_LLAVE_SERVICIO": LLAVE_CANJE, "PERSONAS_LLAVE_SESION": LLAVE_SESION,
                        "SESIONES_BASE": url_sesiones_asistencias, "PERSONAS_LECTURA_LLAVE": doble_sesiones.LLAVE_LECTURA,
                        "MERCADEO_URL": url_sesiones_asistencias, "MERCADEO_ENVIOS_PERSONAS_LLAVE": doble_duenos.LLAVE_MERCADEO,
                        "NOCODB_T_MERCADEO_ENVIOS": doble_nocodb.T_MERCADEO_ENVIOS,
                        "PERSONAS_REGISTRO_ESCRITURA_LLAVE": doble_sesiones.LLAVE_ESCRITURA})
        entorno.update(entorno_extra or {})
        self.registro = tempfile.TemporaryFile()           # lo que el servidor imprime (`[PORTAL-PERSONA-EDITADA] … quien=…`)
        entorno = doble_nocodb.anadir_tablas_vacias(entorno)
        entorno = pg_prueba.con_url(entorno)
        entorno, comando = doble_nocodb.con_esquema_del_doble(entorno, doble_nocodb.comando_servidor(entorno))
        if plazos:          # `test_corte.py`: los plazos de `vigencia_pase` cambiados en el proceso del programa, antes de arrancarlo
            comando = [comando[0], "-B", "-c", "import runpy, sys\nsys.path.insert(0, %r)\nimport vigencia_pase\n"
                       "vars(vigencia_pase).update(%r)\nsys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
                       % (str(RAIZ), dict(plazos))] + comando[2:]
        self.proceso = subprocess.Popen(comando, cwd=str(RAIZ), env=entorno,
                                        stdin=subprocess.DEVNULL, stdout=self.registro, stderr=subprocess.DEVNULL)
        for _ in range(1000):
            if self.proceso.poll() is not None:
                raise RuntimeError("el servidor se cerró al arrancar")
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/healthz" % self.puerto, timeout=5).close()
                return
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("el servidor no levantó")

    def _anotar_asistencias(self, metodo, ruta, cuerpo, codigo):
        """Una escritura de asistencias de Sesiones, en la forma de NocoDB que lee `_escrituras` (así las pruebas la cuentan igual)."""
        self.doble.pedidos.append({"metodo": metodo, "ruta": "/api/v2/tables/%s/records" % doble_sesiones.T_ASISTENCIAS, "query": {},
                                   "cuerpo": cuerpo, "origen": "sesiones", "codigo": codigo})

    def salida(self):
        self.registro.flush()
        self.registro.seek(0)
        return self.registro.read().decode("utf-8", "replace")

    def cerrar(self):
        if self.proceso.poll() is None:
            self.proceso.terminate()
            self.proceso.wait(timeout=10)
        self.registro.close()
        self.doble.parar()
        self.sesiones.parar()
        self.sesiones_asistencias.parar()
        self.duenos.stop()

    def entrar(self, boleto):
        """Entra de verdad por `/entrar-personas` y devuelve la cabecera `Cookie` lista, o None si no hubo cookie."""
        codigo, cab, _ = pedir(self.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + urllib.parse.quote(boleto))
        if codigo != 302:
            return None
        return cab["Set-Cookie"].split(";")[0]

    def pedir(self, metodo, ruta, cookie=None, cuerpo=None, cabeceras=None, crudo=None, ui=False):
        h = dict(cabeceras or {})
        if cookie:
            h["Cookie"] = cookie
        if ui:
            h["X-Personas-Ui"] = "1"
        if cuerpo is not None or crudo is not None:
            h.setdefault("Content-Type", "application/json")
        return pedir(self.puerto, metodo, ruta, cuerpo, h, crudo)

    def sin_tocar_nocodb(self):
        return not self.doble.pedidos and not self.doble.errores


class PruebaConMundo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = Mundo()
        cls.cookie = cls.m.entrar(BOLETO_BUENO)
        cls.cookie_sin_nombre = cls.m.entrar(BOLETO_SIN_NOMBRE)

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def setUp(self):
        self.m.doble.pedidos.clear()
        self.m.doble.errores.clear()


class Entrada(unittest.TestCase):
    def test_e1_boleto_bueno_da_cookie_y_abre_las_paginas(self):
        m = Mundo()
        try:
            codigo, cab, _ = pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + BOLETO_BUENO)
            self.assertEqual(codigo, 302)
            self.assertEqual(cab["Location"], "/personas?de_entrada=1")
            sc = cab["Set-Cookie"]
            self.assertTrue(sc.startswith("personas_sesion="))
            self.assertIn("HttpOnly", sc)
            self.assertIn("SameSite=Lax", sc)
            self.assertNotIn("Pérez", sc)                 # el nombre va firmado dentro, no en claro (queda en base64)
            cookie = sc.split(";")[0]
            for ruta in ("/", "/personas", "/personas/2"):
                c, cab2, cuerpo = m.pedir("GET", ruta, cookie)
                self.assertEqual(c, 200, ruta)
                self.assertIn("text/html", cab2["Content-Type"])
                self.assertEqual(cab2["Cache-Control"], "no-store")
                self.assertIn(b'<main id="raiz"', cuerpo)
                self.assertNotIn(b"Persona de prueba", cuerpo)       # el armazón no lleva datos de nadie
            # La ruta de la ficha pide un número, y nada más.
            for mala in ("/personas/abc", "/personas/", "/personas/2/x", "/personas/1234567890"):
                self.assertEqual(m.pedir("GET", mala, cookie)[0], 404, mala)
            self.assertTrue(m.sin_tocar_nocodb())          # servir una página no toca NocoDB
        finally:
            m.cerrar()

    def test_e2_boleto_que_no_sirve_no_da_cookie(self):
        m = Mundo()
        try:
            self.assertIsNotNone(m.entrar(BOLETO_BUENO))
            casos = [BOLETO_BUENO, "no-existe", "", "x" * 5000]           # el primero ya se usó
            for boleto in casos:
                codigo, cab, _ = pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + urllib.parse.quote(boleto))
                self.assertEqual(codigo, 401, boleto[:20])
                self.assertIsNone(cab.get("Set-Cookie"))
            codigo, cab, _ = pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA)
            self.assertEqual((codigo, cab.get("Set-Cookie")), (401, None))
            # Un boleto bueno de OTRO módulo: 403, sin cookie.
            codigo, cab, _ = pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + BOLETO_OTRO_MODULO)
            self.assertEqual((codigo, cab.get("Set-Cookie")), (403, None))
        finally:
            m.cerrar()

    def test_e2b_sesiones_caido_no_da_cookie(self):
        m = Mundo()
        try:
            m.sesiones.parar()
            codigo, cab, _ = pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + BOLETO_BUENO)
            self.assertEqual((codigo, cab.get("Set-Cookie")), (401, None))
        finally:
            m.doble.parar()
            m.proceso.terminate()
            m.proceso.wait(timeout=10)
            m.registro.close()

    def test_e4_sin_configurar_da_503(self):
        for extra, con_sesiones in (({"PERSONAS_LLAVE_SESION": ""}, True), ({}, False), ({"CREDENCIALES_LLAVE_SERVICIO": ""}, True)):
            m = Mundo(extra, con_sesiones)
            try:
                self.assertEqual(pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + BOLETO_BUENO)[0], 503)
                if "PERSONAS_LLAVE_SESION" not in extra:
                    continue
                self.assertEqual(pedir(m.puerto, "GET", "/personas")[0], 503)
                self.assertEqual(pedir(m.puerto, "GET", "/ui/api/portal-personas")[0], 503)
                self.assertEqual(pedir(m.puerto, "POST", "/ui/api/portal-personas/2/editar", {"cambios": {}})[0], 503)
                self.assertTrue(m.sin_tocar_nocodb())
            finally:
                m.cerrar()


    def test_la_variable_vieja_de_Sesiones_no_da_entrada(self):
        m = Mundo({"CREDENCIALES_CANJE_URL": "", "SESIONES_CANJE_URL": "http://127.0.0.1:9"}, True)
        try:
            self.assertEqual(pedir(m.puerto, "GET", personas_pagina.RUTA_ENTRADA + "?c=" + BOLETO_BUENO)[0], 503)
            self.assertEqual(m.sesiones.canjes, 0)
        finally:
            m.cerrar()


class Puertas(PruebaConMundo):
    def test_e3_sin_cookie_o_con_cookie_mala_no_pasa_nada(self):
        buena = self.cookie.split("=", 1)[1]
        payload, _, firma = buena.rpartition(".")
        ajena = personas_pagina.emitir_cookie({"permisos": ["personas"], "nombre": "Intruso"}, "otra-llave")
        malas = {"sin cookie": None, "firma ajena": "personas_sesion=" + ajena, "cookie rota": "personas_sesion=abc",
                 "firma cambiada": "personas_sesion=" + payload + "." + firma[:-1] + ("0" if firma[-1] != "0" else "1"),
                 "otro nombre": "otra_cookie=" + buena}
        paginas = [re.sub(r"\([^)]*\)", "2", patron) for patron in personas_pagina.RUTAS_DE_PAGINA]
        self.assertGreaterEqual(len(paginas), 5, paginas)
        for nombre, cookie in malas.items():
            for ruta in ["/"] + paginas:
                c, _, cuerpo = self.m.pedir("GET", ruta, cookie)
                self.assertEqual(c, 401, nombre + ruta)
                self.assertNotIn(b"Persona de prueba", cuerpo)
            for ruta in ("/ui/api/portal-personas", "/ui/api/portal-personas/2"):
                self.assertEqual(self.m.pedir("GET", ruta, cookie)[0], 401, nombre + ruta)
            self.assertEqual(self.m.pedir("POST", "/ui/api/portal-personas/2/editar", cookie, {"cambios": {"nombre": "X"}}, ui=True)[0], 401, nombre)
        self.assertTrue(self.m.sin_tocar_nocodb(), self.m.doble.pedidos)

    def test_e3b_la_llave_del_portal_no_abre_ui_y_la_cookie_no_abre_el_portal(self):
        cab = {esc.CABECERA_LLAVE: esc.VALORES["portal"], esc.CABECERA_QUIEN: "Ana", esc.CABECERA_TIPO: "A"}
        self.assertEqual(self.m.pedir("GET", "/ui/api/portal-personas", None, cabeceras=cab)[0], 401)
        self.assertEqual(self.m.pedir("GET", "/api/portal-personas", self.cookie)[0], 401)
        self.assertEqual(self.m.pedir("GET", "/api/portal-personas/2", self.cookie)[0], 401)
        self.assertEqual(self.m.pedir("POST", "/api/portal-personas/2/editar", self.cookie, {"cambios": {}}, ui=True)[0], 401)
        self.assertTrue(self.m.sin_tocar_nocodb())

    def test_la_pagina_sin_cookie_manda_a_sesiones(self):
        m = Mundo({"RAILWAY_SERVICE_CREDENCIALES_URL": "credenciales.prueba.invalid"})
        self.addCleanup(m.cerrar)
        c, cab, _ = m.pedir("GET", "/personas")
        self.assertEqual((c, cab["Location"]), (302, "https://credenciales.prueba.invalid/entrar-personas"))  # la pública


class Lectura(PruebaConMundo):
    def _portal(self, ruta):
        cab = {esc.CABECERA_LLAVE: esc.VALORES["portal"], esc.CABECERA_QUIEN: "Ana", esc.CABECERA_TIPO: "A"}
        c, _, cuerpo = self.m.pedir("GET", ruta, None, cabeceras=cab)
        return c, json_de(cuerpo)

    def test_l1_lo_que_dan_las_pantallas_es_lo_del_portal(self):
        rutas = ["", "?q=prueba&orden=desc&col=nombre", "?col=credito&orden=asc", "?q=zzzz", "?col=mala", "?orden=raro", "?desde=-1", "/1", "/2", "/9999", "/2?q=x"]
        for r in rutas:
            ui = self.m.pedir("GET", "/ui/api/portal-personas" + r, self.cookie)
            self.assertEqual((ui[0], json_de(ui[2])), self._portal("/api/portal-personas" + r), r)
        c, d = self._portal("/api/portal-personas")
        self.assertEqual(c, 200)
        self.assertGreaterEqual(len(d["filas"]), 2)           # que no sea una comparación de dos vacíos
        c, f = self._portal("/api/portal-personas/2")
        self.assertEqual((c, f["nombre"]), (200, "Persona de prueba 2"))

    def test_l2_las_pantallas_piden_solo_lo_de_la_pieza(self):
        # El alcance de las piezas 1 y 2, dicho a mano (si cambia, se cambia aquí a propósito).
        self.assertEqual(sorted(personas_pagina.UI_LECTURAS), ["borradas", "borrar_revisar", "cuadro", "ficha", "lista", "nueva", "por_resolver", "unir_revisar"])   # pieza 3: + nueva, por_resolver; pieza 3c: + cuadro
        self.assertEqual(sorted(personas_pagina.UI_ESCRITURAS), ["borrar", "continuar", "crear", "deshacer", "devolver", "editar", "permiso", "reabrir", "resolver", "unir"])   # pieza 3: + crear, resolver, reabrir; pieza 4a: + permiso (Mercadeo)
        nombres_l = {v[0] for v in servidor.PORTAL_LECTURA.values()}
        nombres_e = {v[0] for v in servidor.PORTAL_ESCRITURA.values()}
        self.assertTrue(set(personas_pagina.UI_LECTURAS) <= nombres_l)
        self.assertTrue(set(personas_pagina.UI_ESCRITURAS) <= nombres_e)
        for patron, (nombre, tipo, _) in servidor.PORTAL_LECTURA.items():
            if nombre in personas_pagina.UI_LECTURAS:
                continue
            # La ruta de cada lectura que no es de la pieza, armada desde su patrón (las `\d` con un 2).
            ruta = patron.replace(r"(\d{1,9})", "2")
            c = self.m.pedir("GET", "/ui" + ruta, self.cookie)[0]
            self.assertEqual(c, 404, "lectura " + nombre + " " + ruta)
        for patron, (nombre, tipo, _) in servidor.PORTAL_ESCRITURA.items():
            if nombre in personas_pagina.UI_ESCRITURAS:
                continue
            ruta = patron.replace(r"(\d{1,9})", "2")
            c = self.m.pedir("POST", "/ui" + ruta, self.cookie, {"cambios": {"nombre": "No debería"}}, ui=True)[0]
            self.assertEqual(c, 404, "escritura " + nombre + " " + ruta)
        self.assertEqual(self.m.pedir("PATCH", "/ui/api/personas/2", self.cookie, {"nombre": "x"}, ui=True)[0], 404)
        self.assertEqual([p for p in self.m.doble.pedidos if p["metodo"] != "GET"], [])
        self.assertEqual(self.m.doble.errores, [])

    def test_la_lista_sin_la_cookie_no_lee_nada(self):
        self.assertEqual(self.m.pedir("GET", "/ui/api/portal-personas")[0], 401)
        self.assertEqual(self.m.doble.pedidos, [])


class Cambiar(PruebaConMundo):
    CUERPO = {"id": 2, "base": {"instagram": ""}, "cambios": {"instagram": "ig_prueba_pantalla"}}

    def _patches(self):
        return [p for p in self.m.doble.pedidos if p["metodo"] != "GET"]

    def test_c1_cambiar_guarda_y_la_ficha_lo_trae(self):
        c, _, cuerpo = self.m.pedir("POST", "/ui/api/portal-personas/2/editar", self.cookie, dict(self.CUERPO, clave_envio="pantalla-1"), ui=True)
        d = json_de(cuerpo)
        self.assertEqual((c, d.get("estado")), (200, "guardado"), d)
        self.assertEqual(len(self._patches()), 1)
        self.assertEqual(self._patches()[0]["metodo"], "PATCH")
        ig = [x["valor"] for g in d["ficha"]["grupos"] for x in g["campos"] if x["llave"] == "instagram"]
        self.assertEqual(ig, ["ig_prueba_pantalla"])
        c, _, cuerpo = self.m.pedir("GET", "/ui/api/portal-personas/2", self.cookie)
        self.assertEqual([x["valor"] for g in json_de(cuerpo)["grupos"] for x in g["campos"] if x["llave"] == "instagram"], ["ig_prueba_pantalla"])

    def test_c2_las_puertas_de_escribir(self):
        ruta = "/ui/api/portal-personas/2/editar"
        cuerpo = dict(self.CUERPO, cambios={"instagram": "no_debe_quedar"})
        self.assertEqual(self.m.pedir("POST", ruta, self.cookie, cuerpo)[0], 403)                     # sin la cabecera de la pantalla
        self.assertEqual(self.m.pedir("POST", ruta, self.cookie, cuerpo, cabeceras={"X-Personas-Ui": "0"})[0], 403)
        self.assertEqual(self.m.pedir("POST", ruta, self.cookie_sin_nombre, cuerpo, ui=True)[0], 403)  # cookie sin nombre: sin firma no se escribe
        self.assertEqual(self.m.pedir("POST", ruta, None, cuerpo, ui=True)[0], 401)
        # Un cuerpo de más de un millón de bytes: se anuncia en `Content-Length` y no se manda (el servidor contesta sin leerlo).
        con = http.client.HTTPConnection("127.0.0.1", self.m.puerto, timeout=30)
        con.putrequest("POST", ruta)
        for k, v in (("Cookie", self.cookie), ("X-Personas-Ui", "1"), ("Content-Type", "application/json"), ("Content-Length", "1000001")):
            con.putheader(k, v)
        con.endheaders()
        self.assertEqual(con.getresponse().status, 413)
        con.close()
        self.assertEqual(self._patches(), [])
        # La cookie sin nombre SÍ puede ver.
        self.assertEqual(self.m.pedir("GET", "/ui/api/portal-personas/2", self.cookie_sin_nombre)[0], 200)

    def test_c2b_el_mismo_envio_escribe_una_vez(self):
        cuerpo = {"id": 1, "base": {"instagram": ""}, "cambios": {"instagram": "una_sola_vez"}, "clave_envio": "pantalla-misma"}
        r1 = self.m.pedir("POST", "/ui/api/portal-personas/1/editar", self.cookie, cuerpo, ui=True)
        r2 = self.m.pedir("POST", "/ui/api/portal-personas/1/editar", self.cookie, cuerpo, ui=True)
        self.assertEqual((r1[0], r2[0]), (200, 200))
        self.assertTrue(json_de(r2[2]).get("ya_guardado"))
        self.assertEqual(len(self._patches()), 1)

    def test_c3_el_quien_del_cuerpo_no_se_lee(self):
        # `editar` deja `quien=` en su línea de registro: es el de la cookie (con el `·` neutralizado), nunca el del cuerpo.
        actual = [x["valor"] for g in json_de(self.m.pedir("GET", "/ui/api/portal-personas/2", self.cookie)[2])["grupos"] for x in g["campos"] if x["llave"] == "instagram"][0]
        base = dict(self.CUERPO, id=2, base={"instagram": actual or ""}, cambios={"instagram": "con_quien"})
        c, _, r = self.m.pedir("POST", "/ui/api/portal-personas/2/editar", self.cookie, dict(base, quien="Otro Nombre"), ui=True)
        self.assertEqual((c, json_de(r).get("estado")), (200, "guardado"))
        self.assertNotIn("Otro Nombre", json.dumps(self._patches()))
        linea = [x for x in self.m.salida().splitlines() if x.startswith("[PORTAL-PERSONA-EDITADA]")][-1]
        self.assertIn("quien=Ana Pérez ", linea)
        self.assertNotIn("Otro Nombre", self.m.salida())


class Cookie(unittest.TestCase):
    def test_e5_vencida_y_sin_permiso_no_valen(self):
        llave = "llave-x"
        v = personas_pagina.emitir_cookie({"permisos": ["personas"], "nombre": "A"}, llave, ahora=1000.0)
        self.assertIsNotNone(personas_pagina.leer_cookie(v, llave, ahora=1000.0 + personas_pagina.VIDA_COOKIE_S - 1))
        self.assertIsNone(personas_pagina.leer_cookie(v, llave, ahora=1000.0 + personas_pagina.VIDA_COOKIE_S))
        self.assertIsNone(personas_pagina.leer_cookie(v, llave, ahora=1000.0 + personas_pagina.VIDA_COOKIE_S + 5))
        sin = personas_pagina.emitir_cookie({"permisos": ["mercadeo"], "nombre": "A"}, llave, ahora=1000.0)
        self.assertIsNone(personas_pagina.leer_cookie(sin, llave, ahora=1001.0))
        vacia = personas_pagina.emitir_cookie({"nombre": "A"}, llave, ahora=1000.0)
        self.assertIsNone(personas_pagina.leer_cookie(vacia, llave, ahora=1001.0))
        self.assertIsNone(personas_pagina.leer_cookie(v, "", ahora=1001.0))             # sin llave no hay con qué verificar
        self.assertIsNone(personas_pagina.leer_cookie(v, "otra", ahora=1001.0))
        for basura in (None, "", ".", "a.b", "e30.zz"):
            self.assertIsNone(personas_pagina.leer_cookie(basura, llave, ahora=1001.0))

    def test_e5b_la_firma_pierde_el_separador(self):
        self.assertEqual(personas_pagina._firma_limpia("Ana · Confirmado por Rosi"), "Ana Confirmado por Rosi")
        self.assertEqual(personas_pagina._firma_limpia("  A\n B  "), "A B")
        self.assertEqual(len(personas_pagina._firma_limpia("x" * 200)), 80)
        self.assertEqual(personas_pagina._firma_limpia(None), "")

    def test_el_nombre_de_la_cookie_sale_del_canje_y_los_permisos_se_filtran(self):
        m = Mundo()
        try:
            cookie = m.entrar(BOLETO_BUENO)
            datos = personas_pagina.leer_cookie(cookie.split("=", 1)[1], LLAVE_SESION)
            self.assertEqual(datos["nombre"], "Ana Pérez")
            self.assertEqual(datos["permisos"], ["personas", "borrar_fichas"])           # «otra_cosa» no pasa a la cookie
            self.assertEqual(datos["tecnico_id"], 7)
        finally:
            m.cerrar()


class Pagina(unittest.TestCase):
    JS = (RAIZ / "pagina" / "personas.js").read_text(encoding="utf-8")

    def test_w1_el_js_no_interpreta_html_ni_llama_fuera(self):
        for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(prohibido, self.JS, prohibido)
        import re
        llamadas = re.findall(r'api\(\s*([^,)]*)', self.JS)
        self.assertGreaterEqual(len(llamadas), 3)
        for ll in llamadas:
            if ll.strip().startswith("ruta"):          # la definición de `api(ruta, ...)`
                continue
            self.assertTrue(ll.strip().startswith("API") or ll.strip().startswith("PR ") or ll.strip() == '"/ui/api/yo"', ll)     # `yo` es la de permisos (pieza 2)
        self.assertIn('var API = "/ui/api/portal-personas"', self.JS)
        self.assertIn('var PR = "/ui/api/por-resolver";', self.JS)
        self.assertEqual(re.findall(r'fetch\(([^,)]*)', self.JS), ["ruta"])             # el único `fetch` es el de `api`

    def test_los_estaticos_se_sirven_sin_cookie_y_sin_datos(self):
        m = Mundo()
        try:
            for ruta, tipo in (("/ui/personas.js", "javascript"), ("/ui/personas.css", "text/css")):
                c, cab, cuerpo = m.pedir("GET", ruta)
                self.assertEqual(c, 200, ruta)
                self.assertIn(tipo, cab["Content-Type"])
                self.assertNotIn(b"Persona de prueba", cuerpo)
            self.assertEqual(m.pedir("GET", "/ui/otra.js")[0], 404)
            self.assertEqual(m.pedir("GET", "/ui/../servidor.py")[0], 404)
            self.assertTrue(m.sin_tocar_nocodb())
        finally:
            m.cerrar()

    def test_cada_archivo_de_la_pagina_que_se_sirve_existe(self):
        for ruta, (archivo, _) in personas_pagina.ESTATICOS.items():
            self.assertTrue((RAIZ / "pagina" / archivo).is_file(), ruta)
        for plantilla in ("app.html", "aviso.html"):
            self.assertTrue((RAIZ / "pagina" / plantilla).is_file(), plantilla)
        # El logo lo pone la barra, que arma `personas_pagina.barra` dentro de `app.html`; el guion de Lucy, su etiqueta (solo a quien la tiene).
        etiqueta = personas_pagina.barra_cliente.etiqueta_lucy(1, {"lucy": {"url": "https://lucy.invalid", "habla": True}},
                                                               personas_pagina.RUTA_GUION_LUCY)
        html = ((RAIZ / "pagina" / "app.html").read_text(encoding="utf-8").replace("{{barra}}", personas_pagina.barra(None, None))
                .replace("{{lucy}}", etiqueta))
        for ruta in personas_pagina.ESTATICOS:
            self.assertIn(ruta, html)

    def test_el_simbolo_de_gal_en_cada_plantilla_y_sin_sesion(self):
        import hashlib, re
        iconos = {"/ui/pestana-16.png": ("icon", 16, "68134f2be5d32fc8402f683364e4febd70820611"),
                  "/ui/pestana-32.png": ("icon", 32, "3cc2b6f303f9eb1fa440d1f3f960c36ac0e161a7"),
                  "/ui/pestana-48.png": ("icon", 48, "12311e5298ba16c19a68693aaa7aecdb7ca0ffe0"),
                  "/ui/icono-celular-180.png": ("apple-touch-icon", 180, "e6e2f306af38b28af086fbc46f139fedcf09ecdf")}
        plantillas = sorted((RAIZ / "pagina").glob("*.html"))
        self.assertGreaterEqual(len(plantillas), 2)
        for plantilla in plantillas:
            cabeza = plantilla.read_text(encoding="utf-8").split("</head>")[0]
            puestos = re.findall(r'<link rel="(icon|apple-touch-icon)"(?: type="image/png")? sizes="(\d+)x\2" href="([^"]+)">', cabeza)
            self.assertEqual(sorted((h, r, int(n)) for r, n, h in puestos),
                             sorted((h, r, n) for h, (r, n, _) in iconos.items()), plantilla.name)
        m = Mundo()
        self.addCleanup(m.cerrar)
        for ruta, (_, lado, huella) in iconos.items():
            c, cab, cuerpo = m.pedir("GET", ruta)
            self.assertEqual((c, cab["Content-Type"]), (200, "image/png"), ruta)
            self.assertEqual(hashlib.sha1(cuerpo).hexdigest(), huella, ruta)          # la del original de `disenos/gal-marca`
            self.assertEqual((int.from_bytes(cuerpo[16:20], "big"), int.from_bytes(cuerpo[20:24], "big")), (lado, lado), ruta)
        for otra in ("/ui/icono-celular-192.png", "/ui/icono-celular-512.png", "/ui/pestana-64.png", "/pestana-16.png"):
            self.assertIn(m.pedir("GET", otra)[0], (401, 404), otra)
        servidos_png = sorted(r for r in personas_pagina.ESTATICOS if r.endswith(".png"))
        self.assertEqual(servidos_png, sorted(list(iconos) + [personas_pagina.RUTA_LOGO]))


if __name__ == "__main__":
    unittest.main()
