# -*- coding: utf-8 -*-
"""Las asistencias de la unión y del deshacer, por Sesiones (P6 de `cerrar-nocodb`, diseño aprobado el 18-dic-2026).

La unión pide la asistencia de la ficha que queda con `POST /api/asistencias` (Sesiones no crea dos de la misma persona en la misma
sesión: `ya_estaba`), y la lee con `GET ?persona_id=`. Borrar la que sobra sigue por NocoDB: Sesiones no tiene ruta de borrado con la
llave de Personas (pendiente, ver `pendientes.txt`). El doble de Sesiones (`doble_sesiones`) contesta como la App; el banco de
Sesiones lo mide contra la App de verdad (`para-el-banco.txt`).

  A1  la unión crea la copia por Sesiones con el titulo de la ficha que queda, y no hay ningún POST a `asistencias` por NocoDB.
  A2  si la ficha que queda ya tenía la asistencia en esa sesión, el POST se manda igual (Sesiones junta) y no se duplica (`ya_estaba`).
  A3  sin llave de escritura: nada se escribe en asistencias, y la unión dice que no se terminó.
  A4  Sesiones caída (nadie escucha): la unión no escribe asistencias por otro lado y lo dice.
  A5  lectura caída (503): la unión no escribe nada y lo dice.
  A6  conexión cortada DESPUÉS de guardar: la unión dice «no se confirmó»; la fila quedó UNA vez; `continuar` la termina sin duplicar.
  A7  respuesta lenta (pasa el tope) con la copia ya guardada: la unión dice «no se confirmó»; `continuar` no duplica.
  A8  dos uniones del mismo par a la vez: una sola copia en la ficha que queda.
  A9  el cliente: `leer_de_persona` trae la forma que lee Personas; `alta` devuelve `(Id, ya_estaba)`; un error de Sesiones sube como `SesionesRechazo`.
  A10 el doble contesta los códigos que contestó Sesiones de verdad (`CONTRATO_REAL`, medido en el banco).
  A11 una asistencia sin fecha: la unión no termina y lo dice (Sesiones contesta 400).
  A12 Sesiones con la base caída (503 «no se guardó nada»): la unión no escribe y lo dice.
  A13 deshacer devuelve la asistencia a la ficha de antes con su titulo y su fecha.
"""
import concurrent.futures
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import asistencias_sesiones  # noqa: E402
import base  # noqa: E402
import doble_sesiones  # noqa: E402
import personas  # noqa: E402
import personas_portal_escritura  # noqa: E402
import test_calcular_grupo_f as gf  # noqa: E402

QUIEN = gf.QUIEN
CUERPO = {"otra": 12, "clave": gf.CLAVE}
RUTA_DESHACER = "/api/portal-personas/11/unir/deshacer"
SESION = 9
TITULO_QUEDA = "persona 11"        # `titulo_q` del plan: sin nombre en la ficha de prueba, la unión usa «persona <Id>»


def copias(corrida, persona, sesion):
    """Las asistencias de `persona` en `sesion` que hay en el doble (la misma lista que NocoDB ve)."""
    return [f for f in corrida.doble.tablas[base.T_ASISTENCIAS] if f.get("persona_id") == persona and f.get("sesion_id") == sesion]


def escrituras_nocodb_de_asistencias(corrida):
    """Los POST, PATCH y DELETE de asistencias que salieron por NocoDB (no por Sesiones). Tienen que ser ninguno (A1, A14)."""
    return [p for p in corrida.doble.pedidos if p["metodo"] in ("POST", "PATCH", "DELETE") and p.get("origen") != "sesiones"
            and "/records" in p["ruta"] and base.T_ASISTENCIAS in p["ruta"]]


class AsistenciasPorSesiones(unittest.TestCase):

    def test_A1_la_copia_va_por_sesiones_con_el_titulo_de_la_que_queda(self):
        codigo, datos, c = gf.correr_union(CUERPO, tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))})
        self.assertEqual(codigo, 200, datos)
        self.assertEqual(escrituras_nocodb_de_asistencias(c), [])
        pedidos = [p for p in c.doble.pedidos if p.get("origen") == "sesiones" and p["metodo"] == "POST"]
        self.assertEqual(len(pedidos), 1, c.doble.pedidos)
        nombre_queda = [f for f in c.doble.tablas[base.T_PERSONAS] if f.get("Id") == 11][0]["nombre"]
        self.assertEqual(pedidos[0]["cuerpo"]["titulo"], nombre_queda, "el titulo es el de la ficha que queda, no el de la que sobra")
        self.assertNotEqual(nombre_queda, [f for f in c.doble.tablas[base.T_PERSONAS] if f.get("Id") == 12][0]["nombre"])
        self.assertEqual(pedidos[0]["cuerpo"]["persona_id"], 11)
        self.assertEqual(pedidos[0]["cuerpo"]["sesion_id"], SESION)
        self.assertEqual(pedidos[0]["codigo"], 201)
        self.assertEqual(len(copias(c, 11, SESION)), 1)
        self.assertEqual(copias(c, 12, SESION), [], "la de la que sobra se borró (por Sesiones, DELETE)")

    def test_A2_no_duplica_si_la_que_queda_ya_la_tenia(self):
        tablas = {base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION), (902, 11, SESION))}
        codigo, datos, c = gf.correr_union(CUERPO, tablas=tablas)
        self.assertEqual(codigo, 200, datos)
        self.assertEqual(len(copias(c, 11, SESION)), 1)
        self.assertEqual([f["Id"] for f in copias(c, 11, SESION)], [902])
        pedidos = [p for p in c.doble.pedidos if p.get("origen") == "sesiones" and p["metodo"] == "POST"]
        self.assertEqual([(p["cuerpo"]["persona_id"], p["cuerpo"]["sesion_id"], p["codigo"]) for p in pedidos], [(11, SESION, 200)],
                         "la que queda ya la tenía: se pide igual a Sesiones para que junte, y contesta `ya_estaba`")

    def test_A2b_ya_estaba_en_sesiones_no_crea_otra(self):
        """La copia que falta ya la creó otro pedido justo antes: el POST dice `ya_estaba` y la unión sigue sin duplicar."""
        with gf.Corrida(tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}) as c:
            c.doble.tablas[base.T_ASISTENCIAS].append(dict(gf.ASISTENCIA, Id=950, persona_id=11, sesion_id=SESION))
            codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
        self.assertEqual(codigo, 200, datos)
        self.assertEqual([f["Id"] for f in copias(c, 11, SESION)], [950])

    def test_A3_sin_llave_de_escritura_no_escribe_y_lo_dice(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}) as c:
            with mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", ""):
                codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
        self.assertEqual(codigo, 502, datos)
        self.assertTrue(datos.get("sin_confirmar"), datos)
        self.assertEqual(set(c.sesiones.peticiones), {"GET"}, "sin llave de escritura, ninguna escritura sale hacia Sesiones")
        self.assertEqual(copias(c, 11, SESION), [])
        self.assertEqual(len(copias(c, 12, SESION)), 1, "la de la que sobra sigue: nada se borró")

    def test_A4_sesiones_caida_no_escribe_por_otro_lado(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}) as c:
            with mock.patch.object(base, "SESIONES_BASE", "http://127.0.0.1:1"):      # nadie escucha: conexión rechazada
                codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
        self.assertEqual(codigo, 502, datos)
        self.assertEqual(datos.get("motivo"), "no_se_pudo_comprobar", datos)     # falló la lectura: nada se escribió, y no se dice «no confirmado»
        self.assertEqual(escrituras_nocodb_de_asistencias(c), [])
        self.assertEqual(len(copias(c, 12, SESION)), 1)
        self.assertEqual(copias(c, 11, SESION), [])

    def test_A5_lectura_caida_no_escribe(self):
        codigo, datos, c = gf.correr_union(CUERPO, tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}, caidas=("GET",))
        self.assertEqual(codigo, 502, datos)
        self.assertEqual(copias(c, 11, SESION), [])
        self.assertEqual(len(copias(c, 12, SESION)), 1)

    def test_A6_cortada_tras_guardar_una_vez_y_continuar_no_duplica(self):
        tablas = {base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}
        with gf.Corrida(tablas=tablas, sesiones_kw={"corte_tras_guardar": True}) as c:
            codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
            self.assertEqual(codigo, 502, datos)
            self.assertTrue(datos.get("sin_confirmar"), datos)
            self.assertEqual(len(copias(c, 11, SESION)), 1, "la copia quedó guardada UNA vez, aunque la respuesta se cortó")
            self.assertEqual(len(copias(c, 12, SESION)), 1, "la de la que sobra no se borró: la unión se paró antes")
            c.sesiones.corte_tras_guardar = False
            codigo2, datos2 = personas.continuar_union(11)
            self.assertEqual(codigo2, 200, datos2)
            self.assertEqual(len(copias(c, 11, SESION)), 1, "continuar no duplica")
            self.assertEqual(copias(c, 12, SESION), [])

    def test_A7_lenta_con_la_copia_guardada_y_continuar_no_duplica(self):
        tablas = {base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}
        with gf.Corrida(tablas=tablas, sesiones_kw={"lenta": True, "pausa_lenta": 3}) as c:
            codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
            self.assertEqual(codigo, 502, datos)
            self.assertTrue(datos.get("sin_confirmar"), datos)
            self.assertEqual(len(copias(c, 11, SESION)), 1)
            c.sesiones.lenta = False
            base.SESIONES_TOPE_SEG = 10          # ya no hay doble lento (el parche de la corrida lo devuelve al salir)
            codigo2, datos2 = personas.continuar_union(11)
            self.assertEqual(codigo2, 200, datos2)
            self.assertEqual(len(copias(c, 11, SESION)), 1, "continuar no duplica")
            self.assertEqual(copias(c, 12, SESION), [])

    def test_A13_deshacer_devuelve_la_asistencia_con_su_titulo_original(self):
        """Deshacer crea otra vez, en la ficha que sobró, la asistencia con el titulo que tenía (no el de la que quedó)."""
        with gf.Corrida(tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}) as c:
            cod, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
            self.assertEqual(cod, 200, datos)
            cod2, datos2 = personas_portal_escritura.responder("deshacer", "/api/portal-personas/11/unir/deshacer", ("11",), b"", QUIEN)
            self.assertEqual(cod2, 200, datos2)
            self.assertEqual(copias(c, 11, SESION), [], "la copia de la que quedó se borró")
            vueltas = copias(c, 12, SESION)
            self.assertEqual(len(vueltas), 1)
            self.assertEqual(vueltas[0]["titulo"], gf.ASISTENCIA["titulo"], "el titulo es el de antes de la unión")
            self.assertEqual(vueltas[0]["checkin_at"], gf.ASISTENCIA["checkin_at"], "la fecha es la de antes de la unión")

    def test_A8_dos_uniones_a_la_vez_una_sola_copia(self):
        tablas = {base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}
        with gf.Corrida(tablas=tablas) as c:
            def pedir(_):
                return personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)[0]
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                codigos = list(ex.map(pedir, range(8)))
            self.assertEqual(set(codigos), {200}, codigos)      # la misma clave: la unión se contesta igual a todos (idempotente)
            self.assertEqual(len(c.doble.tablas[gf.T_U]), 1, "una sola unión, no ocho")
            self.assertEqual(len(copias(c, 11, SESION)), 1, "dos a la vez no duplican la copia")
            self.assertEqual(copias(c, 12, SESION), [])


    def test_A11_sin_checkin_at_la_union_no_termina_y_lo_dice(self):
        """Sesiones contesta 400 «checkin_at tiene que ser una fecha-hora» a una alta sin fecha (medido en el banco, abajo). Si una
        asistencia de la ficha que sobra no tiene fecha, la copia falla: la unión NO termina, dice «no se confirmó», no duplica y no
        borra la que sobra. Qué hacer con esas filas es decisión de Tiziano (pendiente: medir cuántas hay en producción)."""
        filas = gf.asistencias((901, 12, SESION))
        filas[0]["checkin_at"] = None
        with gf.Corrida(tablas={base.T_ASISTENCIAS: filas}) as c:
            codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
        self.assertEqual(codigo, 502, datos)
        self.assertTrue(datos.get("sin_confirmar"), datos)
        self.assertEqual(copias(c, 11, SESION), [])
        self.assertEqual(len(copias(c, 12, SESION)), 1)

    def test_A12_sesiones_con_la_base_caida_contesta_503_y_no_se_guarda(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION))}) as c:
            c.sesiones.falla_escritura_503 = True
            codigo, datos = personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), QUIEN)
        self.assertEqual(codigo, 502, datos)
        self.assertEqual(copias(c, 11, SESION), [])
        self.assertEqual(len(copias(c, 12, SESION)), 1)


# Lo que contestó el Sesiones REAL (la App de registro, main con `abcbc2aa`), medido el 20-dic-2026 en el banco de Sesiones
# (127.0.0.1, datos inventados): (metodo, cuerpo, llave, código esperado). El doble tiene que contestar lo mismo.
CONTRATO_REAL = [
    ("GET", None, "lectura", 200),
    ("GET", None, "ninguna", 401),
    ("GET", None, "escritura", 401),
    ("POST", {"persona_id": 5, "sesion_id": 7, "checkin_at": "2026-10-01T10:00:00Z", "titulo": "Ana", "registrado_por": "Prueba"},
     "escritura", 201),
    ("POST", {"persona_id": 5, "sesion_id": 7, "checkin_at": "2026-10-02T10:00:00Z", "titulo": "Ana", "registrado_por": "Prueba"},
     "escritura", 200),
    ("POST", {"persona_id": 6, "sesion_id": 7, "checkin_at": "2026-10-01T10:00:00Z", "titulo": "x"}, "ninguna", 401),
    ("POST", {"persona_id": 6, "sesion_id": 7, "checkin_at": "2026-10-01T10:00:00Z", "titulo": "x"}, "lectura", 401),
    ("POST", {"persona_id": 6, "sesion_id": 7, "checkin_at": "2026-10-01T10:00:00Z", "titulo": 5}, "escritura", 400),
    ("POST", {"persona_id": 6, "sesion_id": 7, "titulo": "x"}, "escritura", 400),
    ("POST", {"persona_id": 6, "sesion_id": 7, "checkin_at": None, "titulo": "x"}, "escritura", 400),
    ("POST", {"persona_id": 6, "sesion_id": 7, "checkin_at": "ayer", "titulo": "x"}, "escritura", 400),
    ("POST", {"persona_id": 0, "sesion_id": 7, "checkin_at": "2026-10-01T10:00:00Z", "titulo": "x"}, "escritura", 400),
    ("POST", [1, 2], "escritura", 400),
]


class ContratoDelDoble(unittest.TestCase):
    """El doble contesta los códigos que contestó Sesiones de verdad (tabla `CONTRATO_REAL`)."""

    def test_A10_el_doble_contesta_como_sesiones_real(self):
        import urllib.error
        import urllib.request
        filas = [dict(gf.ASISTENCIA, Id=1, persona_id=1, sesion_id=1)]      # otra ficha y otra sesión: la persona 5 / sesión 7 empiezan libres
        doble = doble_sesiones.DobleSesiones(filas, lambda *a, **k: None)
        url = doble.arrancar()
        try:
            llaves = {"lectura": {"X-Personas-Lectura-Llave": doble_sesiones.LLAVE_LECTURA},
                      "escritura": {"X-Personas-Registro-Escritura-Llave": doble_sesiones.LLAVE_ESCRITURA},
                      "ninguna": {}}
            for metodo, cuerpo, llave, esperado in CONTRATO_REAL:
                ruta = "/api/asistencias?persona_id=5" if metodo == "GET" else "/api/asistencias"
                datos = None if cuerpo is None else json.dumps(cuerpo).encode()
                cab = dict(llaves[llave], **({"Content-Type": "application/json"} if datos is not None else {}))
                r = urllib.request.Request(url + ruta, data=datos, method=metodo, headers=cab)
                try:
                    with urllib.request.urlopen(r, timeout=5) as x:
                        codigo = x.status
                except urllib.error.HTTPError as e:
                    codigo = e.code
                self.assertEqual(codigo, esperado, (metodo, cuerpo, llave))
        finally:
            doble.parar()


class ClienteDeAsistencias(unittest.TestCase):
    """El cliente contra el doble: la forma de lo que devuelve y los errores que levanta."""

    def setUp(self):
        self.filas = [dict(gf.ASISTENCIA, Id=1, persona_id=5, sesion_id=7)]
        self.doble = doble_sesiones.DobleSesiones(self.filas, lambda *a, **k: None)
        url = self.doble.arrancar()
        self.parches = [mock.patch.object(base, "SESIONES_BASE", url),
                        mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", doble_sesiones.LLAVE_LECTURA),
                        mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", doble_sesiones.LLAVE_ESCRITURA)]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        self.doble.parar()

    def test_A9_leer_alta_y_errores(self):
        lista = asistencias_sesiones.leer_de_persona(5)
        self.assertEqual([f["Id"] for f in lista], [1])
        self.assertEqual(set(lista[0]), {"Id", "titulo", "checkin_at", "registrado_por", "persona_id", "sesion_id"})
        self.assertEqual(asistencias_sesiones.alta(7, 5, "2026-10-01T10:00:00Z", "t", "Prueba"), (1, True))
        self.assertEqual(asistencias_sesiones.alta(7, 6, "2026-10-01T10:00:00Z", "t", "Prueba")[1], False)
        with mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", "otra"):
            with self.assertRaises(asistencias_sesiones.SesionesRechazo) as ctx:
                asistencias_sesiones.alta(7, 6, "2026-10-01T10:00:00Z", "t", "Prueba")
        self.assertEqual(ctx.exception.codigo, 401)
        with mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", ""):
            with self.assertRaises(asistencias_sesiones.SesionesSinLlave):
                asistencias_sesiones.leer_de_persona(5)
        self.doble.caidas = {"GET"}
        with self.assertRaises(asistencias_sesiones.SesionesRechazo):
            asistencias_sesiones.leer_de_persona(5)


class BorrarEnSesiones(unittest.TestCase):
    """El borrado de una asistencia por `DELETE /api/asistencias/<Id>` con la llave de escritura (P1 de P6, decidido por la sala)."""

    def setUp(self):
        self.filas = [dict(gf.ASISTENCIA, Id=1, persona_id=5, sesion_id=7), dict(gf.ASISTENCIA, Id=2, persona_id=5, sesion_id=8)]
        self.doble = doble_sesiones.DobleSesiones(self.filas, lambda *a, **k: None)
        url = self.doble.arrancar()
        self.parches = [mock.patch.object(base, "SESIONES_BASE", url),
                        mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", doble_sesiones.LLAVE_LECTURA),
                        mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", doble_sesiones.LLAVE_ESCRITURA),
                        mock.patch.object(base, "SESIONES_TOPE_SEG", 10)]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        self.doble.parar()

    def _ids(self):
        return sorted(f["Id"] for f in self.filas)

    def test_B1_borra_con_la_llave_de_escritura_y_queda_fuera(self):
        self.assertEqual(asistencias_sesiones.borrar(1, 5), "borrada")
        self.assertEqual(self._ids(), [2])
        self.assertEqual(self.doble.peticiones[-1], "DELETE")

    def test_B2_ya_no_existe_es_lo_mismo_que_borrada(self):
        self.assertEqual(asistencias_sesiones.borrar(99, 5), "ya_no_existia")
        self.assertEqual(self._ids(), [1, 2])

    def test_B3_la_llave_de_lectura_no_borra(self):
        with mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", doble_sesiones.LLAVE_LECTURA):
            with self.assertRaises(asistencias_sesiones.SesionesRechazo) as ctx:
                asistencias_sesiones.borrar(1, 5)
        self.assertEqual(ctx.exception.codigo, 401)
        self.assertEqual(self._ids(), [1, 2])

    def test_B4_sin_llave_no_llama(self):
        with mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", ""):
            with self.assertRaises(asistencias_sesiones.SesionesSinLlave):
                asistencias_sesiones.borrar(1, 5)
        self.assertNotIn("DELETE", self.doble.peticiones)
        self.assertEqual(self._ids(), [1, 2])

    def test_B5_base_de_sesiones_caida_no_borra_y_lo_dice(self):
        self.doble.falla_escritura_503 = True
        with self.assertRaises(asistencias_sesiones.SesionesRechazo) as ctx:
            asistencias_sesiones.borrar(1, 5)
        self.assertEqual(ctx.exception.codigo, 503)
        self.assertEqual(self._ids(), [1, 2])

    def test_B6_cortada_antes_de_guardar_se_relee_y_no_se_da_por_borrada(self):
        self.doble.caidas = {"DELETE"}
        with self.assertRaises(asistencias_sesiones.SesionesNoContesto):
            asistencias_sesiones.borrar(1, 5)
        self.assertEqual(self._ids(), [1, 2])

    def test_B7_cortada_tras_borrar_se_relee_y_queda_borrada(self):
        self.doble.corte_tras_guardar = True
        self.assertEqual(asistencias_sesiones.borrar(1, 5), "borrada")
        self.assertEqual(self._ids(), [2])
        self.assertEqual(self.doble.cortes, 1)

    def test_B8_error_de_Sesiones_sin_guardar_se_levanta(self):
        self.doble.falla_en = ("DELETE", 1)
        with self.assertRaises(asistencias_sesiones.SesionesRechazo) as ctx:
            asistencias_sesiones.borrar(1, 5)
        self.assertEqual(ctx.exception.codigo, 500)
        self.assertEqual(self._ids(), [1, 2])


class UnionBorraEnSesiones(unittest.TestCase):

    def test_A14_la_union_borra_la_que_sobra_por_sesiones_y_no_por_nocodb(self):
        tablas = {base.T_ASISTENCIAS: gf.asistencias((901, 12, SESION), (902, 12, 8))}
        codigo, datos, c = gf.correr_union(CUERPO, tablas=tablas)
        self.assertEqual(codigo, 200, datos)
        self.assertEqual(escrituras_nocodb_de_asistencias(c), [])
        borrados = [p for p in c.doble.pedidos if p["metodo"] == "DELETE" and p.get("origen") == "sesiones"]
        self.assertEqual(sorted(int(p["ruta"].rsplit("/", 1)[1]) for p in borrados), [901, 902])
        self.assertEqual(copias(c, 12, SESION) + copias(c, 12, 8), [])


if __name__ == "__main__":
    unittest.main()
