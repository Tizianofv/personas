# -*- coding: utf-8 -*-
"""La unión y el id de Instagram (`igsid`), 10-dic-2026. Antes, `igsid` no tenía regla en `personas.UNION_CLASES` y la revisión de unir
rechazaba TODA unión («No sé unir estas casillas: igsid»).

  U1  Por el camino real (`revisar_union`, la meta de `personas` leída del doble): con `igsid` en la tabla, dos fichas con `igsid`
      distinto chocan en esa casilla (`queda`/`sobra`) y la unión no queda bloqueada.
  U2  Si solo una ficha lo tiene, se queda ese (suma, `una_vacia`); si es el mismo, suma (`iguales`).
  U3  Unir de verdad (`responder("unir")`): el `igsid` escogido queda en la ficha que queda y la que sobra queda sin él (un id, una
      persona), también cuando solo lo tenía la que sobra. No escoger cuando chocan no escribe nada.
  U4  Los hermanos: cada columna de identidad (clase de `UNION_CLASES_DE_IDENTIDAD`) está en `UNION_COLUMNAS_QUE_SE_VACIAN`.
  U5  Ninguna columna de `personas` que el programa conoce queda sin regla: se sacan de lo que el programa lee o declara (portal,
      lista, puerta, borrado, memoria de Natalia, equipo, caras), no de una lista tecleada aquí.

Lo que NO ve (declarado): una columna que existe en NocoDB y el programa no nombra en ningún sitio (p. ej. `fb_psid` mientras nadie la use):
esa la frena en producción la propia revisión (`casilla_sin_clasificar`), no esta prueba. El doble es el de escrituras, no NocoDB real.
"""
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import personas_equipo  # noqa: E402,F401
import personas_memoria  # noqa: E402
import personas_portal_escritura  # noqa: E402
import test_calcular_grupo_f as f  # noqa: E402

COLUMNA_IGSID = {"title": "igsid", "uidt": "SingleLineText", "system": False}
ID_Q, ID_S = "17841400000000011", "17841400000000012"      # ids inventados


def corrida(igsid_11, igsid_12):
    """La corrida de unión del grupo (f), con la columna `igsid` puesta en la meta DESDE AQUÍ (no desde `UNION_CLASES`): así la prueba
    sigue viendo la columna aunque la regla falte."""
    c = f.Corrida()
    c.doble.meta[doble_nocodb.T_PERSONAS] = list(c.doble.meta[doble_nocodb.T_PERSONAS]) + [dict(COLUMNA_IGSID)]
    for fila in c.doble.tablas[doble_nocodb.T_PERSONAS]:
        fila["igsid"] = {11: igsid_11, 12: igsid_12}.get(fila["Id"])
    return c


def casilla(datos, nombre="igsid"):
    return next((x for x in datos.get("casillas", []) if x["casilla"] == nombre), None)


def unir(resoluciones, clave="union-igsid-0001"):
    cuerpo = {"otra": 12, "clave": clave, "resoluciones": resoluciones}
    return personas_portal_escritura.responder("unir", f.RUTA, ("11",), json.dumps(cuerpo).encode(), f.QUIEN)


def igsid_de(c, id_):
    return next(x for x in c.doble.tablas[doble_nocodb.T_PERSONAS] if x["Id"] == id_).get("igsid")


class UnionIgsid(unittest.TestCase):
    def test_U1_distintos_chocan_y_no_bloquean(self):
        with corrida(ID_Q, ID_S):
            codigo, datos = personas.revisar_union(11, 12)
        self.assertEqual(codigo, 200, datos)
        self.assertNotIn("casilla_sin_clasificar", [m["motivo"] for m in datos.get("motivos", [])], datos)
        self.assertTrue(datos["unible"], datos)
        c = casilla(datos)
        self.assertEqual((c["estado"], [o["id"] for o in c["opciones"]]), ("choque", ["queda", "sobra"]))
        self.assertIn("igsid", datos["choques"])

    def test_U2_una_sola_o_la_misma_suman(self):
        for que, q, s, por_que in (("solo_la_que_sobra", None, ID_S, "una_vacia"), ("solo_la_que_queda", ID_Q, None, "una_vacia"),
                                   ("iguales", ID_Q, ID_Q, "iguales"), ("vacias", None, None, "vacias")):
            with self.subTest(que), corrida(q, s):
                codigo, datos = personas.revisar_union(11, 12)
                self.assertEqual(codigo, 200, datos)
                self.assertTrue(datos["unible"], datos)
                c = casilla(datos)
                self.assertEqual((c["estado"], c["por_que"]), ("suma", por_que))
                self.assertNotIn("igsid", datos["choques"])

    def test_U3_unir_deja_un_id_en_una_persona(self):
        for eleccion, esperado in (("queda", ID_Q), ("sobra", ID_S)):
            with self.subTest("choque_" + eleccion), corrida(ID_Q, ID_S) as c:
                codigo, datos = unir({"igsid": eleccion})
                self.assertEqual(codigo, 200, datos)
                self.assertEqual((igsid_de(c, 11), igsid_de(c, 12)), (esperado, None))
        with self.subTest("solo_la_que_sobra"), corrida(None, ID_S) as c:
            codigo, datos = unir({})
            self.assertEqual(codigo, 200, datos)
            self.assertEqual((igsid_de(c, 11), igsid_de(c, 12)), (ID_S, None))
        with self.subTest("choque_sin_escoger_no_escribe"), corrida(ID_Q, ID_S) as c:
            codigo, datos = unir({})
            self.assertEqual(codigo, 409, datos)
            self.assertEqual(f.escrituras_de(c), [])
            self.assertEqual((igsid_de(c, 11), igsid_de(c, 12)), (ID_Q, ID_S))

    def test_U4_toda_columna_de_identidad_se_vacia_en_la_que_sobra(self):
        identidad = {col for col, clase in personas.UNION_CLASES.items()
                     if clase in ("telefonos", "correos", "id_whatsapp", "id_instagram", "nombre")}
        self.assertIn("igsid", identidad)
        self.assertEqual(sorted(identidad - set(personas.UNION_COLUMNAS_QUE_SE_VACIAN)), [])

    def test_U5_ninguna_columna_conocida_queda_sin_regla(self):
        conocidas = set(personas.PORTAL_COLUMNAS_VISIBLES) | set(personas.PORTAL_LISTA_CAMPOS) | set(personas.PORTAL_COLUMNAS_NO_DATO)
        conocidas |= set(base.PORTAL_COLUMNAS_VETADAS) | set(personas.PUERTA_CAMPOS.split(",")) | set(base.CAMPOS_DE_UNA_FICHA.split(","))
        conocidas |= set(personas.BORRAR_CAMPOS_DE_LA_FICHA) | set(personas.UNION_COLUMNAS_QUE_SE_VACIAN) | set(personas_memoria.MEMORIA_CAMPOS)
        conocidas |= set(personas_memoria.IDENTIDAD_DE_NATALIA) | set(base.EQUIPO_COLUMNAS.values()) | {base.CARA_COLUMNA}
        memoria = json.loads((RAIZ / "contrato_dorado" / "memoria.json").read_text(encoding="utf-8"))
        conocidas |= set(memoria["campos_natalia"]) | set(memoria["identidad_natalia"])
        self.assertGreater(len(conocidas), 30, "la lista de columnas conocidas salió casi vacía: la prueba no mira nada")
        conocidas.discard("credito")          # no es una casilla de la ficha: es el saldo que dice Caja
        meta = [{"title": c, "uidt": "SingleLineText", "system": False} for c in sorted(conocidas | {"igsid"})]
        _, sin, _ = personas.union_clasificar_columnas(meta)
        self.assertEqual(sin, [], "columnas que el programa conoce y la unión no sabe unir: agrégalas a `UNION_CLASES`")


if __name__ == "__main__":
    unittest.main()


class RegistroDeBorradoDelDoble(unittest.TestCase):
    """U6: el `antes` del registro de borrado que trae el doble tiene TODAS las casillas que el programa exige (`_quitar_antes_de`).
    Si el programa agrega una casilla y el doble no, el registro sale ilegible (502 «registro_ilegible») y esta prueba lo dice antes."""

    def test_U6_el_antes_del_doble_trae_lo_que_el_programa_exige(self):
        exigidas = set(personas.UNION_COLUMNAS_QUE_SE_VACIAN) | {personas.QUITAR_MARCA}
        faltan = sorted(exigidas - set(doble_nocodb._ANTES_DE_PRUEBA))
        self.assertEqual(faltan, [], "el doble no trae estas casillas en antes: %s" % faltan)
        self.assertIsNotNone(personas._quitar_antes_de({"antes": json.dumps(doble_nocodb._ANTES_DE_PRUEBA)}))

    def test_U7_una_ficha_ya_unida_frena_la_revision_con_su_texto(self):
        """La rama «ficha_unida» de `_union_revisar_completo`: con la ficha 11 ya unida a la 12, la revisión lo dice con su texto, el
        motivo sale con su id y no deja unir. (Antes ninguna prueba leía ese texto ni esa condición: mutarlas daba verde.)"""
        with corrida(ID_Q, ID_S) as c:
            for fila in c.doble.tablas[doble_nocodb.T_PERSONAS]:
                if fila["Id"] == 11:
                    fila["unida_a"] = 12
            codigo, datos = personas.revisar_union(11, 12)
        self.assertEqual(codigo, 200, datos)
        self.assertFalse(datos["unible"], datos)
        self.assertIn({"motivo": "ficha_unida", "ids": [11], "texto": "Una de las dos fichas ya se unió a otra."}, datos["motivos"], datos)
