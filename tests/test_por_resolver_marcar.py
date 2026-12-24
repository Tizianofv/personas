# -*- coding: utf-8 -*-
"""Resolver y reabrir un renglón de «Por resolver», de verdad (`personas.portal_por_resolver_marcar`): lo que queda en la bandeja y que se
decide con las fichas de ahora, no con la lista guardada."""
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
from corridas import CorridaFichas  # noqa: E402

QUIEN = "Prueba"
# Una persona más con el nombre de la ficha 2: forma un grupo «Se llaman igual».
DUPLICADA = {"Id": 5, "nombre": "Persona de prueba 2", "nombre_whatsapp": "", "telefono": "18097770005", "telefono_2": "", "bsuid": None,
             "email": "", "email_2": "", "instagram": "", "Cumpleanos": None, "credito": 0, "quitada_el": None, "unida_a": None,
             "CreatedAt": "2026-10-05T10:00:00Z"}


def _con_la_duplicada(c):
    c.doble.tablas[doble_nocodb.T_PERSONAS].append(dict(DUPLICADA))


def _clave_del_grupo():
    with CorridaFichas() as c:
        _con_la_duplicada(c)
        return personas.por_resolver_grupos([p["publica"] for p in personas.portal_personas_todas()])[0]["clave"]


def _marca(c, clave):
    return [(f["estado"], f.get("resuelto_por")) for f in c.doble.tablas[doble_nocodb.T_BANDEJA] if f["clave"] == clave]


class Marcar(unittest.TestCase):
    def test_M1_resolver_apunta_la_marca_con_las_fichas_de_ahora_y_reabrir_la_quita(self):
        clave = _clave_del_grupo()
        with CorridaFichas() as c:
            personas.portal_personas_todas()            # la lista queda guardada SIN la duplicada
            _con_la_duplicada(c)
            codigo, datos = personas.portal_por_resolver_marcar(clave, QUIEN)
            self.assertEqual((codigo, datos.get("estado"), datos.get("ya_estaba")), (200, "resuelto", False), datos)
            self.assertEqual(_marca(c, clave), [("resuelto", QUIEN)])
            escritas = len(c.escrituras())
            codigo, datos = personas.portal_por_resolver_marcar(clave, QUIEN)
            self.assertEqual((codigo, datos.get("ya_estaba")), (200, True), datos)
            self.assertEqual(len(c.escrituras()), escritas, "lo que ya estaba no se vuelve a escribir")
            codigo, datos = personas.portal_por_resolver_marcar(clave, QUIEN, reabrir=True)
            self.assertEqual((codigo, datos.get("estado")), (200, "abierto"), datos)
            self.assertEqual([e for e, _q in _marca(c, clave)], ["por_resolver"])


if __name__ == "__main__":
    unittest.main()
