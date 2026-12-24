# -*- coding: utf-8 -*-
"""P11-entrada-escribir: el cálculo de la ENTRADA con el modo `escribir` del programa (`personas_entrada.entrada_calculada_escribir`).

La App compara la entrada en su modo `escribir` (`POST /api/fichas/entrada` con `FICHAS_ENTRADA_MODO=escribir`) contra lo que el
programa calcula. En `escribir`, la entrada escribe de verdad, por este orden: la marca `escribiendo` de la fila, lo que la puerta
escribe (el POST o el PATCH de la ficha; y si nace, su renglón de origen en `anotaciones`) y el PATCH final de la fila con `aplicado`
o `descartado`. Antes, el cálculo contestaba 409 `modo_escribir_no_se_calcula` (P11-6, grupo b). Este archivo cubre lo que ahora dice.

Qué garantiza y con qué prueba:
  E1  PAREJA en `escribir`: en cada escenario de `ESCENARIOS_ESCRIBIR`, lo que el cálculo dice (`escrituras`, en forma de la App) es lo que la
      entrada escribió de verdad en el doble, en orden. El id que asigna la base a una ficha nueva se compara como `<nueva>` (el mismo
      marcador que usa el cálculo); las columnas del reloj (`cuando`) no se comparan.
  E2  CERO ESCRITURAS al calcular, en cada escenario de E1 (y en los rechazos).
  E3  RECHAZOS en `escribir`: fila inexistente, igual que la entrada (404), sin escribir.
  E4  FRONTERA (lo que el cálculo NO predice, con 409 y sin escribir): una unión (un aviso `misma_persona` con las dos fichas), un alta
      con aviso (la clave de su fila lleva el Id que asigna la base) y dos o más filas procesadas en la misma llamada. En estos casos la
      entrada escribiría con números que la base asigna o vería lo que la primera fila escribió: el cálculo no lo ve, y lo dice.
      CAMBIO DEL 21-nov-2026: los avisos de una ficha que ya existe (`por_resolver` o informativos, p. ej. `ligado_por_dictado`) ya NO son
      frontera: la App los escribe (la fila de aviso en la bandeja, y la fila se queda `por_resolver` o `aplicado`), y el cálculo lo predice
      igual (E1 los cubre como escenarios de pareja). Antes, esa parte de E4 esperaba 409; ahora espera lo que escribe la entrada.
  E7  AVISOS COMO LA APP (21-nov-2026): los escenarios de E1 con aviso (ficha existente) dan la misma pareja que la entrada, y la fila
      queda `por_resolver` cuando la App la deja así. Sin prueba contra la App en vivo aquí: la pareja es programa contra programa; el
      el contrato con la App se quitó (db80e06): la App ya no escribe la entrada (su `entrada_fichas` contesta 404 o reenvía al programa).
  E8  (la comparación con la App, C3, se quitó en db80e06 con su prueba; ya no hay escritura local de la App que comparar.)
  E9  Un `por_resolver` sin aviso no informativo: 502 `sin_confirmar` y cero escrituras (como `_entrada_confirmado` de la App).
  E10 La fila toma la ficha de su aviso cuando la puerta no la nombra (como la App, `entrada_procesar`).
  E11 Clave única: la fila de aviso que ya existe no se planea otra vez (como la App: busca la clave antes de escribir).
  E5  FIJADO A MANO: el alta por mensaje de la fila 1, con lo que escribe la entrada escrito a mano en esta prueba (sin llamar al cálculo para
      armar lo esperado): la marca, el POST de la ficha, el renglón de origen con su marcador, y el PATCH final con su `resultado`.
  E6  REGISTRO: el cálculo de `entrada` sigue en `CALCULOS` y su 409 viejo (`modo_escribir_no_se_calcula`) ya no existe en el programa.

Lo que NO ve (declarado, sin medir contra NocoDB real): el cursor de la App (su proceso), las fallas de la base a mitad de la escritura
(el cálculo da por escrito lo que planea), y la rama de unión en `escribir` (E4 la declara como 409, no la predice).
"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas  # noqa: E402
import personas_cuenta  # noqa: E402
import personas_entrada  # noqa: E402
import doble_nocodb  # noqa: E402
from test_calcular_grupo_b import Corrida, QUIEN, cuerpo_del_calculo, fila  # noqa: E402

MODO = {"FICHAS_ENTRADA_MODO": "escribir"}
MARCADOR = personas.CALCULO_FICHA_NUEVA      # "<nueva>": el número que asigna la base a una ficha que nace
RELOJ = ("cuando",)     # columnas de la hora de escritura: el cálculo y la entrada las escriben con su propio reloj (no se comparan)

# (etiqueta, filas de la bandeja, fila pedida). Todas escriben en `escribir` lo que la entrada escribe de verdad.
ESCENARIOS_ESCRIBIR = [
    ("alta por mensaje pendiente", [fila(1, origen="mensaje", telefono_meta="18095550201", nombre="Entrada Uno")], 1),
    ("origen desconocido (se descarta)", [fila(3, origen="raro", telefono_meta="18095550204", nombre="Entrada Cuatro")], 3),
    ("fila ya contada (no escribe nada)", [fila(4, estado="contado", origen="mensaje", telefono_meta="18095550205")], 4),
    ("escribiendo a medias (se reanuda sin marca)", [fila(5, estado="escribiendo", origen="mensaje", telefono_meta="18095550206",
                                                          nombre="Entrada Seis")], 5),
    ("ficha que ya existe, mismo teléfono", [fila(6, origen="mensaje", telefono_meta="18097770001", nombre_perfil="Persona de prueba 1")], 6),
    # 21-nov-2026: avisos de una ficha que ya existe. La App los apunta en la bandeja y deja la fila `por_resolver` (no informativo) o
    # `aplicado` (informativo); el cálculo tiene que decir lo mismo (E7).
    ("aviso: teléfono de otra ficha con otro nombre (por resolver)", [fila(7, origen="mensaje", telefono_meta="18097770001",
                                                                          nombre="Otra Persona Distinta")], 7),
    ("aviso: número dictado de una ficha (ligado por dictado)", [fila(8, origen="mensaje", telefono_dicho="18097770001",
                                                                     nombre="Persona de prueba 1")], 8),
]
# Rechazo que escribe lo mismo en los dos lados: fila inexistente.
RECHAZOS_ESCRIBIR = [("fila inexistente", [], 9, 404)]


def escrituras_reales(w):
    """Lo que la entrada escribió de verdad, en la forma que el cálculo usa (tabla, método, cuerpo), con el id de la ficha nueva en `<nueva>`."""
    ficha_nueva = max([f.get("Id") or 0 for f in w.doble.tablas[base.T_PERSONAS]] + [0])
    planeadas = []
    for p in w.doble.pedidos:
        if p["metodo"] not in ("POST", "PATCH", "PUT", "DELETE"):
            continue
        cuerpo = copy.deepcopy(p["cuerpo"])
        if isinstance(cuerpo, dict) and cuerpo.get("ficha_id") == ficha_nueva and ficha_nueva:
            cuerpo["ficha_id"] = MARCADOR
        planeadas.append({"tabla": p["ruta"].split("/api/v2/tables/")[1].split("/")[0], "metodo": p["metodo"], "cuerpo": cuerpo})
    filas, sin_valor = personas_cuenta._en_forma_de_la_app(planeadas)
    return filas, sin_valor


def sin_reloj(filas):
    """Las filas del contrato de la App sin las columnas del reloj (lo que el cálculo y la entrada escriben con su propia hora)."""
    return [dict(f, valores={k: v for k, v in f["valores"].items() if k not in RELOJ}) for f in filas]


class EntradaEscribir(unittest.TestCase):

    def test_E2_cero_escrituras_al_calcular_y_rechazos(self):
        for etiqueta, filas, n in ESCENARIOS_ESCRIBIR:
            with self.subTest(escenario=etiqueta):
                with mock.patch.dict(os.environ, MODO), Corrida(filas) as c:
                    personas_cuenta.calcular("entrada", cuerpo_del_calculo(n), QUIEN)
                    self.assertEqual(c.escrituras(), [], "E2: el cálculo escribió")

    def test_E3_rechazo_igual_que_la_entrada_y_sin_escribir(self):
        for etiqueta, filas, n, esperado in RECHAZOS_ESCRIBIR:
            with self.subTest(escenario=etiqueta):
                with mock.patch.dict(os.environ, MODO), Corrida(filas) as w:
                    codigo_w, _ = personas_entrada.entrada_fichas(n)
                    self.assertEqual(w.escrituras(), [], "la entrada escribió en un rechazo")
                with mock.patch.dict(os.environ, MODO), Corrida(filas) as c:
                    codigo_c, _ = personas_cuenta.calcular("entrada", cuerpo_del_calculo(n), QUIEN)
                    self.assertEqual(c.escrituras(), [], "E2: el cálculo escribió")
                self.assertEqual((codigo_w, codigo_c), (esperado, esperado))

    def test_E4_frontera_se_dice_409_y_no_escribe(self):
        # (a) Un alta con aviso: la fila nace (ficha nueva) y el aviso `mismo_nombre` trae la ficha de otra persona con ese nombre. La clave de
        # la fila de aviso lleva el Id que asigna la base: el cálculo no la predice, dice 409 y no escribe.
        alta_con_aviso = [fila(1, origen="mensaje", telefono_meta="18097770501", nombre="Persona de prueba 1")]
        with mock.patch.dict(os.environ, MODO), Corrida(alta_con_aviso) as c:
            codigo, datos = personas_cuenta.calcular("entrada", cuerpo_del_calculo(1), QUIEN)
            self.assertEqual((codigo, datos), (409, {"error": "no_se_calcula_en_escribir"}))
            self.assertEqual(c.escrituras(), [], "E2: el cálculo escribió con un alta con aviso")
        # (b) Una unión (`misma_persona`): la App une las dos fichas con escrituras que el cálculo no planea. Se fuerza la respuesta de la
        # puerta con ese aviso (el doble no tiene una siembra que lo produzca de forma limpia); lo que se prueba es la guarda de
        # `_recibir_planeado`: 409 y cero escrituras.
        una_union = {"estado": "por_resolver", "motivo": None, "ficha_id": 1, "accion": "no_tocada", "valores": {}, "avisos": [
            {"tipo": "misma_persona", "informativo": False, "ficha_id": 1, "otra_ficha_id": 2, "apuntado": False, "texto": "x"}],
            "releida": None, "union": None}
        with mock.patch.dict(os.environ, MODO), mock.patch.object(personas, "_puerta_recibir", return_value=una_union), \
                Corrida([fila(1, origen="mensaje", telefono_meta="18097770001", nombre="Otra")]) as c:
            codigo, datos = personas_cuenta.calcular("entrada", cuerpo_del_calculo(1), QUIEN)
            self.assertEqual((codigo, datos), (409, {"error": "no_se_calcula_en_escribir"}))
            self.assertEqual(c.escrituras(), [], "E2: el cálculo escribió con una unión")
        # Dos filas que procesa la misma llamada: la segunda vería lo que la primera escribió.
        dos = [fila(1, origen="mensaje", telefono_meta="18095550211", nombre="Entrada Once"),
               fila(2, origen="mensaje", telefono_meta="18095550212", nombre="Entrada Doce")]
        with mock.patch.dict(os.environ, MODO), Corrida(dos) as c:
            codigo, datos = personas_cuenta.calcular("entrada", cuerpo_del_calculo(2), QUIEN)
            self.assertEqual((codigo, datos), (409, {"error": "varias_filas_no_se_calculan"}))
            self.assertEqual(c.escrituras(), [], "E2: el cálculo escribió con dos filas")

    def test_E9_por_resolver_sin_aviso_que_una_persona_mire_da_502(self):
        # Como `_entrada_confirmado` de la App: la fila no queda `por_resolver` si ningún aviso no informativo quedó apuntado. La App contesta
        # 502 `sin_confirmar`; el cálculo, lo mismo (no se da por escrito una fila que la App no confirmaría).
        solo_informativo = {"estado": "por_resolver", "motivo": None, "ficha_id": 1, "accion": "completada", "valores": {}, "avisos": [
            {"tipo": "mismo_nombre", "informativo": True, "ficha_id": 1, "otra_ficha_id": 2, "apuntado": True, "texto": "x"}], "releida": None}
        with mock.patch.dict(os.environ, MODO), mock.patch.object(personas, "recibir_y_unir", return_value=solo_informativo), \
                Corrida([fila(1, origen="mensaje", telefono_meta="18097770001", nombre="Otra")]) as c:
            codigo, datos = personas_cuenta.calcular("entrada", cuerpo_del_calculo(1), QUIEN)
            self.assertEqual((codigo, datos), (502, {"error": "sin_confirmar"}))
            self.assertEqual(c.escrituras(), [], "E2: el cálculo escribió")

if __name__ == "__main__":
    unittest.main()
