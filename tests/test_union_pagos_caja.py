# -*- coding: utf-8 -*-
"""Los pagos al unir, terminar, deshacer, comprobar y en `borrar/revisar` van por la puerta de Caja (`pagos_caja.py`;
`disenos/cerrar-nocodb/UNIR-FICHAS.md`, paso 3). La puerta es su doble (`doble_caja`); el de NocoDB da error si alguien le pide pagos
o inscripciones. Caja de verdad con Postgres se probó fuera del repo."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import pagos_caja  # noqa: E402
import personas  # noqa: E402
import personas_portal_escritura  # noqa: E402
import pg_prueba  # noqa: E402
import test_calcular_grupo_f as gf  # noqa: E402

PAGOS = [1, 2, 3]
SIEMBRA = {(base.T_PERSONAS, base.L_PERSONA_PAGOS, 12): PAGOS}


def pedir(accion, cuerpo=None, ficha="11"):
    ruta = "/api/portal-personas/%s/unir%s" % (ficha, "" if accion == "unir" else "/" + accion)
    cuerpo = cuerpo if cuerpo is not None else ({"otra": 12, "clave": gf.CLAVE} if accion == "unir" else {})
    return personas_portal_escritura.responder("unir" if accion == "unir" else accion, ruta, (ficha,), json.dumps(cuerpo).encode(), gf.QUIEN)


class PagosPorCaja(unittest.TestCase):
    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest(pg_prueba.motivo())
        self.c = gf.Corrida(enlaces=SIEMBRA, tablas={base.T_ASISTENCIAS: []})
        self.c.__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        self.caja = self.c.doble.caja

    def pagos(self, ficha):
        return sorted(self.c.doble.enlaces.get((base.T_PERSONAS, base.L_PERSONA_PAGOS, ficha), ()))

    def estados(self):
        return [u["estado"] for u in self.c.doble.tablas[gf.T_U]]

    def posts(self):
        return [cuerpo["cambios"] for metodo, _ruta, cuerpo in self.caja.pedidos if metodo == "POST"]

    def en(self, ficha):
        self.assertEqual((self.pagos(11), self.pagos(12)), (PAGOS, []) if ficha == 11 else ([], PAGOS))

    def test_unir_y_deshacer_un_solo_pedido_cada_uno(self):
        codigo, d = pedir("unir")
        self.assertEqual((codigo, d["movido"]["pagos"]), (200, 3), d)
        self.en(11)
        self.assertEqual(self.posts(), [[{"persona_id": 12, "quitar": PAGOS}, {"persona_id": 11, "agregar": PAGOS}]])
        codigo, d = pedir("deshacer")
        self.assertEqual((codigo, d["devuelto"]["pagos"]), (200, 3), d)
        self.en(12)
        self.assertEqual(self.posts()[1], [{"persona_id": 12, "agregar": PAGOS}, {"persona_id": 11, "quitar": PAGOS}])
        self.assertEqual(self.c.doble.errores, [])

    def test_caja_caida_al_empezar_no_hace_nada(self):
        self.caja.caida = True
        codigo, d = pedir("unir")
        self.assertEqual((codigo, d["motivo"]), (502, "no_se_pudo_comprobar"), d)
        self.assertEqual(self.estados(), [])
        self.en(12)

    def terminar_tras_fallar(self, guardo):
        self.caja.corte_tras_guardar, self.caja.falla_en = guardo, None if guardo else ("POST", 1)
        codigo, d = pedir("unir")
        self.assertEqual((codigo, d.get("estado")), (502, "sin_confirmar"), d)
        self.assertEqual(self.estados(), ["en_curso"])
        self.en(11 if guardo else 12)
        self.caja.corte_tras_guardar, self.caja.falla_en = False, None
        codigo, d = pedir("continuar")
        self.assertEqual((codigo, d.get("estado")), (200, "unida"), d)
        self.en(11)

    def test_falla_al_mover_queda_para_terminar(self):
        self.terminar_tras_fallar(False)

    def test_corte_despues_de_guardar_queda_para_terminar(self):
        self.terminar_tras_fallar(True)

    def test_deshacer_manda_todo_aunque_no_vea_nada_movido(self):
        """Un cambio de la unión que Personas dejó de esperar puede seguir vivo en Caja: deshacer no decide por lo que lee antes,
        manda el plan entero y Caja lo pone en fila."""
        self.caja.falla_en = ("POST", 1)
        self.assertEqual(pedir("unir")[0], 502)
        self.en(12)
        self.assertEqual(pedir("deshacer")[0], 200)
        self.assertEqual(self.posts()[-1], [{"persona_id": 12, "agregar": PAGOS}, {"persona_id": 11, "quitar": PAGOS}])

    def test_un_pago_que_ya_no_existe_se_descuenta(self):
        self.caja.falla_en = ("POST", 1)
        self.assertEqual(pedir("unir")[0], 502)
        self.caja.borrados.add(2)
        codigo, d = pedir("continuar")
        self.assertEqual((codigo, d.get("movido", {}).get("pagos")), (200, 2), d)
        codigo, d = pedir("deshacer")
        self.assertEqual((codigo, d.get("devuelto", {}).get("pagos")), (200, 2), d)
        self.assertEqual(self.estados(), ["deshecha"])

    def test_borrar_revisar_cuenta_en_caja_y_no_inventa_un_cero(self):
        codigo, d = personas.revisar_borrado(12)
        self.assertEqual(d["cuelga"]["pagos"], 3, d)
        self.caja.caida = True
        codigo, d = personas.revisar_borrado(12)
        self.assertIsNone(d["cuelga"]["pagos"])
        self.assertFalse(d["puede"])
        self.assertEqual(self.c.doble.errores, [])


class Cliente(unittest.TestCase):
    """Solo la respuesta que dice que sí cuenta; todo lo demás levanta."""

    def responde(self, respuesta):
        return mock.patch.object(pagos_caja, "_pedir", lambda *a, **k: respuesta)

    def test_leer_sin_leido_o_de_otra_ficha_levanta(self):
        buena = {"ok": True, "leido": True, "persona": 5, "pagos": [{"Id": 9}, {"Id": 4}]}
        with self.responde(buena):
            self.assertEqual(pagos_caja.leer(5), [4, 9])
        for mala in (dict(buena, leido=False), dict(buena, persona=6), dict(buena, pagos=None), dict(buena, pagos=[{"Id": True}])):
            with self.responde(mala), self.assertRaises(pagos_caja.CajaNoContesto):
                pagos_caja.leer(5)

    def test_cambiar_sin_guardado_verdadero_levanta(self):
        for mala in ({"ok": True, "guardado": "no_se_sabe", "no_existen": []}, {"ok": True, "no_existen": []}, {"ok": True, "guardado": True}):
            with self.responde(mala), self.assertRaises(pagos_caja.CajaNoContesto):
                pagos_caja.cambiar([])

    def test_sin_direccion_o_sin_llave_no_llama(self):
        for quitar in ("CAJA_URL", "PERSONAS_CAJA_LLAVE"):
            with mock.patch.object(base, "CAJA_URL", "http://127.0.0.1:1"), mock.patch.object(base, "PERSONAS_CAJA_LLAVE", "x"), \
                    mock.patch.object(base, quitar, ""), self.assertRaises(pagos_caja.CajaSinConfigurar):
                pagos_caja.leer(5)

    def test_el_tope_es_de_diez_segundos(self):
        self.assertEqual(base.CAJA_TOPE_SEG, 10)


if __name__ == "__main__":
    unittest.main()
