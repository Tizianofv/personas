# -*- coding: utf-8 -*-
"""La sincronización de contactos de Google (el reloj de Personas), contra Postgres de verdad. Google va doblado.

  R1  Sin las columnas `google_id` y `google_visto` no se escribe nada (ni fichas ni Google), aunque el modo sea `escribir`.
  R2  Enlazar, crear en los dos lados y repetir sin escribir nada más.
  R3  Google caído, sin token, sin red o sin credencial: no se escribe nada, el hilo sigue y la corrida siguiente entra.
  R4  Otro proceso corriendo: la corrida no arranca y no toca Google.
  R5  Veinte corridas a la vez: el contacto nace una sola vez.
  R6  La base caída: no se llama a Google.
  R7  `python3 servidor.py` arranca el reloj (encendido corre; apagado no corre ni escribe líneas) y el servidor contesta igual.
  C*  Corregir en un lado cambia el otro, sin fichas ni contactos de más.
  P*  Fichas quitadas, unidas y contactos borrados: nada renace y nada se borra.
  D*  Lo que decide una persona.
  N*  Mismo número o correo y nombre de otra persona: nada se pisa ni se borra, un solo aviso. El mismo nombre escrito
      distinto sigue solo.
  F*  Fallos a mitad y el conteo sin escribir.
"""
import copy
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

RAIZ_TESTS = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(RAIZ_TESTS)
for ruta in (RAIZ, RAIZ_TESTS):
    if ruta not in sys.path:
        sys.path.insert(0, ruta)

import base  # noqa: E402
import doble_google  # noqa: E402
import google_contactos  # noqa: E402
import pg_prueba  # noqa: E402

DDL_BANDEJA = ("clave text, origen text, estado text, tipo_aviso text, ficha_id bigint, otra_ficha_id bigint, resultado text, "
               "id_whatsapp text, telefono_meta text, telefono_dicho text, nombre text, nombre_perfil text, correo text, "
               "resuelto_por text, resuelto_en text")
DDL_ANOTACIONES = "ficha_id bigint, clase text, valor text, dicho_el text, quien text, cuando text"
DDL_QUITADAS = "clave text, estado text, ficha_id bigint, antes text"
DDL_UNIONES = "clave text, estado text, queda_id bigint, sobra_id bigint, plan text, antes text"
SQL_COLUMNA = os.path.join(RAIZ, "tools", "columna_google_id.sql")
E = "pzp7kuwj8pmpxn5"

FICHAS = [{"Id": 1, "nombre": "Persona Uno", "telefono": "8097770001"},
          {"Id": 2, "nombre": "Persona Dos", "telefono": "8097770002"}]
ENV = dict(doble_google.VARIABLES_DE_PRUEBA, CONTACTOS_GOOGLE_RELOJ="encendido", CONTACTOS_GOOGLE_MODO="escribir")


def contacto(rn, nombre, telefonos=(), correos=()):
    return doble_google._contacto(rn, nombre, telefonos, correos)


class Google:
    """La libreta de mentira: lee, da token, crea y cambia (con etag, como la People API). `falla` = (dónde, código)."""

    def __init__(self):
        self.gente = [contacto("people/c1", "Persona Uno", ["8097770001"]),
                      contacto("people/c9", "Persona Nueva", ["8095550009"])]
        self.llamadas, self.altas, self.cambios, self.falla = 0, [], [], None
        self.fallas_de_alta = []        # [(código, se_guardó)], una por alta
        self.al_cambiar = None          # se llama antes de aplicar un cambio

    def pedir(self, url, datos=None, cabeceras=None, timeout=30):
        self.llamadas += 1
        etapa = "token" if datos is not None else "contactos"
        if self.falla and self.falla[0] == etapa:
            raise google_contactos.ErrorGoogle("pedido" if self.falla[1] else "red", self.falla[1])
        if datos is not None:
            return {"access_token": "token-de-prueba"}
        return {"connections": copy.deepcopy(self.gente)}

    def persona(self, rn):
        return next(p for p in self.gente if p["resourceName"] == rn)

    def pedir_json(self, url, cuerpo, metodo, cabeceras=None, timeout=30):
        self.llamadas += 1
        if metodo == "POST":
            codigo, guardado = self.fallas_de_alta.pop(0) if self.fallas_de_alta else (None, True)
            rn = "people/n%d" % (len(self.altas) + 1)
            self.altas.append(cuerpo)
            if guardado:
                self.gente.append(contacto(rn, (cuerpo.get("names") or [{}])[0].get("givenName", ""),
                                           [t["value"] for t in cuerpo.get("phoneNumbers", [])],
                                           [m["value"] for m in cuerpo.get("emailAddresses", [])]))
            if codigo is not None:
                raise google_contactos.ErrorGoogle("pedido", codigo)
            return {"resourceName": rn}
        assert metodo == "PATCH", metodo
        if self.al_cambiar:
            self.al_cambiar()
        rn = url.split("/v1/")[1].split(":")[0]
        p = self.persona(rn)
        # Como la People API: el `etag` cuenta para la fuente que se nombra por `type` e `id`; si no, 400.
        mandada, suya = cuerpo["metadata"]["sources"][0], p["metadata"]["sources"][0]
        if any(mandada.get(k) != suya.get(k) for k in ("type", "id", "etag")):
            raise google_contactos.ErrorGoogle("pedido", 400)
        campos = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["updatePersonFields"][0].split(",")
        for campo in campos:
            p[campo] = copy.deepcopy(cuerpo[campo])
            if campo == "names":
                p[campo] = [{"displayName": cuerpo[campo][0]["givenName"]}]
        p["metadata"]["sources"][0]["etag"] += "+"
        self.cambios.append((rn, campos))
        return {"resourceName": rn}

    # ---- lo que hace una persona en Google ----
    def telefonos(self, rn, *valores):
        self.persona(rn)["phoneNumbers"] = [{"value": v} for v in valores]

    def correos(self, rn, *valores):
        self.persona(rn)["emailAddresses"] = [{"value": v} for v in valores]

    def borrar(self, rn):
        self.gente.remove(self.persona(rn))

    def resumen(self):
        return sorted((p["names"][0]["displayName"], tuple(google_contactos._persona(p)["telefonos"]),
                       tuple(google_contactos._persona(p)["correos"])) for p in self.gente)


class _Base(unittest.TestCase):
    CON_COLUMNA = True
    FILAS = FICHAS

    def setUp(self):
        url = pg_prueba.url()
        if url is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        antes = os.environ.get("DATABASE_URL")
        self.addCleanup(lambda: os.environ.pop("DATABASE_URL", None) if antes is None else os.environ.__setitem__("DATABASE_URL", antes))
        os.environ["DATABASE_URL"] = url
        self.sembrar(self.FILAS)
        self.google = Google()

    def sembrar(self, filas):
        self.ficha = pg_prueba.FichasPG()
        self.ficha.reiniciar([dict(f) for f in filas])
        for nombre, ddl in (("bandeja_personas", DDL_BANDEJA), ("personas_anotaciones", DDL_ANOTACIONES),
                            ("personas_quitadas", DDL_QUITADAS), ("uniones_personas", DDL_UNIONES)):
            pg_prueba.TablaPropiaPG(nombre, ddl, {}).reiniciar([])
        if self.CON_COLUMNA:
            self.sql(open(SQL_COLUMNA, encoding="utf-8").read())
        base._pg_meta["columnas"] = None

    def sql(self, texto, *args):
        import psycopg
        with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
            cur.execute(texto, args or None)
            filas = cur.fetchall() if cur.description else None
        base._pg_meta["columnas"] = None
        return filas

    def fichas(self):
        enlace = "google_id" if self.CON_COLUMNA else "NULL"
        return self.sql("SELECT id, nombre, telefono, %s, quitada_el, unida_a FROM %s.personas ORDER BY id" % (enlace, E))

    def ficha_de(self, fid):
        f = self.sql("SELECT nombre, telefono, telefono_2, email, email_2, google_id FROM %s.personas WHERE id = %%s" % E, fid)[0]
        return dict(zip(("nombre", "telefono", "telefono_2", "email", "email_2", "google_id"), f))

    def poner(self, fid, **campos):
        for col, v in campos.items():
            self.sql('UPDATE %s.personas SET "%s" = %%s WHERE id = %%s' % (E, col), v, fid)

    def volcado(self):
        return [self.sql("SELECT to_jsonb(t) FROM %s.%s t ORDER BY id" % (E, n))
                for n in ("personas", "bandeja_personas", "personas_anotaciones")]

    def avisos(self):
        return self.sql("SELECT tipo_aviso, ficha_id FROM %s.bandeja_personas WHERE estado = 'por_resolver' ORDER BY id" % E)

    def correr(self, env=ENV, **dobles):
        return google_contactos.correr_una_vez(env, pedir=self.google.pedir, pedir_json=self.google.pedir_json,
                                               esperar=lambda s: None, **dobles)

    def sincronizar(self, env=ENV):
        import personas
        return google_contactos.sincronizar(env, personas.recibir, pedir=self.google.pedir,
                                            pedir_json=self.google.pedir_json, esperar=lambda s: None)

    def estable(self):
        """Otra corrida no escribe nada en ningún lado."""
        antes, altas, cambios = self.volcado(), len(self.google.altas), len(self.google.cambios)
        self.assertEqual(self.correr(), "ok")
        self.assertEqual(self.volcado(), antes)
        self.assertEqual((len(self.google.altas), len(self.google.cambios)), (altas, cambios))


class SinColumna(_Base):
    CON_COLUMNA = False

    def test_R1_sin_la_columna_no_se_escribe_nada(self):
        antes = self.fichas()
        self.assertEqual(self.correr(), "ok")
        self.assertEqual(self.fichas(), antes)
        self.assertEqual(self.google.altas, [])


class ConColumna(_Base):
    def test_R2_trae_crea_enlaza_y_repetir_no_hace_nada(self):
        self.assertEqual(self.correr(), "ok")
        despues = self.fichas()
        self.assertEqual([(f[1], f[2]) for f in despues],
                         [("Persona Uno", "8097770001"), ("Persona Dos", "8097770002"), ("Persona Nueva", "18095550009")])
        self.assertEqual({f[1]: f[3] for f in despues}, {"Persona Uno": "people/c1", "Persona Dos": "people/n1", "Persona Nueva": "people/c9"})
        self.assertEqual(len(self.google.altas), 1)
        self.assertEqual(self.correr(), "ok")
        self.assertEqual(self.fichas(), despues)
        self.assertEqual(len(self.google.altas), 1)
        self.assertTrue(all(f[4] is None and f[5] is None for f in despues))

    def test_R3_google_falla_no_escribe_y_la_siguiente_entra(self):
        antes = self.fichas()
        for falla in (("token", 400), ("contactos", 503), ("contactos", 0)):
            self.google.falla = falla
            self.assertEqual(self.correr(), "error_google", falla)
            self.assertEqual(self.fichas(), antes, falla)
        self.assertEqual(self.correr(dict(ENV, GOOGLE_CONTACTOS_REFRESH_TOKEN="")), "sin_credencial")
        self.assertEqual(self.fichas(), antes)
        # El hilo: una corrida que falla no lo para.
        self.google.falla = ("token", 400)
        pausas = []
        def pausa(seg):
            pausas.append(seg)
            self.google.falla = None
        google_contactos.reloj(ENV, pausa=pausa, vueltas=2, pedir=self.google.pedir, pedir_json=self.google.pedir_json,
                               esperar=lambda s: None)
        self.assertEqual(pausas, [3600, 3600])
        self.assertEqual(len(self.fichas()), 3)

    def test_R4_otro_proceso_corriendo_no_arranca(self):
        codigo = ("import sys; sys.path.insert(0, %r); import base\n"
                  "with base.candado_entre_procesos(%r) as t:\n"
                  "    print(t, flush=True); sys.stdin.readline()\n") % (RAIZ, google_contactos.CANDADO_DE_BASE)
        otro = subprocess.Popen([sys.executable, "-B", "-c", codigo], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(otro.stdout.readline().strip(), "True")
            self.assertEqual(self.correr(), "ya_corriendo")
            self.assertEqual(self.google.llamadas, 0)
        finally:
            otro.communicate("\n", timeout=30)
        self.assertEqual(self.correr(), "ok")

    def test_R5_veinte_a_la_vez_nace_una_sola(self):
        estados = []
        hilos = [threading.Thread(target=lambda: estados.append(self.correr())) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(120)
        self.assertEqual(len(estados), 20)
        self.assertLessEqual(set(estados), {"ok", "ya_corriendo"})
        self.assertEqual([f[1] for f in self.fichas()].count("Persona Nueva"), 1)
        self.assertEqual(len(self.google.altas), 1)

    def test_R6_base_caida_no_llama_a_google(self):
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        self.assertEqual(self.correr(), "error")
        self.assertEqual(self.google.llamadas, 0)


UNA = [{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001", "email": "ana@ejemplo.test"}]


class _Una(_Base):
    """Una ficha y su contacto, ya enlazados por una primera corrida."""
    FILAS = UNA

    def setUp(self):
        super().setUp()
        self.google.gente = [contacto("people/a", "Ana Prueba", ["+1 809-555-0001"], ["ana@ejemplo.test"])]
        self.assertEqual(self.correr(), "ok")
        self.assertEqual(self.ficha_de(1)["google_id"], "people/a")

    def una_sola_de_cada(self):
        self.assertEqual((len(self.fichas()), len(self.google.gente), len(self.google.altas)), (1, 1, 0))


class Corregir(_Una):
    def test_C1_casar_sin_cambiar_nada_enlaza_y_no_toca_google(self):
        self.una_sola_de_cada()
        self.assertEqual(self.google.cambios, [])
        self.estable()

    def test_C2_numero_corregido_en_google(self):
        self.google.telefonos("people/a", "809-555-0002")
        self.correr()
        self.assertEqual(self.ficha_de(1)["telefono"], "18095550002")
        self.assertIsNone(self.ficha_de(1)["telefono_2"])
        self.una_sola_de_cada()
        self.estable()

    def test_C3_numero_corregido_en_personas(self):
        self.poner(1, telefono="18095550002")
        self.correr()
        self.assertEqual(self.google.resumen(), [("Ana Prueba", ("18095550002",), ("ana@ejemplo.test",))])
        self.assertEqual(self.google.cambios, [("people/a", ["phoneNumbers"])])
        self.una_sola_de_cada()
        self.estable()

    def test_C4_correo_corregido_en_cada_lado(self):
        self.google.correos("people/a", "nueva@ejemplo.test")
        self.correr()
        self.assertEqual(self.ficha_de(1)["email"], "nueva@ejemplo.test")
        self.poner(1, email="otra@ejemplo.test")
        self.correr()
        self.assertEqual(self.google.resumen()[0][2], ("otra@ejemplo.test",))
        self.una_sola_de_cada()
        self.estable()

    def test_C5_un_segundo_numero_pasa_y_el_tercero_no_cabe(self):
        self.google.telefonos("people/a", "8095550001", "8095550002")
        self.correr()
        self.assertEqual(self.ficha_de(1)["telefono_2"], "18095550002")
        self.estable()
        self.google.telefonos("people/a", "8095550001", "8095550002", "8095550003")
        r = self.sincronizar()
        self.assertEqual(r["cuentas"]["para_una_persona"], {"telefono_no_cabe": 1})
        self.assertEqual((self.ficha_de(1)["telefono"], self.ficha_de(1)["telefono_2"]), ("8095550001", "18095550002"))
        self.assertEqual(self.avisos(), [("google_distinto", 1)])
        self.una_sola_de_cada()
        self.estable()

    def test_C6_un_nombre_distinto_lo_decide_una_persona(self):
        for lado in ("google", "personas"):
            with self.subTest(lado=lado):
                if lado == "google":
                    self.google.persona("people/a")["names"] = [{"displayName": "Ana Corregida"}]
                else:
                    self.poner(1, nombre="Ana de Personas")
                r = self.sincronizar()
                self.assertEqual(r["cuentas"]["para_una_persona"], {"nombre_distinto": 1})
                self.assertEqual(self.google.cambios, [])
                self.assertNotEqual(self.ficha_de(1)["nombre"], "Ana Corregida")
                self.una_sola_de_cada()
                self.estable()

    def test_D1_corregido_distinto_en_los_dos_no_cambia_ninguno(self):
        self.poner(1, telefono="18095550002")
        self.google.telefonos("people/a", "8095550003")
        r = self.sincronizar()
        self.assertEqual(r["cuentas"]["para_una_persona"], {"telefono_distinto_en_los_dos": 1})
        self.assertEqual(self.ficha_de(1)["telefono"], "18095550002")
        self.assertEqual(self.google.resumen()[0][1], ("18095550003",))
        self.assertEqual(self.avisos(), [("google_distinto", 1)])
        self.una_sola_de_cada()
        self.estable()

    def test_D2_quitar_un_numero_no_lo_borra_del_otro_lado(self):
        self.google.telefonos("people/a")
        self.correr()
        self.assertEqual(self.ficha_de(1)["telefono"], "8095550001")
        self.assertEqual(self.avisos(), [("google_distinto", 1)])
        self.estable()
        self.google.telefonos("people/a", "8095550001")
        self.poner(1, telefono=None)
        self.correr()
        self.assertEqual(self.google.resumen()[0][1], ("18095550001",))
        self.una_sola_de_cada()

    def test_D3_el_numero_nuevo_es_de_otra_ficha(self):
        self.ficha.append({"Id": 2, "nombre": "Beto", "telefono": "8095550009"})
        self.google.telefonos("people/a", "8095550009")
        r = self.sincronizar()
        self.assertEqual(r["cuentas"]["para_una_persona"], {"telefono_de_otra_ficha": 1})
        self.assertEqual(self.ficha_de(1)["telefono"], "8095550001")

    def test_F1_alguien_edita_la_ficha_entre_el_plan_y_la_escritura(self):
        import personas
        self.google.telefonos("people/a", "8095550002")
        original = personas.recibir

        def recibir(dato, **kw):
            if dato.get("pantalla"):
                self.poner(1, telefono="18095550007")
            return original(dato, **kw)

        self.correr(recibir=recibir)
        self.assertEqual(self.ficha_de(1)["telefono"], "18095550007")
        self.correr()
        self.assertEqual(self.ficha_de(1)["telefono"], "18095550007")
        self.una_sola_de_cada()

    def test_F2_otro_cambia_el_contacto_y_google_rechaza_el_etag(self):
        def ajeno():
            self.google.persona("people/a")["metadata"]["sources"][0]["etag"] = "%otro"
            self.google.al_cambiar = None

        self.poner(1, telefono="18095550002")
        self.google.al_cambiar = ajeno
        self.correr()
        self.assertEqual(self.google.cambios, [])
        self.correr()                                   # la huella no se guardó: se vuelve a intentar
        self.assertEqual(self.google.resumen()[0][1], ("18095550002",))
        self.una_sola_de_cada()

    def test_F3_el_cambio_nombra_la_fuente_por_su_id(self):
        cuerpos, original = [], self.google.pedir_json

        def mirar(url, cuerpo, metodo, cabeceras=None, timeout=30):
            cuerpos.append((metodo, copy.deepcopy(cuerpo)))
            return original(url, cuerpo, metodo, cabeceras, timeout)

        self.google.pedir_json = mirar
        fuente = copy.deepcopy(self.google.persona("people/a")["metadata"]["sources"][0])
        self.poner(1, telefono="18095550002")
        self.correr()
        self.assertEqual([c["metadata"]["sources"] for m, c in cuerpos if m == "PATCH"],
                         [[{"type": "CONTACT", "id": fuente["id"], "etag": fuente["etag"]}]])
        self.assertEqual(self.google.resumen()[0][1], ("18095550002",))

    def test_F4_fuente_sin_id_no_se_manda_y_se_reintenta(self):
        fuente = self.google.persona("people/a")["metadata"]["sources"][0]
        suyo = fuente.pop("id")
        self.poner(1, telefono="18095550002")
        llamadas = []
        original = self.google.pedir_json
        self.google.pedir_json = lambda url, cuerpo, metodo, *a, **k: llamadas.append(metodo) or original(url, cuerpo, metodo, *a, **k)
        self.assertEqual(self.sincronizar()["escrito"]["sin_hacer"], 1)
        self.assertEqual(llamadas, [])
        fuente["id"] = suyo                             # la huella no se guardó: se vuelve a intentar
        self.correr()
        self.assertEqual(self.google.resumen()[0][1], ("18095550002",))

    def test_P1_ficha_quitada_no_renace_y_su_contacto_queda(self):
        self.quitar(1)
        self.google.telefonos("people/a", "8095550002")
        self.google.correos("people/a", "otro@ejemplo.test")        # ni el número ni el correo de la ficha: la reconoce el enlace
        self.correr()
        self.assertEqual([f[4] is not None for f in self.fichas()], [True])
        self.assertEqual(self.google.resumen()[0][1], ("18095550002",))
        self.estable()

    def test_P10_quitada_antes_de_enlazarse_no_renace(self):
        self.poner(1, google_id=None, google_visto=None)
        self.quitar(1)
        self.correr()
        self.assertEqual(len(self.fichas()), 1)
        self.assertEqual(self.google.altas, [])

    def quitar(self, fid):
        import json
        f = self.ficha_de(fid)
        antes = {c: f[c] for c in ("nombre", "telefono", "telefono_2", "email", "email_2")}
        self.sql("INSERT INTO %s.personas_quitadas (clave, estado, ficha_id, antes) VALUES ('x', 'quitada', %%s, %%s)" % E,
                 fid, json.dumps(antes))
        self.poner(fid, nombre=None, telefono=None, telefono_2=None, email=None, email_2=None, quitada_el="2026-12-25")

    def test_P2_contacto_borrado_no_se_repone_y_si_vuelve_se_enlaza(self):
        self.google.borrar("people/a")
        self.google.gente = [contacto("people/z", "Otro", ["8095550099"])]
        self.correr()
        self.assertEqual((len(self.google.altas), self.ficha_de(1)["telefono"]), (0, "8095550001"))
        self.google.gente.append(contacto("people/b", "Ana Prueba", ["8095550001"]))
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], "people/b")
        self.assertEqual(len(self.fichas()), 2)         # la de «Otro», y ninguna más

    def test_P3_google_le_cambia_el_id_al_unir_contactos(self):
        p = self.google.persona("people/a")
        p["resourceName"] = "people/nuevo"
        p["metadata"]["previousResourceNames"] = ["people/a"]
        p["phoneNumbers"] = [{"value": "8095550002"}]
        self.correr()
        self.assertEqual((self.ficha_de(1)["google_id"], self.ficha_de(1)["telefono"]), ("people/nuevo", "18095550002"))
        self.una_sola_de_cada()


class CorreoEnEspera(_Base):
    FILAS = [{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001", "email": "ana@ejemplo.test"}]

    def test_P9_el_correo_de_una_ficha_en_por_resolver_sale_cuando_se_resuelve(self):
        self.google.gente = [contacto("people/a", "Ana Prueba", ["8095550001"])]
        self.sql("INSERT INTO %s.bandeja_personas (clave, origen, estado, tipo_aviso, ficha_id) "
                 "VALUES ('aviso-' || repeat('a', 40), 'mensaje', 'por_resolver', 'otro_valor', 1)" % E)
        self.correr()
        self.assertEqual((self.ficha_de(1)["google_id"], self.google.cambios), ("people/a", []))
        self.sql("UPDATE %s.bandeja_personas SET estado = 'resuelto'" % E)
        self.correr()
        self.assertEqual(self.google.resumen()[0][2], ("ana@ejemplo.test",))
        self.assertEqual(self.google.cambios, [("people/a", ["emailAddresses"])])


class SinEnlazar(_Base):
    FILAS = []

    def libreta(self, *gente):
        self.google.gente = list(gente)

    def anotar_nacida(self, fid):
        self.sql("INSERT INTO %s.personas_anotaciones (ficha_id, clase, valor) VALUES (%%s, 'origen', 'google')" % E, fid)

    def test_P4_nacida_de_google_y_corregida_antes_del_primer_enlace(self):
        for cambio_de_nombre in (False, True):
            with self.subTest(cambio_de_nombre=cambio_de_nombre):
                self.sembrar([{"Id": 1, "nombre": "Ana Prueba", "telefono": "18095550001"}])
                self.anotar_nacida(1)
                nombre = "Ana Otra" if cambio_de_nombre else "Ana Prueba"
                self.libreta(contacto("people/a", nombre, ["8095550002"]))
                r = self.sincronizar()
                self.assertEqual(self.google.altas, [])          # nunca un contacto más
                if not cambio_de_nombre:                         # ni una ficha más
                    self.assertEqual(len(self.fichas()), 1)
                    self.assertEqual(r["cuentas"]["para_una_persona"],
                                     {"contacto_con_el_nombre_de_una_ficha_sin_contacto": 1,
                                      "ficha_nacida_de_google_sin_contacto": 1})

    def test_P5_contacto_nuevo_nace_enlazado_y_corregirlo_no_hace_otra(self):
        self.libreta(contacto("people/a", "Ana Prueba", ["8095550001"]))
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], "people/a")
        self.google.telefonos("people/a", "8095550002")
        self.correr()
        self.assertEqual((len(self.fichas()), self.ficha_de(1)["telefono"]), (1, "18095550002"))
        self.estable()

    def test_D4_dos_contactos_con_el_mismo_numero(self):
        self.libreta(contacto("people/a", "Ana Prueba", ["8095550001"]), contacto("people/b", "Anita", ["809-555-0001"]))
        self.correr()
        self.assertEqual(len(self.fichas()), 1)
        self.google.telefonos("people/b", "8095550002")
        self.correr()
        self.assertEqual((len(self.fichas()), len(self.google.gente), len(self.google.altas)), (1, 2, 0))
        self.estable()

    def test_D6_el_repetido_de_una_ficha_ya_enlazada_se_recuerda(self):
        self.sembrar([{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001"}])
        self.libreta(contacto("people/a", "Ana Prueba", ["8095550001"]), contacto("people/b", "Anita", ["8095550001"]))
        self.correr()
        self.google.telefonos("people/b", "8095550002")
        self.correr()
        self.assertEqual((len(self.fichas()), len(self.google.gente), len(self.google.altas)), (1, 2, 0))

    def test_P11_union_y_el_numero_corregido_antes_de_la_corrida_siguiente(self):
        self.sembrar([{"Id": 1, "nombre": "Ana"}, {"Id": 2, "nombre": "Beto", "telefono": "8095550002"}])
        self.libreta(contacto("people/b", "Beto", ["8095550002"]))
        self.correr()
        self.poner(1, telefono="8095550002")
        self.poner(2, nombre=None, telefono=None, unida_a=1)
        self.google.telefonos("people/b", "8095550003")          # sin haber corrido desde la unión
        self.correr()
        self.assertEqual((len(self.fichas()), len(self.google.altas)), (2, 0))

    def test_D5_un_contacto_con_el_numero_de_dos_fichas(self):
        self.sembrar([{"Id": 1, "nombre": "A", "telefono": "8095550001"}, {"Id": 2, "nombre": "B", "telefono": "8095550001"}])
        self.libreta(contacto("people/a", "A", ["8095550001"]))
        r = self.sincronizar()
        self.assertEqual(r["cuentas"]["para_una_persona"], {"contacto_casa_con_varias_fichas": 1})
        self.google.telefonos("people/a", "8095550002")
        self.correr()
        self.assertEqual((len(self.fichas()), len(self.google.altas)), (2, 0))

    def test_P6_union_antes_del_primer_enlace(self):
        import json
        self.sembrar([{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001"}, {"Id": 2, "unida_a": 1}])
        antes = {"queda": {}, "sobra": {"nombre": {"antes": "Ana B"}, "telefono": {"antes": "8095550002"}}}
        self.sql("INSERT INTO %s.uniones_personas (clave, estado, queda_id, sobra_id, antes) VALUES ('u', 'unida', 1, 2, %%s)" % E,
                 json.dumps(antes))
        self.libreta(contacto("people/b", "Ana B", ["8095550002"]))          # el número que la unión desechó
        self.correr()
        self.assertEqual(len(self.fichas()), 2)
        self.assertEqual(self.ficha_de(1)["google_id"], "people/b")          # lleva a la que quedó
        self.assertIsNone(self.ficha_de(1)["telefono_2"])                    # y lo desechado no vuelve
        self.assertEqual(self.google.altas, [])

    def test_P7_union_despues_de_enlazar_las_dos(self):
        self.sembrar([{"Id": 1, "nombre": "Ana", "telefono": "8095550001"}, {"Id": 2, "nombre": "Ana B", "telefono": "8095550002"}])
        self.libreta(contacto("people/a", "Ana", ["8095550001"]), contacto("people/b", "Ana B", ["8095550002"]))
        self.correr()
        self.poner(1, telefono_2="8095550002")
        self.poner(2, nombre=None, telefono=None, unida_a=1)
        self.correr()
        self.google.telefonos("people/b", "8095550003")
        self.correr()
        self.assertEqual((len(self.fichas()), len(self.google.gente), len(self.google.altas)), (2, 2, 0))

    def test_P8_solo_la_que_sobra_estaba_enlazada(self):
        self.sembrar([{"Id": 1, "nombre": "Ana"}, {"Id": 2, "nombre": "Ana", "telefono": "8095550002"}])
        self.libreta(contacto("people/b", "Ana", ["8095550002"]))
        self.correr()
        self.poner(1, telefono="8095550002")
        self.poner(2, nombre=None, telefono=None, unida_a=1)
        self.correr()
        self.google.telefonos("people/b", "8095550003")
        self.correr()
        self.assertEqual(self.ficha_de(1)["telefono"], "18095550003")
        self.assertEqual((len(self.fichas()), len(self.google.altas)), (2, 0))

    def test_F3_el_conteo_no_escribe_y_dice_lo_que_despues_se_hace(self):
        import psycopg
        self.sembrar([{"Id": 1, "nombre": "Ana", "telefono": "8095550001"}, {"Id": 2, "nombre": "Beto", "telefono": "8095550002"},
                      {"Id": 3, "nombre": "Cira", "telefono": "8095550003"}])
        self.libreta(contacto("people/a", "Ana", ["8095550001"], ["ana@ejemplo.test"]),
                     contacto("people/b", "Otro nombre", ["8095550002"]), contacto("people/n", "Nueva", ["8095550009"]))
        antes = self.volcado()
        r = self.sincronizar(dict(ENV, CONTACTOS_GOOGLE_MODO="contar"))
        self.assertEqual((self.volcado(), self.google.altas, self.google.cambios), (antes, [], []))
        self.assertIsNone(r["escrito"])
        c = r["cuentas"]
        self.assertEqual((c["enlazar"], c["en_personas"], c["en_google"], c["para_una_persona"]),
                         (1, {"crear": 1, "cambiar": 1}, {"crear": 1, "cambiar": 0}, {"nombre_distinto": 1}))
        self.assertEqual((r["por_resolver"]["de_esta_corrida"], r["por_resolver"]["filas_hoy"], r["por_resolver"]["pasa_el_tope"]),
                         (1, 0, False))
        e = self.sincronizar()["escrito"]
        self.assertEqual((e["enlazadas"], e["fichas_creadas"], e["fichas_cambiadas"], e["contactos_creados"],
                          e["contactos_cambiados"], e["sin_hacer"]), (3, 1, 1, 1, 0, 0))
        self.estable()

    def test_F4_libreta_vacia_o_a_medias_no_escribe(self):
        filas = [{"Id": i, "nombre": "F%d" % i, "telefono": "809555%04d" % i} for i in range(1, 13)]
        self.sembrar(filas)
        self.libreta()
        self.assertEqual(self.sincronizar()["estado"], "libreta_incompleta")
        self.assertEqual(self.google.altas, [])
        self.libreta(*[contacto("people/%d" % f["Id"], f["nombre"], [f["telefono"]]) for f in filas])
        self.correr()
        self.google.gente = self.google.gente[:3]
        self.poner(1, telefono="8095551111")
        antes = self.volcado()
        self.assertEqual(self.sincronizar()["estado"], "libreta_incompleta")
        self.assertEqual((self.volcado(), self.google.altas, self.google.cambios), (antes, [], []))

    def test_F5_alta_en_google_sin_respuesta_no_se_repite(self):
        for guardado in (True, False):
            with self.subTest(guardado=guardado):
                self.sembrar([{"Id": 1, "nombre": "Ana", "telefono": "8095550001"}])
                self.google = Google()
                self.libreta(contacto("people/z", "Zeta", ["8095550099"]))
                self.google.fallas_de_alta = [(503, guardado)]
                self.correr()
                self.correr()
                self.correr()
                self.assertEqual(len(self.google.altas), 1)
                self.assertEqual(self.ficha_de(1)["google_id"], "people/n1" if guardado else None)

    def test_F6_un_alta_que_google_rechaza_no_traba_las_demas(self):
        self.sembrar([{"Id": i, "nombre": "F%d" % i, "telefono": "809555%04d" % i} for i in (1, 2, 3)])
        self.libreta(contacto("people/z", "Zeta", ["8095550099"]))
        self.google.fallas_de_alta = [(400, False)]
        self.correr()
        self.assertEqual([self.ficha_de(i)["google_id"] is not None for i in (1, 2, 3)], [False, True, True])

    def test_F10_despues_de_un_alta_sin_respuesta_no_se_manda_otra_en_esa_corrida(self):
        self.sembrar([{"Id": i, "nombre": "F%d" % i, "telefono": "809555%04d" % i} for i in (1, 2, 3)])
        self.libreta(contacto("people/z", "Zeta", ["8095550099"]))
        self.google.fallas_de_alta = [(500, False)]
        self.correr()
        self.assertEqual(len(self.google.altas), 1)
        self.correr()                                   # la marcada no se repite; las otras sí salen
        self.assertEqual([self.ficha_de(i)["google_id"] is not None for i in (1, 2, 3)], [False, True, True])

    def test_F7_muerto_entre_el_alta_y_el_enlace(self):
        self.sembrar([{"Id": 1, "nombre": "Ana", "telefono": "8095550001"}])
        self.libreta(contacto("people/z", "Zeta", ["8095550099"]))

        def muere(*a, **k):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.correr(enlazar=muere)
        self.correr()
        self.correr()
        self.assertEqual((len(self.google.altas), len(self.fichas())), (1, 2))
        self.assertEqual(self.ficha_de(1)["google_id"], "people/n1")

    def test_F8_sin_poder_leer_por_resolver_o_el_historial_no_se_crea(self):
        import personas
        for funcion in ("ids_por_resolver", "historia_para_google"):
            with self.subTest(funcion=funcion):
                self.sembrar([{"Id": 1, "nombre": "Ana", "telefono": "8095550001"}])
                self.libreta(contacto("people/z", "Zeta", ["8095550099"]))
                original = getattr(personas, funcion)

                def caida():
                    raise base.ErrorDeNocodb(503, "caida")

                setattr(personas, funcion, caida)
                try:
                    antes = self.volcado()
                    self.sincronizar()
                finally:
                    setattr(personas, funcion, original)
                self.assertEqual(self.google.altas, [])
                if funcion == "historia_para_google":
                    self.assertEqual(self.volcado(), antes)

    def test_F11_una_ficha_que_se_quito_o_se_unio_mientras_tanto_no_se_enlaza(self):
        import personas
        self.sembrar([{"Id": 1, "quitada_el": "2026-12-25"}, {"Id": 2, "unida_a": 1}, {"Id": 3, "google_id": None}])
        for fid in (1, 2):
            self.assertFalse(personas.enlazar_ficha_con_google(fid, "people/a", visto="{}"), fid)
        self.assertEqual([f[3] for f in self.fichas()], [None, None, None])
        self.assertTrue(personas.enlazar_ficha_con_google(3, "people/a"))
        self.assertFalse(personas.enlazar_ficha_con_google(3, "people/b"))         # no pisa otro enlace

    def test_F9_el_tope_deja_lo_demas_para_la_siguiente(self):
        self.sembrar([{"Id": i, "nombre": "F%d" % i, "telefono": "809555%04d" % i} for i in (1, 2, 3)])
        self.libreta(contacto("people/z", "Zeta", ["8095550099"]))
        self.correr(tope=2)                                    # la ficha de Zeta y un contacto
        self.assertEqual((len(self.fichas()), len(self.google.altas)), (4, 1))
        self.correr()
        self.assertEqual((len(self.fichas()), len(self.google.altas)), (4, 3))


class NombreDeOtraPersona(_Base):
    FILAS = []

    def poner_uno(self, ficha, *gente):
        self.sembrar([dict(ficha, Id=1)])
        self.google = Google()
        self.google.gente = [contacto("people/%s" % "abc"[i], *g) for i, g in enumerate(gente)]

    def no_toca_nada(self, ficha_antes, gente_antes):
        self.assertEqual(self.ficha_de(1), ficha_antes)
        self.assertEqual(self.google.resumen(), gente_antes)
        self.assertEqual((self.google.altas, self.google.cambios), ([], []))

    def corregir_cada_lado(self, ficha, nombre_google):
        """Lo del testigo: número y correo corregidos en cada lado; ninguno pasa al otro y hay un solo aviso."""
        self.poner_uno(ficha, (nombre_google, ["8095550001"], ["otra@ejemplo.test"]))
        correo_ficha = self.ficha_de(1)["email"]
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], None)
        self.assertEqual(self.ficha_de(1)["email"], correo_ficha)
        self.assertEqual(self.avisos(), [("google_distinto", 1)])
        self.estable()
        self.sql("UPDATE %s.bandeja_personas SET estado = 'resuelto'" % E)
        for lado in ("personas", "google"):
            if lado == "personas":
                self.poner(1, telefono="18095550222", email="nuevo@ejemplo.test")
            else:
                self.google.telefonos("people/a", "8095550999")
                self.google.correos("people/a", "mas@ejemplo.test")
            ficha_antes, gente_antes = self.ficha_de(1), self.google.resumen()
            for _ in range(3):
                self.assertEqual(self.correr(), "ok")
            self.no_toca_nada(ficha_antes, gente_antes)
            self.assertEqual(len(self.fichas()), 1)
            self.assertEqual(self.sql("SELECT count(*) FROM %s.bandeja_personas" % E), [(1,)])     # el de la primera vez, y ya

    def test_N1_nombre_de_otra_persona_no_se_pisa_nada(self):
        for ficha, google in (("Carlos Perez", "Maria Gomez (mama de Carlos)"), ("Carlos", "Mama de Carlos"),
                              ("Rosa Diaz", "Pedrito Diaz"), ("Rosa Diaz", "Diaz"), ("Ana Maria", "Maria")):
            with self.subTest(ficha=ficha, google=google):
                self.corregir_cada_lado({"nombre": ficha, "telefono": "8095550001"}, google)

    def test_N1b_cambiarle_el_correo_al_contacto_ajeno_no_deja_otro_aviso(self):
        self.poner_uno({"nombre": "Rosa Diaz", "telefono": "8095550001"}, ("Pedrito Diaz", ["8095550001"], ["a@ejemplo.test"]))
        self.correr()
        self.sql("UPDATE %s.bandeja_personas SET estado = 'resuelto'" % E)
        self.google.correos("people/a", "b@ejemplo.test")      # el número sigue en común
        self.correr()
        self.assertEqual(self.sql("SELECT count(*) FROM %s.bandeja_personas" % E), [(1,)])

    def test_N2_solo_el_correo_en_comun_tampoco(self):
        self.poner_uno({"nombre": "Rosa Diaz", "email": "casa@ejemplo.test"},
                       ("Pedro Gil", ["8095550001"], ["casa@ejemplo.test"]))
        ficha_antes, gente_antes = self.ficha_de(1), self.google.resumen()
        self.correr()
        self.no_toca_nada(ficha_antes, gente_antes)
        self.assertEqual(self.avisos(), [("google_distinto", 1)])
        self.estable()

    def test_N3_el_mismo_nombre_escrito_distinto_sigue_solo(self):
        for ficha, google in (("José Peña", "JOSE   PENA"), ("Ana", "Ana Maria Lopez"), ("Ana Maria Lopez", "Ana Maria"),
                              ("Perez Carlos", "Carlos Perez")):
            with self.subTest(ficha=ficha, google=google):
                self.poner_uno({"nombre": ficha, "telefono": "8095550001"}, (google, ["8095550001"], []))
                self.correr()
                self.assertEqual(self.ficha_de(1)["google_id"], "people/a")
                self.google.telefonos("people/a", "8095550002")
                self.correr()
                self.assertEqual(self.ficha_de(1)["telefono"], "18095550002")
                self.poner(1, telefono="18095550003")
                self.correr()
                self.assertEqual(self.google.resumen()[0][1], ("18095550003",))
                self.assertEqual((self.ficha_de(1)["nombre"], self.google.resumen()[0][0]), (ficha, google))
                self.assertEqual(self.avisos(), [])
                self.estable()

    def test_N4_ya_enlazados_y_un_lado_pasa_a_llamarse_otra_persona(self):
        for lado in ("google", "personas"):
            with self.subTest(lado=lado):
                self.poner_uno({"nombre": "Ana Prueba", "telefono": "8095550001"}, ("Ana Prueba", ["8095550001"], []))
                self.correr()
                visto = self.sql("SELECT google_visto FROM %s.personas" % E)
                if lado == "google":
                    self.google.persona("people/a")["names"] = [{"displayName": "Beto Gil"}]
                    self.google.telefonos("people/a", "8095550002")
                else:
                    self.poner(1, nombre="Beto Gil", telefono="18095550002")
                ficha_antes, gente_antes = self.ficha_de(1), self.google.resumen()
                self.correr()
                self.no_toca_nada(ficha_antes, gente_antes)
                self.assertEqual(self.sql("SELECT google_visto FROM %s.personas" % E), visto)
                self.assertEqual(self.avisos(), [("google_distinto", 1)])
                self.estable()
                # Una persona deja el mismo nombre en los dos: la corrección pasa sola.
                self.poner(1, nombre="Beto Gil")
                self.google.persona("people/a")["names"] = [{"displayName": "Beto Gil"}]
                self.correr()
                esperado = "18095550002"
                self.assertEqual((self.ficha_de(1)["telefono"], self.google.resumen()[0][1]), (esperado, (esperado,)))

    def test_N5_al_dejar_el_mismo_nombre_se_enlaza(self):
        self.poner_uno({"nombre": "Ana", "telefono": "8095550001"}, ("Anita", ["8095550001"], []))
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], None)
        self.google.persona("people/a")["names"] = [{"displayName": "Ana"}]
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], "people/a")
        self.assertEqual((len(self.fichas()), len(self.google.gente)), (1, 1))

    def test_N6_entre_dos_contactos_se_enlaza_el_de_la_misma_persona(self):
        self.poner_uno({"nombre": "Rosa Diaz", "telefono": "8095550001"},
                       ("Pedrito Diaz", ["8095550001"], []), ("Rosa", ["8095550001"], []))
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], "people/b")
        self.assertEqual(self.avisos(), [])
        self.estable()

    def test_N7_el_nombre_que_junto_una_union_es_de_la_ficha(self):
        import json
        self.sembrar([{"Id": 1, "nombre": "Ana Prueba", "telefono": "8095550001"}, {"Id": 2, "unida_a": 1}])
        antes = {"queda": {}, "sobra": {"nombre": {"antes": "Mimi"}, "telefono": {"antes": "8095550002"}}}
        self.sql("INSERT INTO %s.uniones_personas (clave, estado, queda_id, sobra_id, antes) VALUES ('u', 'unida', 1, 2, %%s)" % E,
                 json.dumps(antes))
        self.google.gente = [contacto("people/b", "Mimi", ["8095550001"])]
        self.correr()
        self.assertEqual(self.ficha_de(1)["google_id"], "people/b")
        self.assertEqual(self.avisos(), [])

    def test_N8_el_conteo_dice_si_pasa_el_tope(self):
        import personas
        self.poner_uno({"nombre": "Carlos", "telefono": "8095550001"}, ("Maria", ["8095550001"], []))
        for n in range(3):
            self.sql("INSERT INTO %s.bandeja_personas (clave, origen, estado, tipo_aviso, ficha_id) "
                     "VALUES ('x%d', 'mensaje', 'por_resolver', 'otro_valor', 1)" % (E, n))
        contar = dict(ENV, CONTACTOS_GOOGLE_MODO="contar")
        self.assertEqual(self.sincronizar(contar)["por_resolver"],
                         {"de_esta_corrida": 1, "filas_hoy": 3, "tope_de_filas": 20000, "pasa_el_tope": False})
        antes = (personas.POR_RESOLVER_AVISOS_PAGINA, personas.POR_RESOLVER_AVISOS_TOPE)
        self.addCleanup(lambda: (setattr(personas, "POR_RESOLVER_AVISOS_PAGINA", antes[0]),
                                 setattr(personas, "POR_RESOLVER_AVISOS_TOPE", antes[1])))
        personas.POR_RESOLVER_AVISOS_PAGINA, personas.POR_RESOLVER_AVISOS_TOPE = 1, 3        # no caben las 3
        r = self.sincronizar(contar)["por_resolver"]
        self.assertEqual((r["filas_hoy"], r["tope_de_filas"], r["pasa_el_tope"]), (2, 3, True))     # al tope, lo que alcanzó a leer


def _puerto():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Arranque(unittest.TestCase):
    """R7: el proceso de producción (`Procfile`: `python3 servidor.py`). Sin credenciales: no llega a Google ni a la base."""

    def arrancar(self, extra, hasta=None):
        """Lo que escribió el servidor. Con `hasta`, se le deja correr hasta que esa línea salga (tope 30 s); sin ella, un segundo."""
        puerto = _puerto()
        env = {"PATH": os.environ["PATH"], "HOST": "127.0.0.1", "PORT": str(puerto), "PYTHONUNBUFFERED": "1",
               "PYTHONDONTWRITEBYTECODE": "1", "DATABASE_URL": pg_prueba.url() or pg_prueba.URL_CAIDA}
        env.update(extra)
        p = subprocess.Popen([sys.executable, "-B", "servidor.py"], cwd=RAIZ, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        lineas, visto = [], threading.Event()

        def leer():
            for linea in p.stdout:
                lineas.append(linea)
                if hasta and hasta in linea:
                    visto.set()
        lector = threading.Thread(target=leer, daemon=True)
        lector.start()
        try:
            for _ in range(200):
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/no-existe" % puerto, timeout=5)
                except urllib.error.HTTPError:
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail("el servidor no contestó")
            visto.wait(30 if hasta else 1)
        finally:
            p.terminate()
            p.wait(timeout=30)
            lector.join(30)
            p.stdout.close()
        return "".join(lineas)

    def test_R7_encendido_corre_una_vez_al_arrancar(self):
        salida = self.arrancar({"CONTACTOS_GOOGLE_RELOJ": "encendido"},
                               "corrida=1 estado=sin_credencial" if pg_prueba.url() else "encendido: corre cada")
        self.assertIn("[CONTACTOS-RELOJ] encendido: corre cada 3600 segundos.", salida)
        if pg_prueba.url():
            self.assertIn("corrida=1 estado=sin_credencial", salida)

    def test_R7_apagado_no_corre_ni_escribe_lineas(self):
        self.assertNotIn("[CONTACTOS-RELOJ]", self.arrancar({}))


if __name__ == "__main__":
    unittest.main()
