# -*- coding: utf-8 -*-
"""P4c (`disenos/cerrar-nocodb`): el alta y la edición de la ficha por la puerta (`personas._puerta_recibir`) van directo a Postgres.

Qué garantiza y con qué prueba (contra el Postgres de prueba: la fila se escribe de verdad, con la secuencia y los valores por omisión):
  Q1  un alta crea UNA fila con el número de la secuencia, sus valores por omisión (casillas de equipo en falso, lo demás vacío o nulo),
      `created_at`/`updated_at` en UTC y `created_by`/`updated_by` = `personas`; la respuesta trae el `Id` de esa fila y la relectura la ve.
  Q2  ninguna escritura de la ficha sale por NocoDB (`base._nc_directo` no recibe POST ni PATCH a la tabla de fichas): se mira en Q1.
  Q3  dos altas a la vez con el mismo teléfono dan UNA sola ficha (el candado `_FICHA_TELEFONO_LOCK`).
  Q4  si el proceso se corta justo después de crear, quien llamó reintenta y recibe la MISMA ficha, sin una segunda.
  Q5  si Postgres no guarda, la respuesta es la de falla de siempre (`sin_confirmar` / `base_fallo`), no queda fila y no se vuelve a NocoDB.
  Q6  una edición por pantalla cambia solo sus columnas y `updated_at`; `updated_by` = personas (como lo ponía NocoDB en un PATCH: 938 de 938).
  Q7  una lista de opciones (`instrumento`) se guarda como texto separado por comas.
  Q8  `solo_contar` dice lo que escribiría y no escribe ni una fila.
"""
import contextlib
import io
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import pg_prueba  # noqa: E402
from corridas import CorridaFichas as Corrida  # noqa: E402
from test_correo_identidad import _ficha, _solo_personas, _sin_ruido  # noqa: E402

T_PERSONAS = doble_nocodb.T_PERSONAS
TELEFONO = "18097771234"


def _sql_fila(rid):
    """Las columnas de sistema de la fila `rid`, leídas con SQL (no por la puerta de lectura)."""
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True, connect_timeout=10) as con, con.cursor() as cur:
        cur.execute("SELECT created_by, updated_by, created_at IS NOT NULL, updated_at IS NOT NULL, __nc_deleted, nc_order "
                    "FROM %s.%s WHERE id = %%s" % (pg_prueba.ESQUEMA, pg_prueba.TABLA), (rid,))
        return cur.fetchone()


def _ficha_existente(c, nombre, telefono):
    """Una ficha que ya existe en la tabla de prueba, con el Id que le sigue a las de partida. Devuelve su Id."""
    fid = max(f["Id"] for f in c.doble.tablas[T_PERSONAS]) + 1
    c.doble.tablas[T_PERSONAS].append(_ficha(fid, nombre, telefono=telefono))
    return fid


def _filas_con_telefono(c, tel=TELEFONO):
    return [f for f in c.doble.tablas[T_PERSONAS] if str(f.get("telefono") or "") == tel]


@contextlib.contextmanager
def _sin_nocodb_para_la_ficha(testigo):
    """Si la puerta mandara una escritura de la tabla de fichas a NocoDB por HTTP, la prueba se cae y lo dice."""
    original = base.nc
    pedidos = []

    def vigila(method, path, body=None, query=None):
        if str(method).upper() != "GET" and doble_nocodb.T_PERSONAS in str(path):
            pedidos.append((method, path))
            raise AssertionError("la ficha se escribió por NocoDB: %s %s" % (method, path))
        return original(method, path, body, query)

    with mock.patch.object(base, "nc", vigila):
        yield pedidos


class PuertaEnPostgres(unittest.TestCase):

    def test_Q1_alta_crea_una_fila_con_sus_valores_y_la_respuesta_trae_su_id(self):
        with Corrida() as c, _sin_nocodb_para_la_ficha(self) as pedidos:
            c.nueva_id = max(f["Id"] for f in c.doble.tablas[T_PERSONAS]) + 1
            r = _sin_ruido(lambda: personas.recibir({"origen": "mensaje", "telefono_meta": TELEFONO, "nombre": "Ana Prueba"}))
            filas = _filas_con_telefono(c)
            sistema = _sql_fila(r["ficha_id"]) if r["ficha_id"] else None
        self.assertEqual((r["estado"], r["accion"]), ("aplicado", "creada"), r)
        self.assertEqual(r["ficha_id"], c.nueva_id, "el número nuevo no es el de la secuencia")
        self.assertEqual(len(filas), 1, filas)
        fila = filas[0]
        self.assertEqual(fila["Id"], r["ficha_id"])
        self.assertEqual(fila["nombre"], "Ana Prueba")
        self.assertIs(fila["equipo_miembro"], False, "la casilla de equipo no tomó su valor por omisión")
        self.assertIs(fila["equipo_activo"], False, "la casilla de equipo no tomó su valor por omisión")
        self.assertIsNone(fila.get("instagram"))
        self.assertEqual(sistema, ("personas", "personas", True, True, None, None), sistema)
        self.assertEqual(pedidos, [], "el alta salió por NocoDB")
        self.assertEqual(r["releida"]["Id"], r["ficha_id"])

    def test_Q6_una_edicion_por_pantalla_cambia_solo_sus_columnas(self):
        with Corrida() as c, _sin_nocodb_para_la_ficha(self) as pedidos:
            fid = _ficha_existente(c, "Persona Uno", "18090000001")
            antes = dict(next(f for f in c.doble.tablas[T_PERSONAS] if f["Id"] == fid))
            sistema_antes = _sql_fila(fid)
            r = _sin_ruido(lambda: personas.recibir({"origen": "mensaje", "pantalla": True, "ficha_id": fid,
                                                     "nombre": "Persona Renombrada", "otros": {"instagram": "@nuevo"}}))
            despues = next(f for f in c.doble.tablas[T_PERSONAS] if f["Id"] == fid)
            sistema = _sql_fila(fid)
        self.assertEqual(r["estado"], "aplicado", r)
        self.assertEqual(despues["nombre"], "Persona Renombrada")
        self.assertEqual(despues["instagram"], "@nuevo")
        for col in ("telefono", "email", "equipo_miembro", "credito", "unida_a"):
            self.assertEqual(despues.get(col), antes.get(col), "la edición tocó %s" % col)
        self.assertEqual(sistema[1], "personas", "updated_by = personas en un PATCH (como lo ponía NocoDB: 938 de 938)")
        self.assertTrue(sistema[3], "updated_at no quedó puesta")
        self.assertEqual(pedidos, [])

    def test_Q3_dos_altas_a_la_vez_con_el_mismo_telefono_dan_una_sola_ficha(self):
        original = personas._leer_fichas_de_la_puerta
        barrera = threading.Barrier(2, timeout=3)

        def leer_y_esperar():
            fichas = original()
            try:
                barrera.wait()
            except threading.BrokenBarrierError:
                pass
            return fichas

        resultados = []

        def pedir():
            resultados.append(personas.recibir({"origen": "mensaje", "telefono_meta": TELEFONO, "nombre": "Doble Telefono"}))

        with Corrida() as c:
            c.nueva_id = max(f["Id"] for f in c.doble.tablas[T_PERSONAS]) + 1
            with mock.patch.object(personas, "_leer_fichas_de_la_puerta", leer_y_esperar):
                hilos = [threading.Thread(target=lambda: _sin_ruido(pedir)) for _ in range(2)]
                for h in hilos:
                    h.start()
                for h in hilos:
                    h.join(60)
                self.assertFalse(any(h.is_alive() for h in hilos), "un pedido no terminó")
            filas = _filas_con_telefono(c)
        self.assertEqual(len(resultados), 2, resultados)
        self.assertEqual(len(filas), 1, "dos altas a la vez con el mismo teléfono dieron %d fichas" % len(filas))
        self.assertEqual(sorted(x["accion"] for x in resultados), ["creada", "sin_cambios"], resultados)
        self.assertEqual(resultados[0]["ficha_id"], resultados[1]["ficha_id"])

    def test_Q4_corte_despues_de_crear_el_reintento_da_la_misma_ficha(self):
        dato = {"origen": "mensaje", "telefono_meta": TELEFONO, "nombre": "Corte Y Reintento"}
        with Corrida() as c:
            c.nueva_id = max(f["Id"] for f in c.doble.tablas[T_PERSONAS]) + 1
            with mock.patch.object(personas, "anotar_origen_al_nacer", side_effect=RuntimeError("se corta aquí")):
                with self.assertRaises(RuntimeError):
                    _sin_ruido(lambda: personas.recibir(dict(dato)))
            creada = _filas_con_telefono(c)
            r2 = _sin_ruido(lambda: personas.recibir(dict(dato)))
            filas = _filas_con_telefono(c)
        self.assertEqual(len(creada), 1, "el corte no dejó la ficha creada (no hay nada que reintentar)")
        self.assertEqual(len(filas), 1, "el reintento creó otra ficha: quedaron %d" % len(filas))
        self.assertEqual((r2["accion"], r2["ficha_id"]), ("sin_cambios", creada[0]["Id"]), r2)

    def test_Q5_si_postgres_no_guarda_la_respuesta_es_de_falla_y_no_queda_fila(self):
        for error, motivo in ((base.ErrorDeNocodb(503, "Personas: no se pudo guardar"), "base_fallo"),
                              (base.ErrorDeNocodb(400, "Personas: Postgres rechazó la escritura"), "base_rechazo")):
            with self.subTest(motivo=motivo):
                with Corrida() as c, _sin_nocodb_para_la_ficha(self) as pedidos:
                    c.nueva_id = max(f["Id"] for f in c.doble.tablas[T_PERSONAS]) + 1
                    with mock.patch.object(base, "escribir_ficha_de_puerta", side_effect=error):
                        r = _sin_ruido(lambda: personas.recibir({"origen": "mensaje", "telefono_meta": TELEFONO, "nombre": "Falla"}))
                    filas = _filas_con_telefono(c)
                self.assertEqual(filas, [], "una falla de Postgres dejó una fila")
                self.assertEqual(pedidos, [], "la falla volvió a NocoDB por detrás")
                self.assertNotEqual(r["estado"], "aplicado", r)
                self.assertEqual(r["motivo"], motivo, r)

    def test_Q7_una_lista_se_guarda_como_texto_separado_por_comas(self):
        with Corrida() as c:
            fid = _ficha_existente(c, "Persona Lista", "18090000002")
            r = _sin_ruido(lambda: personas.recibir({"origen": "mensaje", "pantalla": True, "ficha_id": fid,
                                                     "otros": {"instrumento": ["Piano", "Bajo"]}}))
            fila = next(f for f in c.doble.tablas[T_PERSONAS] if f["Id"] == fid)
        self.assertEqual(r["estado"], "aplicado", r)
        self.assertEqual(fila["instrumento"], "Piano,Bajo")

    def test_Q8_solo_contar_no_escribe_ninguna_fila(self):
        with Corrida() as c:
            antes = len(c.doble.tablas[T_PERSONAS])
            r = _sin_ruido(lambda: personas.recibir({"origen": "mensaje", "telefono_meta": TELEFONO, "nombre": "Solo Contar"},
                                                    solo_contar=True))
            despues = len(c.doble.tablas[T_PERSONAS])
            escritas = _solo_personas(c)
        self.assertEqual(antes, despues, "solo_contar escribió una fila")
        self.assertEqual(escritas, [], "solo_contar mandó una escritura")
        self.assertIs(r.get("crearia"), True, r)
        self.assertEqual([m["metodo"] for m in r["mandaria"] if m["tabla"] == T_PERSONAS], ["POST"], r)


class LineaDeLaPuerta(unittest.TestCase):
    """La línea `[PUERTA-FICHAS]` dice si el pedido escribía: `modo=escribir` o `modo=solo_cuenta`. Y en contar, la puerta no escribe."""

    def _lineas(self, fn):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            resultado = fn()
        return resultado, [x for x in buf.getvalue().splitlines() if x.startswith("[PUERTA-FICHAS] ")]

    def test_Q9_la_escritura_de_verdad_dice_escribir_y_la_cuenta_no_escribe(self):
        alta = {"origen": "checkin", "nombre": "Check Recibir", "telefono_dicho": "18095550131"}
        sistema = {"origen": "mensaje", "nombre": "Persona Linea Prueba", "telefono_meta": "18095550177"}
        with Corrida() as c:
            for funcion, dato in ((personas.recibir, alta), (personas.recibir_y_unir, sistema)):
                with self.subTest(funcion=funcion.__name__, modo="contar"):
                    antes = len(c.escrituras())
                    r, lineas = self._lineas(lambda: funcion(dato, solo_contar=True))
                    self.assertEqual(len(c.escrituras()), antes, "contar no escribe ni la ficha ni la bandeja")
                    self.assertEqual(len(lineas), 1, lineas)
                    self.assertIn("modo=solo_cuenta", lineas[0])
                with self.subTest(funcion=funcion.__name__, modo="escribir"):
                    r, lineas = self._lineas(lambda: funcion(dato))
                    self.assertEqual(len(lineas), 1, lineas)
                    self.assertIn("modo=escribir", lineas[0])
                    self.assertNotIn("solo_cuenta", lineas[0])


if __name__ == "__main__":
    unittest.main()
