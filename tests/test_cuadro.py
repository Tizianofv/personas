# -*- coding: utf-8 -*-
"""«Qué habría hecho» (pieza 3c): el cuadro de la entrada que calcula `personas_cuadro.py`.

  C1  EQUIVALENCIA CON SESIONES: con las MISMAS filas de la bandeja, el cuadro de Personas da el mismo cuerpo que el de la App de
      registro (`cuadro_de_la_entrada` de `registro/server.py`). Las funciones de la App (`cuadro_renglon`, `CuadroPersonas`,
      `cuadro_de_la_entrada`, los `CUADRO_*`) se sacan del código fuente con `ast` y se ejecutan en un espacio de nombres aparte, sin
      importar la App (no se importa ni se toca nada suyo). Lo que se sustituye, y por qué:
        · `_cuadro_leer` de la App lo sustituye una lectura de las mismas filas (en la App lee NocoDB por Personas);
        · la puerta (`personas.PUERTA_CASOS`, `PUERTA_AVISOS`, `clave_id`, `clave_telefono`) y el formato del `resultado`
          (`personas_entrada._entrada_leer_resultado`) son los de Personas: la App tiene su copia, que las pruebas de la foto de la
          entrada (`test_entrada`, E2) ya vigilan. Esta prueba mira el CUADRO, no la puerta.
      Si la App no está en `PERSONAS_APP_RAMA` (por defecto `IA CDS/registro`), la prueba se salta con su nombre.
  C2  con las mismas filas, Personas lee la bandeja por su lectura real (`base._bandeja_pagina`, la misma que usa la ruta): los
      renglones, las cuentas y el `completo` salen de ahí. Los números de cada renglón están escritos a mano (ver `ESPERADO`).
  C3  la bandeja no confirma (una página vacía sin ser la última): 503 `CUADRO_SIN_CONFIRMAR`, sin conteo inventado.
  C4  la bandeja falla (cualquier excepción de la lectura): 502 `CUADRO_BANDEJA_CAIDA`.
  C5  sin bandeja configurada: 503 `CUADRO_SIN_BANDEJA` y cero lecturas.

Lo que NO ve (declarado): que la App y Personas tengan la misma puerta; eso lo vigila la foto de la entrada.
"""
import ast
import os
import sys
import types
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import base  # noqa: E402
import personas  # noqa: E402
import personas_cuadro  # noqa: E402
import personas_entrada  # noqa: E402
import escenarios_cuadro as ec  # noqa: E402

APP = Path(os.environ.get("PERSONAS_APP_RAMA", "/Users/controlroom/Documents/IA CDS/registro")) / "server.py"
CONSTANTES_APP = {"CUADRO_PAGINA", "CUADRO_TOPE_LECTURAS", "CUADRO_CAMPOS", "CUADRO_SIN_BANDEJA", "CUADRO_BANDEJA_CAIDA", "CUADRO_RENGLONES",
                  "CUADRO_POR_RESOLVER", "CUADRO_UNION", "CUADRO_SIN_CLASIFICAR", "CUADRO_QUE"}
FUNCIONES_APP = {"cuadro_renglon", "cuadro_de_la_entrada"}
CLASES_APP = {"CuadroPersonas"}


def _cuadro_de_la_app(filas):
    """`(código, cuerpo)` que da `cuadro_de_la_entrada` de la App con esas filas, sacada del código fuente con `ast`."""
    arbol = ast.parse(APP.read_text(encoding="utf-8"))
    piezas = []
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and any(isinstance(t, ast.Name) and t.id in CONSTANTES_APP for t in nodo.targets):
            piezas.append(nodo)
        elif isinstance(nodo, ast.FunctionDef) and nodo.name in FUNCIONES_APP:
            piezas.append(nodo)
        elif isinstance(nodo, ast.ClassDef) and nodo.name in CLASES_APP:
            piezas.append(nodo)
    assert {n.name for n in piezas if isinstance(n, (ast.FunctionDef, ast.ClassDef))} == FUNCIONES_APP | CLASES_APP, "la App cambió de nombres"
    codigo = compile(ast.fix_missing_locations(ast.Module(body=piezas, type_ignores=[])), str(APP), "exec")

    class _SinConfirmar(Exception):
        pass

    class _NoResponde(Exception):
        pass

    def _cuadro_leer(visitar):                  # las mismas filas que lee Personas (la lectura de la App va por la red)
        for f in filas:
            if f["estado"] in ("contado", "descartado"):
                visitar(f["estado"], f)
        return True

    espacio = {"personas": personas, "_entrada_leer_resultado": personas_entrada._entrada_leer_resultado,
               "_EntradaResultadoIlegible": personas_entrada._EntradaResultadoIlegible, "_cuadro_leer": _cuadro_leer,
               "T_BANDEJA_PERSONAS": "x", "lecturas_por_personas": lambda: False, "_EntradaSinConfirmar": base._EntradaSinConfirmar,
               "personas_cliente": types.SimpleNamespace(PersonasSinConfirmar=_SinConfirmar, PersonasNoResponde=_NoResponde,
                                                         MENSAJE_NO_RESPONDE="no responde"),
               "_resumen_del_fallo": base._resumen_del_fallo, "print": lambda *a, **k: None}
    exec(codigo, espacio)
    return espacio["cuadro_de_la_entrada"]()


class _BandejaFalsa:
    """Pone las filas de `filas` como la lectura de la bandeja de Personas (`base._bandeja_pagina`), por páginas y por `Id`."""

    def __init__(self, filas, falla=None, pagina=None):
        self.filas, self.falla, self.pagina = filas, falla, pagina

    def __call__(self, estado, cursor, limite, campos):
        if self.falla is not None:
            raise self.falla
        if self.pagina is not None:
            return self.pagina
        cola = [f for f in self.filas if f["estado"] == estado and f["Id"] > cursor]
        return cola[:limite], len(cola) <= limite


class Cuadro(unittest.TestCase):
    def setUp(self):
        self.guardado = (base._bandeja_pagina, base.T_BANDEJA_PERSONAS)
        base.T_BANDEJA_PERSONAS = "tabla-de-prueba"

    def tearDown(self):
        base._bandeja_pagina, base.T_BANDEJA_PERSONAS = self.guardado

    def _personas(self, filas, **kw):
        base._bandeja_pagina = _BandejaFalsa(filas, **kw)
        return personas_cuadro.cuadro_de_la_entrada()

    @unittest.skipUnless(APP.exists(), "no está la App de registro (PERSONAS_APP_RAMA): la equivalencia no se puede correr")
    def test_c1_mismo_cuerpo_que_el_cuadro_de_la_app(self):
        codigo_p, cuerpo_p = self._personas(ec.FILAS)
        codigo_a, cuerpo_a = _cuadro_de_la_app(ec.FILAS)
        self.assertEqual((codigo_p, codigo_a), (200, 200))
        self.assertEqual(cuerpo_p, cuerpo_a)

    def test_c2_renglones_cuentas_y_completo_a_mano(self):
        codigo, cuerpo = self._personas(ec.FILAS)
        self.assertEqual(codigo, 200)
        self.assertEqual(cuerpo["total"], ec.TOTAL)
        self.assertEqual(cuerpo["personas"], ec.PERSONAS)
        self.assertTrue(cuerpo["completo"])
        cuentas = {r["clave"]: (r["n"], r["personas"]) for r in cuerpo["renglones"]}
        self.assertEqual(cuentas, ec.ESPERADO_RENGLONES)
        motivos = {r["clave"]: (r["n"], r["personas"]) for r in cuerpo["por_resolver"]}
        self.assertEqual(motivos, ec.ESPERADO_MOTIVOS)

    def test_c2b_bandeja_vacia_da_cero(self):
        codigo, cuerpo = self._personas([])
        self.assertEqual((codigo, cuerpo["total"], cuerpo["personas"]), (200, 0, 0))

    def test_c3_bandeja_sin_confirmar_503_sin_conteo(self):
        codigo, cuerpo = self._personas(ec.FILAS, pagina=([], False))
        self.assertEqual(codigo, 503)
        self.assertEqual(cuerpo, {"ok": False, "error": personas_cuadro.CUADRO_SIN_CONFIRMAR})

    def test_c4_bandeja_caida_502(self):
        codigo, cuerpo = self._personas(ec.FILAS, falla=RuntimeError("caída de prueba"))
        self.assertEqual(codigo, 502)
        self.assertEqual(cuerpo, {"ok": False, "error": personas_cuadro.CUADRO_BANDEJA_CAIDA})

    def test_c5_sin_bandeja_503_sin_leer(self):
        base.T_BANDEJA_PERSONAS = ""
        lecturas = []
        base._bandeja_pagina = lambda *a: lecturas.append(a)
        codigo, cuerpo = personas_cuadro.cuadro_de_la_entrada()
        self.assertEqual((codigo, cuerpo), (503, {"ok": False, "error": personas_cuadro.CUADRO_SIN_BANDEJA}))
        self.assertEqual(lecturas, [])


if __name__ == "__main__":
    unittest.main()
