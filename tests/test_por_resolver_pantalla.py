# -*- coding: utf-8 -*-
"""La pantalla «Por resolver» (`disenos/fichas-por-resolver-lucy` §5 y §6, maqueta en `disenos/personas-interfaz/por-resolver`).

  S*  Lo que el programa le da a la pantalla: los grupos parecidos (solo aquí, nunca a Lucy), dos personas a la vez, el toque repetido,
      la última pasada de Lucy y la base caída.
  V*  Lo ya resuelto se reconoce por caso y versión: una tarjeta con dos preguntas, y una ficha que vuelve a salir.
  J*  La pantalla ejecutada (`jsc` + `dom_falso.js`): solo ver, no carga, vacía, un toque, el toque repetido, otra persona, no se sabe.
"""
import contextlib
import io
import json
import sys
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas  # noqa: E402
import personas_resolver as R  # noqa: E402
import test_pantallas as tp  # noqa: E402
import test_pantallas_unir_borrar as ub  # noqa: E402
import test_resolver_lucy as rl  # noqa: E402

E = rl.E
_callado = rl._callado


class Gemelas(rl._Caso):
    """Dos fichas que se llaman igual y ningún aviso."""
    FILAS = [{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001", "email": "ana@ejemplo.test"},
             {"Id": 2, "nombre": "Ana Prueba", "telefono": "8095550002", "email": ""}]

    def pantalla(self):
        codigo, d = _callado(R.casos_de_pantalla)
        self.assertEqual(codigo, 200, d)
        return d

    def test_S1_el_grupo_sale_en_la_pantalla_y_nunca_a_lucy(self):
        d = self.pantalla()
        self.assertEqual(d["total"]["casos"], 1, d)
        c = d["casos"][0]
        self.assertEqual((c["tipo"], c["lucy"]["por_que"], [a["asunto"] for a in c["asuntos"]]), ("fichas", "grupo", ["unir"]), c)
        self.assertTrue(c["grupo"]["titulo"], c)
        self.assertEqual(_callado(R.casos, {})[1]["casos"], [])
        self.assertEqual(self.pedir(c, [{"asunto": "unir", "accion": "no_es_la_misma"}])[0], 409)
        self.assertFalse(personas.no_son_la_misma(1, 2))

    def test_S2_dos_personas_a_la_vez_y_el_toque_repetido(self):
        c = self.pantalla()["casos"][0]
        accion = [{"asunto": "unir", "accion": "no_es_la_misma"}]
        codigo, primero = self.pedir(c, accion, persona="Tere")
        self.assertEqual((codigo, primero["estado"]), (200, "resuelto"), primero)
        antes = self.sql("SELECT count(*) FROM %s.bandeja_personas" % E)
        codigo, repetido = self.pedir(c, accion, persona="Tere")
        self.assertEqual((codigo, repetido.get("ya_estaba"), repetido.get("resolucion")), (200, True, primero["resolucion"]), repetido)
        codigo, otra = self.pedir(c, accion, persona="Rosi")
        self.assertEqual((codigo, otra["estado"], otra["por"]), (409, "ya_resuelto", "Tere"), otra)
        codigo, distinto = self.pedir(c, [{"asunto": "unir"}], persona="Tere")
        self.assertEqual((codigo, distinto["estado"]), (409, "ya_resuelto"), distinto)
        self.assertEqual(self.sql("SELECT count(*) FROM %s.bandeja_personas" % E), antes)
        self.assertEqual(self.pantalla()["casos"], [])
        hechas = _callado(R.resueltas_de_pantalla)[1]["resueltas"]
        self.assertEqual([(x["quien"], x["nombres"]) for x in hechas], [("persona", {"1": "Ana Prueba", "2": "Ana Prueba"})], hechas)

    def test_S3_la_base_caida_no_es_una_lista_vacia(self):
        with mock.patch.object(R, "calcular_casos", side_effect=RuntimeError("caída")):
            codigo, d = _callado(R.casos_de_pantalla)
        self.assertEqual((codigo, d.get("sin_confirmar"), "casos" in d), (502, True, False), d)


class Versiones(rl._Caso):
    """Un aviso con otro nombre y otro teléfono: una tarjeta con dos preguntas, y su id de caso es el de la ficha."""

    def aviso(self, **d):
        _callado(personas.apuntar_aviso_de_google, "otro_valor", 1, None, dict({"origen": "google"}, **d))

    def pantalla(self):
        codigo, d = _callado(R.casos_de_pantalla)
        self.assertEqual(codigo, 200, d)
        return d["casos"]

    def dos_preguntas(self):
        self.aviso(nombre="Carlos Prueba", telefono_dicho="8095550099")
        c = self.pantalla()[0]
        nombre, dato = [a["id"] for a in c["asuntos"]]
        return c, [{"asunto": nombre, "nombre": "Carlos Prueba"}], [{"asunto": dato}]

    def a_la_vez(self, c, pedidos):
        """`pedidos`: `(persona, acciones)`. Todos salen con la misma pantalla."""
        salidas = [None] * len(pedidos)
        def uno(i, persona, acciones):
            salidas[i] = R.resolver({"caso": c["caso"], "version": c["version"], "acciones": acciones}, persona=persona)
        hilos = [threading.Thread(target=uno, args=(i,) + p) for i, p in enumerate(pedidos)]
        with contextlib.redirect_stdout(io.StringIO()):
            for h in hilos:
                h.start()
            for h in hilos:
                h.join(120)
        return salidas

    def test_V1_con_una_pregunta_abierta_no_se_dice_que_ya_lo_resolvieron(self):
        c, nombre, dato = self.dos_preguntas()
        self.assertEqual(self.pedir(c, nombre, persona="Tere")[1]["estado"], "parcial")
        antes = self.todo()
        for quien, acciones in (("Tere", dato), ("Rosi", dato), ("Rosi", nombre)):
            with self.subTest(quien=quien, acciones=acciones):
                codigo, d = self.pedir(c, acciones, persona=quien)
                self.assertEqual((codigo, d["estado"]), (409, "ya_no_aplica"), d)
        self.assertEqual((self.todo(), len(self.lista()), len(self.pantalla()[0]["asuntos"])), (antes, 1, 1))
        self.assertEqual(self.pedir(self.pantalla()[0], dato, persona="Rosi")[1]["estado"], "resuelto")

    def test_V2_la_ficha_que_vuelve_a_salir_no_contesta_con_lo_de_antes(self):
        self.aviso(nombre="Carlos Prueba", telefono_dicho="8095550001")
        viejo = self.pantalla()[0]
        deja = [{"asunto": "nombre", "nombre": "Ana Prueba"}]
        self.assertEqual(self.pedir(viejo, deja, persona="Rosi")[1]["estado"], "resuelto")
        self.aviso(nombre="Pedro Otro", telefono_dicho="8095550001")
        nuevo = self.pantalla()[0]
        self.assertEqual(nuevo["caso"], viejo["caso"])
        self.aviso(nombre="Luis Tercero", telefono_dicho="8095550001")        # cambia con la pantalla abierta
        antes = self.todo()
        for quien, acciones in (("Rosi", deja), ("Tere", [{"asunto": "nombre", "nombre": "Pedro Otro"}])):
            with self.subTest(quien=quien):
                codigo, d = self.pedir(nuevo, acciones, persona=quien)
                self.assertEqual((codigo, d["estado"]), (409, "ya_no_aplica"), d)
        self.assertEqual((self.todo(), len(self.lista()), len(self.pantalla())), (antes, 1, 1))
        codigo, d = self.pedir(self.pantalla()[0], deja, persona="Rosi")       # recargada, su botón sí decide
        self.assertEqual((codigo, d["estado"], d.get("ya_estaba"), len(self.lista())), (200, "resuelto", None, 2), d)

    def test_V3_dos_personas_a_la_vez_una_sola_decide(self):
        c, nombre, dato = self.dos_preguntas()
        salidas = self.a_la_vez(c, [("Tere", nombre), ("Rosi", dato)])
        self.assertEqual(sorted((codigo, d["estado"]) for codigo, d in salidas), [(200, "parcial"), (409, "ya_no_aplica")], salidas)
        self.assertEqual((len(self.lista()), len(self.pantalla()[0]["asuntos"])), (1, 1))

    def test_V4_el_mismo_boton_tras_cortarse_la_respuesta_no_decide_dos_veces(self):
        c, nombre, _ = self.dos_preguntas()
        salidas = self.a_la_vez(c, [("Tere", nombre)] * 10)                   # la primera respuesta «se perdió»; las demás repiten
        self.assertEqual([codigo for codigo, _ in salidas], [200] * 10, salidas)
        self.assertEqual(sum(1 for _, d in salidas if d.get("ya_estaba")), 9, salidas)
        self.assertEqual(len({d["resolucion"] for _, d in salidas}), 1, salidas)
        codigo, d = self.pedir(c, nombre, persona="Tere")
        self.assertEqual((codigo, d["ya_estaba"]), (200, True), d)
        self.assertEqual((len(self.lista()), self.notas().count("antes: «Ana Prueba»")), (1, 1))

    def test_V5_lo_resuelto_dice_de_que_caso_es(self):
        c, nombre, _ = self.dos_preguntas()
        self.pedir(c, nombre, persona="Tere")
        self.assertEqual([x["caso"] for x in _callado(R.resueltas_de_pantalla)[1]["resueltas"]], [c["caso"]])


class Paso(unittest.TestCase):
    """S4: cuándo se dice que Lucy no pasó. S5: quién deja anotada la pasada."""

    def test_S4_el_atraso(self):
        hora = lambda d, h: datetime(2026, 12, d, h, 0, tzinfo=R.RD)
        paso = "2026-12-25T13:00:00+00:00"                                # 25 dic, 9:00 a. m. en Santo Domingo
        self.assertIsNone(R.atraso_de_lucy(None, hora(26, 15)))           # nunca anotada: no se sabe
        self.assertIsNone(R.atraso_de_lucy(paso, hora(26, 9)))            # todavía no es hora
        self.assertEqual(R.atraso_de_lucy(paso, hora(26, 10)), {"fecha": "2026-12-25", "hora": "09:00", "ayer": True})
        self.assertEqual(R.atraso_de_lucy(paso, hora(28, 8))["ayer"], False)
        self.assertIsNone(R.atraso_de_lucy("2026-12-26T13:05:00+00:00", hora(26, 10)))

    def test_S5_la_pasada_la_anota_lucy_y_no_la_pantalla(self):
        m = tp.Mundo(entorno_extra={"PERSONAS_LUCY_LLAVE": "llave-de-lucy-de-prueba"})
        self.addCleanup(m.cerrar)
        m.sesiones.boletos["b"] = {"tecnico_id": 20, "nombre": "Persona de Prueba", "permisos": ["personas"]}
        cookie = m.entrar("b")
        filas = lambda: [f for f in m.doble.tablas[base.T_BANDEJA_PERSONAS] if f.get("clave") == "lucy-paso"]
        self.assertEqual(m.pedir("GET", "/ui/api/por-resolver/casos", cookie=cookie)[0], 200)
        self.assertEqual(filas(), [])
        llave = {"X-Personas-Lucy-Llave": "llave-de-lucy-de-prueba"}
        for _ in range(2):
            self.assertEqual(m.pedir("POST", R.RUTA_CASOS, cuerpo={}, cabeceras=llave)[0], 200)
        self.assertEqual(len(filas()), 1, filas())


UI = "/ui/api/por-resolver"
RAIZ_P = "/personas/por-resolver"


def caso(**mas):
    c = {"caso": "c1", "version": "v1", "tipo": "ficha", "lucy": {"puede": True, "por_que": None}, "dejado": None,
         "fichas": [{"id": 9002, "nombre": "Marea Prueba", "telefono": "8095550102", "correo": "", "visitas": "0", "ultima_visita": ""}],
         "asuntos": [{"asunto": "nombre", "id": "nombre", "nombres": [{"nombre": "Marea Prueba", "fuentes": ["ficha"]},
                                                                   {"nombre": "Carlos Prueba", "fuentes": ["google"]}]}]}
    c.update(mas)
    return c


def servidor(casos=None, resueltas=(), atraso=None, **mas):
    casos = [caso()] if casos is None else casos
    r = {"GET /ui/api/yo": [200, {"permisos": ["personas"]}],
         "GET " + UI + "/casos": [200, {"ok": True, "total": {"casos": len(casos)}, "casos": casos, "natalia": "", "lucy_atraso": atraso, "etiquetas": {}}],
         "GET " + UI + "/resueltas": [200, {"ok": True, "resueltas": list(resueltas)}],
         "GET /ui/api/portal-personas/por-resolver": [200, {"ok": True, "resueltos": [], "abiertos": [], "avisos_puerta": []}]}
    r.update(mas)
    return r


def correr(guion, srv, antes=""):
    return ub.correr(guion, srv, ruta=RAIZ_P, antes=antes)


DECIDIR = "POST " + UI + "/decidir"


class Js(unittest.TestCase):
    def posts(self, e):
        return [p for p in e["pedidos"] if p["clave"].startswith("POST")]

    def test_J1_solo_ver_ensena_los_casos_sin_botones_de_decidir(self):
        hecha = {"resolucion": 3, "quien": "lucy", "estado": "hecha", "puede_deshacer": True, "google": "hecho", "fichas": [9001],
                 "nombres": {}, "cuando": "2026-12-26T13:00:00+00:00", "hecho": [{"asunto": "nombre", "ficha": 9001, "antes": "A", "ahora": "B"}]}
        e = correr("await tocar('Resueltas por Lucy')", servidor(resueltas=[hecha]), antes=ub.SOLO_VER)
        self.assertIn("Puso «B»", e["texto"])
        for t, _ in e["botones"]:
            self.assertNotIn("Deshacer", t)
        e = correr("", servidor(), antes=ub.SOLO_VER)
        self.assertIn("Carlos Prueba", e["texto"])
        for t, _ in e["botones"]:
            self.assertFalse(t.startswith(("Poner", "Dejar", "Escribir", "Guardar", "Volver a")), t)

    def test_J2_no_carga_y_vacia_no_se_parecen(self):
        e = correr("", servidor(**{"GET " + UI + "/casos": [502, {"error": "x", "sin_confirmar": True}]}))
        self.assertIn("No se pudo cargar esta lista. No quiere decir que esté vacía.", e["texto"])
        self.assertNotIn("No hay nada por resolver.", e["texto"])
        self.assertIn("Volver a intentar", [b[0] for b in e["botones"]])
        e = correr("", servidor(casos=[]))
        self.assertIn("No hay nada por resolver.", e["texto"])

    def test_J3_un_toque_manda_una_vez_y_dice_lo_que_quedo(self):
        hecho = [{"asunto": "nombre", "ficha": 9002, "antes": "Marea Prueba", "ahora": "Carlos Prueba"}]
        hecha = {"resolucion": 7, "quien": "persona", "por": "Persona: Tere", "estado": "hecha", "google": "pendiente", "fichas": [9002],
                 "nombres": {}, "cuando": "2026-12-26T13:00:00+00:00", "puede_deshacer": True, "hecho": hecho}
        srv = servidor(resueltas=[hecha], **{DECIDIR: [200, {"ok": True, "estado": "resuelto", "resolucion": 7, "hecho": hecho, "google": "pendiente"}]})
        e = correr("await tocar('Poner «Carlos Prueba»')", srv)
        posts = self.posts(e)
        self.assertEqual([p["cuerpo"] for p in posts], [{"caso": "c1", "version": "v1", "acciones": [{"asunto": "nombre", "nombre": "Carlos Prueba"}]}])
        self.assertIn("Quedó «Carlos Prueba» en la ficha.", e["texto"])
        self.assertIn("Falta pasarlo a Google", e["texto"])

    def test_J4_mientras_guarda_no_hay_boton_que_tocar(self):
        e = correr("await tocar('Poner «Carlos Prueba»')", servidor(**{DECIDIR: "cuelga"}))
        self.assertEqual(len(self.posts(e)), 1)
        self.assertIn("Guardando…", e["texto"])
        self.assertEqual([t for t, _ in e["botones"] if t.startswith(("Poner", "Dejar", "Escribir"))], [])

    def test_J5_otra_persona_no_se_sabe_y_sin_conexion(self):
        casos = (([409, {"ok": False, "estado": "ya_resuelto", "por": "Tiziano"}], "Tiziano ya resolvió este caso. No se cambió nada."),
                 ([502, {"ok": False, "sin_confirmar": True}], "No se sabe si quedó hecho."),
                 ("caida", "No se sabe si quedó hecho."),
                 ([409, {"ok": False, "estado": "ya_no_aplica"}], "Este caso cambió desde que lo abriste. No se cambió nada."))
        for respuesta, frase in casos:
            with self.subTest(respuesta=respuesta):
                e = correr("await tocar('Poner «Carlos Prueba»')", servidor(**{DECIDIR: respuesta}))
                self.assertIn(frase, e["texto"])
                self.assertNotIn("Quedó «", e["texto"])

    def test_J7_la_linea_deshecha_dice_faltan_solo_si_el_caso_esta(self):
        deshecha = {"resolucion": 3, "caso": "c1", "quien": "lucy", "estado": "deshecha", "puede_deshacer": False, "google": "no_hace_falta",
                    "fichas": [9002], "nombres": {}, "cuando": "2026-12-26T13:00:00+00:00",
                    "hecho": [{"asunto": "nombre", "ficha": 9002, "antes": "Marea Prueba", "ahora": "Carlos Prueba"}]}
        for casos, esta in ((None, True), ([], False), ([caso(caso="otro")], False)):
            with self.subTest(casos=casos):
                e = correr("await tocar('Resueltas por Lucy')", servidor(casos=casos, resueltas=[deshecha]))
                self.assertIn("Volvió «Marea Prueba».", e["texto"])
                self.assertEqual("El caso está en «Faltan»." in e["texto"], esta, e["texto"])

    def test_J8_la_pregunta_que_ya_no_esta_deja_dicho_que_no_se_cambio_nada(self):
        queda = caso(version="v2", asuntos=[{"asunto": "nada", "id": "nada"}])
        e = correr("RUTAS['GET %s/casos'][1].casos = [%s]; await tocar('Poner «Carlos Prueba»')" % (UI, json.dumps(queda)),
                   servidor(**{DECIDIR: [409, {"ok": False, "estado": "ya_no_aplica"}]}))
        self.assertIn("Este caso cambió desde que lo abriste. No se cambió nada.", e["texto"])
        self.assertTrue([t for t, _ in e["botones"] if t.startswith("Cerrar el aviso")], e["botones"])

    def test_J6_lucy_no_paso_hoy(self):
        e = correr("", servidor(atraso={"fecha": "2026-12-25", "hora": "09:00", "ayer": True}))
        self.assertIn("Lucy no pudo revisar hoy. La última vez fue ayer, 25 dic, 9:00 a. m. Puedes decidir igual.", e["texto"])
        self.assertNotIn("Lucy no pudo revisar", correr("", servidor())["texto"])


if __name__ == "__main__":
    unittest.main()
