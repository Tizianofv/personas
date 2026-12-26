# -*- coding: utf-8 -*-
"""Unir y borrar y los avisos de la pantalla (`pagina/personas.js`), EJECUTADO: `jsc` (el JavaScript del Mac) con un navegador mínimo
(`tests/dom_falso.js`) y un servidor de mentira por escenario. Se mira qué sale escrito, qué botones hay, cuáles están quietos y qué
se le pide al servidor. Las formas de las respuestas son las de `personas.py`; que el programa las dé así lo cubren las pruebas de
unión, borrado y portal. No mira la apariencia (CSS): esa se miró en un navegador.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import personas  # noqa: E402

JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
DOM = (RAIZ / "tests" / "dom_falso.js").read_text(encoding="utf-8")
JS = (RAIZ / "pagina" / "personas.js").read_text(encoding="utf-8")
UI = "/ui/api/portal-personas"

GRUPOS = [{"titulo": g, "campos": [{"llave": k, "etiqueta": e, "tipo": t, "valor": "", "forma": None} for k, e, t in campos]}
          for g, campos in personas.PORTAL_FICHA_GRUPOS]


def ficha(**mas):
    return dict({"id": 2, "nombre": "Ana Prueba", "grupos": GRUPOS, "edicion": None, "mercadeo": None}, **mas)


def rutas(**mas):
    r = {"GET /ui/api/yo": [200, {"permisos": ["personas", "borrar_fichas"]}], "GET " + UI + "/2": [200, ficha()],
         "GET " + UI: [200, {"filas": [{"Id": 9, "nombre": "Ana P.", "telefono": "809-555-0101", "Visitas": 1, "email": ""}], "total": 1,
                             "coincidencias": 1, "hay_mas": False}]}
    r.update(mas)
    return r


def revision(**mas):
    r = {"ok": True, "unible": True, "motivos": [], "queda": {"id": 2, "nombre": "Ana Prueba"}, "sobra": {"id": 9, "nombre": "Ana P."},
         "credito": {"queda": 500, "sobra": 300, "junto": 800},
         "casillas": [
             {"casilla": "email", "clase": "texto", "estado": "choque", "opciones": [{"id": "queda", "de": "queda", "valor": "a@prueba.invalid"},
                                                                                    {"id": "sobra", "de": "sobra", "valor": "b@prueba.invalid"}]},
             {"casilla": "bsuid", "clase": "id_whatsapp", "estado": "suma", "por_que": "una_vacia"},
             {"casilla": "igsid", "clase": "id_instagram", "estado": "suma", "por_que": "vacias", "resultado": ""},
             {"casilla": "caras", "clase": "caras", "estado": "suma", "caras_que_quedan": 2},
             {"casilla": "columna_nueva", "clase": "texto", "estado": "suma", "por_que": "una_vacia", "resultado": "x"},
             {"casilla": "notas", "clase": "largo", "estado": "suma", "por_que": "una_vacia", "resultado": "n"}]}
    r.update(mas)
    return r


SOLO_VER = "var sv = new El('p'); sv.atr.id = 'solo-ver'; body.appendChild(sv);"


def correr(guion, servidor, ruta="/personas/2", entrar="https://c.invalid/entrar-personas?a=ficha&id=2", antes=""):
    programa = "\n".join([DOM, antes, "RUTAS = %s;" % json.dumps(servidor), "location.pathname = %s;" % json.dumps(ruta),
                          "body.atr['data-entrar'] = %s;" % json.dumps(entrar), JS,
                          "(async function () { await quieto(); %s; print(JSON.stringify(estado())); })().catch(function (e) { print('ERROR ' + e.message + e.stack); });" % guion])
    r = subprocess.run([JSC, "-e", programa], capture_output=True, text=True, timeout=60)
    salida = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    if not salida.startswith("{"):
        raise AssertionError("el guion no terminó: %s %s" % (r.stdout[-1500:], r.stderr[-500:]))
    return json.loads(salida)


def nombres(e):
    return [b[0] for b in e["botones"]]


ELEGIR = "await tocar('Unir con otra…'); await escribir('input.ent', 'ana'); await tocar('Ana P.')"
REVISAR = "GET " + UI + "/2/unir/revisar"


class Unir(unittest.TestCase):
    def test_al_abrir_se_esconden_borrar_unir_y_cerrar(self):
        e = correr("", rutas())
        self.assertTrue({"Borrar", "Unir con otra…", "Cerrar"} <= set(nombres(e)), nombres(e))
        for guion in ("await tocar('Unir con otra…')", "await tocar('Borrar')"):
            e = correr(guion, rutas(**{"GET " + UI + "/2/borrar/revisar": "cuelga"}))
            self.assertFalse({"Borrar", "Unir con otra…", "Cerrar"} & set(nombres(e)), nombres(e))

    def test_revision_en_palabras_de_la_gente_y_nada_escogido(self):
        e = correr(ELEGIR, rutas(**{REVISAR: [200, revision()]}))
        t = e["texto"]
        self.assertIn("La otra: Ana P. · 809-555-0101 · 1 visita · ficha 9", t)
        self.assertIn("Queda una sola ficha, «Ana Prueba», con las sesiones, asistencias y pagos de las dos. "
                      "Su crédito será RD$800: RD$500 de esta y RD$300 de la otra.", t)
        self.assertIn("Se suma solo: ID de WhatsApp, Reconocimiento de cara, Otro dato y Notas.", t)
        for interno in ("bsuid", "igsid", "caras", "columna_nueva"):
            self.assertNotIn(interno, t)
        self.assertIn("a@prueba.invalidde esta", t)
        self.assertIn("b@prueba.invalidde la otra", t)
        self.assertIn("Falta escoger: Email.", t)
        self.assertIn(["Sí, son la misma persona", True], e["botones"])

    def test_vista_desde_la_que_sobra_los_montos_y_el_de_quien_se_voltean(self):
        r = revision(queda={"id": 9, "nombre": "Ana P."}, sobra={"id": 2, "nombre": "Ana Prueba"})
        t = correr(ELEGIR, rutas(**{REVISAR: [200, r]}))["texto"]
        self.assertIn("RD$800: RD$300 de esta y RD$500 de la otra.", t)
        self.assertIn("a@prueba.invalidde la otra", t)

    def test_si_el_nombre_esta_en_juego_no_se_promete(self):
        r = revision()
        r["casillas"].append({"casilla": "nombre", "clase": "nombre", "estado": "choque",
                              "opciones": [{"id": "queda", "de": "queda", "valor": "Ana Prueba"}, {"id": "sobra", "de": "sobra", "valor": "Ana P."}]})
        self.assertIn("Queda una sola ficha, la 2, con", correr(ELEGIR, rutas(**{REVISAR: [200, r]}))["texto"])

    def test_mientras_une_nada_se_mueve(self):
        e = correr(ELEGIR + "; await tocar('a@prueba.invalid'); await tocar('Sí, son la misma persona')",
                   rutas(**{REVISAR: [200, revision()], "POST " + UI + "/2/unir": "cuelga"}))
        self.assertIn(["Uniendo…", True], e["botones"])
        self.assertIn(["Cancelar", True], e["botones"])
        self.assertIn(["Cambiar", True], e["botones"])
        self.assertEqual([b for b in e["botones"] if b[0].startswith(("a@", "b@"))], [["a@prueba.invalidde esta", True], ["b@prueba.invalidde la otra", True]])
        enviado = [p for p in e["pedidos"] if p["clave"].startswith("POST")]
        self.assertEqual([(p["cuerpo"]["otra"], p["cuerpo"]["queda"], p["cuerpo"]["resoluciones"]) for p in enviado], [(9, 2, {"email": "queda"})])

    def test_no_se_sabe_si_quedo(self):
        for respuesta in ([502, {"sin_confirmar": True}], "caida"):
            e = correr(ELEGIR + "; await tocar('a@prueba.invalid'); await tocar('Sí, son la misma persona')",
                       rutas(**{REVISAR: [200, revision()], "POST " + UI + "/2/unir": respuesta}))
            self.assertIn("No se sabe si quedó hecho. No llegó la confirmación del servidor. Revisa tu conexión a internet y, cuando vuelva, "
                          "recarga esta página y mira cómo quedó antes de repetirlo.", e["texto"])
            self.assertIsNone(e["navego"])

    def test_no_se_pueden_unir_y_no_se_pudo_revisar(self):
        r = {"ok": True, "unible": False, "motivos": [{"motivo": "casilla_sin_clasificar", "casillas": ["col_x"], "texto": "No sé unir estas casillas: col_x."},
                                                      {"motivo": "ficha_quitada", "texto": "Una de las dos fichas fue borrada de Personas."}]}
        e = correr(ELEGIR, rutas(**{REVISAR: [200, r]}))
        self.assertIn("Estas dos fichas no se pueden unir.Hay datos en las fichas que el programa todavía no sabe unir.Una de las dos fichas fue borrada de Personas.", e["texto"])
        self.assertNotIn("col_x", e["texto"])
        self.assertNotIn("Sí, son la misma persona", nombres(e))
        for respuesta in ([502, {}], "caida"):
            e = correr(ELEGIR, rutas(**{REVISAR: respuesta}))
            self.assertIn("No se pudieron revisar las fichas. No se cambió nada.", e["texto"])
            self.assertTrue({"Volver a intentar", "Cancelar"} <= set(nombres(e)))
        e = correr(ELEGIR, rutas(**{REVISAR: [404, {"error": "Una de las dos fichas ya no está en la base."}]}))
        self.assertIn("Una de las dos fichas ya no está en la base.", e["texto"])


class UnionHecha(unittest.TestCase):
    def con(self, union, guion="", **mas):
        return correr(guion, rutas(**dict({"GET " + UI + "/2": [200, ficha(union=union)]}, **mas)))

    def test_dicha_en_la_ficha_con_su_pregunta(self):
        u = {"id": 5, "estado": "unida", "queda": 2, "sobra": 9}
        self.assertIn("Está unida con la ficha 9.", self.con(u)["texto"])
        t = self.con(u, "await tocar('Deshacer la unión')")["texto"]
        self.assertIn("La otra ficha vuelve con sus teléfonos, correos, sesiones y asistencias de antes. Lo que se escribió después en esta se queda aquí.", t)
        self.assertIn("Si esta gastó más de lo suyo, esa parte se descuenta de la otra.", t)

    def test_solo_ver_la_dice_sin_botones(self):
        e = correr("", rutas(**{"GET " + UI + "/2": [200, ficha(union={"id": 5, "estado": "unida", "queda": 2, "sobra": 9})]}), antes=SOLO_VER)
        self.assertIn("Está unida con la ficha 9.", e["texto"])
        self.assertFalse({"Deshacer la unión", "Unir con otra…"} & set(nombres(e)), nombres(e))

    def test_a_medias_vista_desde_la_que_sobra_no_dice_esta_gasto(self):
        u = {"id": 5, "estado": "en_curso", "queda": 9, "sobra": 2}
        t = self.con(u, "await tocar('Deshacer la unión')")["texto"]
        self.assertIn("¿Deshacer la unión que quedó a medias?", t)
        self.assertIn("Si la que quedó gastó más de lo que era suyo", t)
        self.assertNotIn("Si esta gastó", t)

    def test_mientras_deshace_quedan_quietos_y_el_error_sale_en_la_caja(self):
        u = {"id": 5, "estado": "unida", "queda": 2, "sobra": 9}
        ruta = "POST " + UI + "/2/unir/deshacer"
        e = self.con(u, "await tocar('Deshacer la unión'); await tocar('Sí, deshacer la unión')", **{ruta: "cuelga"})
        self.assertIn(["Deshaciendo…", True], e["botones"])
        self.assertIn(["Cancelar", True], e["botones"])
        self.assertNotIn("Guardando", e["texto"])
        e = self.con(u, "await tocar('Deshacer la unión'); await tocar('Sí, deshacer la unión')", **{ruta: [503, {"error": "No se quitó la unión: prueba."}]})
        self.assertIn("No se quitó la unión: prueba.", e["texto"])
        self.assertIn(["Sí, deshacer la unión", False], e["botones"])


BORRAR = "GET " + UI + "/2/borrar/revisar"
PUEDE = [200, {"ok": True, "puede": True, "paradas": [], "cuelga": {"visitas": 4, "reservas": 0, "pagos": 3, "mensajes": 12}}]
SI = "await tocar('Borrar'); await tocar('Sí, borrar')"


class Borrar(unittest.TestCase):
    def test_la_pregunta_y_mientras_borra(self):
        e = correr("await tocar('Borrar')", rutas(**{BORRAR: PUEDE}))
        self.assertIn("Tiene 4 visitas, 0 reservas, 3 pagos y 12 mensajes.", e["texto"])
        e = correr(SI, rutas(**{BORRAR: PUEDE, "POST " + UI + "/2/borrar": "cuelga"}))
        self.assertIn(["Borrando…", True], e["botones"])
        self.assertIn(["No, dejarla", True], e["botones"])
        self.assertFalse({"Cerrar", "Unir con otra…", "Borrar"} & set(nombres(e)))

    def test_no_se_puede_sin_unir_con_otra(self):
        r = [200, {"ok": True, "puede": False, "paradas": [{"motivo": "credito_a_favor"}, {"motivo": "reserva_por_venir"}], "cuelga": {}}]
        e = correr("await tocar('Borrar')", rutas(**{BORRAR: r}))
        self.assertIn("Todavía no se puede borrar a «Ana Prueba».", e["texto"])
        self.assertIn("Entendido", nombres(e))
        self.assertNotIn("Unir con otra…", nombres(e))

    def test_no_se_pudo_revisar_y_no_se_sabe(self):
        e = correr("await tocar('Borrar')", rutas(**{BORRAR: "caida"}))
        self.assertIn("No se pudo revisar la ficha. No se cambió nada.", e["texto"])
        self.assertTrue({"Volver a intentar", "Cancelar"} <= set(nombres(e)))
        e = correr(SI, rutas(**{BORRAR: PUEDE, "POST " + UI + "/2/borrar": [502, {"sin_confirmar": True, "puede_repetir": True,
                                                                                "error": personas._QUITAR_TEXTO_SIN_CONFIRMAR}]}))
        self.assertIn("No se sabe si quedó hecho.", e["texto"])
        self.assertIn("Volver a intentar", nombres(e))
        self.assertIn("Cerrar", nombres(e))
        self.assertNotIn("No, dejarla", nombres(e))

    def test_borrada_devolviendo_y_devuelta(self):
        ok = {BORRAR: PUEDE, "POST " + UI + "/2/borrar": [200, {"ok": True, "estado": "quitada"}]}
        e = correr(SI, rutas(**ok))
        self.assertIn("«Ana Prueba» ya no sale en la lista.", e["texto"])
        e = correr(SI + "; await tocar('Deshacer')", rutas(**dict(ok, **{"POST " + UI + "/2/devolver": "cuelga"})))
        self.assertIn(["Devolviendo…", True], e["botones"])
        e = correr(SI + "; await tocar('Deshacer')", rutas(**dict(ok, **{"POST " + UI + "/2/devolver": [409, {"error": "No se devolvió: prueba."}]})))
        self.assertIn("No se devolvió: prueba.", e["texto"])
        e = correr(SI + "; await tocar('Deshacer')", rutas(**dict(ok, **{"POST " + UI + "/2/devolver": [200, {"ok": True, "estado": "devuelta"}]})))
        self.assertIn("Devuelta «Ana Prueba».", e["texto"])


class Avisos(unittest.TestCase):
    def test_ficha_que_no_existe(self):
        e = correr("", rutas(**{"GET " + UI + "/2": [404, {"error": "no"}]}))
        self.assertEqual(e["texto"], "Esa ficha no existeVer las personas")

    def test_sesion_cerrada_al_leer(self):
        e = correr("", rutas(**{"GET " + UI + "/2": [401, {"error": "Tu sesión se cerró."}]}))
        self.assertEqual(e["avisos"], [["Tu sesión se cerró", "Entra otra vez y sigues donde estabas.", "Entrar otra vez"]])
        e = correr("", rutas(**{"GET " + UI + "/nueva": [401, {}]}), ruta="/personas/nueva", entrar="https://c.invalid/entrar-personas")
        self.assertEqual(e["avisos"], [["Tu sesión se cerró", "Entra otra vez para seguir.", "Entrar otra vez"]])

    def test_sesion_cerrada_al_escribir_dice_que_no_se_guardo(self):
        e = correr(SI, rutas(**{BORRAR: PUEDE, "POST " + UI + "/2/borrar": [401, {"error": "Tu sesión se cerró."}]}))
        self.assertEqual(e["avisos"], [["Tu sesión se cerró y no se guardó nada", "Entrar otra vez"]])

    def test_si_antes_quedo_algo_sin_saberse_no_se_promete(self):
        guion = SI + "; RUTAS['POST %s/2/borrar'] = [401, {}]; await tocar('Volver a intentar')" % UI
        e = correr(guion, rutas(**{BORRAR: PUEDE, "POST " + UI + "/2/borrar": [502, {"sin_confirmar": True, "puede_repetir": True}]}))
        self.assertEqual(e["avisos"][0][0], "Tu sesión se cerró")


class AntesDelSistema(unittest.TestCase):
    def con(self, **valores):
        grupos = [{"titulo": g["titulo"], "campos": [dict(c, valor=valores.get(c["llave"], "")) for c in g["campos"]]} for g in GRUPOS]
        return correr("var d = body.querySelectorAll('details'); PEDIDOS = d.map(function (x) { return [x.textContent, 'open' in x.atr]; })",
                      rutas(**{"GET " + UI + "/2": [200, ficha(grupos=grupos)]}))

    def test_sin_datos_de_antes_no_sale_ninguna_casilla_de_antes(self):
        e = self.con()
        self.assertNotIn("antes del sistema", e["texto"])
        self.assertEqual(e["pedidos"], [])
        self.assertIn("Monto típico", e["texto"], "las demás casillas vacías se siguen viendo")

    def test_los_renglones_salen_recogidos_y_solo_lo_que_hay(self):
        e = self.con(antes_otros="Banco: Uno\nTipo: Banda", antes_total_hojas_rd=1500)
        self.assertEqual(e["pedidos"], [["Ver (2 datos)Banco: Uno\nTipo: Banda", False]])
        self.assertIn("Total de las hojas antes del sistema (RD$)RD$1,500", e["texto"])
        self.assertNotIn("Total estimado antes", e["texto"])
        self.assertIn("Ver (1 dato)", self.con(antes_otros="Tipo: Banda")["texto"])


if __name__ == "__main__":
    unittest.main()
