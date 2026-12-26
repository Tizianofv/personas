# -*- coding: utf-8 -*-
"""Guardar sin conexión o sin respuesta: lo que dicen TODAS las pantallas que escriben (`pagina/personas.js` en `jsc`, como
`test_pantallas_unir_borrar`). Ningún aviso lleva el texto del navegador, ninguno afirma que no se guardó, y el paso que indica se
puede dar desde donde está la persona.

  S1  cada pedido `POST` de la pantalla, sin respuesta, cortado a mitad de la respuesta y con un 500 o 503 sin cuerpo: su frase y su botón.
  S2  los `POST` del archivo son los de S1 (uno nuevo sin escenario pone esto en rojo).
  S3  con la conexión de vuelta, «Guardar» repite el mismo envío (mismo cuerpo) y sale «Guardado ✓».
  S4  una respuesta cortada deja la escritura en duda: un 401 después no dice «no se guardó nada».
"""
import json
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import test_fallas_del_manual as fm  # noqa: E402
import test_pantallas_unir_borrar as ub  # noqa: E402
import test_por_resolver_pantalla as pr  # noqa: E402

UI = ub.UI
SIN = fm.SIN
SIGUE = fm.SIGUE
GUARDAR = SIN % "guardado" + "toca «Guardar» otra vez: si ya había quedado, no se guarda dos veces." + SIGUE
CREAR = SIN % "creada" + "busca a la persona por su nombre en la lista, en otra pestaña; toca «Crear» otra vez solo si no aparece." + SIGUE
ANOTAR = SIN % "anotado" + "toca «Mirar cómo quedó» antes de repetirlo."
HECHO = SIN % "hecho" + "recarga esta página y mira cómo quedó antes de repetirlo."
BORRAR = SIN % "borrada" + "toca «Volver a intentar»: no se borra dos veces."
DEVOLVER = SIN % "devuelta" + "abre «Borradas» desde la lista: si ya no sale ahí, quedó devuelta."
DEVOLVER_LISTA = SIN % "devuelta" + "recarga esta página: si ya no sale en la lista, quedó devuelta."

# Sin respuesta, respuesta cortada a mitad (la cabecera llegó, el cuerpo no) y un fallo de en medio sin frase.
RESPUESTAS = ("caida", "cortada", [500, {}], [503, {}])
CORTADA = """var _fetch = fetch; fetch = function (ruta, op) { var r = RUTAS[(op.method || "GET") + " " + ruta.split("?")[0]];
  if (r !== "cortada") return _fetch(ruta, op);
  PEDIDOS.push({ clave: (op.method || "GET") + " " + ruta.split("?")[0], ruta: ruta, cuerpo: op.body ? JSON.parse(op.body) : null });
  return Promise.resolve({ status: 200, ok: true, text: function () { return Promise.reject(new TypeError("network error")); } }); };"""

UNION = {"id": 5, "estado": "en_curso", "queda": 2, "sobra": 9}
UNIDA = dict(UNION, estado="unida")
PERMISO = {"sabido": True, "permiso": "sin_preguntar", "renglon_visto": None}
QUITADA = {"POST " + UI + "/2/borrar": [200, {"ok": True, "estado": "quitada"}]}
BORRADA = {"ficha": 7, "nombre": "Bea Prueba", "cuando": "2026-12-20", "quien": "Ana"}
AVISO = {"clave": "av1", "color": "amarillo", "frase": "Se unieron dos fichas.", "fichas": [], "deshacer": 9001,
         "deshacer_union": {"union": 4, "sobra": 9002}}
HECHA = {"resolucion": 3, "caso": "c9", "quien": "lucy", "estado": "hecha", "puede_deshacer": True, "google": "no_hace_falta", "fichas": [9002],
         "nombres": {}, "cuando": "2026-12-26T13:00:00+00:00", "hecho": [{"asunto": "nombre", "ficha": 9002, "antes": "A", "ahora": "B"}]}
VIEJO = [200, {"ok": True, "resueltos": [], "abiertos": [], "avisos_puerta": [AVISO]}]


def _ficha(llave, respuesta, **mas):
    return ub.rutas(**{"GET " + UI + "/2": [200, ub.ficha(**mas)], llave: respuesta})


def _editar(r):
    return ub.correr("await escribir('input', 'Ana B'); await tocar('Guardar')",
                     _ficha("POST " + UI + "/2/editar", r, edicion=fm.EDITABLE, grupos=fm.GRUPO_NOMBRE), antes=CORTADA)


def _crear(r):
    nueva = ub.ficha(id=0, nombre="", nueva=True, edicion={"campos": {"nombre": {"tipo": "texto"}}, "base": {"nombre": ""}},
                     grupos=fm.GRUPO_NOMBRE)
    return ub.correr("await escribir('input', 'Sin Red'); await tocar('Crear')",
                     ub.rutas(**{"GET " + UI + "/nueva": [200, nueva], "POST " + UI: r}), ruta="/personas/nueva", antes=CORTADA)


def _permiso(r):
    return ub.correr("await tocar('Anotar: dijo que sí'); await tocar('Anotar')",
                     _ficha("POST " + UI + "/2/permiso", r, mercadeo=PERMISO), antes=CORTADA)


def _unir(r):
    return ub.correr(ub.ELEGIR + "; await tocar('a@prueba.invalid'); await tocar('Sí, son la misma persona')",
                     ub.rutas(**{ub.REVISAR: [200, ub.revision()], "POST " + UI + "/2/unir": r}), antes=CORTADA)


def _continuar(r):
    return ub.correr("await tocar('Terminar la unión')", _ficha("POST " + UI + "/2/unir/continuar", r, union=UNION), antes=CORTADA)


def _separar(r):
    return ub.correr("await tocar('Deshacer la unión'); await tocar('Sí, deshacer la unión')",
                     _ficha("POST " + UI + "/2/unir/deshacer", r, union=UNIDA), antes=CORTADA)


def _borrar(r):
    return ub.correr(ub.SI, ub.rutas(**{ub.BORRAR: ub.PUEDE, "POST " + UI + "/2/borrar": r}), antes=CORTADA)


def _devolver(r):
    return ub.correr(ub.SI + "; await tocar('Deshacer')",
                     ub.rutas(**dict(QUITADA, **{ub.BORRAR: ub.PUEDE, "POST " + UI + "/2/devolver": r})), antes=CORTADA)


def _devolver_lista(r):
    return ub.correr("await tocar('Devolver')",
                     ub.rutas(**{"GET " + UI + "/borradas": [200, {"filas": [BORRADA]}], "POST " + UI + "/7/devolver": r}),
                     ruta="/personas/borradas", antes=CORTADA)


def _decidir(r):
    return pr.correr("await tocar('Poner «Carlos Prueba»')", pr.servidor(**{pr.DECIDIR: r}), antes=CORTADA)


def _pr_deshacer(r):
    return pr.correr("await tocar('Resueltas por Lucy'); await tocar('Deshacer')",
                     pr.servidor(resueltas=[HECHA], **{"POST " + pr.UI + "/deshacer": r}), antes=CORTADA)


def _visto(r):
    return pr.correr("await tocar('Visto')", pr.servidor(**{"GET " + UI + "/por-resolver": VIEJO, "POST " + UI + "/por-resolver/resolver": r}),
                     antes=CORTADA)


def _aviso_separar(r):
    return pr.correr("await tocar('Deshacer la unión'); await tocar('Sí, deshacer la unión')",
                     pr.servidor(**{"GET " + UI + "/por-resolver": VIEJO, "POST " + UI + "/9001/unir/deshacer": r}), antes=CORTADA)


# (escenario, frase, las direcciones `POST` que cubre)
ESCENARIOS = ((_editar, GUARDAR, ("/2/editar",)), (_crear, CREAR, ("",)), (_permiso, ANOTAR, ("/2/permiso",)),
              (_unir, HECHO, ("/2/unir",)), (_continuar, HECHO, ("/2/unir/continuar",)), (_separar, HECHO, ("/2/unir/deshacer",)),
              (_borrar, BORRAR, ("/2/borrar",)), (_devolver, DEVOLVER, ("/2/devolver",)), (_devolver_lista, DEVOLVER_LISTA, ("/7/devolver",)),
              (_decidir, HECHO, ("/decidir",)), (_pr_deshacer, HECHO, ("/deshacer",)), (_visto, HECHO, ("/por-resolver/resolver",)),
              (_aviso_separar, HECHO, ("/9001/unir/deshacer",)))


class SinRespuesta(unittest.TestCase):
    def test_s1_cada_escritura_dice_que_no_se_sabe_y_que_hacer(self):
        for hacer, frase, rutas_ in ESCENARIOS:
            for respuesta in RESPUESTAS:
                with self.subTest(escenario=hacer.__name__, respuesta=respuesta):
                    e = hacer(respuesta)
                    self.assertTrue([p for p in e["pedidos"] if p["clave"].startswith("POST") and p["ruta"].endswith(rutas_[0])], e["pedidos"])
                    self.assertIn(frase, e["texto"])
                    for malo in fm.TECNICO + ("network", "No se guardó", "No se pudo devolver"):
                        self.assertNotIn(malo, e["texto"])
                    self.assertIsNone(e["navego"])
                    # El botón que la frase manda tocar está ahí.
                    for boton in re.findall("toca «([^»]+)»", frase):
                        self.assertIn(boton, ub.nombres(e))

    def test_s2_no_hay_un_post_sin_escenario(self):
        # La cuenta sale del archivo: cada `method: "POST"` es un sitio que escribe. `accion()` sirve a terminar y a deshacer, y el
        # de «Por resolver» a «Visto» y «Volver a poner»: 12 sitios, 13 escenarios.
        self.assertEqual(ub.JS.count('method: "POST"'), 12)
        self.assertEqual(len(ESCENARIOS), 13)

    def test_s3_con_la_conexion_de_vuelta_guardar_repite_el_mismo_envio(self):
        ok = [200, {"ok": True, "estado": "guardado", "ya_guardado": True, "base": {"nombre": "Ana B"}}]
        guion = ("await escribir('input', 'Ana B'); await tocar('Guardar'); RUTAS['POST %s/2/editar'] = %s; await tocar('Guardar')"
                 % (UI, json.dumps(ok)))
        e = ub.correr(guion, _ficha("POST " + UI + "/2/editar", "caida", edicion=fm.EDITABLE, grupos=fm.GRUPO_NOMBRE))
        envios = [p["cuerpo"] for p in e["pedidos"] if p["clave"].startswith("POST")]
        self.assertEqual(len(envios), 2)
        self.assertEqual(envios[0], envios[1])
        self.assertIn("Guardado ✓ (ya estaba guardado: no se escribió otra vez)", e["texto"])
        self.assertNotIn("No se sabe", e["texto"])

    def test_s4_tras_una_respuesta_cortada_no_se_dice_que_no_se_guardo_nada(self):
        guion = ("await escribir('input', 'Ana B'); await tocar('Guardar'); RUTAS['POST %s/2/editar'] = [401, {}]; await tocar('Guardar')" % UI)
        for respuesta in ("caida", "cortada"):
            e = ub.correr(guion, _ficha("POST " + UI + "/2/editar", respuesta, edicion=fm.EDITABLE, grupos=fm.GRUPO_NOMBRE), antes=CORTADA)
            self.assertEqual([a[0] for a in e["avisos"]], ["Tu sesión se cerró"], respuesta)


if __name__ == "__main__":
    unittest.main()
