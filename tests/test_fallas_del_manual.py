# -*- coding: utf-8 -*-
"""Las cuatro fallas vistas al escribir el manual (26-dic-2026).

  C  Cumpleaños: DD/MM y una fecha que exista (29/02 vale), al crear y al editar, en la pantalla y en el check-in. Uno raro que la ficha
     ya tenía no frena guardar lo demás, aunque llegue repetido en el pedido. Servidor de verdad (`test_pantallas.Mundo`).
  J  `pagina/personas.js` ejecutado en `jsc` (`test_pantallas_unir_borrar.correr`): «Crear» sin respuesta; los botones que piden la ficha
     sin cambios se apagan al escribir; «1 visita» en «Por resolver».
"""
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb  # noqa: E402
import doble_sesiones  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import test_pantallas as tp  # noqa: E402
import test_pantallas_unir_borrar as ub  # noqa: E402

UI = "/ui/api/portal-personas"
CHECKIN = "/api/servicio/personas/"
NO_EXISTEN = ("40/40", "31/02", "30/02", "31/04", "00/05", "05/00", "05/13")
EXISTEN = ("29/02", "31/12", "01/01", "30/04")


class Cumple(tp.PruebaConMundo):
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo(entorno_extra=dict(esc.ENTORNO_BORRAR))
        cls.cookie = cls.m.entrar(tp.BOLETO_BUENO)

    def _fila(self, i):
        return [f for f in self.m.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == i][0]

    def _crear(self, nombre, cumple):
        cod, _, b = self.m.pedir("POST", UI, cookie=self.cookie, ui=True,
                                 cuerpo={"cambios": {"nombre": nombre, "Cumpleanos": cumple}, "clave_envio": "fallas-" + nombre.replace(" ", "-")})
        return cod, tp.json_de(b)

    def _nueva(self, nombre):
        cod, d = self._crear(nombre, "")
        self.assertEqual(cod, 201, d)
        return d["id"]

    def _editar(self, i, cambios, base, clave):
        cod, _, b = self.m.pedir("POST", UI + "/%d/editar" % i, cookie=self.cookie, ui=True,
                                 cuerpo={"id": i, "cambios": cambios, "base": base, "clave_envio": clave})
        return cod, tp.json_de(b)

    def _checkin(self, ruta, cuerpo):
        cod, _, b = self.m.pedir("POST", CHECKIN + ruta, cuerpo=cuerpo,
                                 cabeceras={"X-Personas-Registro-Escritura-Llave": doble_sesiones.LLAVE_ESCRITURA})
        return cod, tp.json_de(b)

    def test_c1_al_crear_la_fecha_tiene_que_existir(self):
        antes = len(self.m.doble.tablas[doble_nocodb.T_PERSONAS])
        for n, v in enumerate(NO_EXISTEN):
            cod, d = self._crear("No Existe %d" % n, v)
            self.assertEqual((cod, d.get("campo")), (422, "Cumpleanos"), (v, d))
            self.assertIn("esa fecha no existe", d["error"])
            cod, d = self._checkin("nueva", {"nombre": "Mostrador %d" % n, "cumpleanos": v})
            self.assertEqual(cod, 400, (v, d))
            self.assertIn("esa fecha no existe", d["error"])
        self.assertEqual(len(self.m.doble.tablas[doble_nocodb.T_PERSONAS]), antes)
        for n, v in enumerate(EXISTEN):
            cod, d = self._crear("Si Existe %d" % n, v)
            self.assertEqual(cod, 201, (v, d))
            self.assertEqual(self._fila(d["id"])["Cumpleanos"], v)

    def test_c2_al_editar_la_fecha_tiene_que_existir(self):
        i = self._nueva("Editar Fecha")
        for n, v in enumerate(NO_EXISTEN):
            cod, d = self._editar(i, {"Cumpleanos": v}, {"Cumpleanos": ""}, "fallas-editar-mal-%d" % n)
            self.assertEqual((cod, d.get("campo")), (422, "Cumpleanos"), (v, d))
            cod, d = self._checkin("editar", {"persona_id": i, "datos": {"nombre": "Editar Fecha", "cumpleanos": v}})
            self.assertEqual(cod, 400, (v, d))
        self.assertFalse(self._fila(i).get("Cumpleanos"))
        cod, d = self._editar(i, {"Cumpleanos": "29/02"}, {"Cumpleanos": ""}, "fallas-editar-bien")
        self.assertEqual((cod, d.get("estado")), (200, "guardado"), d)

    def test_c3_uno_raro_ya_guardado_no_frena_lo_demas(self):
        for n, raro in enumerate(("40/40", "31/02", "5/3", "1990-03-05")):
            i = self._nueva("Rara %d" % n)
            self._fila(i)["Cumpleanos"] = raro
            cod, d = self._editar(i, {"Resumen": "uno"}, {"Resumen": ""}, "fallas-raro-a-%d" % n)
            self.assertEqual((cod, d.get("estado")), (200, "guardado"), (raro, d))
            cod, d = self._editar(i, {"Cumpleanos": raro, "Resumen": "dos"}, {"Cumpleanos": raro, "Resumen": "uno"}, "fallas-raro-b-%d" % n)
            self.assertEqual((cod, d.get("estado"), d.get("campos")), (200, "guardado", ["Resumen"]), (raro, d))
            # El check-in lo manda como lo dejan sus dos casillas (`setCumple`/`getCumple` de la App).
            dd, mm = (raro.split("/") + [""])[:2]
            for k, eco in enumerate((raro, "%s/%s" % (dd, mm))):
                cod, d = self._checkin("editar", {"persona_id": i, "datos": {"nombre": "Rara %d" % n, "cumpleanos": eco, "notas": "nota %d" % k}})
                self.assertEqual(cod, 200, (raro, eco, d))
                self.assertEqual((self._fila(i)["notas"], self._fila(i)["Cumpleanos"]), ("nota %d" % k, raro))


SIN = "No se sabe si quedó %s. No llegó la confirmación del servidor. Revisa tu conexión a internet y, cuando vuelva, "
SIGUE = " Mientras tanto no cierres ni recargues esta página: lo que escribiste sigue aquí."
TECNICO = ("sin conexión", "fetch", "Failed", "Error", "HTTP", "sin respuesta", "No se pudo guardar")


def _crear_sin(respuesta):
    nueva = ub.ficha(id=0, nombre="", nueva=True, edicion={"campos": {"nombre": {"tipo": "texto"}}, "base": {"nombre": ""}},
                     grupos=[{"titulo": "Contacto", "campos": [{"llave": "nombre", "etiqueta": "Nombre", "tipo": "texto", "valor": "", "forma": {"tipo": "texto"}}]}])
    return ub.correr("await escribir('input', 'Sin Red'); await tocar('Crear')",
                     ub.rutas(**{"GET " + ub.UI + "/nueva": [200, nueva], "POST " + ub.UI: respuesta}), ruta="/personas/nueva")


EDITABLE = {"campos": {"nombre": {"tipo": "texto"}}, "base": {"nombre": "Ana Prueba"}}
GRUPO_NOMBRE = [{"titulo": "Contacto", "campos": [{"llave": "nombre", "etiqueta": "Nombre", "tipo": "texto", "valor": "Ana Prueba", "forma": {"tipo": "texto"}}]}]
PIDEN_LIMPIA = ("Borrar", "Unir con otra…", "Terminar la unión", "Deshacer la unión")


class Pantalla(unittest.TestCase):
    def test_j1_crear_sin_respuesta_no_dice_nada_tecnico_y_dice_que_hacer(self):
        for respuesta in ("caida", [502, {}], [504, {}]):
            t = _crear_sin(respuesta)["texto"]
            self.assertIn(SIN % "creada" + "busca a la persona por su nombre en la lista, en otra pestaña; toca «Crear» otra vez solo si no aparece." + SIGUE, t, respuesta)
            for tecnico in TECNICO + ("Abre la ficha",):
                self.assertNotIn(tecnico, t, respuesta)
        self.assertIn("Frase del servidor.", _crear_sin([500, {"error": "Frase del servidor."}])["texto"])

    def test_j2_al_escribir_se_apagan_y_al_deshacer_se_encienden(self):
        for union, hay in ((None, 2), ({"id": 5, "estado": "en_curso", "queda": 2, "sobra": 9}, 4),
                           ({"id": 5, "estado": "unida", "queda": 2, "sobra": 9}, 3)):
            servidor = ub.rutas(**{"GET " + ub.UI + "/2": [200, ub.ficha(edicion=EDITABLE, grupos=GRUPO_NOMBRE, union=union)]})
            for guion, apagados in (("", False), ("await escribir('input', 'Ana B')", True),
                                    ("await escribir('input', 'Ana B'); await escribir('input', 'Ana Prueba')", False),
                                    ("await escribir('input', 'Ana B'); await tocar('Deshacer')", False)):
                vistos = [b for b in ub.correr(guion, servidor)["botones"] if b[0] in PIDEN_LIMPIA]
                self.assertEqual(len(vistos), hay, (union, guion, vistos))
                self.assertEqual([b[1] for b in vistos], [apagados] * hay, (union, guion, vistos))

    def test_j4_por_resolver_dice_una_visita(self):
        fichas = [{"id": n, "nombre": "F%d" % n, "visitas": v, "telefono": "", "correo": ""} for n, v in enumerate((1, 2, 0, "1", None, ""), 1)]
        d = {"ok": True, "resueltos": [], "abiertos": [], "avisos_puerta": []}
        c = {"caso": "c", "version": "v", "tipo": "fichas", "lucy": {"puede": False, "por_que": "sin_clasificar"}, "dejado": None,
             "fichas": fichas, "asuntos": [{"asunto": "otro", "id": "otro"}]}
        rutas = {"GET " + ub.UI + "/por-resolver": [200, d], "GET /ui/api/por-resolver/resueltas": [200, {"ok": True, "resueltas": []}],
                 "GET /ui/api/por-resolver/casos": [200, {"ok": True, "total": {"casos": 1}, "casos": [c], "etiquetas": {}}]}
        t = ub.correr("", ub.rutas(**rutas), ruta="/personas/por-resolver")["texto"]
        self.assertEqual(t.count("1 visita"), 2, t)
        self.assertNotIn("1 visitas", t)
        for n in ("2 visitas", "0 visitas"):
            self.assertIn(n, t)
        self.assertNotIn("sin medir", t)


if __name__ == "__main__":
    unittest.main()
