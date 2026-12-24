# -*- coding: utf-8 -*-
"""El esquema de `personas` que Personas lee (`esquema_personas.json`, en la raíz del repo) cuadra con la tabla de Postgres de prueba.

La tabla de prueba trae el DDL medido en producción el 19-dic-2026 (`pg_prueba.DDL_COLUMNAS`). Si el JSON y esa tabla no tienen las mismas
columnas propias, esta prueba sale roja y dice cuáles le faltan a la tabla o le sobran. Es un aviso: no detiene el programa.
Las columnas de enlace, de sistema, de respaldo y de marcador (`_nc_ph_`) no son propias: no se comparan.
`credito` sigue en la tabla hasta que Tiziano mande borrarla, pero el programa ya no la tiene como casilla: tampoco se compara.
"""
import os
import subprocess
import sys
import unittest

RAIZ_TESTS = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(RAIZ_TESTS)
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)
if RAIZ_TESTS not in sys.path:
    sys.path.insert(0, RAIZ_TESTS)

import base  # noqa: E402
import pg_prueba  # noqa: E402

# Tipos de NocoDB que no son un dato de la fila (enlaces, sistema, metadatos): no van a la comparación.
NO_DATO = frozenset({"ID", "CreatedTime", "LastModifiedTime", "CreatedBy", "LastModifiedBy", "Links", "LinkToAnotherRecord",
                     "Meta", "Order", "Deleted", "Formula", "Lookup", "Rollup"})


class EsquemaPersonas(unittest.TestCase):
    def test_el_archivo_tiene_las_57_columnas_y_titulos_unicos(self):
        titulos = [c["title"] for c in base._ESQUEMA_PERSONAS]
        self.assertEqual(len(titulos), 57)
        self.assertEqual(len(set(titulos)), len(titulos), "títulos repetidos en el esquema")

    def test_cada_tipo_es_de_nocodb_conocido_o_de_no_dato(self):
        tipos = {c["uidt"] for c in base._ESQUEMA_PERSONAS}
        self.assertEqual(tipos - NO_DATO, {"Checkbox", "Date", "Decimal", "Email", "Number", "LongText", "MultiSelect",
                                          "PhoneNumber", "SingleLineText", "SingleSelect"})

    def test_las_listas_cerradas_traen_sus_opciones_y_solo_ellas(self):
        con_opciones = [c["title"] for c in base._ESQUEMA_PERSONAS if "options" in c]
        self.assertEqual(sorted(con_opciones), sorted(["Agendo", "Posible_proveedor", "Riesgo_noshow", "equipo_perfiles",
                                                        "genero", "instrumento"]))
        for c in base._ESQUEMA_PERSONAS:
            self.assertEqual("options" in c, c["uidt"] in ("SingleSelect", "MultiSelect"), c["title"])

    def test_la_forma_de_siempre_con_opciones_en_colOptions(self):
        todas = base._opciones_select(base.T_PERSONAS, None, columnas=base.TODAS_LAS_COLUMNAS)
        self.assertEqual(len(todas), 57)
        por_titulo = {c["title"]: c for c in todas}
        self.assertEqual(por_titulo["genero"]["colOptions"]["options"][0], {"title": "Bachata"})
        self.assertNotIn("colOptions", por_titulo["telefono"])
        self.assertEqual(base._opciones_select(base.T_PERSONAS, "instrumento")[:2], ["Cantante", "Bajo"])
        self.assertEqual(base._opciones_select(base.T_PERSONAS, "no_existe"), [])
        sel = base._opciones_select(base.T_PERSONAS, None, columnas=["telefono", "columna_que_no_existe"])
        self.assertEqual(sel["telefono"]["uidt"], "PhoneNumber")
        self.assertIsNone(sel["columna_que_no_existe"])

    def test_solo_la_tabla_personas_tiene_esquema(self):
        with self.assertRaises(ValueError):
            base._opciones_select(base.T_PERSONAS_QUITADAS, None, columnas=base.TODAS_LAS_COLUMNAS)

    def test_no_pregunta_el_esquema_a_nocodb(self):
        llamadas = []
        original = base.nc
        base.nc = lambda *a, **k: llamadas.append(a) or {}
        try:
            base._opciones_select(base.T_PERSONAS, None, columnas=base.TODAS_LAS_COLUMNAS)
        finally:
            base.nc = original
        self.assertEqual(llamadas, [])

    def test_los_ids_de_las_tablas_propias_no_salen_de_variables(self):
        nombres = ("BANDEJA_PERSONAS", "UNIONES_PERSONAS", "PERSONAS_QUITADAS", "PERSONAS_ANOTACIONES", "MERCADEO_ENVIOS")
        for valor in ("otra-tabla", ""):
            entorno = dict(os.environ, **{"NOCODB_T_" + n: valor for n in nombres})
            r = subprocess.run([sys.executable, "-B", "-c",
                                "import sys; sys.path.insert(0, '.'); import base; print(base.T_BANDEJA_PERSONAS, "
                                "base.T_UNIONES_PERSONAS, base.T_PERSONAS_QUITADAS, base.T_PERSONAS_ANOTACIONES, "
                                "hasattr(base, 'T_MERCADEO_ENVIOS'))"], cwd=RAIZ, env=entorno, capture_output=True, text=True)
            self.assertEqual(r.stdout.split(), ["m7nvyimvxky528o", "mpsc4pvux3tz2jb", "mmq4jcvsoluyeiz", "mvwveewawqnzjb6",
                                                "False"], r.stderr)

    def test_las_columnas_propias_son_las_de_la_tabla_de_postgres(self):
        url = pg_prueba.url()
        if not url:
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        with pg_prueba.STORE._candado:
            pg_prueba.STORE._asegurar()  # la tabla de prueba con el DDL medido en producción (si no está lista, la crea como cualquier lectura)
        con = pg_prueba._conexion(url)
        try:
            with con.cursor() as cur:
                cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
                            (base.PG_ESQUEMA, base.PG_TABLA_PERSONAS))
                en_pg = {r[0] for r in cur.fetchall()}
        finally:
            con.close()
        propias_pg = {c for c in en_pg if not base._pg_sale_fuera(c) and c not in ("id", "created_at", "updated_at")}  # Id y fechas: CreatedAt/UpdatedAt del esquema
        propias_json = {c["column_name"] for c in base._ESQUEMA_PERSONAS
                        if c["uidt"] not in NO_DATO and not c.get("system") and not base._pg_sale_fuera(c["column_name"])}
        self.assertEqual(sorted(propias_json - propias_pg), [], "el esquema trae columnas que la tabla no tiene")
        self.assertEqual(sorted(propias_pg - propias_json - {"credito"}), [], "la tabla tiene columnas que el esquema no trae")


if __name__ == "__main__":
    unittest.main()
