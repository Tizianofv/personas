# -*- coding: utf-8 -*-
"""Las ACCIONES QUE ESCRIBEN de la pantalla de Personas (`pagina/personas.js`) preguntan antes donde la pantalla de hoy pregunta.

Estático (esta máquina no tiene node): la lista de escrituras sale del código, no tecleada a mano.
  AC1  cada `method: "POST"` del JS cae en una de las rutas que esta prueba conoce (y no hay ninguna nueva sin clasificar).
  AC2  las que preguntan antes (la pregunta de la página, o la confirmación del servidor 409 `pide_confirmar`) tienen su pregunta
       en el archivo, antes de la escritura, y la escritura sin pregunta es la que hoy tampoco pregunta.
  AC3  las preguntas que hoy hace la pantalla vieja (`registro/pantalla/app/03-personas.js`, solo lectura, con PERSONAS_APP_RAMA)
       siguen en la nueva con su mismo texto.
  AC4  los textos que faltaban (Mercadeo: «Vuelve a sin preguntar», «Anotar baja», «Mirar de nuevo»; progreso «Borrando…»
       y «Deshaciendo el borrado…») están en la página.

Lo que NO ve: que el botón de verdad pregunte en un navegador (eso va en el recorrido del reporte).
"""
import os
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
JS = RAIZ / "pagina" / "personas.js"
APP = os.environ.get("PERSONAS_APP_RAMA", "")
VIEJA = Path(APP) / "pantalla" / "app" / "03-personas.js" if APP else None

# Cada escritura del JS: fragmento que la identifica (lo que va en la llamada), y la pregunta que hoy existe antes (o None).
# (fragmento, marca, motivo). La marca debe aparecer en el archivo ANTES de la llamada (en las 4.000 letras de antes).
ESCRITURAS = [
    ('"/permiso"', "pide_confirmar", "Mercadeo: el servidor pide confirmar una baja o un cambio (409); la página lo muestra con dos botones"),
    ('"/editar"', "confirmar_cambio_telefono", "cambio de teléfono: pregunta en la página (hoy es un confirm() del navegador)"),
    ('"/unir"', "Sí, son la misma persona", "unir: el botón de confirmar la unión"),
    ('"/borrar"', "Sí, borrar", "borrar: la pregunta «¿Borrar a …?» con su botón"),
    ('"/devolver"', None, "devolver desde la ficha borrada: sin pregunta, como hoy"),
    ('encodeURIComponent(f.ficha) + "/devolver"', None, "devolver desde Borradas: sin pregunta, como hoy"),
    ('"/unir/deshacer"', "¿Deshacer la unión?", "deshacer un aviso: la pregunta antes de escribir"),
    ('"/por-resolver/"', None, "resolver o reabrir un aviso: sin pregunta, como hoy"),
    ('API, { method: "POST", body: JSON.stringify({ cambios', None, "crear persona nueva: sin pregunta, como hoy"),
    ('api(ruta, { method: "POST"', None, "escritor común de unir, terminar y deshacer (accion): la pregunta va en quien lo llama (ACCIONES)"),
]
# Las llamadas `accion(...)` (unir, continuar, deshacer desde la ficha) también escriben.
ACCIONES = [
    ('accion(ruta + "/unir/deshacer"', "preguntaDeshacer", "deshacer desde la ficha: pregunta «¿Deshacer la unión?» antes (como hoy)"),
    ('accion(ruta + "/unir/continuar"', None, "terminar la unión: sin pregunta, como hoy"),
]
# Preguntas de la pantalla vieja que la nueva tiene que conservar (texto exacto de hoy).
PREGUNTAS_VIEJAS = ["¿Borrar a", "¿Deshacer la unión?", "¿Deshacer la unión que quedó a medias?", "Hay cambios sin guardar en esta ficha. ¿Descartarlos?"]
# Textos que faltaban y ahora deben estar.
CONSTRUIDOS = ["Vuelve a sin preguntar", "Anotar baja", "Mirar de nuevo", "Borrando… No cierres ni toques nada hasta que termine.",
               "Deshaciendo el borrado… No toques nada hasta que termine."]


def _texto():
    return JS.read_text(encoding="utf-8")


class Escrituras(unittest.TestCase):
    def test_ac1_cada_post_del_js_esta_clasificado(self):
        t = _texto()
        sitios = [m.start() for m in re.finditer(r'method:\s*"POST"', t)]
        self.assertEqual(len(sitios), 10, "cambió la cantidad de escrituras POST: clasificarla aquí antes de seguir")
        for frag, _marca, motivo in ESCRITURAS:
            self.assertGreaterEqual(t.count(frag), 1, "no aparece la escritura «%s» (%s)" % (frag, motivo))
        # Cada POST cae cerca de un fragmento conocido (dentro de 400 letras antes de `method: "POST"`).
        sin_clasificar = []
        for s in sitios:
            ventana = t[max(0, s - 400):s + 160]
            if not any(frag.split("\n")[0] in ventana for frag, _m, _r in ESCRITURAS):
                sin_clasificar.append(t[s - 60:s].split("\n")[-1].strip()[:90])
        self.assertEqual(sin_clasificar, [], "escrituras sin clasificar en esta prueba")

    def test_ac1b_las_acciones_de_unir_son_las_conocidas(self):
        t = _texto()
        n = len(re.findall(r"\baccion\(ruta(?!, cuerpo)", t))   # la definición `function accion(ruta, cuerpo…)` no cuenta
        self.assertEqual(n, 2, "cambió la cantidad de llamadas `accion(ruta …)`: clasificarla aquí")


class Preguntas(unittest.TestCase):
    def test_ac2_las_que_preguntan_tienen_su_pregunta_antes_de_escribir(self):
        t = _texto()
        for frag, marca, motivo in ESCRITURAS:
            if marca is None:
                continue
            i = t.find(frag)
            self.assertGreaterEqual(i, 0, frag)
            self.assertIn(marca, t, "falta la pregunta «%s» (%s)" % (marca, motivo))
            self.assertLess(t.find(marca), i + len(frag) + 4000, "la pregunta «%s» no está antes de la escritura" % marca)

    def test_ac2b_las_acciones_de_la_ficha_que_preguntan(self):
        t = _texto()
        for frag, marca, motivo in ACCIONES:
            self.assertGreaterEqual(t.count(frag), 1, frag)
            if marca:
                self.assertIn(marca, t, "falta la pregunta de «%s» (%s)" % (frag, motivo))

    def test_ac2c_la_pregunta_de_deshacer_no_escribe_hasta_confirmar(self):
        t = _texto()
        i = t.find("function bannerDeUnion")
        cuerpo = t[i:i + 2500]
        self.assertIn("function deshacer() { preguntaDeshacer = true", t)   # el botón «Deshacer la unión» de la ficha solo pregunta
        self.assertIn("if (preguntaDeshacer)", cuerpo)
        self.assertLess(cuerpo.find("if (preguntaDeshacer)"), cuerpo.find('accion(ruta + "/unir/deshacer"'),
                        "la escritura de deshacer va antes de la pregunta")


@unittest.skipUnless(VIEJA is not None and VIEJA.exists(), "falta PERSONAS_APP_RAMA (la pantalla vieja)")
class ComoHoy(unittest.TestCase):
    def test_ac3_las_preguntas_de_hoy_siguen_con_su_texto(self):
        vieja = VIEJA.read_text(encoding="utf-8")
        t = _texto()
        for p in PREGUNTAS_VIEJAS:
            self.assertIn(p, vieja, "la pantalla vieja ya no tiene «%s»: revisar la lista" % p)
            self.assertIn(p, t, "la pantalla nueva no tiene la pregunta «%s»" % p)


class Construidos(unittest.TestCase):
    def test_ac4_lo_que_faltaba_esta_en_la_pagina(self):
        t = _texto()
        for txt in CONSTRUIDOS:
            self.assertIn(txt, t, "falta «%s» en pagina/personas.js" % txt)

    def test_ac4c_el_progreso_sale_solo_mientras_se_envia(self):
        t = _texto()
        for txt in ["Borrando… No cierres ni toques nada hasta que termine.", "Deshaciendo el borrado… No toques nada hasta que termine."]:
            self.assertRegex(t, r"if \(B\.enviando\) nodos\.push\(h\(\"p\"[^\n]*" + re.escape(txt), "el progreso «%s» no depende de B.enviando" % txt)

    def test_ac4b_baja_y_sin_preguntar_salen_de_la_lista_de_botones(self):
        t = _texto()
        self.assertIn('["sin_preguntar", "si", "no", "baja"]', t)


if __name__ == "__main__":
    unittest.main()
