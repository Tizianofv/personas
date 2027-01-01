# -*- coding: utf-8 -*-
"""El reloj de clientes (E28b, `personas_clientes_reloj.py`): un «no» con reserva a su teléfono, pago en Caja o proyecto en Proyectos pasa
a «si», por `personas_lucy_correo._subir_a_cliente`. Por el camino real: `correr_una_vez` y `arrancar_reloj`, contra los dobles de la
unión (`corrida_union`: NocoDB, Sesiones, Caja y el Postgres de prueba) y un doble de Proyectos que se levanta aquí mismo.

  P1  «no» con una reserva a su teléfono → «si».
  P2  «no» con un pago y sin teléfono → «si».
  P3  «no» con un proyecto y sin nada más → «si».
  P4  «no» sin nada → «no».
  P5  «no» con una sesión que no es de su teléfono (la asistencia por persona no cuenta) → «no».
  P6  vacía o «si» → ni se pregunta a ningún dueño.
  P7  Sesiones caída y Caja dice que hay pago → «si».
  P8  las tres caídas → sigue «no»; la vuelta siguiente la vuelve a mirar.
  P9  unida, quitada o del equipo → no se toca y no se pregunta.
  P10 sin las variables de Proyectos: no se pregunta a Proyectos, reserva y pago siguen, y se dice una vez al arrancar.
  P11 dos vueltas → una sola escritura.
  F1  caída: Sesiones y Caja caen → la vuelta termina pronto (sin preguntar por las demás fichas) y el arranque no espera.
  F2  cortada: Proyectos corta la conexión a mitad → no se sabe, la ficha queda «no».
  F3  dos a la vez: 20 vueltas a la vez → una sola corre y una sola escritura; repetir tras una respuesta cortada no duplica.
  F4  lenta: Proyectos contesta después del tope → cuenta como caída, la vuelta termina.
Roturas que cada una nota: ver `mutaciones.py` y su salida en la carpeta de pruebas.
"""
import contextlib
import io
import json
import os
import socket
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import corrida_union as cu  # noqa: E402
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import personas_clientes_reloj as reloj  # noqa: E402
import personas_lucy_correo  # noqa: E402
import pg_prueba  # noqa: E402

LLAVE_PROYECTOS = "llave-proyectos-lectura-prueba"
TEL = "18090001101"
TEL_B = "18090001102"
FICHA_ASISTENCIA = 99


def _callado(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as salida:
        r = fn(*a, **k)
    return r, salida.getvalue()


def puerto_cerrado():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class DobleProyectos:
    """Proyectos de mentira (`GET /lectura/clientes/{id}/proyectos`). `con_proyecto` son los Ids que tienen proyectos.
    `modo`: ok | caida (cierra el puerto) | corta (lee el pedido y corta sin contestar) | lenta (contesta después de `pausa`) |
    no_lista (200 con algo que no es una lista) | redirige (302 a la misma ruta con ?v=2, que daría un «si» si se siguiera)."""

    def __init__(self, con_proyecto=(), modo="ok", pausa=3.0):
        self.con_proyecto, self.modo, self.pausa = set(con_proyecto), modo, pausa
        self.pedidos, self.llaves = [], []
        doble = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                import re
                m = re.fullmatch(r"/lectura/clientes/(\d+)/proyectos", self.path.split("?")[0])
                doble.pedidos.append(self.path)
                doble.llaves.append(self.headers.get("X-Proyectos-Llave"))
                if not m:
                    self.send_response(404); self.end_headers(); return
                if doble.modo == "redirige" and "v=2" not in self.path:
                    self.send_response(302); self.send_header("Location", self.path + "?v=2")
                    self.send_header("Content-Length", "0"); self.end_headers(); return
                if doble.modo == "corta":
                    self.connection.close(); return
                if doble.modo == "lenta":
                    time.sleep(doble.pausa)
                if doble.modo == "no_lista":
                    cuerpo = b'{"no": "lista"}'
                else:
                    fid = int(m.group(1))
                    cuerpo = json.dumps([{"id": 1, "nombre": "x"}] if fid in doble.con_proyecto else []).encode()
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(cuerpo)))
                    self.end_headers()
                    self.wfile.write(cuerpo)
                except OSError:
                    pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.hilo = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def __enter__(self):
        self.hilo.start()
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()
        return False


class Clientes(unittest.TestCase):
    """Fichas, reservas, pagos y proyectos de partida. Cada prueba empieza limpia."""

    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        self.proy = DobleProyectos()
        self.proy.__enter__()
        self.addCleanup(self.proy.__exit__, None, None, None)
        self.sesiones_ = []
        self.fichas = [
            self._ficha(11, "no", telefono=TEL),                    # P1: reserva a su teléfono
            self._ficha(12, "no", telefono=""),                     # P2: pago sin teléfono
            self._ficha(13, "no", telefono=""),                     # P3: proyecto y nada más
            self._ficha(14, "no", telefono=""),                     # P4: sin nada
            self._ficha(15, "no", telefono=TEL_B),                  # P5: la sesión es de otro teléfono
            self._ficha(16, ""),                                    # P6: vacía
            self._ficha(17, "si", telefono=TEL_B),                  # P6: ya «si», con reserva
        ]
        self.c = cu.Corrida(enlaces={(base.T_PERSONAS, base.L_PERSONA_PAGOS, 12): [7]},
                            tablas={doble_nocodb.T_PERSONAS: self.fichas,
                                    doble_nocodb.T_SESIONES: [self._sesion(TEL, "2027-01-10")]})
        self.c.__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        self.proy.con_proyecto = {13}
        self.c.doble.caja.caida = False
        for p in (mock.patch.object(base, "PROYECTOS_URL", self.proy.url),
                  mock.patch.object(base, "PERSONAS_PROYECTOS_LECTURA_LLAVE", LLAVE_PROYECTOS)):
            p.start()
            self.addCleanup(p.stop)

    def _ficha(self, fid, es_cliente, telefono="", **extra):
        f = {"Id": fid, "nombre": "Ficha %d" % fid, "telefono": telefono, "telefono_2": "", "email": "", "email_2": "",
             "es_cliente": es_cliente, "unida_a": None, "quitada_el": None, "equipo_miembro": False}
        f.update(extra)
        return f

    def _sesion(self, telefono, fecha):
        return {"Id": 500 + len(self.sesiones_), "telefono_cliente": telefono, "fecha": fecha, "estado": "confirmada"}

    def es_cliente(self, fid):
        f = next(x for x in self.c.doble.tablas[doble_nocodb.T_PERSONAS] if x["Id"] == fid)
        return f.get("es_cliente") or ""

    def poner(self, fid, **cambios):
        next(x for x in self.c.doble.tablas[doble_nocodb.T_PERSONAS] if x["Id"] == fid).update(cambios)

    def vuelta(self):
        return _callado(reloj.correr_una_vez)

    def spy_preguntas(self):
        return mock.patch.object(reloj, "_preguntar", wraps=reloj._preguntar)

    def preguntadas(self, spy):
        return sorted({c.args[1] for c in spy.call_args_list})


class Puntos(Clientes):
    def test_P1_reserva_a_su_telefono_pasa_a_si(self):
        self.assertEqual(self.es_cliente(11), "no")
        estado, _ = self.vuelta()
        self.assertEqual(estado, "ok")
        self.assertEqual(self.es_cliente(11), "si")

    def test_P2_pago_sin_telefono_pasa_a_si(self):
        self.vuelta()
        self.assertEqual(self.es_cliente(12), "si")

    def test_P3_proyecto_y_nada_mas_pasa_a_si(self):
        self.vuelta()
        self.assertEqual(self.es_cliente(13), "si")
        self.assertIn("/lectura/clientes/13/proyectos", self.proy.pedidos)

    def test_P4_sin_nada_queda_no(self):
        self.vuelta()
        self.assertEqual(self.es_cliente(14), "no")

    def test_P5_solo_asistencia_a_una_sesion_queda_no(self):
        # Sesiones solo cuenta por el teléfono de la ficha; una sesión de otro teléfono no es de esta ficha.
        self.vuelta()
        self.assertEqual(self.es_cliente(15), "no")

    def test_P6_vacia_o_si_ni_se_pregunta(self):
        with self.spy_preguntas() as spy:
            self.vuelta()
        self.assertNotIn(16, self.preguntadas(spy))
        self.assertNotIn(17, self.preguntadas(spy))
        self.assertEqual((self.es_cliente(16), self.es_cliente(17)), ("", "si"))

    def test_P7_sesiones_caida_y_caja_con_pago_queda_si(self):
        with mock.patch.object(base, "SESIONES_BASE", "http://127.0.0.1:%d" % puerto_cerrado()):
            self.c.doble.caja.caida = False
            # la ficha 11 tiene reserva, pero Sesiones está caída: la 12 tiene pago en Caja y nada más
            self.vuelta()
        self.assertEqual(self.es_cliente(12), "si")
        self.assertEqual(self.es_cliente(11), "no")

    def test_P8_las_tres_caidas_queda_no_y_la_vuelta_siguiente_mira_otra_vez(self):
        with mock.patch.object(base, "SESIONES_BASE", "http://127.0.0.1:%d" % puerto_cerrado()), \
                mock.patch.object(base, "PROYECTOS_URL", "http://127.0.0.1:%d" % puerto_cerrado()):
            self.c.doble.caja.caida = True
            with self.spy_preguntas() as spy:
                self.vuelta()
                n1 = spy.call_count
                self.vuelta()
                n2 = spy.call_count
        self.assertEqual((self.es_cliente(12), self.es_cliente(13)), ("no", "no"))
        self.assertGreater(n2, n1)          # la segunda vuelta pregunta de nuevo

    def test_P9_unida_quitada_o_del_equipo_no_se_toca(self):
        self.poner(14, unida_a=99)
        self.poner(15, quitada_el="2026-12-01")
        self.poner(11, equipo_miembro=True)
        with self.spy_preguntas() as spy:
            self.vuelta()
        self.assertEqual((self.es_cliente(14), self.es_cliente(15), self.es_cliente(11)), ("no", "no", "no"))
        self.assertTrue({14, 15, 11}.isdisjoint(self.preguntadas(spy)))

    def test_P10_sin_variables_de_proyectos_no_pregunta_y_lo_dice_una_vez(self):
        with mock.patch.object(base, "PROYECTOS_URL", ""), mock.patch.object(base, "PERSONAS_PROYECTOS_LECTURA_LLAVE", ""):
            antes = len(self.proy.pedidos)
            estado, salida = self.vuelta()
            self.assertEqual(estado, "ok")
            self.assertEqual(len(self.proy.pedidos), antes)            # Proyectos no se pregunta
            self.assertEqual(self.es_cliente(11), "si")               # reserva sigue
            self.assertEqual(self.es_cliente(12), "si")               # pago sigue
            self.assertIn("caidas=- ", salida)                         # ninguna fuente cayó: Proyectos no es falla
            hilos = []
            with mock.patch.object(reloj.threading, "Thread", lambda **k: (hilos.append(k), mock.Mock())[1]):
                _, aviso = _callado(reloj.arrancar_reloj)
        self.assertEqual(aviso.count("Proyectos no se pregunta"), 1)
        self.assertEqual(len(hilos), 1)

    def test_P0_corre_siempre_sin_apagador(self):
        hilos = []
        with mock.patch.object(reloj.threading, "Thread", lambda **k: (hilos.append(k), mock.Mock())[1]), \
                mock.patch.dict(os.environ, {}, clear=True):
            _callado(reloj.arrancar_reloj)
        self.assertEqual([h["target"] for h in hilos], [reloj.reloj])
        fuente = open(os.path.join(os.path.dirname(__file__), "..", "servidor.py"), encoding="utf-8").read()
        self.assertIn("    personas_clientes_reloj.arrancar_reloj()", fuente)

    def test_P0b_al_arrancar_no_lee_primero_espera(self):
        orden = []
        with mock.patch.object(reloj, "correr_una_vez", lambda: orden.append("vuelta")):
            reloj.reloj(pausa=lambda s: orden.append(s), vueltas=2)
        self.assertEqual(orden, [900, "vuelta", 900, "vuelta"])

    def test_A1_no_a_mano_desde_la_pantalla_no_se_toca(self):
        base_de = {"es_cliente": "si"}
        self.poner(11, es_cliente="si")
        codigo, datos = _callado(personas.editar_persona_portal, 11,
                                 {"id": 11, "cambios": {"es_cliente": "no"}, "base": base_de}, "Rosi")[0]
        self.assertEqual((codigo, datos.get("estado"), self.es_cliente(11)), (200, "guardado", "no"), datos)
        self.assertEqual([(f["ficha_id"], f["resuelto_por"], bool(f["resuelto_en"])) for f in self.marcas()], [(11, "Rosi", True)])
        _, salida = self.vuelta()
        self.assertEqual(self.es_cliente(11), "no")
        self.assertEqual(self.es_cliente(12), "si")          # los demás «no» siguen subiendo
        self.assertIn("a_mano=1", salida)

    def test_A2_si_no_se_puede_apuntar_no_se_guarda(self):
        self.poner(11, es_cliente="si")
        with mock.patch.object(personas, "apuntar_es_cliente_a_mano", return_value=False):
            codigo, datos = _callado(personas.editar_persona_portal, 11,
                                     {"id": 11, "cambios": {"es_cliente": "no"}, "base": {"es_cliente": "si"}}, "Rosi")[0]
        self.assertEqual((codigo, datos.get("estado"), self.es_cliente(11)), (502, "no_guardado", "si"), datos)

    def test_A3_creada_en_la_pantalla_con_no_queda_no(self):
        codigo, datos = _callado(personas.crear_persona_portal, {"cambios": {"nombre": "Nueva Prueba", "telefono": "8095550999",
                                                                           "es_cliente": "no"}}, "Rosi")[0]
        self.assertEqual(codigo, 201, datos)
        self.c.doble.tablas[doble_nocodb.T_SESIONES].append(self._sesion("8095550999", "2027-01-11"))
        self.vuelta()
        self.assertEqual(self.es_cliente(datos["id"]), "no")

    def test_A4_marca_de_una_ficha_unida_protege_a_la_que_queda(self):
        self.assertTrue(_callado(personas.apuntar_es_cliente_a_mano, 14, "Rosi")[0])
        self.poner(14, unida_a=11)
        self.vuelta()
        self.assertEqual(self.es_cliente(11), "no")

    def test_A5_sin_poder_leer_las_marcas_no_se_toca_nada(self):
        with mock.patch.object(personas, "es_cliente_puesto_a_mano", side_effect=OSError("corte")):
            estado, _ = self.vuelta()
        self.assertEqual((estado, self.es_cliente(11), self.es_cliente(12)), ("error", "no", "no"))

    def test_G1_pago_anulado_o_duplicado_no_cuenta(self):
        for estado, espera in (("rechazado", "no"), ("duplicado", "no"), ("", "no"), ("por verificar", "si")):
            with self.subTest(estado=estado):
                self.poner(12, es_cliente="no")
                self.c.doble.caja.filas = {7: {"estado_pagos": estado}}
                self.vuelta()
                self.assertEqual(self.es_cliente(12), espera)

    def test_G2_reserva_cancelada_cuenta(self):
        self.c.doble.tablas[doble_nocodb.T_SESIONES][0]["estado"] = "CANCELADA"
        self.vuelta()
        self.assertEqual(self.es_cliente(11), "si")

    def marcas(self):
        return [f for f in self.c.doble.tablas.get(base.T_BANDEJA_PERSONAS, [])
                if f.get("origen") == personas.ES_CLIENTE_A_MANO_ORIGEN]

    def test_P11_dos_vueltas_una_sola_escritura(self):
        with mock.patch.object(personas_lucy_correo, "_subir_a_cliente", wraps=personas_lucy_correo._subir_a_cliente) as sube:
            self.vuelta()
            self.vuelta()
        self.assertEqual(sube.call_count, 3)              # 11, 12 y 13: una vez cada una, la segunda vuelta no las vuelve a subir
        self.assertEqual(self.es_cliente(11), "si")


class Fallas(Clientes):
    def test_F1_caida_termina_la_vuelta_pronto_y_el_arranque_no_espera(self):
        with mock.patch.object(base, "SESIONES_BASE", "http://127.0.0.1:%d" % puerto_cerrado()):
            self.c.doble.caja.caida = True
            with self.spy_preguntas() as spy:
                t0 = time.monotonic()
                estado, salida = self.vuelta()
                dur = time.monotonic() - t0
        self.assertEqual(estado, "ok")
        self.assertLess(dur, 5)
        self.assertIn("parada=sesiones_y_caja_caidas", salida)
        # tras la caída de reserva y pago, la vuelta no pregunta por las demás fichas
        self.assertNotIn(13, self.preguntadas(spy))
        hilos = []
        with mock.patch.object(reloj.threading, "Thread", lambda **k: (hilos.append(k), mock.Mock())[1]):
            t0 = time.monotonic()
            _callado(reloj.arrancar_reloj)
        self.assertLess(time.monotonic() - t0, 2)

    def test_F2_cortada_en_proyectos_no_se_sabe_y_queda_no(self):
        self.proy.modo = "corta"
        self.poner(11, telefono="")          # solo le queda Proyectos
        self.c.doble.tablas[doble_nocodb.T_SESIONES].clear()
        self.c.doble.caja.caida = False
        estado, salida = self.vuelta()
        self.assertEqual(self.es_cliente(13), "no")
        self.assertIn("caidas=proyecto", salida)

    def test_F2b_una_que_falla_al_subir_no_frena_las_demas(self):
        with mock.patch.object(personas_lucy_correo, "_subir_a_cliente", side_effect=[OSError("corte"), None, None]):
            _, salida = self.vuelta()
        self.assertIn("fallas=1", salida)
        self.assertIn("subidas=2", salida)

    def test_F3_dos_a_la_vez_una_sola_corre_y_una_sola_escribe(self):
        resultados = []
        with mock.patch.object(personas_lucy_correo, "_subir_a_cliente", wraps=personas_lucy_correo._subir_a_cliente) as sube:
            hilos = [threading.Thread(target=lambda: resultados.append(_callado(reloj.correr_una_vez)[0])) for _ in range(20)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            self.assertEqual(sorted(set(resultados)), ["ok", "ya_corriendo"])
            self.assertEqual(resultados.count("ok"), 1)
            self.assertEqual(sube.call_count, 3)
        # tras una respuesta cortada (la vuelta repetida) no se duplica
        self.vuelta()
        self.assertEqual(self.es_cliente(11), "si")

    def test_F5_redireccion_de_proyectos_no_se_sigue(self):
        # «sin redirecciones»: una respuesta 302 es una falla (no se sabe), aunque la ruta de destino diría «si».
        self.proy.modo = "redirige"
        self.poner(11, telefono="")
        self.c.doble.tablas[doble_nocodb.T_SESIONES].clear()
        self.c.doble.caja.caida = False
        _, salida = self.vuelta()
        self.assertEqual(self.es_cliente(13), "no")
        self.assertIn("caidas=proyecto", salida)

    def test_F4_lenta_cuenta_como_caida_y_la_vuelta_termina(self):
        self.proy.modo = "lenta"
        self.proy.pausa = 3.0
        with mock.patch.object(base, "PERSONAS_PROYECTOS_LECTURA_LLAVE", LLAVE_PROYECTOS), \
                mock.patch.object(reloj, "TOPE_PROYECTOS_SEG", 1):
            self.poner(11, telefono="")
            self.c.doble.tablas[doble_nocodb.T_SESIONES].clear()
            self.c.doble.caja.caida = False
            t0 = time.monotonic()
            _, salida = self.vuelta()
            dur = time.monotonic() - t0
        self.assertLess(dur, 10)
        self.assertIn("caidas=proyecto", salida)
        self.assertEqual(self.es_cliente(13), "no")


if __name__ == "__main__":
    unittest.main()
