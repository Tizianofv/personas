# -*- coding: utf-8 -*-
"""Lo que quitar, devolver y la unión (`unir`, `continuar`, `deshacer`) escriben en la FICHA: DIRECTO a Postgres (P4b de
`disenos/cerrar-nocodb`, aprobado por Tiziano el 18-dic-2026). Por `base.escribir_columnas_de_ficha`, con la lista
`base.PG_FICHA_DE_UNION`. Los enlaces los escriben sus dueños.

Contra Postgres de prueba (`pg_prueba`) y el doble de NocoDB que ya usan las pruebas de la unión. El doble anota las escrituras de
la ficha como las anotaba antes (`pg_prueba.espiar_ficha_directa`), así que las pruebas de la unión y del borrado miran lo mismo.

  U1  la lista es la de lo que la unión escribe: `UNION_CLASES` menos `credito`, más `quitada_el` y `unida_a`; las casillas que el
      borrado vacía están todas en ella; `credito` no está nunca.
  U2  la tabla SIN `google_id` (así es en producción): quitar y devolver corren y la fila vuelve igual.
  U3  quitar vacía las nueve casillas, y devolver deja la fila entera (y toda la tabla) como estaba, salvo la fecha de la ficha.
  U5  Postgres caído en el paso de la ficha durante el borrado: la respuesta es la de falla de siempre (502 `sin_confirmar`, la ficha
      no cambia), y `continuar` la termina cuando vuelve la base.
  U6  Postgres caído en la unión: la respuesta es de falla, y `continuar` la termina después.
  U9  el registro: `base.PG_FICHA_DIRECTO` incluye la lista nueva y la de P4a sigue igual.
"""
import contextlib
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
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import personas_portal_escritura as pe  # noqa: E402
import pg_prueba  # noqa: E402
import corrida_union as td  # noqa: E402

QUIEN = td.QUIEN
CLAVE = td.CLAVE
FICHA = 11
OTRA = 12
CREDITO = "credito"
ESCRITURA_DE_LA_FICHA = "/api/v2/tables/%s/records" % base.T_PERSONAS


@contextlib.contextmanager
def corrida(**kw):
    """La corrida de la unión con las tablas del borrado y de la revisión."""
    with contextlib.ExitStack() as st:
        st.enter_context(mock.patch.object(base, "T_PERSONAS_QUITADAS", doble_nocodb.T_QUITADAS))
        st.enter_context(mock.patch.object(base, "T_UNIONES_PERSONAS", doble_nocodb.T_UNIONES))
        st.enter_context(mock.patch.object(base, "T_PERSONAS_ANOTACIONES", doble_nocodb.TABLA_ANOTACIONES))
        c = st.enter_context(td.CorridaDeshacer(tablas={base.T_ASISTENCIAS: []}, **kw))
        base.estrenar_la_cuenta_de_escrituras()
        yield c


def fila(pid):
    return base.leer_personas_pg("/api/v2/tables/%s/records/%d" % (base.T_PERSONAS, pid), {})


def sin_fecha(f):
    return {k: v for k, v in f.items() if k != "UpdatedAt"}


def tabla_entera():
    """Todas las filas de `personas` en Postgres, con todas sus columnas, menos `updated_at` (la fecha de la ficha)."""
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute('SELECT * FROM "%s"."personas" ORDER BY id' % base.PG_ESQUEMA)
        cols = [d.name for d in cur.description]
        return [{k: v for k, v in zip(cols, r) if k != "updated_at"} for r in cur.fetchall()]


def columnas_tabla():
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = 'personas'",
                    (base.PG_ESQUEMA,))
        return {r[0] for r in cur.fetchall()}


def borrar():
    return pe.responder("borrar", "/api/portal-personas/%d/borrar" % FICHA, (str(FICHA),), json.dumps({"clave": CLAVE}).encode(), QUIEN)


def devolver():
    return pe.responder("devolver", "/api/portal-personas/%d/devolver" % FICHA, (str(FICHA),), b"", QUIEN)


def unir():
    return pe.responder("unir", td.RUTA_UNIR, (str(FICHA),), json.dumps({"otra": OTRA, "clave": CLAVE}).encode(), QUIEN)


def deshacer():
    return pe.responder("deshacer", td.RUTA_DESHACER, (str(FICHA),), b"", QUIEN)


def continuar():
    return pe.responder("continuar", "/api/portal-personas/%d/continuar" % FICHA, (str(FICHA),), b"", QUIEN)


def continuar_quitar():
    return personas.continuar_quitar(FICHA)


class TestLista(unittest.TestCase):
    def test_U1_la_lista_es_la_de_lo_que_la_union_escribe(self):
        esperada = (set(personas.UNION_CLASES) - {CREDITO}) | {"quitada_el", "unida_a"}
        self.assertEqual(set(base.PG_FICHA_DE_UNION), esperada)

    def test_U1b_las_casillas_que_el_borrado_vacia_estan_en_la_lista_y_no_el_credito(self):
        self.assertTrue(set(personas.UNION_COLUMNAS_QUE_SE_VACIAN) <= base.PG_FICHA_DE_UNION)
        self.assertNotIn(CREDITO, base.PG_FICHA_DIRECTO)
        self.assertNotIn(CREDITO, base.PG_FICHA_DE_UNION)

    def test_U9_la_lista_directa_suma_la_de_p4a_y_la_de_la_union(self):
        self.assertTrue(base.PG_FICHA_DE_UNION <= base.PG_FICHA_DIRECTO)
        for c in (base.CARA_COLUMNA, "google_id", "equipo_miembro", "equipo_activo", "equipo_perfiles", "equipo_chat"):
            self.assertIn(c, base.PG_FICHA_DIRECTO)


class TestSinGoogleId(unittest.TestCase):
    def test_U2_la_tabla_no_tiene_google_id_y_el_borrado_y_la_devolucion_corren(self):
        import psycopg
        try:
            with corrida():
                with psycopg.connect(pg_prueba.url(), autocommit=True) as c:      # otra prueba de la corrida pudo dejarla: se quita
                    c.execute('ALTER TABLE "%s"."personas" DROP COLUMN IF EXISTS google_id' % base.PG_ESQUEMA)
                self.assertNotIn("google_id", columnas_tabla(), "la tabla de prueba tiene que ser como la de producción")
                antes = fila(FICHA)
                self.assertEqual(borrar()[0], 200)
                self.assertEqual(devolver()[0], 200)
                self.assertEqual(sin_fecha(fila(FICHA)), sin_fecha(antes))
        finally:
            # Las pruebas siguientes resiembran con `google_id`: la columna vuelve (como la dejaba `pg_prueba` antes).
            with psycopg.connect(pg_prueba.url(), autocommit=True) as c:
                c.execute('ALTER TABLE "%s"."personas" ADD COLUMN IF NOT EXISTS google_id text' % base.PG_ESQUEMA)


# Las nueve casillas del borrado, escritas aquí a mano (no sacadas de `UNION_COLUMNAS_QUE_SE_VACIAN`): si una sale de esa lista, la prueba la ve.
NUEVE_QUE_SE_VACIAN = ("nombre", "nombre_whatsapp", "telefono", "telefono_2", "email", "email_2", "bsuid", "igsid", "caras")


class TestBorrarYDevolver(unittest.TestCase):
    def test_U3_quitar_vacia_las_casillas_y_devolver_deja_la_tabla_como_estaba(self):
        with corrida():
            # Las nueve casillas que el borrado vacía, con valor (en la fila de prueba, varias están vacías y no dirían nada).
            base.escribir_columnas_de_ficha({"Id": FICHA, "nombre": "Union Uno", "nombre_whatsapp": "WA Uno",
                                             "telefono": "18090001101", "telefono_2": "18090001199", "email": "uno@correo.com",
                                             "email_2": "uno.dos@gmail.com", "bsuid": "US.BSUIDUNO1", "igsid": "IG-1", "caras": "AAAABBBB"})
            tabla_antes = tabla_entera()
            for c in NUEVE_QUE_SE_VACIAN:
                self.assertNotIn(fila(FICHA).get(c), (None, ""), "la prueba tiene que partir con %s con valor" % c)
            codigo, datos = borrar()
            self.assertEqual((codigo, datos.get("estado")), (200, "quitada"))
            quitada = fila(FICHA)
            for c in NUEVE_QUE_SE_VACIAN:
                self.assertIn(quitada.get(c), (None, ""), "quitar tiene que vaciar %s" % c)
            self.assertIsNotNone(quitada.get("quitada_el"))
            codigo, datos = devolver()
            self.assertEqual((codigo, datos.get("estado")), (200, "devuelta"))
            self.assertEqual(tabla_entera(), tabla_antes, "devolver deja la tabla entera como estaba")


class TestPostgresCaido(unittest.TestCase):
    def test_U5_caida_en_el_paso_de_la_ficha_al_borrar_responde_igual_y_se_termina(self):
        with corrida():
            antes = tabla_entera()
            pg_prueba.caida_de_escrituras(True)
            try:
                codigo, datos = borrar()
            finally:
                pg_prueba.caida_de_escrituras(False)
            self.assertEqual(codigo, 502)
            self.assertIs(datos.get("sin_confirmar"), True)
            self.assertEqual(datos.get("motivo"), "no_termino")
            self.assertEqual(tabla_entera(), antes, "la ficha no cambia con la base caída")
            codigo, datos = continuar_quitar()
            self.assertEqual((codigo, datos.get("estado")), (200, "quitada"))
            self.assertIsNotNone(fila(FICHA).get("quitada_el"))

    def test_U5b_devolver_deja_marcado_devolviendo_antes_de_tocar_la_ficha(self):
        def estados():
            return [r["estado"] for r in personas._quitar_registros("(ficha_id,eq,%d)" % FICHA)]
        with corrida():
            self.assertEqual(borrar()[0], 200)
            quitada = tabla_entera()
            self.assertEqual(estados(), ["quitada"])
            pg_prueba.caida_de_escrituras(True)
            try:
                codigo, datos = devolver()
            finally:
                pg_prueba.caida_de_escrituras(False)
            self.assertEqual((codigo, datos.get("sin_confirmar")), (502, True), datos)
            self.assertEqual(estados(), ["devolviendo"], "quedó apuntado que se estaba devolviendo")
            self.assertEqual(tabla_entera(), quitada, "la ficha no cambió")
            self.assertEqual(devolver()[0], 200)
            self.assertEqual(estados(), ["devuelta"])

    def test_U6_caida_en_la_union_responde_de_falla_y_continuar_la_termina(self):
        with corrida():
            pg_prueba.caida_de_escrituras(True)
            try:
                codigo, datos = unir()
            finally:
                pg_prueba.caida_de_escrituras(False)
            self.assertEqual(codigo, 502)
            self.assertIs(datos.get("sin_confirmar"), True)
            codigo, datos = continuar()
            self.assertEqual((codigo, datos.get("estado")), (200, "unida"))
            self.assertEqual(fila(OTRA).get("unida_a"), FICHA)


class TestCaches(unittest.TestCase):
    def test_U10_continuar_borrar_devolver_y_deshacer_tiran_las_caches(self):
        """La lista y las caras no se quedan con lo de antes de la escritura."""
        def tira(accion, estado):
            with mock.patch.object(personas, "invalidate_portal_personas") as lista, mock.patch.object(base, "invalidate_caras") as caras:
                codigo, datos = accion()
            self.assertEqual((codigo, datos.get("estado")), (200, estado), datos)
            self.assertTrue(lista.called, "no tiró la lista")
            self.assertTrue(caras.called, "no tiró las caras")
        with corrida():
            tira(borrar, "quitada")
            tira(devolver, "devuelta")
        with corrida():
            pg_prueba.caida_de_escrituras(True)
            try:
                self.assertEqual(unir()[0], 502)
            finally:
                pg_prueba.caida_de_escrituras(False)
            tira(continuar, "unida")
            tira(deshacer, "deshecha")

    def test_U11_devolver_no_dice_devuelta_si_la_ficha_no_quedo_como_estaba(self):
        with corrida():
            self.assertEqual(borrar()[0], 200)
            with mock.patch.object(base, "escribir_columnas_de_ficha", lambda cuerpo: None):
                codigo, datos = devolver()
            self.assertEqual(codigo, 502, datos)
            self.assertIs(datos.get("sin_confirmar"), True)


class TestAvisoDeLaUnion(unittest.TestCase):
    def test_U12_unir_desde_un_aviso_dice_que_paso_con_el_aviso(self):
        clave = "aviso-" + "d" * 40           # formato válido; en la bandeja no hay ninguno así
        with corrida():
            codigo, datos = pe.responder("unir", td.RUTA_UNIR, (str(FICHA),),
                                         json.dumps({"otra": OTRA, "clave": CLAVE, "aviso": clave}).encode(), QUIEN)
            self.assertEqual((codigo, datos.get("estado")), (200, "unida"), datos)
            aviso = datos.get("aviso") or {}
            self.assertEqual((aviso.get("clave"), aviso.get("marcado")), (clave, False), datos)


if __name__ == "__main__":
    unittest.main()
