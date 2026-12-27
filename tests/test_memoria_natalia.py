# -*- coding: utf-8 -*-
"""La memoria de Natalia en el programa (P8a-1): `POST /api/servicio/personas/memoria`.

Qué garantiza y con qué prueba:
  M2  los campos de `personas_memoria.MEMORIA_CAMPOS` son los de la foto (`campos_natalia`, sacados de `CAMPOS` de Natalia), no son de
      identidad, y todos están en el editor del portal.
  M3  el programa contesta a cada escenario dorado lo que contesta la App `142d45f` a su `editar` del portal: código, respuesta
      (con la ficha releída) y pedidos a NocoDB (servidor real, doble por HTTP).
  M4  la llave se mira ANTES de NocoDB: ausente, mala, la del portal (otro grupo), cabecera vacía con variable vacía, o variable vacía
      con cabecera buena: 401 y ningún pedido llega al doble.
  M5  sin identidad (cabecera ausente, vacía o solo espacios): 400 y ningún pedido llega al doble.
  M6  un campo fuera de la lista (identidad, teléfono, crédito, caras, bsuid…), un `id` que no es entero o un cuerpo roto: 400 y
      ninguna escritura (ningún POST, PATCH ni DELETE).
  M7  ningún paso que no guardó (409, 404, 400, 422, 502, sin cambios) manda un PATCH.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import escenarios_memoria as em  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402  (`normalizar`, el mismo de la foto)
import personas  # noqa: E402
import personas_memoria  # noqa: E402
import doble_nocodb  # noqa: E402
from sin_antes import sin_antes  # noqa: E402

CONTRATO = RAIZ / "contrato_dorado"
ESCRITURAS = ("POST", "PATCH", "DELETE", "PUT")


def _sin_clave(p):
    """Un paso comparable: código, respuesta y pedidos (lo que guarda la foto además del cuerpo que se mandó)."""
    return {k: p[k] for k in ("cuerpo", "status", "respuesta", "pedidos")}


def _asistencias_de_nocodb(pedidos):
    """La lectura de las asistencias de la ficha por NocoDB: la que la App hace y Personas ya no (P7)."""
    return [p for p in pedidos if p["metodo"] == "GET" and p["ruta"] == "/api/v2/tables/%s/records" % doble_nocodb.T_ASISTENCIAS]


def _sin_asistencias_de_nocodb(pedidos):
    quitadas = {id(p) for p in _asistencias_de_nocodb(pedidos)}
    return [p for p in pedidos if id(p) not in quitadas]


_CORRIDOS = {}


def _correr(escenario):
    """Cada escenario levanta su servidor y su doble: se corre una vez por proceso y M3/M7 y M6/M6b miran la misma corrida."""
    clave = escenario["nombre"], json.dumps(escenario, sort_keys=True, default=repr)
    if clave not in _CORRIDOS:
        _CORRIDOS[clave] = em.ejecutar(escenario, str(RAIZ))
    return copy.deepcopy(_CORRIDOS[clave])


class FotoYContrato(unittest.TestCase):
    """M2."""

    @classmethod
    def setUpClass(cls):
        cls.texto = (CONTRATO / "memoria.json").read_bytes()
        cls.foto = json.loads(cls.texto.decode("utf-8"))

    def test_M2_los_campos_son_los_de_natalia_sin_identidad(self):
        self.assertEqual(list(personas_memoria.MEMORIA_CAMPOS), self.foto["campos_natalia"])
        self.assertEqual(len(self.foto["campos_natalia"]), 12)
        self.assertFalse(set(personas_memoria.MEMORIA_CAMPOS) & set(personas_memoria.IDENTIDAD_DE_NATALIA))
        self.assertEqual(set(self.foto["identidad_natalia"]), set(personas_memoria.IDENTIDAD_DE_NATALIA))
        for campo, etiqueta in personas_memoria.MEMORIA_CAMPOS.items():
            self.assertEqual(etiqueta, personas.PORTAL_EDITABLES[campo])


class ProgramaContestaComoLaApp(unittest.TestCase):
    """M3 y M7: cada escenario dorado contra el servidor real y el doble, igual que la foto de la App."""

    @classmethod
    def setUpClass(cls):
        cls.foto = json.loads((CONTRATO / "memoria.json").read_text(encoding="utf-8"))

    def test_M3_los_escenarios_dorados_dan_lo_mismo_que_la_app(self):
        # P7: la App lee las asistencias de la ficha por NocoDB (lo que dice la foto); Personas las lee por Sesiones. Esa lectura
        # vieja se quita de la foto, y en su lugar se exige que Sesiones reciba EXACTAMENTE las mismas lecturas de la ficha.
        for escenario, de_la_foto in zip(em.DORADOS, self.foto["escenarios"]):
            with self.subTest(escenario=escenario["nombre"]):
                pasos, errores = _correr(escenario)
                self.assertEqual(errores, [], "el doble recibió un pedido que no conoce")
                self.assertEqual([esc.normalizar(sin_antes(_sin_clave(p))) for p in doble_nocodb.tras_el_esquema(pasos, de_la_foto["pasos"])],
                                 esc.normalizar([_sin_clave(dict(p, pedidos=_sin_asistencias_de_nocodb(p["pedidos"])))
                                                 for p in doble_nocodb.sin_esquema(de_la_foto["pasos"])]))
                for paso, de_foto in zip(pasos, de_la_foto["pasos"]):
                    lecturas_vieja = len(_asistencias_de_nocodb(de_foto["pedidos"]))
                    lecturas_nuevas = [s for s in paso["sesiones"] if s["metodo"] == "GET" and s["ruta"].startswith("/api/asistencias?")]
                    self.assertEqual(len(lecturas_nuevas), lecturas_vieja)
                    for s in lecturas_nuevas:
                        self.assertIn("persona_id=2", s["ruta"])

    def test_M7_sin_guardar_no_hay_PATCH(self):
        # Un 502 con `sin_confirmar` sí puede llevar un PATCH (la escritura se intentó y el doble la tumbó): ese caso es el que se
        # vigila en `escritura_caida_502`, así que no se exige ausencia ahí. Todo lo demás que no guarda, no escribe.
        for escenario in em.DORADOS:
            pasos, _ = _correr(escenario)
            for paso in pasos:
                if paso["status"] == 200 and paso["respuesta"].get("estado") == "guardado":
                    continue
                if paso["status"] == 502 and paso["respuesta"].get("sin_confirmar"):
                    continue
                with self.subTest(escenario=escenario["nombre"], status=paso["status"]):
                    self.assertNotIn("PATCH", [p["metodo"] for p in paso["pedidos"]])


class GuardaDeLaLlaveYDeLaIdentidad(unittest.TestCase):
    """M4 y M5: 401 o 400 y cero pedidos a NocoDB."""

    def test_M4_la_llave_se_mira_antes_de_nocodb(self):
        for escenario in em.GUARDA:
            with self.subTest(escenario=escenario["nombre"]):
                pasos, errores = _correr(escenario)
                self.assertEqual(errores, [])
                self.assertTrue(pasos)
                for paso in pasos:
                    self.assertEqual(paso["status"], 401, paso)
                    self.assertEqual(paso["pedidos"], [], "llegó a NocoDB sin la llave buena")

    def test_M5_sin_identidad_no_hay_nada_que_leer_ni_escribir(self):
        for escenario in em.IDENTIDAD:
            with self.subTest(escenario=escenario["nombre"]):
                pasos, errores = _correr(escenario)
                self.assertEqual(errores, [])
                for paso in pasos:
                    self.assertEqual(paso["status"], 400, paso)
                    self.assertEqual(paso["pedidos"], [], "llegó a NocoDB sin identidad")


class FueraDeLaLista(unittest.TestCase):
    """M6: nada que no sea de la memoria llega a una escritura."""

    def test_M6_fuera_de_la_lista_no_escribe(self):
        for escenario in em.FUERA:
            with self.subTest(escenario=escenario["nombre"]):
                pasos, errores = _correr(escenario)
                self.assertEqual(errores, [])
                for paso in pasos:
                    self.assertEqual(paso["status"], 400, paso)
                    self.assertNotIn(paso["respuesta"].get("estado"), ("guardado",))
                    self.assertFalse([p for p in paso["pedidos"] if p["metodo"] in ESCRITURAS], "escribió con un campo fuera")

    def test_M6b_los_campos_de_identidad_se_rechazan_por_nombre(self):
        for escenario in em.FUERA:
            if not escenario["nombre"].endswith("_fuera"):
                continue
            campo = escenario["nombre"][: -len("_fuera")]
            with self.subTest(campo=campo):
                pasos, _ = _correr(escenario)
                self.assertEqual(pasos[0]["respuesta"].get("campos_rechazados"), [campo])


if __name__ == "__main__":
    unittest.main()
