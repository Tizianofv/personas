# -*- coding: utf-8 -*-
"""La pantalla «Por resolver» (`disenos/fichas-por-resolver-lucy` §5 y §6, maqueta en `disenos/personas-interfaz/por-resolver`).

  S*  Lo que el programa le da a la pantalla: los grupos parecidos (solo aquí, nunca a Lucy), dos personas a la vez, el toque repetido,
      la última pasada de Lucy y la base caída.
  V*  Lo ya resuelto se reconoce por caso y versión: una tarjeta con dos preguntas, y una ficha que vuelve a salir.
      La tarjeta se cierra cuando todas sus preguntas están contestadas, cambien o no la ficha.
  K*  La `clave` única de la bandeja: volver a decidir tras anular o deshacer, y deshacer sin tocar lo ajeno.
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

    def setUp(self):
        super().setUp()
        personas.invalidate_portal_personas()        # la lista de personas queda en memoria: otra clase del archivo deja la suya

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


class CerrarPorPartes(Versiones):
    """Las respuestas llegan de una en una, como las manda la pantalla."""
    IGUAL_NOMBRE = {"asunto": "nombre", "nombre": "Ana Prueba"}
    CAMBIA_NOMBRE = {"asunto": "nombre", "nombre": "Carlos Prueba"}

    def respuestas(self):
        c, _, dato = self.dos_preguntas()
        igual_dato = dict(dato[0], accion="no_cambiar")
        return c, self.IGUAL_NOMBRE, igual_dato, dato[0]

    def una(self, accion, quien="Tere"):
        codigo, d = self.pedir(self.pantalla()[0], [accion], persona=quien)
        self.assertEqual(codigo, 200, d)
        return d

    def abiertas(self):
        return [a["asunto"] for c in self.pantalla() for a in c["asuntos"]]

    def avisos(self):
        return [e for e, _, _ in self.bandeja()]

    def limpiar(self):
        self.sql("DELETE FROM %s.bandeja_personas" % E)
        self.sql("UPDATE %s.personas SET nombre = 'Ana Prueba', telefono_2 = NULL" % E)

    def test_C1_se_cierra_en_cualquier_orden_y_mezclando(self):
        for nom in ("igual", "cambia"):
            for tel in ("igual", "cambia"):
                for primero in (0, 1):
                    for segunda in ("Tere", "Rosi"):
                        with self.subTest(nombre=nom, telefono=tel, primero=primero, segunda=segunda):
                            self.limpiar()
                            _, igual_n, igual_d, guarda = self.respuestas()
                            par = [igual_n if nom == "igual" else self.CAMBIA_NOMBRE, igual_d if tel == "igual" else guarda]
                            if primero:
                                par.reverse()
                            a = self.una(par[0])
                            self.assertEqual((a["estado"], len(a["quedan"]), len(self.abiertas())), ("parcial", 1, 1), a)
                            b = self.una(par[1], segunda)
                            self.assertEqual((b["estado"], b["quedan"], self.abiertas()), ("resuelto", [], []), b)
                            self.assertEqual((self.avisos(), len(self.lista())), (["resuelto"], 2))
                            self.assertEqual(self.nombre(), "Ana Prueba" if nom == "igual" else "Carlos Prueba")

    def test_C2_dos_personas_a_la_vez_una_cada_una(self):
        c, nombre, dato, _ = self.respuestas()
        salidas = self.a_la_vez(c, [("Tere", [nombre]), ("Rosi", [dato])])
        self.assertEqual(sorted((codigo, d["estado"]) for codigo, d in salidas), [(200, "parcial"), (409, "ya_no_aplica")], salidas)
        perdio = ("Tere", nombre) if salidas[0][0] == 409 else ("Rosi", dato)
        self.assertEqual(self.una(perdio[1], perdio[0])["estado"], "resuelto")
        self.assertEqual((self.abiertas(), self.avisos(), len(self.lista())), ([], ["resuelto"], 2))

    def test_C3_repetir_una_que_no_cambia_nada_no_la_anota_dos_veces(self):
        c, nombre, _, _ = self.respuestas()
        salidas = self.a_la_vez(c, [("Tere", [nombre])] * 10)
        self.assertEqual([codigo for codigo, _ in salidas], [200] * 10, salidas)
        self.assertEqual((len({d["resolucion"] for _, d in salidas}), len(self.lista()), self.abiertas()), (1, 1, ["dato"]), salidas)

    def test_C4_cortada_antes_de_quedar_anotada_se_repite(self):
        c, nombre, dato, _ = self.respuestas()
        de_verdad = R._guardar_registro

        def corta(rid, estado, r, **k):
            if estado == R.HECHA:
                raise RuntimeError("cortada")
            return de_verdad(rid, estado, r, **k)
        with mock.patch.object(R, "_guardar_registro", corta):
            self.assertEqual(self.pedir(c, [nombre], persona="Tere")[0], 502)
        self.assertEqual(self.abiertas(), ["nombre", "dato"])
        self.assertEqual(self.una(nombre)["estado"], "parcial")
        self.assertEqual((len(self.lista()), self.abiertas()), (1, ["dato"]))
        self.assertEqual(self.una(dato)["estado"], "resuelto")

    def test_C5_deshacer_una_devuelve_solo_su_pregunta_aunque_cerrara_la_otra(self):
        _, nombre, dato, _ = self.respuestas()
        primera, segunda = self.una(nombre), self.una(dato, "Rosi")
        self.assertEqual(self.deshacer(primera["resolucion"], persona="Tere", contar=True)[1]["reabriria"], 1)
        self.assertEqual(self.deshacer(primera["resolucion"], persona="Tere")[0], 200)
        self.assertEqual((self.abiertas(), self.avisos()), (["nombre"], ["por_resolver"]))
        tercera = self.una(nombre)
        self.assertEqual((tercera["estado"], self.abiertas()), ("resuelto", []))
        self.assertEqual(self.deshacer(segunda["resolucion"], persona="Rosi")[0], 200)
        self.assertEqual((self.abiertas(), self.avisos()), (["dato"], ["por_resolver"]))
        self.assertEqual(self.deshacer(tercera["resolucion"], persona="Tere")[0], 200)
        self.assertEqual(self.abiertas(), ["nombre", "dato"])

    def test_C6_tras_deshacer_la_misma_pantalla_vuelve_a_servir(self):
        c, nombre, _, _ = self.respuestas()
        uno = self.pedir(c, [nombre], persona="Tere")[1]
        self.deshacer(uno["resolucion"], persona="Tere")
        codigo, dos = self.pedir(c, [nombre], persona="Tere")
        self.assertEqual((codigo, dos["estado"], dos["resolucion"] != uno["resolucion"]), (200, "parcial", True), dos)
        codigo, tres = self.pedir(c, [nombre], persona="Tere")
        self.assertEqual((codigo, tres["ya_estaba"], tres["resolucion"]), (200, True, dos["resolucion"]), tres)

    def test_C7_un_aviso_nuevo_vuelve_a_preguntar_y_lo_ya_cuadrado_se_puede_cerrar(self):
        _, nombre, dato, _ = self.respuestas()
        self.una(nombre)
        self.aviso(nombre="Luis Tercero")
        self.assertEqual(sorted(self.abiertas()), ["dato", "nombre"])
        self.limpiar()
        _, nombre, dato, _ = self.respuestas()
        self.una(dato)
        self.sql("UPDATE %s.personas SET nombre = 'Carlos Prueba'" % E)          # alguien lo cambió a mano
        self.assertEqual(self.abiertas(), ["nada"])
        self.assertEqual((self.una({"asunto": "nada"})["estado"], self.avisos()), ("resuelto", ["resuelto"]))


class ClaveUnica(CerrarPorPartes):
    """`clave` es única en la bandeja: un registro anulado o deshecho no puede dejar el caso sin salida."""
    NUMERO = "8095550099"

    def registros(self):
        return self.sql("SELECT estado, clave FROM %s.bandeja_personas WHERE origen = 'lucy-resuelve' ORDER BY id" % E)

    def test_K1_deshecho_se_vuelve_a_decidir_las_veces_que_haga_falta(self):
        self.aviso(nombre="Carlos Prueba")
        for vuelta, quien in enumerate(("Tere", "Rosi", "Tere")):
            c = self.pantalla()[0]
            codigo, d = self.pedir(c, [self.CAMBIA_NOMBRE], persona=quien)
            self.assertEqual((codigo, d.get("estado"), self.nombre()), (200, "resuelto", "Carlos Prueba"), d)
            codigo, r = self.pedir(c, [self.CAMBIA_NOMBRE], persona=quien)          # la respuesta se perdió: se repite
            self.assertEqual((codigo, r.get("ya_estaba"), r.get("resolucion")), (200, True, d["resolucion"]), r)
            self.assertEqual(len(self.registros()), vuelta + 1)
            self.assertEqual(self.deshacer(d["resolucion"], persona=quien)[0], 200)
        self.assertEqual(len({clave for _, clave in self.registros()}), 3, self.registros())

    def test_K2_parciales_deshechas_se_contestan_otra_vez(self):
        _, nombre, dato, _ = self.respuestas()
        uno, dos = self.una(nombre), self.una(dato, "Rosi")
        for x, quien in ((dos, "Rosi"), (uno, "Tere")):
            self.assertEqual(self.deshacer(x["resolucion"], persona=quien)[0], 200)
        self.assertEqual(self.una(nombre)["estado"], "parcial")
        self.assertEqual(self.una(dato, "Rosi")["estado"], "resuelto")
        self.assertEqual((self.abiertas(), self.avisos()), ([], ["resuelto"]))

    def test_K3_ponerlo_en_lugar_de_pide_confirmar_y_confirmado_queda(self):
        self.aviso(telefono_dicho=self.NUMERO)
        c = self.pantalla()[0]
        toca = {"asunto": c["asuntos"][0]["id"], "casilla": "telefono"}
        codigo, d = self.pedir(c, [toca], persona="Tere")
        self.assertEqual((codigo, d["estado"]), (409, "confirmar_cambio_telefono"), d)
        confirma = dict(toca, confirmo_telefono={"de": d["de"], "a": d["a"]})
        codigo, d = self.pedir(c, [confirma], persona="Tere")
        self.assertEqual((codigo, d.get("estado"), self.abiertas()), (200, "resuelto", []), d)
        codigo, r = self.pedir(c, [confirma], persona="Tere")
        self.assertEqual((codigo, r.get("ya_estaba"), r.get("resolucion")), (200, True, d["resolucion"]), r)
        self.assertEqual([e for e, _ in self.registros()], ["lucy_anulada", "lucy_hecha"])

    def test_K4_a_lucy_un_intento_anulado_no_la_deja_sin_salida(self):
        self.aviso(nombre="Carlos Prueba", telefono_dicho=self.NUMERO)
        c = self.casos()[0]
        guarda = [{"asunto": a["id"]} for a in c["asuntos"] if a["asunto"] == "dato"]
        with mock.patch.object(R, "_editar", side_effect=R._Fallo(409, "cambio_entre_medio")):
            for _ in range(2):
                self.assertEqual(self.pedir(c, guarda)[0], 409)
        codigo, d = self.pedir(self.casos()[0], guarda)
        self.assertEqual((codigo, d.get("estado")), (200, "parcial"), d)
        self.assertEqual([e for e, _ in self.registros()], ["lucy_anulada", "lucy_anulada", "lucy_hecha"])

    def test_K5_tras_deshacer_diez_iguales_a_la_vez_deciden_una_vez(self):
        c, nombre, dato, _ = self.respuestas()
        self.deshacer(self.pedir(c, [nombre], persona="Tere")[1]["resolucion"], persona="Tere")
        salidas = self.a_la_vez(c, [("Tere", [nombre])] * 10)
        self.assertEqual([codigo for codigo, _ in salidas], [200] * 10, salidas)
        self.assertEqual((len({d["resolucion"] for _, d in salidas}), [e for e, _ in self.registros()]),
                         (1, ["lucy_deshecha", "lucy_hecha"]), salidas)

    def test_K6_cortada_al_crear_el_registro_se_repite_sin_duplicar(self):
        c, nombre, _, _ = self.respuestas()
        self.deshacer(self.pedir(c, [nombre], persona="Tere")[1]["resolucion"], persona="Tere")
        de_verdad = base.nc

        def corta(metodo, ruta, *a, **k):
            salida = de_verdad(metodo, ruta, *a, **k)
            if metodo == "POST" and (k.get("body") or {}).get("origen") == R.ORIGEN:
                raise RuntimeError("cortada después de guardar")
            return salida
        with mock.patch.object(base, "nc", corta):
            self.assertEqual(self.pedir(c, [nombre], persona="Tere")[0], 502)
        codigo, d = self.pedir(c, [nombre], persona="Tere")
        self.assertEqual((codigo, d["estado"]), (200, "parcial"), d)
        self.assertEqual([e for e, _ in self.registros()], ["lucy_deshecha", "lucy_hecha"])

    def test_K7_dos_que_toman_la_misma_clave_no_deciden_dos_veces(self):
        # Sin el candado (dos procesos): el segundo calculó la clave antes de que el primero la ocupara.
        c, nombre, _, _ = self.respuestas()
        self.deshacer(self.pedir(c, [self.CAMBIA_NOMBRE], persona="Tere")[1]["resolucion"], persona="Tere")
        ocupada = self.registros()[0][1]
        antes = (self.nombre(), self.registros())
        with mock.patch.object(R, "_clave_libre", return_value=ocupada):
            self.assertEqual(self.pedir(c, [self.CAMBIA_NOMBRE], persona="Rosi")[0], 502)
        self.assertEqual((self.nombre(), self.registros()), antes)


class Ajeno(rl._Caso):
    """Deshacer no toca lo que cerró el registro de otra ficha."""
    FILAS = rl.UNA + [{"Id": 2, "nombre": "Berta Muestra", "telefono": "8095550002", "email": ""}]

    def test_K8_deshacer_reabre_solo_lo_suyo(self):
        for fid, nombre, tel in ((1, "Carlos Prueba", "8095550091"), (2, "Diana Muestra", "8095550092")):
            _callado(personas.apuntar_aviso_de_google, "otro_valor", fid, None, {"origen": "google", "nombre": nombre, "telefono_dicho": tel})
        primeras = []
        for fid in (1, 2):
            for i in (0, 1):
                c = next(x for x in self.casos() if x["fichas"][0]["id"] == fid)
                a = c["asuntos"][0]
                accion = {"asunto": a["id"], "accion": "no_cambiar"}
                codigo, d = self.pedir(c, [accion], persona="Tere")
                self.assertEqual(codigo, 200, d)
                if not i:
                    primeras.append(d["resolucion"])
        estados = lambda: self.sql("SELECT ficha_id, estado FROM %s.bandeja_personas WHERE origen = 'google' ORDER BY ficha_id" % E)
        self.assertEqual(estados(), [(1, "resuelto"), (2, "resuelto")])
        self.assertEqual(self.deshacer(primeras[0], persona="Tere", contar=True)[1]["reabriria"], 1)
        self.assertEqual(self.deshacer(primeras[0], persona="Tere")[0], 200)
        self.assertEqual(estados(), [(1, "por_resolver"), (2, "resuelto")])


for _n in [n for n in vars(Versiones) if n.startswith("test_")]:       # las V* no se corren otra vez en CerrarPorPartes
    setattr(CerrarPorPartes, _n, None)
for _n in [n for n in vars(CerrarPorPartes) if n.startswith("test_C")]:       # ni las C* en ClaveUnica
    setattr(ClaveUnica, _n, None)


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
