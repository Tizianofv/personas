# -*- coding: utf-8 -*-
"""«Qué habría hecho»: el cuadro de la entrada de Natalia (`GET /api/portal-personas/entrada/cuadro`, pieza 3c de las pantallas).

Hoy lo calcula la App de registro (`cuadro_de_la_entrada`, `cuadro_renglon`, `CuadroPersonas` y los `CUADRO_*` de `registro/server.py`,
leídos el 12-dic-2026 con HEAD `b919d0d`). Personas es la dueña de la bandeja (`base._bandeja_leer`) y del formato del `resultado` de
cada fila (`personas_entrada._entrada_leer_resultado`), así que el cuadro se calcula AQUÍ, leyendo la bandeja directo, sin pedirle nada
a la App. Es un port: mismos renglones, mismos motivos, misma cuenta de datos y de personas. La prueba `tests/test_cuadro.py` (C2) saca
las funciones de la App y las corre con las mismas filas: si dan otra cosa, la prueba es roja.

Contestación (`cuadro_de_la_entrada` devuelve `(código, cuerpo)`):
  - sin bandeja configurada (`NOCODB_T_BANDEJA_PERSONAS` vacía): 503 `CUADRO_SIN_BANDEJA`, sin leer nada;
  - la bandeja no confirma que leyó toda la lista (`_EntradaSinConfirmar`): 503 `CUADRO_SIN_CONFIRMAR`, sin conteo inventado;
  - cualquier otro fallo de NocoDB: 502 `CUADRO_BANDEJA_CAIDA`;
  - 200 con `total`, `personas`, `completo`, `renglones` y `por_resolver`.
No escribe nada. No escribe logs (la App imprime el tipo del fallo; aquí no, para no sacar datos de clientes).
"""
import base
import personas
import personas_entrada

CUADRO_PAGINA = 200
CUADRO_TOPE_LECTURAS = 100
CUADRO_CAMPOS = "Id,estado,id_whatsapp,telefono_meta,telefono_dicho,resultado"
CUADRO_SIN_BANDEJA = "La bandeja de la entrada no está configurada: no se puede contar."
CUADRO_BANDEJA_CAIDA = "No se pudo leer la bandeja de la entrada. Inténtalo en un momento."
CUADRO_SIN_CONFIRMAR = "No se pudo confirmar que se leyó toda la bandeja. No se cuenta nada: inténtalo otra vez."
CUADRO_RENGLONES = (
    ("crearia", "Habría creado una ficha nueva"),
    ("completaria", "Habría completado una ficha que ya existe"),
    ("sin_cambios", "No habría cambiado nada"),
    ("uniria", "Habría unido dos fichas solas"),
    ("por_resolver", "Te habría mandado a «Por resolver»"),
    ("descartadas", "Descartadas: sin ID de WhatsApp ni número, o de un origen que no se conoce"),
    ("sin_clasificar", "Sin clasificar: el cuadro no supo en qué renglón ponerlas"),
)
CUADRO_POR_RESOLVER = (
    ("choca", "Porque algo choca entre las dos fichas"),
    ("no_son_la_misma", "Porque alguien dijo que no son la misma persona"),
    ("credito", "Por el crédito"),
    ("nueva_por_unir", "Persona nueva que habría que unir después"),
    ("no_cabe", "Un teléfono o un correo no cabe, está repetido o es de otra ficha"),
)
# `union.estado` de una fila → (renglón, motivo)
CUADRO_UNION = {
    "sin_choques": ("uniria", None),
    "con_choques": ("por_resolver", "choca"),
    "no_son_la_misma": ("por_resolver", "no_son_la_misma"),
    "credito": ("por_resolver", "credito"),
    "alta_sin_evaluar": ("por_resolver", "nueva_por_unir"),
}
CUADRO_SIN_CLASIFICAR = ("sin_clasificar", None)
# `caso` sin unión → (renglón, motivo)
CUADRO_QUE = {"crea": ("crearia", None), "completa": ("completaria", None), "sin_cambios": ("sin_cambios", None),
              "telefono_y_correo": ("por_resolver", "no_cabe"), "sin_decidir": ("por_resolver", "no_cabe")}


def cuadro_renglon(estado_fila, resumen):
    """El renglón del cuadro y su motivo para una fila `contado` o `descartado`, a partir de su `resultado` ya reducido."""
    if estado_fila == "descartado":
        return ("descartadas", None) if resumen.get("estado") == "rechazado" else CUADRO_SIN_CLASIFICAR
    caso, union = resumen.get("caso"), resumen.get("union")
    if estado_fila != "contado" or resumen.get("estado") == "rechazado" or caso not in personas.PUERTA_CASOS:
        return CUADRO_SIN_CLASIFICAR
    que = caso.split(":", 1)[1]
    if union is not None:
        return CUADRO_UNION.get(union, CUADRO_SIN_CLASIFICAR) if que == "misma_persona" else CUADRO_SIN_CLASIFICAR
    tipos = [a.get("tipo") for a in resumen.get("avisos") or []]
    if que not in CUADRO_QUE or any(t not in personas.PUERTA_AVISOS for t in tipos):
        return CUADRO_SIN_CLASIFICAR
    if any(not personas.PUERTA_AVISOS[t][0] for t in tipos):
        return ("por_resolver", "no_cabe")
    return CUADRO_QUE[que]


class CuadroPersonas:
    """Agrupa filas en personas: dos filas son de la misma persona si comparten el ID de WhatsApp o un número, y eso se encadena."""

    def __init__(self):
        self.padre = {}

    def _raiz(self, k):
        while self.padre[k] != k:
            self.padre[k] = self.padre[self.padre[k]]
            k = self.padre[k]
        return k

    def agregar(self, fila):
        """Une las claves de la fila y devuelve una de ellas, o `None` si la fila no trae ninguna."""
        idw = personas.clave_id(fila.get("id_whatsapp"))
        claves = ["id:" + idw] if idw else []
        claves += ["tel:" + str(t) for t in (personas.clave_telefono(fila.get("telefono_meta")), personas.clave_telefono(fila.get("telefono_dicho"))) if t]
        for k in claves:
            self.padre.setdefault(k, k)
        for k in claves[1:]:
            self.padre[self._raiz(k)] = self._raiz(claves[0])
        return claves[0] if claves else None

    def cuantas(self, anclas):
        """Cuántas personas distintas hay entre las claves dadas (las `None` no cuentan)."""
        return len({self._raiz(a) for a in anclas if a is not None})


def cuadro_de_la_entrada():
    """El cuadro de la entrada: `(código HTTP, cuerpo)`. Lee la bandeja de Personas (`contado` y `descartado`) y cuenta."""
    if not base.T_BANDEJA_PERSONAS:
        return 503, {"ok": False, "error": CUADRO_SIN_BANDEJA}
    renglones, motivos = dict.fromkeys((c for c, _ in CUADRO_RENGLONES), 0), dict.fromkeys((c for c, _ in CUADRO_POR_RESOLVER), 0)
    anclas_r, anclas_m, todas = {c: [] for c in renglones}, {c: [] for c in motivos}, []
    gente = CuadroPersonas()
    total = [0]

    def visitar(estado, fila):
        try:
            resumen = personas_entrada._entrada_leer_resultado(fila.get("resultado"))
        except personas_entrada._EntradaResultadoIlegible:
            resumen = {}
        renglon, motivo = cuadro_renglon(estado, resumen)
        ancla = gente.agregar(fila)
        renglones[renglon] += 1
        anclas_r[renglon].append(ancla)
        if motivo:
            motivos[motivo] += 1
            anclas_m[motivo].append(ancla)
        todas.append(ancla)
        total[0] += 1
    try:
        completo = base._bandeja_leer(("contado", "descartado"), CUADRO_CAMPOS, visitar, CUADRO_PAGINA, CUADRO_TOPE_LECTURAS)
    except base._EntradaSinConfirmar:
        return 503, {"ok": False, "error": CUADRO_SIN_CONFIRMAR}
    except Exception:  # noqa: BLE001 — el cuadro dice que la bandeja falló; nunca un conteo parcial pasado por completo
        return 502, {"ok": False, "error": CUADRO_BANDEJA_CAIDA}
    return 200, {"ok": True, "total": total[0], "personas": gente.cuantas(todas), "completo": completo,
                 "renglones": [{"clave": c, "frase": f, "n": renglones[c], "personas": gente.cuantas(anclas_r[c])} for c, f in CUADRO_RENGLONES],
                 "por_resolver": [{"clave": c, "frase": f, "n": motivos[c], "personas": gente.cuantas(anclas_m[c])} for c, f in CUADRO_POR_RESOLVER]}
