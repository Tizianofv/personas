# -*- coding: utf-8 -*-
"""Unir y deshacer conservan lo que la cámara le suma a una asistencia (CONTRATOS.md 2.4). Sesiones es el doble `doble_sesiones`, con
el A2 del contrato (Sesiones todavía no lo publica; contra la de hoy no viaja ningún campo: `test_asistencias_sesiones.py`).

  N1  la copia que se mueve lleva los cinco campos; deshacer los devuelve a la ficha que sobró.
  N2  la que queda ya la tenía: se llama igual a A2, que junta; `participacion` de la que queda no cambia; deshacer devuelve a la que
      sobró lo suyo y no le resta nada a la que quedó.
  N3  dos copias de la que sobra en la misma sesión: viaja la suma de las dos, también al deshacer.
  N4  la unión se corta, la cámara le suma un enlace a la de la que sobra y se termina: el plan lo guarda y deshacer lo devuelve.
  N5  cortada tras guardar en la llamada que junta: no se borra la de la que sobra; terminar no duplica nada.
  N6  ninguna copia tiene fecha y no hay nada que juntar: la unión termina sin llamar a A2 (como hoy).
  N7  A2 rechaza o la base de Sesiones cae al juntar: la de la que sobra sigue.
  N8  el plan lleva los campos desde que anota la asistencia, antes de tocarla.
"""
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import asistencias_sesiones  # noqa: E402
import base  # noqa: E402
import personas  # noqa: E402
import personas_portal_escritura  # noqa: E402
import test_calcular_grupo_f as gf  # noqa: E402

SESION = 9
CUERPO = {"otra": 12, "clave": gf.CLAVE}
CAMARA = {"participacion": "acompana", "origen": "camara", "confirmada_por": "Técnica Inventada",
          "confirmada_el": "2026-10-01T11:00:00+00:00", "enlaces_camara": [31]}
SIN_CONFIRMAR = {"participacion": "participa", "origen": "camara", "enlaces_camara": [40]}


def fila(i, persona, **campos):
    return dict(gf.ASISTENCIA, Id=i, persona_id=persona, sesion_id=SESION, **campos)


def copias(c, persona):
    return [f for f in c.doble.tablas[base.T_ASISTENCIAS] if f.get("persona_id") == persona and f.get("sesion_id") == SESION]


def campos(f):
    return {k: f[k] for k in asistencias_sesiones.CAMPOS_CAMARA if k in f}


def unir(c):
    return personas_portal_escritura.responder("unir", gf.RUTA, ("11",), json.dumps(CUERPO).encode(), gf.QUIEN)


def deshacer(c):
    return personas_portal_escritura.responder("deshacer", gf.RUTA + "/deshacer", ("11",), b"", gf.QUIEN)


def posts(c):
    return [p["cuerpo"] for p in c.doble.pedidos if p.get("origen") == "sesiones" and p["metodo"] == "POST"]


class UnionConCamara(unittest.TestCase):
    def test_N8_el_plan_los_lleva_desde_que_anota_la_asistencia(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: [fila(901, 12, **CAMARA)]}) as c:
            codigo, datos = unir(c)
            self.assertEqual(codigo, 200, datos)
            planes = [json.loads(p["cuerpo"]["plan"]) for p in c.doble.pedidos
                      if p["metodo"] in ("POST", "PATCH") and "plan" in (p.get("cuerpo") or {})]
            primero = next(x["asistencias"] for x in planes if x.get("asistencias"))
            self.assertEqual([campos(e) for e in primero], [CAMARA])

    def test_N1_mover_y_deshacer_conservan_los_campos(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: [fila(901, 12, **CAMARA)]}) as c:
            codigo, datos = unir(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual([campos(f) for f in copias(c, 11)], [CAMARA])
            codigo, datos = deshacer(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual([campos(f) for f in copias(c, 12)], [CAMARA])
            self.assertEqual(copias(c, 11), [])

    def test_N2_la_que_queda_ya_la_tenia_se_junta(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: [fila(901, 12, **CAMARA), fila(902, 11, **SIN_CONFIRMAR)]}) as c:
            codigo, datos = unir(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(len(posts(c)), 1)
            (queda,) = copias(c, 11)
            self.assertEqual((queda["Id"], queda["enlaces_camara"], queda["participacion"],
                              queda["confirmada_por"]), (902, [40, 31], "participa", "Técnica Inventada"))
            self.assertEqual(copias(c, 12), [])
            codigo, datos = deshacer(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual([campos(f) for f in copias(c, 12)], [CAMARA])
            self.assertEqual(copias(c, 11)[0]["enlaces_camara"], [40, 31], "lo sumado a la que quedó no se le resta")

    def test_N3_dos_copias_de_la_que_sobra(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: [fila(901, 12, **SIN_CONFIRMAR), fila(903, 12, **CAMARA)]}) as c:
            codigo, datos = unir(c)
            self.assertEqual(codigo, 200, datos)
            (queda,) = copias(c, 11)
            self.assertEqual((sorted(queda["enlaces_camara"]), queda["confirmada_por"]), ([31, 40], "Técnica Inventada"))
            codigo, datos = deshacer(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(sorted(copias(c, 12)[0]["enlaces_camara"]), [31, 40])

    def test_N4_lo_que_la_camara_suma_a_medias_se_guarda_en_el_plan(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: [fila(901, 12, **CAMARA)]}) as c:
            c.sesiones.falla_escritura_503 = True
            codigo, datos = unir(c)
            self.assertNotEqual(codigo, 200, datos)
            c.sesiones.falla_escritura_503 = False
            copias(c, 12)[0]["enlaces_camara"] = [31, 55]
            codigo, datos = personas.continuar_union(11)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(copias(c, 11)[0]["enlaces_camara"], [31, 55])
            codigo, datos = deshacer(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(copias(c, 12)[0]["enlaces_camara"], [31, 55])

    def test_N5_cortada_tras_juntar_no_borra_y_terminar_no_duplica(self):
        tablas = {base.T_ASISTENCIAS: [fila(901, 12, **CAMARA), fila(902, 11, **SIN_CONFIRMAR)]}
        with gf.Corrida(tablas=tablas, sesiones_kw={"corte_tras_guardar": True}) as c:
            codigo, datos = unir(c)
            self.assertEqual((codigo, datos.get("sin_confirmar")), (502, True), datos)
            self.assertEqual(len(copias(c, 12)), 1)
            c.sesiones.corte_tras_guardar = False
            codigo, datos = personas.continuar_union(11)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual((copias(c, 11)[0]["enlaces_camara"], copias(c, 12)), ([40, 31], []))

    def test_N6_sin_fecha_y_sin_nada_que_juntar_no_llama(self):
        tablas = {base.T_ASISTENCIAS: [dict(fila(901, 12), checkin_at=None), dict(fila(902, 11), checkin_at=None)]}
        with gf.Corrida(tablas=tablas) as c:
            codigo, datos = unir(c)
            self.assertEqual(codigo, 200, datos)
            self.assertEqual(posts(c), [])
            self.assertEqual((len(copias(c, 11)), copias(c, 12)), (1, []))

    def test_N7_base_de_sesiones_caida_al_juntar_no_borra(self):
        with gf.Corrida(tablas={base.T_ASISTENCIAS: [fila(901, 12, **CAMARA), fila(902, 11, **SIN_CONFIRMAR)]}) as c:
            c.sesiones.falla_escritura_503 = True
            codigo, datos = unir(c)
            self.assertNotEqual(codigo, 200, datos)
            self.assertEqual((len(copias(c, 12)), copias(c, 11)[0]["enlaces_camara"]), (1, [40]))


if __name__ == "__main__":
    unittest.main()
