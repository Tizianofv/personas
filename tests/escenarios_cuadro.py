# -*- coding: utf-8 -*-
"""Las filas de prueba del cuadro «Qué habría hecho» (pieza 3c) y lo que tiene que contar. Datos inventados (teléfonos y nombres de
prueba). Las cifras de `ESPERADO_*` salieron a mano, contando las filas de `FILAS` antes de correr nada:

  · 16 filas (contado y descartado); 7 personas distintas.
  · R1 y R16 son la misma persona (el mismo teléfono); R5 y R6 también; R9 y R10 también (el mismo ID de WhatsApp).
  · R4 trae ID de WhatsApp y dos teléfonos iguales: una persona.

Cada fila lleva un `resultado` en la forma que guarda la entrada (`personas_entrada._entrada_leer_resultado` la lee): `caso`, `union`,
`avisos`, `crearia`, `estado`.
"""
import json

import doble_nocodb  # noqa: F401  (registra las tablas propias de Postgres, P3)
import pg_prueba

T_BANDEJA = "tabla-bandeja-cuadro-prueba"
pg_prueba.alias_tabla_propia(T_BANDEJA, "bandeja_personas")     # la misma tabla propia de Postgres (P3)


def res(caso, estado="aplicado", union=None, avisos=(), crearia=None):
    return json.dumps({"accion": "crea", "avisos": list(avisos), "caso": caso, "crearia": crearia, "estado": estado,
                       "modo": "contar", "union": union, "valores": {}})


def fila(Id, estado, resultado, **campos):
    base = {"Id": Id, "estado": estado, "id_whatsapp": None, "telefono_meta": None, "telefono_dicho": None, "resultado": resultado}
    base.update(campos)
    return base


AVISO_ROJO = [{"tipo": "llave_repetida", "ficha_id": 1, "otra_ficha_id": 2}]
AVISO_INFORMATIVO = [{"tipo": "mismo_nombre", "ficha_id": 1, "otra_ficha_id": 2}]

FILAS = [
    fila(1, "contado", res("telefono_meta:crea", crearia=True), telefono_meta="18097770501"),
    fila(2, "contado", res("telefono_meta:completa"), telefono_meta="18097770001"),
    fila(3, "contado", res("id:sin_cambios"), id_whatsapp="US.WA100"),
    fila(4, "contado", res("id:misma_persona", union="sin_choques"), id_whatsapp="US.WA200", telefono_meta="18090001101", telefono_dicho="18090001101"),
    fila(5, "contado", res("telefono_dicho:misma_persona", union="con_choques"), telefono_dicho="18090001102"),
    fila(6, "contado", res("correo:misma_persona", union="credito"), telefono_meta="18090001102"),
    fila(7, "contado", res("telefono_meta:telefono_y_correo"), telefono_meta="18097770777"),
    fila(8, "contado", res("ninguna:sin_decidir", avisos=AVISO_ROJO)),
    fila(9, "contado", res("id:misma_persona", union="no_son_la_misma"), id_whatsapp="US.WA300"),
    fila(10, "contado", res("id:misma_persona", union="alta_sin_evaluar"), id_whatsapp="US.WA300"),
    fila(11, "descartado", res("ninguna:rechazado", estado="rechazado")),
    fila(12, "descartado", None),
    fila(13, "contado", "no es json"),
    fila(14, "contado", None),
    fila(15, "descartado", res("ninguna:crea")),
    fila(16, "contado", res("telefono_dicho:crea", avisos=AVISO_INFORMATIVO), telefono_dicho="18097770501"),
]

TOTAL = 16
PERSONAS = 7
# clave → (datos, personas) de cada renglón; el renglón «por_resolver» suma sus motivos aparte (ESPERADO_MOTIVOS).
ESPERADO_RENGLONES = {"crearia": (2, 1), "completaria": (1, 1), "sin_cambios": (1, 1), "uniria": (1, 1), "por_resolver": (6, 3),
                      "descartadas": (1, 0), "sin_clasificar": (4, 0)}
ESPERADO_MOTIVOS = {"choca": (1, 1), "no_son_la_misma": (1, 1), "credito": (1, 1), "nueva_por_unir": (1, 1), "no_cabe": (2, 1)}
