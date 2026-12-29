# -*- coding: utf-8 -*-
"""EL CORTE AL MOMENTO (`disenos/credenciales-casillas-de-verdad/CONTRATO-CORTE.md`): lo que se apaga o se cambia en Credenciales vale en
Personas para quien ya está dentro.

Dos partes. La PIEZA (`vigencia_pase.py`) en proceso, contra un Credenciales falso por HTTP y con el reloj en la mano: los plazos
exactos. El PROGRAMA como proceso aparte (`tp.Mundo`): todas las puertas con cookie, Credenciales caído o colgado, y una prueba con
los plazos de verdad (unos 31 s de reloj). El Credenciales falso imita `credenciales_servicio.pase_vigente` y `pase_canjear` de
Credenciales `dc79f55`.

En las pruebas del programa marcadas «sin espera» los plazos de la pieza se ponen en cero al arrancar el proceso: miran QUÉ hace cada
puerta con cada respuesta, no cuánto dura la copia (eso lo miran `Plazos` y `ConLosPlazosDeVerdad`).
"""
import ast
import hmac
import http.server
import json
import os
import re
import sys
import threading
import time
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import escenarios_portal_escrituras as esc  # noqa: E402
import personas_pagina  # noqa: E402
import servidor  # noqa: E402
import test_pantallas as tp  # noqa: E402
import vigencia_pase  # noqa: E402

SIN_ESPERA = {"SIRVE_SEG": 0, "RESPIRO_SEG": 0}
SIN_ESPERA_NI_GRACIA = {"SIRVE_SEG": 0, "RESPIRO_SEG": 0, "GRACIA_SEG": 0}
UI = "/ui/api/portal-personas"
PAGINAS = ("/", "/personas", "/personas/2", "/personas/nueva", "/personas/borradas", "/personas/por-resolver", "/personas/que-habria-hecho")
LECTURAS = ("/ui/api/yo", UI, UI + "/2", UI + "/nueva", UI + "/borradas", UI + "/por-resolver", UI + "/2/unir/revisar",
            UI + "/2/borrar/revisar", UI + "/cuadro", "/ui/api/por-resolver/casos", "/ui/api/por-resolver/resueltas")
ESCRITURAS = (UI, UI + "/2/editar", UI + "/2/permiso", UI + "/2/unir", UI + "/2/borrar", "/ui/api/por-resolver/decidir",
              "/ui/api/por-resolver/deshacer")


# ───────────────────────────────────────── LA PIEZA ─────────────────────────────────────────

class Falso:
    """Solo `/api/pase/vigente`. `responde(pedido)` -> (código, cuerpo en bytes, cabeceras)."""
    def __init__(self):
        self.pedidos = []
        self.llaves = []
        self.soltar = threading.Event()
        self.responde = lambda p: (200, json.dumps({"vigente": True, "tecnico_id": p["persona"], "corte": 0, "permisos": ["x"]}).encode(), {})
        dueno = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)        # un GET (una redirección seguida) llega sin cuerpo
                pedido = json.loads(self.rfile.read(largo)) if largo else {"persona": 7}
                dueno.llaves.append(self.headers.get("X-Credenciales-Llave"))
                dueno.pedidos.append((self.path, pedido))
                dueno.responde_en(self, pedido)

            do_GET = do_POST

        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.servidor.server_address[1]
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def responde_en(self, h, pedido):
        codigo, cuerpo, cabeceras = self.responde(pedido)
        h.send_response(codigo)
        h.send_header("Content-Length", str(len(cuerpo)))
        for k, v in cabeceras.items():
            h.send_header(k, v)
        h.end_headers()
        try:
            h.wfile.write(cuerpo)
        except OSError:
            pass

    def parar(self):
        self.soltar.set()
        self.servidor.shutdown()
        self.servidor.server_close()


def dice(vigente=True, **mas):
    def responde(p):
        d = dict({"vigente": vigente}, **mas)
        if vigente is True:
            d.setdefault("tecnico_id", p["persona"])
        return 200, json.dumps(d).encode(), {}
    return responde


def roto(codigo=503):
    return lambda p: (codigo, b'{"error": "no"}', {})


class ConFalso(unittest.TestCase):
    def setUp(self):
        self.f = Falso()
        self.addCleanup(self.f.parar)
        self.antes = {k: os.environ.get(k) for k in ("CREDENCIALES_CANJE_URL", "CREDENCIALES_URL", "CREDENCIALES_LLAVE_SERVICIO")}
        os.environ.pop("CREDENCIALES_URL", None)
        os.environ["CREDENCIALES_CANJE_URL"] = self.f.url
        os.environ["CREDENCIALES_LLAVE_SERVICIO"] = "llave-de-prueba"
        self.t = 1000.0
        vigencia_pase.olvidar_todo()
        vigencia_pase._reloj = lambda: self.t
        self.addCleanup(self._volver)

    def _volver(self):
        vigencia_pase._reloj = time.monotonic
        vigencia_pase.olvidar_todo()
        for k, v in self.antes.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def p(self, persona=7, corte=0, destino="prog"):
        return vigencia_pase.preguntar(persona, destino, corte)


class Plazos(ConFalso):
    def test_la_respuesta_sirve_30_segundos(self):
        self.assertEqual(self.p()[0], "vigente")
        self.assertEqual(self.f.pedidos, [("/api/pase/vigente", {"persona": 7, "destino": "prog", "corte": 0})])
        self.assertEqual(self.f.llaves, ["llave-de-prueba"])
        self.f.responde = dice(False, motivo="cerrada")
        self.t += 29.9
        self.assertEqual(self.p()[0], "vigente")
        self.assertEqual(len(self.f.pedidos), 1)
        self.t += 0.1
        self.assertEqual(self.p(), ("fuera", {"motivo": "cerrada"}))
        self.assertEqual(len(self.f.pedidos), 2)

    def test_el_canje_cuenta_como_la_primera_y_es_por_persona_destino_y_marca(self):
        vigencia_pase.recordar(7, "prog", 3, {"permisos": ["a"]}, self.t)
        self.assertEqual(self.p(corte=3), ("vigente", {"permisos": ["a"]}))
        self.assertEqual(self.f.pedidos, [])
        for persona, corte, destino in ((8, 3, "prog"), (7, 4, "prog"), (7, 3, "otro")):
            self.assertEqual(self.p(persona, corte, destino)[0], "vigente")
        self.assertEqual(len(self.f.pedidos), 3)

    def test_lo_que_se_devuelve_es_una_copia(self):
        self.p()[1]["permisos"].append("de-mas")
        self.assertEqual(self.p()[1]["permisos"], ["x"])

    def test_sin_respuesta_vale_la_ultima_hasta_120_segundos(self):
        self.assertEqual(self.p()[0], "vigente")
        self.f.responde = roto()
        self.t += 120
        self.assertEqual(self.p()[0], "vigente")
        self.t += 0.1
        self.assertEqual(self.p(), ("sin_saber", None))

    def test_un_no_reemplaza_al_si_y_sin_respuesta_sigue_siendo_no(self):
        self.p()
        self.f.responde = dice(False, motivo="sin_acceso")
        self.t += 31
        self.assertEqual(self.p()[0], "fuera")
        self.f.responde = roto()
        self.t += 31
        self.assertEqual(self.p()[0], "fuera")

    def test_tras_un_fallo_no_se_pregunta_en_5_segundos(self):
        self.f.responde = roto()
        self.assertEqual(self.p(), ("sin_saber", None))
        self.t += 4.9
        self.assertEqual(self.p(), ("sin_saber", None))
        self.assertEqual(len(self.f.pedidos), 1)
        self.f.responde = dice()
        self.t += 0.1
        self.assertEqual(self.p()[0], "vigente")
        self.assertEqual(len(self.f.pedidos), 2)

    def test_nada_que_no_sea_un_si_o_un_no_claro_cuenta(self):
        casos = {"503": roto(503), "404": roto(404), "401": roto(401), "201": lambda p: (201, dice()(p)[1], {}),
                 "html": lambda p: (200, b"<html>", {}), "lista": lambda p: (200, b"[]", {}),
                 "vacio": lambda p: (200, b"{}", {}), "vigente_texto": dice("false"), "otra_persona": dice(tecnico_id=99),
                 "redirige": lambda p: (302, b"", {"Location": self.f.url + "/otra"})}
        for nombre, responde in casos.items():
            vigencia_pase.olvidar_todo()
            self.f.responde = responde
            del self.f.pedidos[:]
            self.assertEqual(self.p(), ("sin_saber", None), nombre)
            self.assertEqual(len(self.f.pedidos), 1, nombre + ": la redirección se siguió")

    def test_sin_configurar_no_se_sabe_y_no_se_llama(self):
        os.environ.pop("CREDENCIALES_LLAVE_SERVICIO")
        self.assertEqual(self.p(), ("sin_saber", None))
        self.assertEqual(self.f.pedidos, [])

    def test_una_respuesta_que_salio_antes_no_pisa_a_la_nueva(self):
        vigencia_pase.recordar(7, "prog", 0, {"permisos": ["nueva"]}, 1000.0)
        vigencia_pase.recordar(7, "prog", 0, {"permisos": ["vieja"]}, 999.0)
        self.assertEqual(self.p()[1], {"permisos": ["nueva"]})

    def test_veinte_a_la_vez_una_sola_pregunta_y_todos_la_reciben(self):
        def lento(p):
            self.f.soltar.wait(0.5)
            return dice(permisos=["y"])(p)
        self.f.responde = lento
        with ThreadPoolExecutor(20) as g:
            res = list(g.map(lambda _: self.p()[0], range(20)))
        self.assertEqual(res, ["vigente"] * 20)
        self.assertEqual(len(self.f.pedidos), 1)

    def test_con_copia_de_100_segundos_los_que_esperan_reciben_la_respuesta_nueva(self):
        """El que llega con otra pregunta en vuelo no se salta los 30 segundos usando una copia vieja: espera la misma."""
        self.p()
        self.t += 100

        def lento(p):
            self.f.soltar.wait(0.5)
            return dice(False, motivo="cerrada")(p)
        self.f.responde = lento
        with ThreadPoolExecutor(10) as g:
            res = list(g.map(lambda _: self.p()[0], range(10)))
        self.assertEqual(res, ["fuera"] * 10)
        self.assertEqual(len(self.f.pedidos), 2)

    def test_el_tope_es_de_reloj_aunque_conteste_gota_a_gota(self):
        vigencia_pase._reloj = time.monotonic

        def gotas(h, pedido):
            h.send_response(200)
            h.send_header("Content-Length", "1000")
            h.end_headers()
            try:
                while not self.f.soltar.wait(0.4):
                    h.wfile.write(b" ")
                    h.wfile.flush()
            except OSError:
                pass
        self.f.responde_en = gotas
        t0 = time.monotonic()
        self.assertEqual(self.p(), ("sin_saber", None))
        self.assertLess(time.monotonic() - t0, 2.6)
        t0 = time.monotonic()
        self.assertEqual(self.p(), ("sin_saber", None))       # el respiro: el segundo no espera
        self.assertLess(time.monotonic() - t0, 0.2)
        self.assertEqual(len(self.f.pedidos), 1)

    def test_la_pieza_no_tiene_nada_de_este_programa(self):
        arbol = ast.parse((RAIZ / "vigencia_pase.py").read_text(encoding="utf-8"))
        usados = {a.name.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names}
        usados |= {n.module.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(usados, {"copy", "json", "os", "threading", "time", "urllib"})
        self.assertNotIn("PERSONAS", (RAIZ / "vigencia_pase.py").read_text(encoding="utf-8"))


# ───────────────────────────────────────── EL PROGRAMA ─────────────────────────────────────────

def mundo(prueba, plazos=None, extra=None):
    m = tp.Mundo(dict(esc.ENTORNO_BORRAR, RAILWAY_SERVICE_CREDENCIALES_URL="credenciales.prueba.invalid", **(extra or {})), plazos=plazos)
    prueba.addCleanup(m.cerrar)
    return m


def escrituras(m):
    return [p for p in m.doble.pedidos if p["metodo"] != "GET"]


class Puertas(unittest.TestCase):
    """Sin espera: qué hace cada puerta con cookie con cada respuesta."""
    def borra(self, cab):
        self.assertEqual(cab.get("Set-Cookie"), personas_pagina.COOKIE_BORRADA)

    def todo_cerrado(self, m, cookie, codigo_api, cuerpo_api, borra):
        """Ninguna puerta con cookie atiende: cada página, lectura y escritura, y un verbo o ruta que no existe."""
        antes = len(escrituras(m))
        for ruta in LECTURAS:
            codigo, cab, cuerpo = m.pedir("GET", ruta, cookie)
            self.assertEqual((codigo, tp.json_de(cuerpo)), (codigo_api, cuerpo_api), ruta)
            self.assertEqual(cab.get("Set-Cookie"), personas_pagina.COOKIE_BORRADA if borra else None, ruta)
        for metodo, ruta in [("POST", r) for r in ESCRITURAS] + [("PATCH", "/api/no-existe"), ("DELETE", UI), ("POST", "/no-existe")]:
            codigo, cab, cuerpo = m.pedir(metodo, ruta, cookie, cuerpo={"cambios": {}}, ui=True)
            self.assertEqual((codigo, tp.json_de(cuerpo)), (codigo_api, cuerpo_api), (metodo, ruta))
            self.assertEqual(cab.get("Set-Cookie"), personas_pagina.COOKIE_BORRADA if borra else None, (metodo, ruta))
        self.assertEqual(len(escrituras(m)), antes)

    def test_apagar_puede_entrar_saca_a_quien_ya_esta_dentro(self):
        m = mundo(self, SIN_ESPERA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        self.assertEqual(m.pedir("GET", "/personas", cookie)[0], 200)
        del m.sesiones.hoy[7]                                                   # de baja: `vigente: false, sin_acceso`
        self.todo_cerrado(m, cookie, 401, servidor.ERROR_UI_SIN_SESION, True)
        for ruta in PAGINAS:
            codigo, cab, _ = m.pedir("GET", ruta, cookie)
            self.assertEqual(codigo, 302, ruta)
            self.assertTrue(cab["Location"].startswith("https://credenciales.prueba.invalid/entrar-personas"), ruta)
            self.borra(cab)
        codigo, cab, cuerpo = m.pedir("GET", "/personas?de_entrada=1", cookie)     # de vuelta: no da otra vuelta
        self.assertEqual(codigo, 401)
        self.assertIn("Tu sesión se cerró", cuerpo.decode())
        self.borra(cab)
        codigo, cab, cuerpo = m.pedir("GET", "/no-existe", cookie)
        self.assertEqual(codigo, 404)
        self.borra(cab)
        self.assertNotIn(b"gsb-ini", cuerpo)

    def test_cerrar_sus_sesiones_y_volver_a_entrar(self):
        m = mundo(self, SIN_ESPERA)
        vieja = m.entrar(tp.BOLETO_BUENO)
        m.sesiones.marcas[7] = 41
        codigo, cab, _ = m.pedir("GET", UI, vieja)
        self.assertEqual(codigo, 401)
        self.borra(cab)
        m.sesiones.boletos["otro"] = dict(m.sesiones.hoy[7])
        nueva = m.entrar("otro")
        self.assertEqual(m.sesiones.cuerpos_de_canje[-1], {"codigo": "otro", "corte": True})
        self.assertEqual(m.pedir("GET", UI, nueva)[0], 200)
        self.assertEqual(m.sesiones.vigentes[-1], {"persona": 7, "destino": "personas", "corte": 41})
        self.assertEqual(m.pedir("GET", UI, vieja)[0], 401)                        # la de antes sigue fuera

    def test_quitar_y_devolver_personas_sin_volver_a_entrar(self):
        m = mundo(self, SIN_ESPERA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        m.sesiones.hoy[7]["permisos"] = ["mercadeo"]
        self.todo_cerrado(m, cookie, 403, servidor.ERROR_UI_SIN_PERMISO, False)
        for ruta in PAGINAS:
            codigo, cab, cuerpo = m.pedir("GET", ruta, cookie)
            self.assertEqual((codigo, cab.get("Set-Cookie"), cab.get("Location")), (403, None, None), ruta)
            self.assertIn("Tu acceso no incluye Personas", cuerpo.decode())
        m.sesiones.hoy[7]["permisos"] = ["personas"]
        self.assertEqual(m.pedir("GET", UI, cookie)[0], 200)

    def test_cambiar_una_casilla_vale_en_el_pedido_siguiente(self):
        m = mundo(self, SIN_ESPERA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        yo = lambda: tp.json_de(m.pedir("GET", "/ui/api/yo", cookie)[2])["permisos"]     # noqa: E731
        revisar = lambda: m.pedir("GET", UI + "/2/borrar/revisar", cookie)[0]            # noqa: E731
        self.assertEqual((yo(), revisar()), (["personas", "borrar_fichas"], 200))
        m.sesiones.hoy[7]["permisos"] = ["personas"]                                     # se le quita borrar
        self.assertEqual((yo(), revisar()), (["personas"], 403))
        m.sesiones.hoy[7]["permisos"] = ["personas_ver"]                                 # pasa a «Solo ver»
        self.assertEqual(yo(), ["personas_ver"])
        self.assertIn(b'id="solo-ver"', m.pedir("GET", "/personas", cookie)[2])
        antes = len(escrituras(m))
        codigo, _, cuerpo = m.pedir("POST", UI + "/2/editar", cookie, cuerpo={"cambios": {"nombre": "Otro"}}, ui=True)
        self.assertEqual((codigo, tp.json_de(cuerpo)), (403, servidor.ERROR_UI_SOLO_VER))
        self.assertEqual(len(escrituras(m)), antes)
        m.sesiones.hoy[7]["permisos"] = ["personas", "borrar_fichas"]                    # se le dan las dos
        self.assertEqual((yo(), revisar()), (["personas", "borrar_fichas"], 200))
        self.assertNotIn(b'id="solo-ver"', m.pedir("GET", "/personas", cookie)[2])

    def test_se_firma_con_el_nombre_de_hoy(self):
        m = mundo(self, SIN_ESPERA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        m.sesiones.hoy[7]["nombre"] = ""
        codigo, _, cuerpo = m.pedir("POST", UI + "/2/editar", cookie, cuerpo={"cambios": {}}, ui=True)
        self.assertEqual((codigo, tp.json_de(cuerpo)), (403, servidor.ERROR_UI_SIN_NOMBRE))

    def test_una_cookie_de_antes_del_corte_sigue_dentro_mandando_cero(self):
        m = mundo(self, SIN_ESPERA)
        m.sesiones.hoy[7] = {"tecnico_id": 7, "nombre": "Ana", "permisos": ["personas"]}
        cookie = "personas_sesion=" + personas_pagina.emitir_cookie({"permisos": ["personas"], "nombre": "Ana", "tecnico_id": 7}, tp.LLAVE_SESION)
        self.assertEqual(m.pedir("GET", "/personas", cookie)[0], 200)
        self.assertEqual(m.pedir("GET", UI, cookie)[0], 200)
        self.assertEqual({(v["persona"], v["corte"]) for v in m.sesiones.vigentes}, {(7, 0)})
        m.sesiones.marcas[7] = 5                                                  # si alguna vez se las cerraron: entra otra vez
        self.assertEqual(m.pedir("GET", "/personas", cookie)[0], 302)

    def test_un_canje_sin_marca_o_sin_numero_no_deja_entrar(self):
        m = mundo(self)
        for nombre, datos in (("sin-numero", {"permisos": ["personas"]}), ("sin-marca", None)):
            if datos is None:                                                     # un Credenciales que no devuelve `corte`
                real = personas_pagina.canjear
                self.addCleanup(setattr, personas_pagina, "canjear", real)
                os.environ.update({"CREDENCIALES_CANJE_URL": "http://x", "CREDENCIALES_LLAVE_SERVICIO": "y", "PERSONAS_LLAVE_SESION": "z"})
                self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("CREDENCIALES_CANJE_URL", "CREDENCIALES_LLAVE_SERVICIO", "PERSONAS_LLAVE_SESION")])
                personas_pagina.canjear = lambda *a: {"tecnico_id": 7, "permisos": ["personas"]}
                r = personas_pagina.entrar("x")
                self.assertEqual((r.codigo, r.cabeceras.get("Set-Cookie")), (403, None))
            else:
                m.sesiones.boletos[nombre] = datos
                codigo, cab, _ = tp.pedir(m.puerto, "GET", "/entrar-personas?c=" + nombre)
                self.assertEqual((codigo, cab.get("Set-Cookie")), (403, None))

    def test_lo_que_no_lleva_sesion_no_le_pregunta_a_nadie_y_no_cambia(self):
        m = mundo(self, SIN_ESPERA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        for ruta in list(personas_pagina.ESTATICOS) + ["/healthz"]:
            self.assertEqual(m.pedir("GET", ruta, cookie)[0], 200, ruta)
        llaves = (list(servidor.LECTURA_POST) + list(servidor.POR_RESOLVER_RUTAS) + list(servidor.LUCY_SERVICIO_RUTAS)
                  + [servidor.PROYECTOS_BUSCAR_RUTA, servidor.TEXTOS_RUTA, servidor.ENTRADA_RUTA, servidor.MEMORIA_RUTA, "/api/portal-personas"])
        for ruta in llaves:
            self.assertIn(m.pedir("POST", ruta, cuerpo={})[0], (401, 503), ruta)     # sin su llave, como siempre
        self.assertEqual(m.pedir("GET", "/api/portal-personas")[0], 401)
        self.assertEqual(m.sesiones.vigentes, [])

    def test_salir_no_pregunta_y_sale_aunque_credenciales_no_conteste(self):
        m = mundo(self, SIN_ESPERA_NI_GRACIA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        m.sesiones.modo = "503"
        t = hmac.new(tp.LLAVE_CANJE.encode(), b"salir:7", "sha256").hexdigest()
        codigo, cab, _ = m.pedir("GET", "/personas/salir?t=" + t, cookie)
        self.assertEqual((codigo, cab["Set-Cookie"]), (302, personas_pagina.COOKIE_BORRADA))
        self.assertEqual(m.sesiones.vigentes, [])


class CredencialesNoContesta(unittest.TestCase):
    MODOS = ("503", "404", "basura", "cortado", "colgado")

    def test_pasada_la_gracia_no_se_atiende_ni_se_borra_la_cookie(self):
        m = mundo(self, SIN_ESPERA_NI_GRACIA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        for modo in self.MODOS:
            m.sesiones.modo = modo
            antes = len(escrituras(m))
            for ruta in ("/personas", "/personas/2", "/personas/por-resolver"):
                codigo, cab, cuerpo = m.pedir("GET", ruta, cookie)
                texto = cuerpo.decode()
                self.assertEqual((codigo, cab.get("Set-Cookie"), cab.get("Location")), (503, None, None), (modo, ruta))
                self.assertIn("No se pudo comprobar tu acceso", texto, modo)
                self.assertIn('href="%s">Volver a intentar</a>' % ruta, texto, modo)
            for metodo, ruta in (("GET", UI), ("GET", "/ui/api/yo"), ("POST", UI + "/2/editar")):
                codigo, cab, cuerpo = m.pedir(metodo, ruta, cookie, cuerpo={"cambios": {"nombre": "Otro"}} if metodo == "POST" else None, ui=True)
                self.assertEqual((codigo, tp.json_de(cuerpo), cab.get("Set-Cookie")), (503, servidor.ERROR_UI_SIN_COMPROBAR, None), (modo, ruta))
            self.assertEqual(len(escrituras(m)), antes, modo)
        m.sesiones.modo = ""
        self.assertEqual(m.pedir("GET", "/personas", cookie)[0], 200)

    def test_dentro_de_la_gracia_sigue_con_la_ultima_respuesta(self):
        m = mundo(self, SIN_ESPERA)
        cookie = m.entrar(tp.BOLETO_BUENO)
        for modo in self.MODOS:
            m.sesiones.modo = modo
            self.assertEqual(m.pedir("GET", "/personas", cookie)[0], 200, modo)
        self.assertGreaterEqual(len(m.sesiones.vigentes), len(self.MODOS))

    def test_recien_arrancado_y_sin_credenciales_no_se_atiende(self):
        m = mundo(self)
        cookie = "personas_sesion=" + personas_pagina.emitir_cookie({"permisos": ["personas"], "tecnico_id": 7, "corte": 0}, tp.LLAVE_SESION)
        m.sesiones.modo = "503"
        self.assertEqual(m.pedir("GET", "/personas", cookie)[0], 503)

    def test_colgado_una_pagina_no_tranca_a_las_demas_y_veinte_hacen_una_pregunta(self):
        # La cola de conexiones del programa es la de Python (5) y no es lo que se mira aquí: con la máquina cargada resetea.
        with mock.patch("socketserver.TCPServer.request_queue_size", 64):
            m = mundo(self, {"SIRVE_SEG": 0})
        cookie = m.entrar(tp.BOLETO_BUENO)
        m.sesiones.modo = "colgado"
        t0 = time.monotonic()
        with ThreadPoolExecutor(20) as g:
            pedidos = []
            for _ in range(20):
                pedidos.append(g.submit(m.pedir, "GET", UI, cookie))
                time.sleep(0.03)
            t1 = time.monotonic()
            self.assertEqual(m.pedir("GET", "/healthz")[0], 200)
            self.assertEqual(m.pedir("GET", "/ui/personas.js", cookie)[0], 200)
            self.assertLess(time.monotonic() - t1, 1.0)
            self.assertEqual({p.result()[0] for p in pedidos}, {200})           # la última buena tiene menos de 120 s
        self.assertLess(time.monotonic() - t0, 8)
        self.assertEqual(len(m.sesiones.vigentes), 1)


class ConLosPlazosDeVerdad(unittest.TestCase):
    """El plazo prometido, con el reloj de verdad y sin tocar nada de la pieza: unos 31 segundos."""
    def test_en_menos_de_un_minuto_vale_lo_cambiado(self):
        m = mundo(self)
        for tid, nombre in ((7, "uno"), (8, "dos"), (9, "tres")):
            m.sesiones.boletos[nombre] = {"tecnico_id": tid, "nombre": "Persona", "permisos": ["personas", "borrar_fichas"]}
        apagado, cerrado, casilla = (m.entrar(n) for n in ("uno", "dos", "tres"))
        t0 = time.monotonic()
        del m.sesiones.hoy[7]
        m.sesiones.marcas[8] = 1
        m.sesiones.hoy[9]["permisos"] = ["personas_ver"]
        for c in (apagado, cerrado, casilla):
            self.assertEqual(m.pedir("GET", UI, c)[0], 200)                      # el canje cuenta como la primera respuesta
        self.assertEqual(m.sesiones.vigentes, [])
        time.sleep(max(0, t0 + 30.5 - time.monotonic()))
        self.assertEqual(m.pedir("GET", UI, apagado)[0], 401)
        self.assertEqual(m.pedir("GET", UI, cerrado)[0], 401)
        self.assertEqual(tp.json_de(m.pedir("GET", "/ui/api/yo", casilla)[2]), {"permisos": ["personas_ver"]})
        self.assertLess(time.monotonic() - t0, 60)


if __name__ == "__main__":
    unittest.main()
