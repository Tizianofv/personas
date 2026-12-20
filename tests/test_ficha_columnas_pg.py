# -*- coding: utf-8 -*-
"""Las columnas chicas de la ficha que Personas escribe DIRECTO a Postgres (P4a de `disenos/cerrar-nocodb`, 19-dic-2026).
Contra Postgres de verdad (`pg_prueba`). La escritura es `base.escribir_columnas_de_ficha`: lista blanca `base.PG_FICHA_DIRECTO`
(`caras`, `google_id`, `equipo_miembro`, `equipo_activo`, `equipo_perfiles`, `equipo_chat`).

  F1  una columna por caso: cambia esa sola; el resto de la fila queda igual (sin `UpdatedAt`, que siempre se pone).
  F2  `updated_at` se pone en UTC y `updated_by` = personas; `created_at` y `created_by` no cambian.
  F5  la ficha no acepta columnas de sistema en el cuerpo (400 y nada cambia).
  F3  devuelve la fila con los nombres de NocoDB y el valor escrito.
  F4  ficha que no existe o borrada (`__nc_deleted`): 404 y no crea nada.
  F5  vacío y nulo: `""` en `caras` queda `""`; `None` en `google_id` queda NULL; `""` en un booleano queda NULL.
  F6  tipo equivocado (booleano en texto, texto en booleano, entero en texto): 400 y la fila no cambia.
  F7  fuera de la lista (`credito`, `created_by`, `CreatedAt`, una columna que no existe) o sin columnas: 400, nada se guarda,
      y no cuenta como mandado.
  F8  Postgres caído: sin conexión, 503, no cuenta como mandado y la fila no cambia; falla del UPDATE (disparador de la prueba), 503,
      cuenta como mandado y la fila no cambia.
  F9  dos escrituras a la vez, columnas distintas de la misma ficha: quedan las dos.
  F10 lo que no es P4a sigue por NocoDB: `nc("PATCH", ...)` sobre la ficha no entra a la escritura directa.
  F11 la lectura de la ficha por la puerta ve lo escrito.
"""
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import pg_prueba  # noqa: E402

FILAS = [
    dict(Id=1, nombre="Ana Prueba", telefono="8095550001", caras="", google_id=None, equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
    dict(Id=2, nombre="Luis Prueba", telefono="8095550002", caras="c1|c2", google_id="people/c2", equipo_miembro=True,
         equipo_activo=True, equipo_perfiles="pasante", equipo_chat="700002", credito=5, unida_a=None, quitada_el=None),
    dict(Id=3, nombre="Borrada Prueba", telefono="8095550003", caras=None, google_id=None, equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
]


def _auditoria(pid):
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute('SELECT created_at, updated_at, created_by, updated_by FROM "%s"."personas" WHERE id = %%s' % base.PG_ESQUEMA, (pid,))
        return cur.fetchone()


class _Base(unittest.TestCase):
    def setUp(self):
        self._viejo = os.environ.get("DATABASE_URL")
        url = pg_prueba.url()
        if url is None:
            self.fail("sin Postgres de prueba: " + pg_prueba.motivo())
        os.environ["DATABASE_URL"] = url
        base._pg_hilo.conn = None
        pg_prueba.STORE.reiniciar([dict(f) for f in FILAS])
        import psycopg
        with psycopg.connect(url, autocommit=True) as c:       # la fila 3 queda borrada (NocoDB marca `__nc_deleted`)
            c.execute('UPDATE "%s"."personas" SET "__nc_deleted" = true, updated_at = timestamp \'2026-12-01 10:00:00\' '
                      'WHERE id = 3' % base.PG_ESQUEMA)
            c.execute('UPDATE "%s"."personas" SET updated_at = timestamp \'2026-12-01 10:00:00\', created_at = '
                      'timestamp \'2026-11-30 09:00:00\' WHERE id IN (1, 2)' % base.PG_ESQUEMA)
        base.estrenar_la_cuenta_de_escrituras()

    def tearDown(self):
        base._pg_cortar_conexion()
        pg_prueba.caida_de_escrituras(False)
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def fila(self, pid):
        return base.leer_personas_pg("/api/v2/tables/%s/records/%d" % (base.T_PERSONAS, pid), {})

    def cambiadas(self, antes, despues):
        return {k for k in set(antes) | set(despues) if antes.get(k) != despues.get(k)} - {"UpdatedAt"}


class TestColumnaPorColumna(_Base):
    def test_F1_cada_columna_cambia_sola(self):
        casos = [("caras", "AAAA" * 3), ("google_id", "people/c1"), ("equipo_miembro", True), ("equipo_activo", True),
                 ("equipo_perfiles", "tecnico senior,pasante"), ("equipo_chat", "700111")]
        for col, valor in casos:
            with self.subTest(columna=col):
                self.setUp()
                antes = self.fila(1)
                base.escribir_columnas_de_ficha({"Id": 1, col: valor})
                despues = self.fila(1)
                self.assertEqual(self.cambiadas(antes, despues), {col})
                self.assertEqual(despues[col], valor)
                self.assertNotEqual(antes["UpdatedAt"], despues["UpdatedAt"])

    def test_F2_auditoria_solo_mueve_updated_at(self):
        antes = _auditoria(1)
        base.escribir_columnas_de_ficha({"Id": 1, "caras": "x"})
        despues = _auditoria(1)
        self.assertEqual(antes[0], despues[0], "created_at no cambia")
        self.assertEqual(antes[2], despues[2], "created_by no cambia")
        self.assertEqual(despues[3], base.ESCRITOR_PG, "updated_by = personas al editar (como lo ponía NocoDB: 938 de 938)")
        self.assertGreater(despues[1], antes[1], "updated_at se pone en la hora de la escritura")
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 1)

    def test_F5_la_ficha_no_acepta_columnas_de_sistema(self):
        """Un alta o una edición de la ficha con una columna de sistema es 400 y no cambia nada: `updated_by`, `created_by`, `nc_order`
        y `__nc_deleted` no se escriben desde el cuerpo (los pone la puerta)."""
        antes = _auditoria(3)
        for cuerpo in ({"Id": 3, "updated_by": "otro"}, {"Id": 3, "created_by": "otro"}, {"Id": 3, "nc_order": 1},
                       {"Id": 3, "__nc_deleted": True}):
            with self.assertRaises(base.ErrorDeNocodb) as ctx:
                base.escribir_ficha_de_puerta("PATCH", cuerpo)
            self.assertEqual(ctx.exception.status, 400, cuerpo)
        with self.assertRaises(base.ErrorDeNocodb) as ctx:
            base.escribir_ficha_de_puerta("POST", {"nombre": "x", "created_by": "otro"})
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(_auditoria(3), antes, "ninguna de esas escrituras cambió la ficha")

    def test_F3_devuelve_la_fila_con_nombres_de_nocodb(self):
        fila = base.escribir_columnas_de_ficha({"Id": 2, "equipo_activo": False})
        self.assertEqual(fila["Id"], 2)
        self.assertIs(fila["equipo_activo"], False)
        self.assertIn("UpdatedAt", fila)
        self.assertEqual(fila["nombre"], "Luis Prueba")


class TestFichaQueNoEsta(_Base):
    def test_F4_inexistente_y_borrada_son_404_y_no_crean(self):
        for pid in (99, 3):
            with self.subTest(pid=pid):
                with self.assertRaises(base.ErrorDeNocodb) as cm:
                    base.escribir_columnas_de_ficha({"Id": pid, "caras": "x"})
                self.assertEqual(cm.exception.status, 404)
        self.assertEqual(len(base.leer_personas_pg("/api/v2/tables/%s/records" % base.T_PERSONAS, {"limit": 50})["list"]), 2)


class TestVacioYNulo(_Base):
    def test_F5_vacio_y_nulo_por_tipo_de_columna(self):
        base.escribir_columnas_de_ficha({"Id": 2, "caras": "", "google_id": None, "equipo_activo": None})
        self.assertEqual(self.fila(2)["caras"], "")
        self.assertIsNone(self.fila(2)["google_id"])
        self.assertIsNone(self.fila(2)["equipo_activo"])
        base.escribir_columnas_de_ficha({"Id": 1, "equipo_activo": "", "equipo_perfiles": None})
        self.assertIsNone(self.fila(1)["equipo_activo"], "vacío en una columna que no es texto es NULL")
        self.assertIsNone(self.fila(1)["equipo_perfiles"])


class TestTipoEquivocado(_Base):
    def test_F6_tipo_malo_da_400_y_no_cambia_la_fila(self):
        antes = self.fila(1)
        malos = [{"Id": 1, "caras": True}, {"Id": 1, "equipo_activo": "si"}, {"Id": 1, "equipo_activo": 5}]
        for cuerpo in malos:
            with self.subTest(cuerpo=cuerpo):
                with self.assertRaises(base.ErrorDeNocodb) as cm:
                    base.escribir_columnas_de_ficha(cuerpo)
                self.assertEqual(cm.exception.status, 400)
        self.assertEqual(self.fila(1), antes)


class TestListaBlanca(_Base):
    def test_F7_fuera_de_la_lista_es_400_y_no_cuenta(self):
        antes = self.fila(1)
        # P4b amplió la lista con las columnas de quitar/devolver/unir (`nombre`, `telefono`, ...): fuera de ella siguen `credito`
        # (la unión no la escribe nunca), la auditoría, las fechas de sistema y lo que no existe.
        malos = [{"Id": 1, "credito": 9}, {"Id": 1, "created_by": "x"},
                 {"Id": 1, "CreatedAt": "2026-01-01 00:00:00+00:00"}, {"Id": 1, "columna_que_no_existe": 1}, {"Id": 1},
                 {"Id": 1, "caras": "x", "credito": 9}, {"caras": "x"}]
        for cuerpo in malos:
            with self.subTest(cuerpo=cuerpo):
                with self.assertRaises(base.ErrorDeNocodb) as cm:
                    base.escribir_columnas_de_ficha(cuerpo)
                self.assertEqual(cm.exception.status, 400)
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 0, "lo que se rechaza no cuenta como mandado")
        self.assertEqual(self.fila(1), antes)


class TestPostgresCaido(_Base):
    def test_F8a_sin_conexion_es_503_sin_contar_y_no_cambia(self):
        antes = self.fila(1)
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        base._pg_hilo.conn = None
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.escribir_columnas_de_ficha({"Id": 1, "caras": "x"})
        self.assertEqual(cm.exception.status, 503)
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 0, "sin conexión no salió: no cuenta como mandado")
        os.environ["DATABASE_URL"] = pg_prueba.url()
        self.assertEqual(self.fila(1), antes)

    def test_F8b_sin_DATABASE_URL_es_503_y_no_cambia(self):
        antes = self.fila(1)
        os.environ.pop("DATABASE_URL", None)
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.escribir_columnas_de_ficha({"Id": 1, "caras": "x"})
        self.assertEqual(cm.exception.status, 503)
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 0)
        os.environ["DATABASE_URL"] = pg_prueba.url()
        self.assertEqual(self.fila(1), antes)

    def test_F8c_falla_del_update_es_503_contado_y_no_cambia(self):
        antes = self.fila(1)
        pg_prueba.caida_de_escrituras(True)
        try:
            with self.assertRaises(base.ErrorDeNocodb) as cm:
                base.escribir_columnas_de_ficha({"Id": 1, "caras": "x", "equipo_miembro": True})
        finally:
            pg_prueba.caida_de_escrituras(False)
        self.assertEqual(cm.exception.status, 503)
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 1, "se mandó y no se sabe: cuenta como mandado")
        self.assertEqual(self.fila(1), antes, "ROLLBACK: ni una columna quedó a medias")


class TestDosALaVez(_Base):
    def test_F9_dos_columnas_distintas_de_la_misma_ficha(self):
        barrera = threading.Barrier(2)
        errores = []

        def escribir(cuerpo):
            try:
                base._pg_cortar_conexion()
                barrera.wait(timeout=10)
                base.escribir_columnas_de_ficha(cuerpo)
            except Exception as e:  # noqa: BLE001
                errores.append(e)

        hilos = [threading.Thread(target=escribir, args=({"Id": 1, "caras": "uno"},)),
                 threading.Thread(target=escribir, args=({"Id": 1, "equipo_chat": "700999"},))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(20)
        self.assertEqual(errores, [])
        despues = self.fila(1)
        self.assertEqual(despues["caras"], "uno")
        self.assertEqual(despues["equipo_chat"], "700999")
        self.assertEqual(despues["nombre"], "Ana Prueba")


class TestLoQueNoEsP4a(_Base):
    def test_F10_nc_patch_de_la_ficha_sigue_por_nocodb(self):
        # Ni una columna de P4a pasada por `nc` cambia de camino: solo `escribir_columnas_de_ficha` escribe directo.
        for cuerpo in ({"Id": 1, "nombre": "Otra"}, {"Id": 1, "caras": "x"}, {"Id": 1, "google_id": "people/x"},
                       {"Id": 1, "equipo_activo": True}):
            with self.subTest(cuerpo=cuerpo):
                with mock.patch.object(base, "_nc_directo", return_value={}) as nocodb:
                    base.nc("PATCH", "/api/v2/tables/%s/records" % base.T_PERSONAS, body=cuerpo)
                nocodb.assert_called_once()
        self.assertEqual(self.fila(1)["nombre"], "Ana Prueba", "el PATCH de NocoDB no tocó Postgres")
        self.assertEqual(self.fila(1)["caras"], "", "ni `caras` cambió por el PATCH de NocoDB")

    def test_F11_la_lectura_ve_lo_escrito(self):
        base.escribir_columnas_de_ficha({"Id": 1, "equipo_perfiles": "dueno", "equipo_activo": True})
        lectura = base.nc("GET", "/api/v2/tables/%s/records/1" % base.T_PERSONAS, query={"fields": "Id,equipo_perfiles,equipo_activo"})
        self.assertEqual(lectura, {"Id": 1, "equipo_perfiles": "dueno", "equipo_activo": True})


class TestCandadoDeLaFicha(_Base):
    def test_F12_cara_y_google_escriben_con_el_candado_de_la_ficha_tomado(self):
        import personas  # noqa: E402
        vistos = []
        original = base.escribir_columnas_de_ficha

        def vigilar(cuerpo):
            vistos.append(personas._candado_de_ficha(1).locked())
            return original(cuerpo)

        with mock.patch.object(base, "escribir_columnas_de_ficha", side_effect=vigilar):
            personas.escribir_cara(1, [0.5] * base.CARA_DIMS)
            self.assertTrue(personas.enlazar_ficha_con_google(1, "people/c9"))
        self.assertEqual(vistos, [True, True], "la escritura de la cara y la del contacto van con el candado de la ficha")
        self.assertEqual(self.fila(1)["google_id"], "people/c9")
        self.assertTrue(self.fila(1)["caras"])


if __name__ == "__main__":
    unittest.main()
