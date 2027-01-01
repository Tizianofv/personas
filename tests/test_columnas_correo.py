# -*- coding: utf-8 -*-
"""Las columnas de correo de la ficha (E1 de `disenos/correos-de-clientes-flujo/CONSTRUIR.md`), contra Postgres de verdad (`pg_prueba`).

Columnas nuevas: empresa, cargo, rnc, direccion, web, idioma, recomendado_por, es_cliente (texto; es_cliente es «si», «no» o vacío).
Tabla nueva: datos_de_correo. La migración es tools/columnas_correo.sql (la corre la sala, una vez, antes de publicar).

  E1  la ficha del portal las lee: salen en el grupo «Contacto» con su valor, y no salen columnas del equipo.
  E2  el portal las edita (PATCH de la ficha, `editar_persona_portal`) y cambian solo la que se pidió.
  E3  es_cliente acepta «si», «no» y vacío; otra cosa es 422 y nada cambia.
  E4  la migración solo agrega: corre dos veces sin error, y no toca las filas.
  E5  la tabla datos_de_correo existe con sus columnas, tras la migración.
  E6  las fichas que ya existen quedan con las columnas vacías: nada cambia en sus lecturas de hoy.
  E7  la ficha de Natalia (`FICHA_EDITABLES`) no gana las columnas nuevas: su forma no cambia.
  E8  la unión y el borrado (`UNION_CLASES`, `PG_FICHA_DE_UNION`) tienen regla para las ocho, sin casilla sin clasificar.
"""
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas  # noqa: E402
import pg_prueba  # noqa: E402
import doble_nocodb  # noqa: E402,F401  (registra las tablas propias, la bandeja entre ellas)

# Filas de partida SIN google_id: `reiniciar` agrega a la tabla las columnas que traen las filas, y una columna que no es de
# producción (google_id) quedaría para la prueba que corre después (test_esquema_personas compara con producción).
FILAS = [
    dict(Id=1, nombre="Ana Prueba", telefono="8095550001", caras="", equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
]


class _Base(unittest.TestCase):
    def setUp(self):
        self._viejo = os.environ.get("DATABASE_URL")
        url = pg_prueba.url()
        if url is None:
            self.fail("sin Postgres de prueba: " + pg_prueba.motivo())
        os.environ["DATABASE_URL"] = url
        base._pg_hilo.conn = None
        pg_prueba.STORE.reiniciar([dict(f) for f in FILAS])
        base.estrenar_la_cuenta_de_escrituras()

    def tearDown(self):
        base._pg_cortar_conexion()
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def fila(self, pid):
        return base.leer_personas_pg("/api/v2/tables/%s/records/%d" % (base.T_PERSONAS, pid), {})

NUEVAS = ("empresa", "cargo", "rnc", "direccion", "web", "idioma", "recomendado_por", "es_cliente")
MIGRACION = RAIZ / "tools" / "columnas_correo.sql"
VALORES_1 = {"empresa": "Estudio Prueba SRL", "cargo": "Gerente", "rnc": "101000001", "direccion": "Calle Falsa 1",
             "web": "ejemplo.invalid", "idioma": "Español", "recomendado_por": "Persona de prueba", "es_cliente": "si"}


def _sql_de_la_migracion():
    return MIGRACION.read_text(encoding="utf-8")


class _BaseCorreo(_Base):
    def _ejecutar(self, sql, params=None):
        import psycopg
        with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else None

    def _columnas(self):
        rows = self._ejecutar("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = 'personas'",
                              (base.PG_ESQUEMA,))
        return {r[0] for r in rows}

    def _ficha(self, pid):
        codigo, datos = 200, personas.portal_persona_ficha(pid)
        return datos

    def _editar(self, pid, cambios):
        """El pedido que manda la ficha del portal: `cambios` y `base` (lo que la persona vio al abrir, como texto)."""
        fila = self.fila(pid)
        base_vista = {k: ("" if fila.get(k) is None else str(fila.get(k))) for k in cambios}
        return personas.editar_persona_portal(pid, {"id": pid, "cambios": cambios, "base": base_vista}, "prueba-e1")

    def _valores_de_contacto(self, datos):
        grupo = next(g for g in datos["grupos"] if g["titulo"] == "Contacto")
        return {c["llave"]: c.get("valor") for c in grupo["campos"]}


class TestLeerYEditar(_BaseCorreo):
    def setUp(self):
        super().setUp()
        pg_prueba.PROPIAS_POR_NOMBRE["bandeja_personas"].reemplazar([])      # E28b: un «no» en «Es cliente» se apunta en la bandeja

    def test_E1_la_ficha_las_muestra_en_contacto_con_su_valor(self):
        self._ejecutar('UPDATE "%s"."personas" SET ' % base.PG_ESQUEMA + ", ".join('%s = %%s' % c for c in NUEVAS) + " WHERE id = 1",
                       tuple(VALORES_1[c] for c in NUEVAS))
        contacto = self._valores_de_contacto(self._ficha(1))
        for c in NUEVAS:
            with self.subTest(columna=c):
                self.assertIn(c, contacto)
                self.assertEqual(contacto[c], VALORES_1[c])

    def test_E1b_ninguna_columna_del_equipo_sale_en_la_ficha(self):
        datos = self._ficha(1)
        llaves = {c["llave"] for g in datos["grupos"] for c in g["campos"]}
        self.assertFalse({k for k in llaves if k.startswith("equipo_")}, "la ficha del portal trae columnas del equipo")

    def test_E2_el_portal_las_edita_y_cambia_solo_la_pedida(self):
        antes = self.fila(1)
        codigo, datos = self._editar(1, {"empresa": "Nueva Empresa"})
        self.assertEqual(codigo, 200, datos)
        despues = self.fila(1)
        self.assertEqual(despues["empresa"], "Nueva Empresa")
        cambiadas = {k for k in set(antes) | set(despues) if antes.get(k) != despues.get(k)} - {"UpdatedAt"}
        self.assertEqual(cambiadas, {"empresa"})

    def test_E2b_cada_una_se_edita(self):
        for c in NUEVAS:
            with self.subTest(columna=c):
                valor = "si" if c == "es_cliente" else "valor-" + c
                codigo, datos = self._editar(1, {c: valor})
                self.assertEqual(codigo, 200, datos)
                self.assertEqual(self.fila(1)[c], valor)

    def test_E3_es_cliente_solo_si_no_o_vacio(self):
        for valor in ("si", "no", ""):
            with self.subTest(valor=valor):
                codigo, datos = self._editar(1, {"es_cliente": valor})
                self.assertEqual(codigo, 200, datos)
                self.assertIn(self.fila(1)["es_cliente"] or "", ("si", "no", ""))
        antes = self.fila(1)
        for malo in ("tal vez", "SI ", "1", "true"):
            with self.subTest(malo=malo):
                codigo, datos = self._editar(1, {"es_cliente": malo})
                self.assertEqual(codigo, 422, datos)          # lista cerrada: no es una opción válida (como Posible_proveedor)
                self.assertEqual(self.fila(1)["es_cliente"], antes["es_cliente"])


class TestMigracion(_BaseCorreo):
    def _quitar_las_nuevas(self):
        for c in NUEVAS:
            self._ejecutar('ALTER TABLE "%s"."personas" DROP COLUMN IF EXISTS %s' % (base.PG_ESQUEMA, c))
        self._ejecutar('DROP TABLE IF EXISTS "%s"."datos_de_correo"' % base.PG_ESQUEMA)

    def test_E4_la_migracion_agrega_y_corre_dos_veces(self):
        self._quitar_las_nuevas()
        self.assertFalse(set(NUEVAS) & self._columnas())
        antes = self._ejecutar('SELECT id, nombre, telefono FROM "%s"."personas" ORDER BY id' % base.PG_ESQUEMA)
        sql = _sql_de_la_migracion()
        self._ejecutar(sql)
        self.assertTrue(set(NUEVAS) <= self._columnas())
        self._ejecutar(sql)               # segunda vez: sin error
        self.assertTrue(set(NUEVAS) <= self._columnas())
        despues = self._ejecutar('SELECT id, nombre, telefono FROM "%s"."personas" ORDER BY id' % base.PG_ESQUEMA)
        self.assertEqual(antes, despues, "la migración tocó filas")

    def test_E5_datos_de_correo_existe_con_sus_columnas(self):
        self._quitar_las_nuevas()
        self._ejecutar(_sql_de_la_migracion())
        rows = self._ejecutar("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s "
                              "AND table_name = 'datos_de_correo'", (base.PG_ESQUEMA,))
        self.assertEqual(dict(rows), {"mensaje_id": "text", "ficha_id": "bigint", "fecha": "timestamp with time zone",
                                      "correo": "text", "datos": "jsonb", "creado_en": "timestamp with time zone"})
        pk = self._ejecutar("SELECT kcu.column_name FROM information_schema.table_constraints tc JOIN "
                            "information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name AND "
                            "tc.table_schema = kcu.table_schema WHERE tc.table_schema = %s AND tc.table_name = 'datos_de_correo' "
                            "AND tc.constraint_type = 'PRIMARY KEY'", (base.PG_ESQUEMA,))
        self.assertEqual(pk, [("mensaje_id",)])

    def test_E6_las_fichas_de_antes_quedan_vacias(self):
        fila = self.fila(1)
        for c in NUEVAS:
            self.assertIn(fila.get(c), (None, ""), c)


class TestContratos(unittest.TestCase):
    def test_E7_la_ficha_de_natalia_no_gana_las_nuevas(self):
        self.assertFalse(set(NUEVAS) & set(personas.FICHA_EDITABLES))
        self.assertTrue(set(NUEVAS) <= set(personas.PORTAL_EDITABLES))

    def test_E8_la_union_tiene_regla_para_las_ocho(self):
        for c in NUEVAS:
            self.assertIn(c, personas.UNION_CLASES)
            self.assertIn(c, base.PG_FICHA_DE_UNION)
        esquema = [{"title": c} for c in NUEVAS]
        _, sin, _ = personas.union_clasificar_columnas(esquema)
        self.assertEqual(sin, [])

    def test_E8b_las_nuevas_estan_en_la_ficha_del_portal_y_no_sin_clasificar(self):
        visibles = set(personas.PORTAL_COLUMNAS_VISIBLES)
        self.assertTrue(set(NUEVAS) <= visibles)
        self.assertEqual(personas.portal_columnas_sin_clasificar([{"title": c, "uidt": "SingleLineText"} for c in NUEVAS]), [])


if __name__ == "__main__":
    unittest.main()
