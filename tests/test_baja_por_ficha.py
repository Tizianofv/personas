# -*- coding: utf-8 -*-
"""La baja por FICHA de Mercadeo hacia Personas (E13e1): `POST /api/servicio/personas/mercadeo/baja` con `{ficha, dicho_el, clave}`.

Qué garantiza y con qué prueba (servidor real contra el doble, igual que `test_mercadeo_servicio.py`):
  B1  `{ficha, dicho_el, clave}` se acepta y anota SOLO en esa ficha, canal `correo`, quien `Natalia`; repetirla contesta `ya_estaba`.
  B2  una ficha unida se anota en la que quedó (la 4 va a la 1): el POST sale con `ficha_id` 1.
  B3  una ficha quitada o que no existe: 404 `sin_ficha`, sin escribir.
  B4  `ficha` y `identidad` juntas, o ninguna: 400 `pedido_malo`; `ficha` bool, texto, 0, negativo o decimal: 400.
  B5  con `identidad` todo igual (canal `whatsapp`): lo cubre el censo `baja_ok` y `baja_errores` de `test_mercadeo_servicio.py`.
  B6  las fallas: base sin la tabla (503), lectura caída (502 `sin_confirmar`), escritura caída (502), y el reintento tras fallo.
"""
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import escenarios_mercadeo as escenarios  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import personas  # noqa: E402
import reloj  # noqa: E402

CONTRATO = RAIZ / "contrato_dorado"
DIA = escenarios.DIA


def _por_nombre(nombre):
    return next(e for e in escenarios.ESCENARIOS if e["nombre"] == nombre)


def _correr(nombre):
    pasos, errores = escenarios.ejecutar(_por_nombre(nombre), "programa", reloj.comando_programa(), str(RAIZ))
    if errores:
        raise AssertionError("el doble recibió un pedido que no conoce: %r" % errores)
    return pasos


def _posts(paso):
    return [q for q in paso["pedidos"] if q["metodo"] == "POST"]


class FichaViva(unittest.TestCase):
    """B1: la ficha 2 (viva, sin baja) queda en baja por correo; la segunda vez es `ya_estaba`."""

    @classmethod
    def setUpClass(cls):
        cls.pasos = _correr("baja_ficha_ok")

    def test_B1_anota_la_baja_de_la_ficha_por_correo(self):
        primero = self.pasos[0]
        self.assertEqual(primero["status"], 200, primero["respuesta"])
        self.assertEqual(primero["respuesta"]["estado"], "anotado")
        posts = _posts(primero)
        self.assertEqual(len(posts), 1, "una ficha sola, un renglón")
        self.assertEqual(posts[0]["cuerpo"]["ficha_id"], 2)
        self.assertEqual(posts[0]["cuerpo"]["valor"], "baja")
        self.assertEqual(posts[0]["cuerpo"]["canal"], "correo")
        self.assertEqual(posts[0]["cuerpo"]["quien"], "Natalia")

    def test_B1b_repetirla_contesta_ya_estaba_sin_escribir(self):
        segundo = self.pasos[1]
        self.assertEqual(segundo["status"], 200)
        self.assertEqual(segundo["respuesta"]["estado"], "ya_estaba")
        self.assertEqual(_posts(segundo), [])


class FichaUnida(unittest.TestCase):
    """B2: la ficha 4 está unida a la 1; la baja va a la 1 (la que quedó)."""

    @classmethod
    def setUpClass(cls):
        cls.paso = _correr("baja_ficha_unida")[0]

    def test_B2_va_a_la_ficha_que_quedo(self):
        self.assertEqual(self.paso["status"], 200, self.paso["respuesta"])
        self.assertIn(1, [q["cuerpo"]["ficha_id"] for q in _posts(self.paso)])
        self.assertTrue(all(q["cuerpo"]["canal"] == "correo" for q in _posts(self.paso)))


class FichaQuitadaOInexistente(unittest.TestCase):
    """B3: 404 `sin_ficha` y ningún POST."""

    def test_B3_quitada(self):
        paso = _correr("baja_ficha_quitada")[0]
        self.assertEqual((paso["status"], paso["respuesta"]["estado"]), (404, "sin_ficha"))
        self.assertEqual(_posts(paso), [])

    def test_B3_no_existe(self):
        paso = _correr("baja_ficha_no_existe")[0]
        self.assertEqual((paso["status"], paso["respuesta"]["estado"]), (404, "sin_ficha"))
        self.assertEqual(_posts(paso), [])


class PedidoMalo(unittest.TestCase):
    """B4: cada forma mala da 400 `pedido_malo` y ningún pedido llega a la base."""

    def test_B4_formas_malas(self):
        pasos = _correr("baja_ficha_errores")
        self.assertEqual(len(pasos), 9)
        for paso in pasos:
            with self.subTest(cuerpo=paso.get("cuerpo")):
                self.assertEqual((paso["status"], paso["respuesta"]["estado"]), (400, "pedido_malo"))
                self.assertEqual(paso["pedidos"], [], "llegó a la base sin pasar la forma")

    def test_B4_la_forma_se_valida_sin_leer(self):
        malos = [{"ficha": True, "dicho_el": DIA, "clave": "c"}, {"ficha": "2", "dicho_el": DIA, "clave": "c"},
                 {"ficha": 0, "dicho_el": DIA, "clave": "c"}, {"ficha": 2.0, "dicho_el": DIA, "clave": "c"},
                 {"ficha": 2, "identidad": "18097770002", "dicho_el": DIA, "clave": "c"},
                 {"dicho_el": DIA, "clave": "c"}, {"ficha": 2, "dicho_el": DIA}]
        for cuerpo in malos:
            with self.subTest(cuerpo=cuerpo):
                codigo, datos = personas.baja_de_natalia(cuerpo)
                self.assertEqual((codigo, datos["estado"]), (400, "pedido_malo"))
        self.assertEqual(personas._baja_pedido({"ficha": 2, "dicho_el": DIA, "clave": "c"}), ({"ficha": 2, "dicho_el": DIA}, None))


class Identidad(unittest.TestCase):
    """B5: la forma de identidad sigue igual (canal `whatsapp`); lo cubren sus censos."""

    def test_B5_la_identidad_sigue_en_whatsapp(self):
        d = json.loads((CONTRATO / "mercadeo.json").read_text(encoding="utf-8"))
        baja_ok = next(e for e in d["escenarios"] if e["nombre"] == "baja_ok")
        for q in _posts(baja_ok["pasos"][0]):
            self.assertEqual(q["cuerpo"]["canal"], "whatsapp")


class Fallas(unittest.TestCase):
    """B6: sin tabla, lectura caída, escritura caída y reintento tras fallo."""

    def test_B6_sin_tabla(self):
        paso = _correr("baja_ficha_sin_tabla")[0]
        self.assertEqual((paso["status"], paso["respuesta"]["estado"]), (503, "sin_tabla"))
        self.assertEqual(paso["pedidos"], [])

    def test_B6_lectura_caida(self):
        paso = _correr("baja_ficha_lectura_caida")[0]
        self.assertEqual((paso["status"], paso["respuesta"]["estado"]), (502, "sin_confirmar"))
        self.assertEqual(_posts(paso), [])

    def test_B6_escritura_caida(self):
        paso = _correr("baja_ficha_escritura_caida")[0]
        self.assertEqual((paso["status"], paso["respuesta"]["estado"]), (502, "sin_confirmar"))

    def test_B6_reintento_tras_fallo(self):
        primero, segundo = _correr("baja_ficha_reintento_tras_fallo")
        self.assertEqual(primero["status"], 502)
        self.assertEqual((segundo["status"], segundo["respuesta"]["estado"]), (200, "anotado"))


if __name__ == "__main__":
    unittest.main()
