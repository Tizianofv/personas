# -*- coding: utf-8 -*-
"""Resolver lo que está «por resolver» (`disenos/fichas-por-resolver-lucy`, CONTRATO.md) y «el nombre correcto también en Google».
Postgres de verdad; Google va doblado (el doble de `test_google_contactos_reloj`).

  N*  La vuelta de Google: lo corregido a mano pasa al otro lado; lo que parece de otra persona, no; la primera vuelta no cambia nombres.
  R*  `casos`, `resolver`, `deshacer` y `resueltas`: la prueba, contar, dos a la vez, cortes, Google caído y lo cambiado después.
  U*  Unir: la regla 3, «no es la misma» y deshacer.
  W*  Las puertas: la llave de Lucy y la cookie del panel.
"""
import contextlib
import io
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import corrida_union as cu  # noqa: E402
import google_contactos  # noqa: E402
import nombres  # noqa: E402
import personas  # noqa: E402
import personas_por_resolver  # noqa: E402
import personas_resolver as R  # noqa: E402
import test_google_contactos_reloj as G  # noqa: E402
import test_pantallas as tp  # noqa: E402

E = G.E
UNA = [{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001", "email": "ana@ejemplo.test"}]


def _callado(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class _Caso(G._Base):
    FILAS = UNA
    GOOGLE = "Ana Prueba"

    def setUp(self):
        super().setUp()
        self.google.gente = [G.contacto("people/a", self.GOOGLE, ["+1 809-555-0001"], ["ana@ejemplo.test"])]
        self.assertEqual(self.correr(), "ok")

    def correr(self, *a, **k):
        return _callado(super().correr, *a, **k)

    def nombre(self, fid=1):
        return self.sql("SELECT nombre FROM %s.personas WHERE id = %%s" % E, fid)[0][0]

    def notas(self, fid=1):
        return self.sql("SELECT notas FROM %s.personas WHERE id = %%s" % E, fid)[0][0] or ""

    def visto(self, fid=1):
        return json.loads(self.sql("SELECT google_visto FROM %s.personas WHERE id = %%s" % E, fid)[0][0] or "{}")

    def en_google(self, rn="people/a"):
        return self.google.persona(rn)["names"][0]["displayName"]

    def cambiar_en_google(self, nombre, rn="people/a"):
        self.google.persona(rn)["names"] = [{"displayName": nombre}]

    def casos(self):
        codigo, d = _callado(R.casos, {})
        self.assertEqual(codigo, 200, d)
        return d["casos"]

    def pedir(self, caso, acciones=None, persona=None, **extra):
        cuerpo = dict({"caso": caso["caso"], "version": caso["version"]}, **extra)
        if not persona:
            cuerpo.setdefault("quien_pidio", "modelo")
        if acciones is not None:
            cuerpo["acciones"] = acciones
        return _callado(R.resolver, cuerpo, persona=persona)

    def deshacer(self, rid, **k):
        persona = k.pop("persona", None)
        cuerpo = dict({"resolucion": rid}, **k)
        if not persona:
            cuerpo["quien_pidio"] = "Prueba"
        return _callado(R.deshacer, cuerpo, persona=persona)

    def lista(self):
        return _callado(R.resueltas, {})[1]["resueltas"]

    def bandeja(self):
        return self.sql("SELECT estado, tipo_aviso, origen FROM %s.bandeja_personas WHERE origen <> 'lucy-resuelve' ORDER BY id" % E)

    def todo(self):
        return self.volcado(), [(p["resourceName"], p["names"], p.get("phoneNumbers"), p.get("emailAddresses")) for p in self.google.gente]


class NombresEnLaVuelta(_Caso):
    def test_N1_lo_que_ya_era_distinto_y_nadie_toco_no_cambia(self):
        # Como está hoy en producción: un par enlazado con nombres distintos (mismo nombre) y la huella vieja, sin `x`.
        self.cambiar_en_google("Ana Prueba Díaz")
        v = self.visto()
        v["g"]["n"] = nombres.huella(personas.clave_nombre("Ana Prueba Díaz"))
        del v["f"]["x"], v["g"]["x"]
        self.sql("UPDATE %s.personas SET google_visto = %%s" % E, json.dumps(v))
        for _ in range(2):
            self.correr()
            self.assertEqual((self.nombre(), self.en_google()), ("Ana Prueba", "Ana Prueba Díaz"))
        self.assertEqual(self.google.cambios, [])
        self.assertEqual(self.bandeja(), [])

    def test_N2_corregido_en_la_ficha_pasa_a_google_y_queda_lo_de_antes(self):
        self.poner(1, nombre="Anna Prueba")
        self.correr()
        self.assertEqual(self.en_google(), "Anna Prueba")
        self.assertIn("Google decía: «Ana Prueba»", self.notas())
        self.estable()

    def test_N3_corregido_en_google_pasa_a_la_ficha_sin_emoji(self):
        self.cambiar_en_google("Ana Pruebas 🎤")
        self.correr()
        self.assertEqual(self.nombre(), "Ana Pruebas")
        self.assertIn("antes: «Ana Prueba»", self.notas())
        self.assertEqual(self.en_google(), "Ana Pruebas 🎤")
        self.estable()

    def test_N4_solo_un_emoji_no_cambia_nada(self):
        self.cambiar_en_google("Ana Prueba 🎸")
        self.correr()
        self.assertEqual((self.nombre(), self.en_google(), self.google.cambios), ("Ana Prueba", "Ana Prueba 🎸", []))
        self.estable()

    def test_N5_una_tilde_corregida_tambien_pasa(self):
        self.poner(1, nombre="Aná Prueba")
        self.correr()
        self.assertEqual(self.en_google(), "Aná Prueba")
        self.estable()

    def test_N6_lo_que_parece_de_otra_persona_no_pasa(self):
        for lado, nuevo in (("google", "Mamá de Ana Prueba"), ("google", "Berta Otra"), ("personas", "Berta Otra")):
            with self.subTest(lado=lado, nuevo=nuevo):
                self.cambiar_en_google(nuevo) if lado == "google" else self.poner(1, nombre=nuevo)
                self.correr()
                self.assertEqual((self.nombre(), self.en_google()),
                                 ("Ana Prueba", nuevo) if lado == "google" else (nuevo, "Ana Prueba"))
                self.assertIn("google_distinto", [t for _, t, _ in self.bandeja()])
                self.estable()
                self.cambiar_en_google("Ana Prueba")
                self.poner(1, nombre="Ana Prueba")
                self.correr()

    def test_N7_cambiado_distinto_en_los_dos_no_cambia_ninguno(self):
        self.poner(1, nombre="Anna Prueba")
        self.cambiar_en_google("Ana Pruebas")
        self.correr()
        self.assertEqual((self.nombre(), self.en_google()), ("Anna Prueba", "Ana Pruebas"))
        self.assertEqual(self.bandeja(), [("por_resolver", "google_distinto", "google")])
        self.estable()

    def test_N8_google_falla_y_la_siguiente_lo_pasa(self):
        self.poner(1, nombre="Anna Prueba")
        with mock.patch.object(self.google, "pedir_json", side_effect=google_contactos.ErrorGoogle("pedido", 503)):
            self.correr()
        self.assertEqual(self.en_google(), "Ana Prueba")
        self.correr()
        self.assertEqual(self.en_google(), "Anna Prueba")

    def test_N9_la_misma_comparacion_en_los_dos_sitios(self):
        for dato, ficha in (("Ana 🎤", "Ana"), ("Ana", "Ana Prueba"), ("ANA PRUEBA.", "Aná Prueba"), ("Berta", "Ana")):
            with self.subTest(dato=dato):
                self.assertEqual(google_contactos._otra_persona(dato, ficha),
                                 personas_por_resolver._clase_por_nombre({"nombre": dato}, {"nombre": ficha}, {"nombre"}) != "cubierto")

    def test_N10_mas_corto_en_google_no_recorta_la_ficha_y_google_vuelve_al_completo(self):
        for corto in ("Ana", "ana 🎸", "Prueba"):
            with self.subTest(corto=corto):
                self.cambiar_en_google(corto)
                self.correr()
                self.assertEqual((self.nombre(), self.en_google()), ("Ana Prueba", "Ana Prueba"))
                self.assertIn("Google decía: «%s»" % corto, self.notas())
                self.estable()

    def test_N11_palabras_de_mas_en_google_no_pasan_solas_ni_se_pierden(self):
        for largo in ("Ana Prueba bajista", "Ana Prueba (Los Ejemplo)"):
            with self.subTest(largo=largo):
                self.sql("DELETE FROM %s.bandeja_personas" % E)
                self.cambiar_en_google(largo)
                self.correr()
                self.correr()
                self.assertEqual((self.nombre(), self.en_google()), ("Ana Prueba", largo))
                c = self.casos()[0]
                a = c["asuntos"][0]
                self.assertEqual((a["asunto"], a["regla1"], c["lucy"]["puede"]), ("nombre", None, True), c)
                self.assertEqual({x["clase"] for x in personas_por_resolver.calcular()[0]}, {"otra"})
                self.estable()
                self.poner(1, nombre="Ana Prueba")
                self.cambiar_en_google("Ana Prueba")
                self.correr()
        self.sql("DELETE FROM %s.bandeja_personas" % E)
        self.cambiar_en_google("Ana Prueba Muestra")
        self.correr()
        c = self.casos()[0]
        accion = {"asunto": "nombre", "nombre": "Ana Prueba Muestra", "regla": "juzgado",
                  "prueba": {"donde": "mensaje", "texto": "soy Ana Prueba Muestra"}}
        self.assertEqual(self.pedir(c, [accion])[1]["estado"], "resuelto")
        self.correr()
        self.assertEqual((self.nombre(), self.en_google()), ("Ana Prueba Muestra", "Ana Prueba Muestra"))


class Resolver(_Caso):
    """Google trae otro nombre con el mismo número: no se enlaza, queda el aviso (como los 13 abiertos de hoy)."""
    GOOGLE = "Carlos Muestra 🥁"                                # el nombre correcto va encima del adorno
    NUEVO = "Carlos Muestra"
    ACCION = {"asunto": "nombre", "nombre": "Carlos Muestra", "regla": "juzgado",
              "prueba": {"donde": "mensaje", "texto": "soy Carlos Muestra"}}

    def caso(self):
        casos = self.casos()
        self.assertEqual(len(casos), 1, casos)
        return casos[0]

    def test_R1_el_caso_trae_los_dos_nombres(self):
        c = self.caso()
        self.assertEqual((c["tipo"], c["avisos"], c["lucy"]["puede"]), ("ficha", 1, True))
        a = c["asuntos"][0]
        self.assertEqual((a["asunto"], a["actual"], [n["nombre"] for n in a["nombres"]], a["regla1"], a["pocas_letras"]),
                         ("nombre", "Ana Prueba", ["Ana Prueba", "Carlos Muestra"], None, False))

    def test_R2_contar_no_escribe(self):
        antes = self.todo()
        codigo, d = self.pedir(self.caso(), [self.ACCION], contar=True)
        self.assertEqual((codigo, d["estado"], d["google"], d["cerraria"]), (200, "contado", "pendiente", 1), d)
        self.assertEqual(self.todo(), antes)
        self.assertEqual(self.lista(), [])

    def test_R3_resolver_pasa_a_google_y_deshacer_devuelve_los_dos(self):
        codigo, d = self.pedir(self.caso(), [self.ACCION])
        self.assertEqual((codigo, d["estado"], d["google"]), (200, "resuelto", "pendiente"), d)
        self.assertEqual(self.nombre(), self.NUEVO)
        self.assertIn("antes: «Ana Prueba»", self.notas())
        self.assertEqual(self.casos(), [])
        self.assertEqual(self.lista()[0]["google"], "pendiente")
        self.correr()
        self.assertEqual(self.en_google(), self.NUEVO)
        self.assertEqual((self.lista()[0]["google"], self.ficha_de(1)["google_id"]), ("hecho", "people/a"))
        self.estable()
        codigo, u = self.deshacer(d["resolucion"])
        self.assertEqual((codigo, u["estado"], u["google"]), (200, "deshecha", "pendiente"), u)
        self.assertEqual(self.nombre(), "Ana Prueba")
        self.assertEqual(self.bandeja(), [("por_resolver", "google_distinto", "google")])
        self.correr()
        self.assertEqual(self.en_google(), "Carlos Muestra 🥁")
        self.assertEqual(self.lista()[0]["google"], "hecho")
        self.estable()
        c = self.caso()
        self.assertEqual(c["lucy"], {"puede": False, "por_que": "la_persona_lo_deshizo"})
        self.assertEqual(self.pedir(c, [self.ACCION])[1]["estado"], "la_persona_lo_deshizo")
        self.assertTrue(self.deshacer(d["resolucion"])[1]["ya_estaba"])
        codigo, p = self.pedir(c, [{"asunto": "nombre", "nombre": "Ana Muestra"}], persona="Tere")   # la persona sí puede
        self.assertEqual((codigo, p["estado"], self.nombre()), (200, "resuelto", "Ana Muestra"), p)

    def test_R4_veinte_a_la_vez_una_sola_escritura(self):
        c, salidas = self.caso(), []
        hilos = [threading.Thread(target=lambda: salidas.append(R.resolver(
            {"caso": c["caso"], "version": c["version"], "quien_pidio": "modelo", "acciones": [self.ACCION]}))) for _ in range(20)]
        with contextlib.redirect_stdout(io.StringIO()):
            for h in hilos:
                h.start()
            for h in hilos:
                h.join(120)
        self.assertEqual([s[0] for s in salidas], [200] * 20, salidas)
        self.assertEqual(len({s[1]["resolucion"] for s in salidas}), 1)
        self.assertEqual(sum(1 for s in salidas if s[1].get("ya_estaba")), 19)
        self.assertEqual((len(self.lista()), self.notas().count("antes: «Ana Prueba»")), (1, 1))

    def test_R5_lo_que_no_cumple_no_escribe(self):
        c, antes = self.caso(), self.todo()
        malas = (({"nombre": "Otro Cualquiera", "regla": "juzgado", "prueba": {"texto": "x"}}, "nombre_no_esta_en_el_caso"),
                 ({"nombre": self.NUEVO, "regla": "juzgado"}, "falta_prueba"),
                 ({"nombre": self.NUEVO, "regla": "1"}, "no_es_la_regla_1"),
                 ({"nombre": self.NUEVO, "regla": "2", "prueba": {"donde": "correo", "texto": "x@ejemplo.test"}}, "no_es_la_regla_2"))
        for accion, motivo in malas:
            with self.subTest(motivo=motivo):
                codigo, d = self.pedir(c, [dict(accion, asunto="nombre")])
                self.assertEqual((codigo, d.get("motivo")), (409, motivo), d)
        for persona in ({"accion": "no_cambiar"}, {"casilla": "email"}):
            self.assertEqual(self.pedir(c, [dict(persona, asunto="nombre")])[0], 400)
        self.assertEqual(self.pedir(dict(c, version="0" * 40), [self.ACCION])[1]["estado"], "ya_no_aplica")
        self.assertEqual(self.todo(), antes)
        self.poner(1, nombre="Ana Cambiada")                        # la ficha cambió entre leer y escribir
        self.assertEqual(self.pedir(c, [self.ACCION])[1]["estado"], "ya_no_aplica")
        self.assertEqual(self.nombre(), "Ana Cambiada")

    def test_R6_google_caido_queda_pendiente_y_se_repite(self):
        self.pedir(self.caso(), [self.ACCION])
        with mock.patch.object(self.google, "pedir_json", side_effect=google_contactos.ErrorGoogle("red", 0)):
            self.correr()
        self.assertEqual((self.en_google(), self.lista()[0]["google"]), ("Carlos Muestra 🥁", "pendiente"))
        self.correr()
        self.assertEqual((self.en_google(), self.lista()[0]["google"]), (self.NUEVO, "hecho"))

    def test_R7_deshacer_no_pisa_lo_cambiado_despues(self):
        d = self.pedir(self.caso(), [self.ACCION])[1]
        self.poner(1, nombre="Carla Muestra")
        antes = self.todo()
        codigo, u = self.deshacer(d["resolucion"])
        self.assertEqual((codigo, u["estado"], u["cambiado"]), (409, "ficha_cambio_despues", [{"ficha": 1, "casilla": "nombre"}]), u)
        self.assertEqual(self.todo(), antes)

    def test_R8_cortado_a_la_mitad_se_termina_y_se_deshace_a_lo_de_antes(self):
        c = self.caso()
        with mock.patch.object(R, "_escribir_filas", side_effect=RuntimeError("corte")):
            codigo, d = self.pedir(c, [self.ACCION])
        self.assertEqual((codigo, d["estado"]), (502, "sin_confirmar"), d)
        self.assertEqual(self.lista()[0]["estado"], "a_medias")
        codigo, d = self.pedir(self.caso(), [self.ACCION])
        self.assertEqual((codigo, d["estado"]), (200, "resuelto"), d)
        self.assertEqual([(x["estado"], x["hecho"][0]["antes"]) for x in self.lista()], [("hecha", "Ana Prueba")])
        self.assertEqual(self.deshacer(d["resolucion"])[0], 200)
        self.assertEqual(self.nombre(), "Ana Prueba")

    def test_R9_si_la_orden_se_da_a_mitad_de_una_vuelta_no_se_pierde(self):
        self.pedir(self.caso(), [self.ACCION])
        orden = self.visto()["poner"]
        self.assertTrue(personas.enlazar_ficha_con_google(1, "people/a", visto='{"id":"people/a"}'))
        self.assertEqual(self.visto()["poner"], orden)

    def test_R10_dejar_en_el_panel_y_contar(self):
        c, antes = self.caso(), self.bandeja()
        dejar = {"averiguado": "Desde ese teléfono escribe otra persona.", "sugerido": "Carlos Muestra"}
        self.assertEqual(self.pedir(c, dejar=dejar)[1]["estado"], "dejado")
        self.assertEqual(self.pedir(self.caso(), dejar=dejar)[1]["estado"], "dejado")
        self.assertEqual((self.caso()["dejado"]["sugerido"], self.bandeja(), self.lista()), ("Carlos Muestra", antes, []))

    def test_R11_una_persona_escribe_otro_o_no_cambia_nada(self):
        codigo, d = self.pedir(self.caso(), [{"asunto": "nombre", "accion": "no_cambiar"}], persona="Tere")
        self.assertEqual((codigo, self.nombre(), self.casos(), self.lista()[0]["quien"]), (200, "Ana Prueba", [], "persona"), d)
        self.assertEqual(self.deshacer(d["resolucion"], persona="Tere")[0], 200)
        codigo, d = self.pedir(self.caso(), [{"asunto": "nombre", "nombre": "Ana P. ✨"}], persona="Tere")
        self.assertEqual((codigo, self.nombre()), (200, "Ana P."), d)

    def test_R12_la_ruta_vieja_no_cierra_lo_que_una_persona_deshizo(self):
        d = self.pedir(self.caso(), [self.ACCION])[1]
        self.deshacer(d["resolucion"])
        # «Ana» está dentro de «Ana Prueba»: sin lo deshecho, la regla de hoy lo cerraría sola.
        self.assertTrue(_callado(personas.apuntar_aviso_de_google, "otro_valor", 1, None, {"origen": "google", "nombre": "Ana"}))
        self.sql("UPDATE %s.bandeja_personas SET resultado = %%s WHERE nombre = 'Ana'" % E,
                 json.dumps({"estado": "por_resolver", "accion": "sin_cambios", "valores": {"nombre": "no_guardado"}}))
        self.assertEqual([x["clase"] for x in personas_por_resolver.calcular()[0]], ["otra", "otra"])

    def test_R13_la_base_caida_no_dice_resuelto(self):
        c = self.caso()
        with mock.patch.dict("os.environ", {"DATABASE_URL": G.pg_prueba.URL_CAIDA}):
            base._pg_hilo.conn = None
            for fn, cuerpo in ((R.casos, {}), (R.resueltas, {}), (R.deshacer, {"resolucion": 1, "quien_pidio": "x"}),
                               (R.resolver, {"caso": c["caso"], "version": c["version"], "quien_pidio": "x", "acciones": [self.ACCION]})):
                codigo, d = _callado(fn, cuerpo)
                self.assertEqual((codigo, d["ok"]), (502, False), (fn.__name__, d))
        base._pg_hilo.conn = None
        self.assertEqual(self.nombre(), "Ana Prueba")


    def test_R15_vuelta_lenta_si_cambian_la_ficha_antes_de_escribir_google_no_se_escribe(self):
        self.pedir(self.caso(), [self.ACCION])
        vigente = R.orden_vigente

        def tarde(fid, orden):
            self.poner(1, nombre="Carla Muestra")
            return vigente(fid, orden)
        with mock.patch.object(R, "orden_vigente", tarde):
            self.correr()
        self.assertEqual((self.en_google(), self.nombre()), ("Carlos Muestra 🥁", "Carla Muestra"))

    def tels(self):
        return [t["value"] for t in self.google.persona("people/a").get("phoneNumbers", [])]

    def correos(self):
        return [m["value"] for m in self.google.persona("people/a").get("emailAddresses", [])]

    def test_R16_deshacer_quita_de_google_solo_lo_que_la_resolucion_puso(self):
        self.poner(1, telefono_2="8295550002", email_2="segundo@ejemplo.test")
        antes = (self.tels(), self.correos())
        d = self.pedir(self.caso(), [self.ACCION])[1]
        self.correr()                                               # enlaza, y le agrega a Google el segundo correo
        self.assertIn("segundo@ejemplo.test", self.correos())
        self.google.persona("people/a")["phoneNumbers"].append({"value": "+1 849-555-0003"})
        self.google.persona("people/a")["emailAddresses"].append({"value": "nuevo@ejemplo.test"})
        self.assertEqual(self.deshacer(d["resolucion"])[0], 200)
        for _ in range(3):
            self.correr()
            self.assertEqual(self.tels(), antes[0] + ["+1 849-555-0003"])
            self.assertEqual(self.correos(), antes[1] + ["nuevo@ejemplo.test"])
            self.assertEqual(self.en_google(), "Carlos Muestra 🥁")

    def test_R17_deshacer_no_pisa_el_nombre_cambiado_despues_en_google(self):
        d = self.pedir(self.caso(), [self.ACCION])[1]
        self.correr()
        self.cambiar_en_google("Carlos Muestra Nuevo")
        self.assertEqual(self.deshacer(d["resolucion"])[0], 200)
        self.correr()
        self.assertEqual((self.en_google(), self.lista()[0]["google"]), ("Carlos Muestra Nuevo", "no_se_toco"))

    def test_R18_una_orden_descartada_no_queda_pendiente(self):
        self.pedir(self.caso(), [self.ACCION])
        self.poner(1, nombre="Carla Muestra")
        self.correr()
        self.assertEqual((self.lista()[0]["google"], self.en_google()), ("descartada", "Carlos Muestra 🥁"))
        self.assertNotIn("poner", self.visto())

    def test_R19_google_lento_no_detiene_lo_demas_y_deshacer_a_la_vez_se_cumple(self):
        d = self.pedir(self.caso(), [self.ACCION])[1]
        real, dicho = self.google.pedir_json, []

        def lento(*a, **k):
            if not dicho:
                hilo = threading.Thread(target=lambda: dicho.append(R.deshacer({"resolucion": d["resolucion"], "quien_pidio": "x"})))
                hilo.start()
                hilo.join(30)
                dicho.append(hilo.is_alive())
            return real(*a, **k)
        with mock.patch.object(self.google, "pedir_json", side_effect=lento):
            self.correr()
        self.assertEqual((dicho[0][0], dicho[1]), (200, False), dicho)
        self.correr()
        self.assertEqual((self.en_google(), self.nombre()), ("Carlos Muestra 🥁", "Ana Prueba"))


class ReglaDeLasLetras(_Caso):
    FILAS = [{"Id": 1, "nombre": "Jon Muestra", "telefono": "8095550001"}]
    GOOGLE = "John Muestra"

    def test_R14_regla_2_pide_que_el_cliente_lo_haya_escrito(self):
        c = self.casos()[0]
        self.assertTrue(c["asuntos"][0]["pocas_letras"])
        accion = lambda texto, donde="correo": {"asunto": "nombre", "nombre": "John Muestra", "regla": "2",
                                                "prueba": {"donde": donde, "texto": texto}}
        self.assertEqual(self.pedir(c, [accion("jon@ejemplo.test")])[1]["motivo"], "prueba_no_trae_el_nombre")
        self.assertEqual(self.pedir(c, [accion("john muestra", "nota_de_voz")])[1]["motivo"], "no_es_la_regla_2")
        self.assertEqual(self.pedir(c, [accion("johnmuestra@ejemplo.test")])[1]["estado"], "resuelto")
        self.assertEqual(self.nombre(), "John Muestra")


class Dato(_Caso):
    FILAS = [{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001", "email": "ana@ejemplo.test"}]

    def aviso(self, correo):
        self.assertTrue(_callado(personas.apuntar_aviso_de_google, "otro_valor", 1, None,
                                 {"origen": "google", "nombre": "Ana Prueba", "correo": correo}))
        return self.casos()[0]

    def test_D1_va_a_la_casilla_libre_y_si_esta_ocupada_al_panel(self):
        c = self.aviso("nueva@ejemplo.test")
        a = next(x for x in c["asuntos"] if x["asunto"] == "dato")
        self.assertEqual(a["casilla_libre"], "email_2", c)
        codigo, d = self.pedir(c, [{"asunto": a["id"]}])
        self.assertEqual((codigo, self.ficha_de(1)["email_2"]), (200, "nueva@ejemplo.test"), d)
        c = self.aviso("tercera@ejemplo.test")
        a = next(x for x in c["asuntos"] if x["asunto"] == "dato")
        self.assertEqual((a["casilla_libre"], self.pedir(c, [{"asunto": a["id"]}])[1]["motivo"]), (None, "casilla_ocupada"))
        codigo, p = self.pedir(c, [{"asunto": a["id"], "casilla": "email"}], persona="Tere")
        self.assertEqual((codigo, self.ficha_de(1)["email"]), (200, "tercera@ejemplo.test"), p)
        self.assertIn("antes: «ana@ejemplo.test»", self.notas())
        self.assertEqual(self.deshacer(p["resolucion"])[0], 200)
        self.assertEqual(self.ficha_de(1)["email"], "ana@ejemplo.test")
        self.assertEqual(self.deshacer(d["resolucion"])[0], 200)
        self.assertFalse(self.ficha_de(1)["email_2"])

    def test_D2_de_otra_ficha_no(self):
        self.ficha.append({"Id": 2, "nombre": "Beto", "telefono": "8095550009", "email": "beto@ejemplo.test"})
        c = self.aviso("beto@ejemplo.test")
        a = next(x for x in c["asuntos"] if x["asunto"] == "dato")
        self.assertEqual(self.pedir(c, [{"asunto": a["id"]}])[1]["motivo"], "de_otra_ficha")


class Puertas(unittest.TestCase):
    """El servidor como proceso, igual que en producción."""

    def test_W1_la_llave_de_lucy_y_la_cookie_del_panel(self):
        m = tp.Mundo(entorno_extra={"PERSONAS_LUCY_LLAVE": "llave-de-lucy-de-prueba"})
        self.addCleanup(m.cerrar)
        cookies = {}
        for i, permiso in enumerate(("personas", "personas_ver")):
            m.sesiones.boletos["boleto-" + permiso] = {"tecnico_id": 20 + i, "nombre": "Persona de Prueba", "permisos": [permiso]}
            cookies[permiso] = m.entrar("boleto-" + permiso)
        for ruta in R.RUTAS:
            self.assertEqual(m.pedir("POST", ruta, cuerpo={})[0], 401, ruta)
        self.assertEqual(m.pedir("POST", R.RUTA_RESUELTAS, cuerpo={}, cabeceras={"X-Personas-Lucy-Llave": "llave-de-lucy-de-prueba"})[0], 200)
        for ruta in ("/ui/api/por-resolver/casos", "/ui/api/por-resolver/resueltas"):
            self.assertEqual(m.pedir("GET", ruta)[0], 401, ruta)
            self.assertEqual(m.pedir("GET", ruta, cookie=cookies["personas"])[0], 200, ruta)
        for ruta in ("/ui/api/por-resolver/decidir", "/ui/api/por-resolver/deshacer"):
            self.assertEqual(m.pedir("POST", ruta, cuerpo={}, ui=True)[0], 401, ruta)
            self.assertEqual(m.pedir("POST", ruta, cuerpo={}, cookie=cookies["personas_ver"], ui=True)[0], 403, ruta)
            self.assertEqual(m.pedir("POST", ruta, cuerpo={}, cookie=cookies["personas"])[0], 403, ruta)
            self.assertEqual(m.pedir("POST", ruta, cuerpo={}, cookie=cookies["personas"], ui=True)[0], 400, ruta)
        # Decide la persona de la cookie: sin `quien_pidio` ni prueba el pedido vale, y solo falta que el caso exista.
        cuerpo = {"caso": "x", "version": "y", "acciones": []}
        self.assertEqual(m.pedir("POST", "/ui/api/por-resolver/decidir", cuerpo=cuerpo, cookie=cookies["personas"], ui=True)[0], 409)

class DatoEnGoogle(Dato):
    def test_D3_deshacer_un_dato_lo_quita_de_google_si_lo_puso_la_resolucion_y_no_si_ya_estaba(self):
        correos = lambda: [m["value"] for m in self.google.persona("people/a")["emailAddresses"]]
        for origen, queda in (("dictado", False), ("google", True)):
            with self.subTest(origen=origen):
                correo = "%s@ejemplo.test" % origen
                if origen == "google":
                    self.google.persona("people/a")["emailAddresses"].append({"value": correo})
                self.assertTrue(_callado(personas.apuntar_aviso_de_google, "otro_valor", 1, None,
                                         {"origen": origen, "nombre": "Ana Prueba", "correo": correo}))
                c = self.casos()[0]
                a = next(x for x in c["asuntos"] if x["asunto"] == "dato")
                d = self.pedir(c, [{"asunto": a["id"]}])[1]
                self.correr()
                self.assertIn(correo, correos())
                self.assertEqual(self.deshacer(d["resolucion"])[0], 200)
                self.correr()
                self.correr()
                self.assertEqual(correo in correos(), queda)
                self.assertIn("ana@ejemplo.test", correos())
                self.sql("DELETE FROM %s.bandeja_personas" % E)
                self.sql("UPDATE %s.personas SET email_2 = NULL" % E)


for _n in ("test_D1_va_a_la_casilla_libre_y_si_esta_ocupada_al_panel", "test_D2_de_otra_ficha_no"):
    setattr(DatoEnGoogle, _n, None)

A, B = 11, 12
TEL = "18090001101"


class Unir(unittest.TestCase):
    """Con los dobles de la unión (Sesiones y Caja) y las fichas en Postgres."""

    def setUp(self):
        self.c = cu.CorridaDeshacer(tablas={base.T_ASISTENCIAS: []})
        self.c.__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        self.cambiar(A, nombre="Ana Prueba", telefono=TEL, email="", email_2="", bsuid="", visitas=0)
        self.cambiar(B, nombre="Ana", telefono="18090001102", email="ana.b@ejemplo.test", email_2="", bsuid="")
        base.nc("POST", "/api/v2/tables/%s/records" % base.T_BANDEJA_PERSONAS,
                body={"clave": "aviso-" + "1" * 40, "origen": "dictado", "estado": "por_resolver", "tipo_aviso": "misma_persona",
                      "ficha_id": A, "otra_ficha_id": B})

    def cambiar(self, ficha, **campos):
        campos.pop("visitas", None)
        next(f for f in self.c.doble.tablas[base.T_PERSONAS] if f["Id"] == ficha).update(campos)

    def ficha(self, ficha):
        return next(f for f in self.c.doble.tablas[base.T_PERSONAS] if f["Id"] == ficha)

    def caso(self):
        codigo, d = _callado(R.casos, {})
        self.assertEqual((codigo, len(d["casos"])), (200, 1), d)
        return d["casos"][0]

    def unir(self, persona=None, **accion):
        c = self.caso()
        cuerpo = {"caso": c["caso"], "version": c["version"], "acciones": [dict(accion, asunto="unir")]}
        if not persona:
            cuerpo["quien_pidio"] = "regla"
        return _callado(R.resolver, cuerpo, persona=persona)

    def test_U1_la_regla_3_por_el_correo_escrito_y_deshacer(self):
        a = self.caso()["asuntos"][0]
        self.assertEqual((a["asunto"], a["union"]["unible"], a["union"]["hay_que_escoger"]), ("unir", True, []), a)
        base_accion = {"regla": "3", "motivo": "correo_escrito"}
        for prueba in ({"telefono": TEL, "texto": "mi correo es otro@ejemplo.test"},
                       {"telefono": "18090009999", "texto": "ana.b@ejemplo.test"}):
            self.assertEqual(self.unir(prueba=prueba, **base_accion)[1]["motivo"], "no_se_puede_unir")
        self.assertIsNone(self.ficha(B).get("unida_a"))
        codigo, d = self.unir(prueba={"telefono": TEL, "texto": "escríbeme a Ana.B@ejemplo.test"}, telefono_principal=TEL, **base_accion)
        self.assertEqual((codigo, d["estado"]), (200, "resuelto"), d)
        queda = self.ficha(B).get("unida_a") or self.ficha(A).get("unida_a")
        self.assertIn(queda, (A, B))
        f = self.ficha(queda)
        self.assertEqual((f["nombre"], f["telefono"], f["telefono_2"]), ("Ana Prueba", TEL, "18090001102"), f)
        codigo, u = _callado(R.deshacer, {"resolucion": d["resolucion"], "quien_pidio": "Prueba"})
        self.assertEqual((codigo, u["estado"]), (200, "deshecha"), u)
        self.assertEqual((self.ficha(A).get("unida_a"), self.ficha(B).get("unida_a")), (None, None))
        self.assertEqual(self.ficha(B)["email"], "ana.b@ejemplo.test")
        self.assertEqual(self.caso()["lucy"]["por_que"], "la_persona_lo_deshizo")

    def test_U2_juzgando_nunca_une_y_la_ficha_vacia_pide_el_mismo_telefono(self):
        self.assertEqual(self.unir(regla="juzgado", motivo="ficha_vacia")[1]["motivo"], "no_se_puede_unir")
        self.assertEqual(self.unir(regla="3", motivo="ficha_vacia")[1]["motivo"], "no_se_puede_unir")
        self.assertIsNone(self.ficha(B).get("unida_a"))

    def test_U4_unir_deshacer_y_volver_a_unir(self):
        accion = {"regla": "3", "motivo": "correo_escrito", "prueba": {"telefono": TEL, "texto": "ana.b@ejemplo.test"}}
        codigo, d = self.unir(**accion)
        self.assertEqual(codigo, 200, d)
        self.assertEqual(_callado(R.deshacer, {"resolucion": d["resolucion"], "quien_pidio": "Prueba"})[0], 200)
        codigo, p = self.unir(persona="Tere")
        self.assertEqual((codigo, p.get("estado")), (200, "resuelto"), p)
        self.assertTrue(self.ficha(A).get("unida_a") or self.ficha(B).get("unida_a"))

    def test_U3_no_es_la_misma_y_deshacerlo(self):
        codigo, d = self.unir(persona="Tere", accion="no_es_la_misma")
        self.assertEqual((codigo, d["estado"], personas.no_son_la_misma(A, B)), (200, "resuelto", True), d)
        self.assertEqual(_callado(R.casos, {})[1]["casos"], [])
        self.assertEqual(_callado(R.deshacer, {"resolucion": d["resolucion"]}, persona="Tere")[0], 200)
        self.assertEqual((personas.no_son_la_misma(A, B), len(_callado(R.casos, {})[1]["casos"])), (False, 1))


if __name__ == "__main__":
    unittest.main()
