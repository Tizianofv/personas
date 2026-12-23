# -*- coding: utf-8 -*-
"""P11-proveedores: `editar` del cálculo para las DOS rutas de Proveedores que la App nombra igual (`personas_cuenta.RUTAS_ALTERNAS`):
`POST /api/proveedores/<id>/editar` y `POST /api/personas/<id>/precio-referencia` (las dos rutas salieron de la App: Proveedores lo pide Compras a Personas).

Qué garantiza y con qué prueba:
  G1  PAREJA: para un cuerpo que la validación de la App acepta, lo que el cálculo dice es EXACTAMENTE lo que escribe la escritura del
      programa (`personas.editar_persona_portal`, la del portal), en el mismo doble de NocoDB. Clases: `ParejaConLaEscritura`.
  G2  CERO ESCRITURAS: el cálculo no manda ninguna escritura, ni con la base caída en lecturas ni en escrituras.
  G3  RECHAZOS: un cuerpo que la validación de la App rechaza da el mismo código y el mismo cuerpo, sin escribir. Los valores esperados
      de estos rechazos están FIJADOS A MANO (copiados de cuando la App los validaba).
  G5  REGISTRO: `RUTAS_ALTERNAS["editar"]` tiene las dos rutas; `CALCULOS` y `RUTAS` no cambian (la prueba C6 lo vigila).

Lo que NO ve (declarado): la llave de envío y la firma del servidor (`clave_envio` y `firma_escrita` de la App: los pone o los exige la
ruta, antes de llegar a la validación; el cálculo no los repite). Las lecturas de NocoDB no se comparan, solo las escrituras.
"""
import contextlib
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ / "tools"))
import base  # noqa: E402
import doble_nocodb  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402
import personas  # noqa: E402
import personas_cuenta  # noqa: E402
from test_calcular_grupo_a import Corrida, forma_app  # noqa: E402

QUIEN = "Prueba"
COLUMNA = esc.COLUMNA_PRECIO
METODOS_ESCRITURA = ("POST", "PATCH", "PUT", "DELETE")
RUTA_PROVEEDORES = "/api/proveedores/2/editar"
RUTA_PRECIO = "/api/personas/2/precio-referencia"
RUTAS = (RUTA_PROVEEDORES, RUTA_PRECIO)

# Textos fijados a mano, copiados de la App (`registro/personas.py` FICHA_ERROR_SIN_ESCRIBIR y `registro/proveedores.py`).
FIJO_SIN_ESCRIBIR = "No se guardó nada."
FIJO_SIN_COLUMNA = ("La base todavía no tiene la columna «Precio de referencia» en personas, o no es un número: "
                    "no se guardó nada. Avisa a Tiziano antes de repetirlo.")

# Cuerpos de la tabla. `valido` = la validación de la App los acepta (la escritura del portal los escribe o los rechaza igual que la App).
CUERPOS = {
    "precio_nuevo": {"id": 2, "base": {"Precio_referencia": ""}, "cambios": {"Precio_referencia": "1500"}, "clave_envio": "envio-p-1"},
    "precio_mismo_numero": {"id": 2, "base": {"Precio_referencia": "1500"}, "cambios": {"Precio_referencia": "1500.00"}, "clave_envio": "envio-p-2"},
    "precio_quitar": {"id": 2, "base": {"Precio_referencia": "1500"}, "cambios": {"Precio_referencia": ""}, "clave_envio": "envio-p-3"},
    "precio_negativo": {"id": 2, "base": {"Precio_referencia": ""}, "cambios": {"Precio_referencia": "-1500"}, "clave_envio": "envio-p-4"},
    "cambio_entre_medio": {"id": 2, "base": {"Precio_referencia": "900"}, "cambios": {"Precio_referencia": "1500"}, "clave_envio": "envio-p-5"},
    "precio_texto": {"id": 2, "base": {"Precio_referencia": ""}, "cambios": {"Precio_referencia": "abc"}, "clave_envio": "envio-p-6"},
    "sin_base": {"id": 2, "cambios": {"Precio_referencia": "1500"}, "clave_envio": "envio-p-7"},
    "campo_ajeno": {"id": 2, "base": {"nombre": "Persona de prueba 2"}, "cambios": {"nombre": "Otro"}, "clave_envio": "envio-p-8"},
    "campo_ajeno_y_precio": {"id": 2, "base": {"Precio_referencia": "", "nombre": "P"},
                             "cambios": {"Precio_referencia": "1500", "nombre": "Otro"}, "clave_envio": "envio-p-9"},
    "cambios_vacios": {"id": 2, "base": {}, "cambios": {}, "clave_envio": "envio-p-10"},
    "sin_cambios_clave": {"id": 2, "base": {"Precio_referencia": ""}, "clave_envio": "envio-p-11"},
    "cambios_no_son_objeto": {"id": 2, "base": {}, "cambios": "1500", "clave_envio": "envio-p-12"},
    "id_de_otra_ficha": {"id": 3, "base": {"Precio_referencia": ""}, "cambios": {"Precio_referencia": "1500"}, "clave_envio": "envio-p-13"},
    "id_texto": {"id": "2", "base": {"Precio_referencia": ""}, "cambios": {"Precio_referencia": "1500"}, "clave_envio": "envio-p-14"},
    "id_bool": {"id": True, "base": {"Precio_referencia": ""}, "cambios": {"Precio_referencia": "1500"}, "clave_envio": "envio-p-15"},
}
VALIDOS = ("precio_nuevo", "precio_mismo_numero", "precio_quitar", "precio_negativo", "cambio_entre_medio", "precio_texto", "sin_base")


@contextlib.contextmanager
def _sin_columna_de_precio():
    """El escenario «sin columna de precio»: la tabla de Personas del doble NO declara `Precio_referencia`. En producción la columna
    existe (DDL medido el 19-dic-2026); aquí se quita del meta solo para este escenario."""
    original = doble_nocodb.COLUMNAS_META
    doble_nocodb.COLUMNAS_META = {k: ([c for c in v if c["title"] != "Precio_referencia"] if k == doble_nocodb.T_PERSONAS else v)
                                  for k, v in original.items()}
    # El cálculo corre en este proceso y lee la estructura del archivo de Personas: a esa también se le quita la columna.
    esquema = [c for c in base.esquema_personas() if c["title"] != "Precio_referencia"]
    try:
        with mock.patch.object(base, "esquema_personas", lambda: esquema):
            yield
    finally:
        doble_nocodb.COLUMNAS_META = original


def _cuerpo_del_calculo(ruta, cuerpo):
    """Lo que la App manda al cálculo: el mismo cuerpo más `ruta_de_la_escritura` (la dirección va en la ruta, igual que la escritura)."""
    return dict(cuerpo, ruta_de_la_escritura=ruta)


def _numero(texto):
    if texto in ("", None):
        return None
    try:
        return int(texto)
    except ValueError:
        return float(texto)


def _sembrar(doble, cuerpo):
    """Pone en la ficha 2 del doble el precio que dice la base del cuerpo (lo que la persona vio al abrir). Sin `base`, no toca nada."""
    base = cuerpo.get("base") if isinstance(cuerpo, dict) else None
    if not isinstance(base, dict) or "Precio_referencia" not in base:
        return
    for fila in doble.tablas[doble_nocodb.T_PERSONAS]:
        if fila["Id"] == 2:
            fila["Precio_referencia"] = _numero(base["Precio_referencia"])


class _Sembrada(Corrida):
    """Un `Corrida` cuyo precio de la ficha 2 es el de la base del cuerpo: así la validación y la comparación de la escritura ven lo mismo."""

    def __init__(self, cuerpo, **kw):
        super().__init__(**kw)
        self.cuerpo = cuerpo

    def __enter__(self):
        ahora = super().__enter__()
        _sembrar(self.doble, self.cuerpo)
        return ahora


def _escrituras_de(pedidos):
    """Las escrituras de una lista de pedidos del doble, en la forma del cálculo (`forma_app`): `{tabla, metodo, cuerpo}`."""
    salida = []
    for p in pedidos:
        if p["metodo"] in METODOS_ESCRITURA:
            tabla = p["ruta"].split("/api/v2/tables/")[1].split("/")[0]
            salida.append({"tabla": tabla, "metodo": p["metodo"], "cuerpo": p["cuerpo"]})
    return salida


def _escribir_en_el_programa(cuerpo):
    """La escritura de verdad del programa para la ficha 2: el `editar` del portal, con el cuerpo sin la ruta (igual que la ruta del portal)."""
    return personas.editar_persona_portal(2, dict(cuerpo, id=2), QUIEN, solo_contar=False)


class ParejaConLaEscritura(unittest.TestCase):
    """G1, G2, G3 (fijados a mano), G5. Corre el programa de verdad, sin la App."""

    def test_G1_pareja_con_la_escritura_del_portal_para_cada_cuerpo_valido(self):
        for nombre in VALIDOS:
            for ruta in RUTAS:
                with self.subTest(cuerpo=nombre, ruta=ruta):
                    with _Sembrada(CUERPOS[nombre], columnas_personas=[COLUMNA]) as w:
                        codigo_w, datos_w = _escribir_en_el_programa(CUERPOS[nombre])
                        escrituras_w = forma_app(_escrituras_de(w.doble.pedidos))
                    with _Sembrada(CUERPOS[nombre], columnas_personas=[COLUMNA]) as c:
                        codigo_c, datos_c = personas_cuenta.calcular("editar", _cuerpo_del_calculo(ruta, CUERPOS[nombre]), QUIEN)
                        escrituras_c = c.escrituras()
                    self.assertEqual(escrituras_c, [], "G2: el cálculo mandó escrituras")
                    self.assertEqual(codigo_c, codigo_w, "G1: código distinto")
                    if codigo_w == 200:
                        self.assertEqual(datos_c["escrituras"], escrituras_w, "G1: el cálculo no dice lo que la escritura mandó")
                    else:
                        self.assertEqual(datos_c, datos_w, "G1: rechazo distinto del de la escritura")

    def test_G1_el_precio_nuevo_es_un_patch_del_precio_y_nada_mas(self):
        """Lo que el cálculo dice para el precio nuevo, fijado a mano (el mismo `PATCH` que mide la App y el programa)."""
        with Corrida(columnas_personas=[COLUMNA]) as c:
            codigo, datos = personas_cuenta.calcular("editar", _cuerpo_del_calculo(RUTA_PRECIO, CUERPOS["precio_nuevo"]), QUIEN)
        self.assertEqual(codigo, 200)
        self.assertEqual(datos["escrituras"], [{"tabla": "personas", "metodo": "PATCH", "enlace": None,
                                                "valores": {"Precio_referencia": 1500}}])
        self.assertEqual(datos["sin_valor"], [])

    def test_G2_cero_escrituras_con_la_base_caida_en_escrituras_o_en_lecturas(self):
        for nombre in CUERPOS:
            for ruta in RUTAS:
                for caidas in (("POST", "PATCH", "PUT", "DELETE"), ("GET",)):
                    with self.subTest(cuerpo=nombre, ruta=ruta, caidas=caidas):
                        with _Sembrada(CUERPOS[nombre], columnas_personas=[COLUMNA], caidas=caidas) as c:
                            personas_cuenta.calcular("editar", _cuerpo_del_calculo(ruta, CUERPOS[nombre]), QUIEN)
                            self.assertEqual(c.escrituras(), [], "el cálculo mandó una escritura")

    def test_G3_rechazos_fijados_a_mano(self):
        """Los rechazos de la validación, con el texto y el código que tienen en la App (copiados a mano, no leídos del cálculo)."""
        fijados = [
            ("campo_ajeno", 400, {"error": "esos campos no se pueden escribir desde aquí: nombre. " + FIJO_SIN_ESCRIBIR,
                                  "campos_rechazados": ["nombre"]}),
            ("campo_ajeno_y_precio", 400, {"error": "esos campos no se pueden escribir desde aquí: nombre. " + FIJO_SIN_ESCRIBIR,
                                           "campos_rechazados": ["nombre"]}),
            ("cambios_vacios", 400, {"error": "no hay nada que guardar. " + FIJO_SIN_ESCRIBIR}),
            ("sin_cambios_clave", 400, {"error": "no hay nada que guardar. " + FIJO_SIN_ESCRIBIR}),
            ("cambios_no_son_objeto", 400, {"error": "no hay nada que guardar. " + FIJO_SIN_ESCRIBIR}),
            ("id_de_otra_ficha", 400, {"error": "el número de la ficha no coincide con el de la dirección. " + FIJO_SIN_ESCRIBIR}),
            ("id_texto", 400, {"error": "el número de la ficha no coincide con el de la dirección. " + FIJO_SIN_ESCRIBIR}),
            ("id_bool", 400, {"error": "el número de la ficha no coincide con el de la dirección. " + FIJO_SIN_ESCRIBIR}),
        ]
        for nombre, codigo_esperado, cuerpo_esperado in fijados:
            for ruta in RUTAS:
                with self.subTest(cuerpo=nombre, ruta=ruta), _Sembrada(CUERPOS[nombre], columnas_personas=[COLUMNA]) as c:
                    codigo, datos = personas_cuenta.calcular("editar", _cuerpo_del_calculo(ruta, CUERPOS[nombre]), QUIEN)
                    self.assertEqual((codigo, datos), (codigo_esperado, cuerpo_esperado))
                    self.assertEqual(c.escrituras(), [])

    def test_G3_la_columna_que_no_es_numero_da_502_fijado_a_mano(self):
        for ruta in RUTAS:
            with self.subTest(ruta=ruta), _sin_columna_de_precio(), Corrida(columnas_personas=()) as c:
                codigo, datos = personas_cuenta.calcular("editar", _cuerpo_del_calculo(ruta, CUERPOS["precio_nuevo"]), QUIEN)
                self.assertEqual((codigo, datos), (502, {"error": FIJO_SIN_COLUMNA, "estado": "no_guardado"}))
                self.assertEqual(c.escrituras(), [])

    def test_G5_registro_de_las_dos_rutas(self):
        self.assertEqual(len(personas_cuenta.RUTAS_ALTERNAS["editar"]), 2)
        for ruta in RUTAS:
            self.assertTrue(any(p.fullmatch(ruta) for p in personas_cuenta.RUTAS_ALTERNAS["editar"]), ruta)
        self.assertIsNone(personas_cuenta.RUTAS["editar"][1].fullmatch(RUTA_PRECIO), "la ruta del portal no debe cambiar")
        self.assertIn("editar", personas_cuenta.CALCULOS)

    def test_G5_una_ruta_ajena_con_el_nombre_editar_sigue_dando_400(self):
        for ruta in ("/api/proveedores/2/editar/extra", "/api/personas/2/precio-referencia/x", "/api/proveedores/2/borrar"):
            with self.subTest(ruta=ruta), Corrida(columnas_personas=[COLUMNA]) as c:
                codigo, _ = personas_cuenta.calcular("editar", _cuerpo_del_calculo(ruta, CUERPOS["precio_nuevo"]), QUIEN)
                self.assertEqual(codigo, 400)
                self.assertEqual(c.escrituras(), [])


if __name__ == "__main__":
    unittest.main()
