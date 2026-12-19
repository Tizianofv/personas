# -*- coding: utf-8 -*-
"""Las lecturas de `personas` por Postgres (P1 y P2 de `disenos/cerrar-nocodb`, 19-dic-2026). Contra Postgres de verdad.

Lo que se prueba:
  L1  Una fila por `Id` (`records/<Id>`) con `fields`: solo esas claves, con el nombre de NocoDB; un `Id` que no existe, o una fila
      marcada como borrada, es `ErrorDeNocodb(404)` («no existe»).
  L2  Sin `fields`: `Id`, `CreatedAt`, `UpdatedAt` y las columnas de dato; fuera las de respaldo, las de marcador y las de sistema.
  L3  Listas con `where` simple: `(campo,eq,valor)`, `(campo,gt,0)` y `~or` de `eq` (la forma de `leer_fichas`). Devuelven exactamente
      las filas que cumplen, ordenadas por `Id`.
  L4  `limit`/`offset` y `pageInfo` (`totalRows`, `isLastPage`): paginar de 2 en 2 junta todas las filas, una vez cada una.
  L5  Vacíos y nulos: `''` se queda `''`, `NULL` sale `None`; fechas como texto de NocoDB; `credito` entero cuando es entero.
  L6  Lo que no encaja levanta `ErrorDeLecturaPg` (campo que no existe, operador no soportado, `~and` con `~or`, parámetro ajeno).
  L7  Postgres caído: `ErrorDeLecturaPg`, nunca `ErrorDeNocodb(404)` («no pude leer» no es «no existe»).
  L8  Sin respaldo: una lectura de `personas` NO llega a `_nc_directo`; una lectura de otra tabla sí (no se tocan). Las funciones
      de Personas que leen la tabla pasan por la puerta (`leer_ficha_para_lucy`, `credito_de_cliente`, `fichas_con_credito_vivo`).
  L9  Los llamadores de `personas.py` que leen `personas` solo llaman a `nc()` (ninguno llama a `_nc_directo`).

Corre contra la base que dice `PERSONAS_PG_PRUEBA_URL` (una base de prueba que la prueba crea y reemplaza; nunca producción).
Si falta la variable, la prueba FALLA con el motivo: no se salta en silencio.
Lo que NO ve (declarado): las claves de enlace de NocoDB (`sesiones`, `pagos`, `proyectos`, `inscripciones`...), que llegan en P5.
"""
import ast
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import pg_prueba  # noqa: E402

ESQUEMA = base.PG_ESQUEMA
TABLA = base.PG_TABLA_PERSONAS
TABLA_T = base.T_PERSONAS
RUTA = "/api/v2/tables/%s/records" % TABLA_T

# Las columnas de `personas` en producción (lectura de esquema del 19-dic-2026, nombres y tipos, sin filas).
DDL_COLUMNAS = """
 nombre text, telefono varchar, instagram text, instrumento text, genero text, notas text,
 telefono_cife7czysaem43m_backup_mgbs1l text, genero_cq8ou0irs4izrrq_backup_eo59jb text, notas_cuh6r1zrvrtr2wx_backup_rp6alj text,
 "Cumpleanos" text, email varchar, _nc_ph_cwsa6s8mnbjc0sf text, instrumento_cpmkn2yel9z0tr6_backup_f3k27j text, nombre_whatsapp text,
 _nc_ph_cm9wkb2jl3hm4c5 text, "Maestro_id" bigint, "Agendo" text, "Resumen" text, "Tono" text, "Clave" text,
 "Comportamiento_reserva" text, "Preferencias_operativas" text, "Sensibilidad_precio" text, "Riesgo_noshow" text, "Consumo" text,
 "Visitas" bigint, "Ultima_visita" date, "Monto_tipico" text, "Forma_pago" text, "Sala_preferida" text, "Fuentes" text,
 "Cumpleanos_ca17mkpi82kc5er_backup_miwv1b" date, credito numeric, bsuid text, caras text, telefono_2 varchar, email_2 varchar,
 unida_a bigint, "Posible_proveedor" text, "Precio_referencia" numeric, quitada_el text, equipo_miembro boolean,
 equipo_perfiles text, equipo_chat text, equipo_activo boolean, igsid text
"""
DDL = ("CREATE SCHEMA %s; CREATE TABLE %s.%s (id serial PRIMARY KEY, created_at timestamp, updated_at timestamp, "
       "created_by varchar, updated_by varchar, nc_order numeric, __nc_deleted boolean, nc_row_meta jsonb, %s);"
       % (ESQUEMA, ESQUEMA, TABLA, DDL_COLUMNAS))

# Filas de prueba. Ningún dato real: nombres y números inventados.
FILAS = [
    # id, datos
    dict(nombre="Ana Prueba", telefono="8095550001", credito=0, bsuid="BS-A", notas="", email=None, Visitas=3, quitada_el=None, unida_a=None),
    dict(nombre="Beto Prueba", telefono="8095550002", credito=25.5, bsuid="BS-B", notas=None, email="b@prueba.test", Visitas=0, quitada_el=None, unida_a=None),
    dict(nombre="Cari Prueba", telefono="8095550003", credito=120, bsuid="BS-C", notas="x", email="", Visitas=7, quitada_el=None, unida_a=None),
    dict(nombre="Dani Prueba", telefono="8095550002", credito=0, bsuid=None, notas=None, email=None, Visitas=1, quitada_el=None, unida_a=2),
    dict(nombre="Eli Prueba", telefono="8095550005", credito=4, bsuid="BS-E", notas=None, email=None, Visitas=2, quitada_el=None, unida_a=None),
    dict(nombre="Fede Prueba", telefono="8095550006", credito=0, bsuid="BS-F", notas=None, email=None, Visitas=0, quitada_el="2026-12-01", unida_a=None),
    dict(nombre="Gina Prueba", telefono="8095550007", credito=0, bsuid="BS-G", notas=None, email=None, Visitas=5, quitada_el=None, unida_a=None),
]
BORRADA_ID = 8   # fila con __nc_deleted = true: no existe para la lectura


def _url_prueba():
    """El Postgres de prueba de la corrida (`pg_prueba`). Sin Postgres, la clase queda SALTADA con su motivo, nunca en verde."""
    url = pg_prueba.url()
    if not url:
        raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
    return url


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        cls.url = _url_prueba()
        with psycopg.connect(cls.url, autocommit=True) as c:
            c.execute("DROP SCHEMA IF EXISTS %s CASCADE" % ESQUEMA)
            c.execute(DDL)
            for f in FILAS:
                c.execute("INSERT INTO %s.%s (nombre, telefono, credito, bsuid, notas, email, \"Visitas\", quitada_el, unida_a, "
                          "telefono_2, \"Ultima_visita\", created_at, updated_at, created_by, updated_by, __nc_deleted, "
                          "telefono_cife7czysaem43m_backup_mgbs1l) VALUES (%%s,%%s,%%s,%%s,%%s,%%s,%%s,%%s,%%s,NULL,"
                          "'2026-11-30',timestamp '2026-12-01 10:00:00',timestamp '2026-12-02 11:30:00','pa','pa',false,'viejo')"
                          % (ESQUEMA, TABLA),
                          (f["nombre"], f["telefono"], f["credito"], f["bsuid"], f["notas"], f["email"], f["Visitas"],
                           f["quitada_el"], f["unida_a"]))
            c.execute("INSERT INTO %s.%s (nombre, telefono, __nc_deleted, created_at, updated_at) "
                      "VALUES ('Borrada Prueba', '8095550009', true, now(), now())" % (ESQUEMA, TABLA))
        cls.ids_vivas = None

    @classmethod
    def tearDownClass(cls):
        import psycopg
        with psycopg.connect(cls.url, autocommit=True) as c:
            c.execute("DROP SCHEMA IF EXISTS %s CASCADE" % ESQUEMA)
        pg_prueba.STORE.olvidar()     # el esquema se borró: la próxima prueba que use la tabla la vuelve a crear

    def setUp(self):
        self._viejo = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = self.url
        base._pg_hilo.conn = None
        base._pg_meta["columnas"] = None

    def tearDown(self):
        base._pg_cortar_conexion()
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def ids_de(self, lista):
        return sorted(f["Id"] for f in lista)


class TestLecturaPorId(_Base):
    def test_L1_una_fila_con_fields_solo_esas_claves(self):
        fila = base.leer_personas_pg("%s/1" % RUTA, {"fields": "Id,telefono,credito"})
        self.assertEqual(sorted(fila), ["Id", "credito", "telefono"])
        self.assertEqual(fila["Id"], 1)
        self.assertEqual(fila["telefono"], "8095550001")
        self.assertEqual(fila["credito"], 0)

    def test_L1_id_que_no_existe_es_404(self):
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.leer_personas_pg("%s/999" % RUTA, {"fields": "Id"})
        self.assertEqual(cm.exception.status, 404)

    def test_L1_fila_borrada_es_404(self):
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.leer_personas_pg("%s/%d" % (RUTA, BORRADA_ID), {"fields": "Id"})
        self.assertEqual(cm.exception.status, 404)

    def test_L2_sin_fields_trae_sistema_y_datos_sin_respaldo(self):
        fila = base.leer_personas_pg("%s/2" % RUTA, {})
        for clave in ("Id", "CreatedAt", "UpdatedAt", "nombre", "telefono", "credito", "Ultima_visita", "Visitas"):
            self.assertIn(clave, fila)
        for prohibida in ("__nc_deleted", "nc_order", "nc_row_meta", "created_by", "updated_by",
                          "telefono_cife7czysaem43m_backup_mgbs1l", "_nc_ph_cwsa6s8mnbjc0sf", "id", "created_at"):
            self.assertNotIn(prohibida, fila)

    def test_L5_fechas_como_texto_de_nocodb(self):
        fila = base.leer_personas_pg("%s/2" % RUTA, {"fields": "Id,CreatedAt,UpdatedAt,Ultima_visita"})
        self.assertEqual(fila["CreatedAt"], "2026-12-01 10:00:00+00:00")
        self.assertEqual(fila["UpdatedAt"], "2026-12-02 11:30:00+00:00")
        self.assertEqual(fila["Ultima_visita"], "2026-11-30")

    def test_L5_vacio_se_queda_vacio_y_nulo_sale_none(self):
        self.assertEqual(base.leer_personas_pg("%s/1" % RUTA, {"fields": "notas"})["notas"], "")
        self.assertIsNone(base.leer_personas_pg("%s/2" % RUTA, {"fields": "notas"})["notas"])

    def test_L5_credito_entero_cuando_es_entero_y_decimal_si_no(self):
        self.assertEqual(base.leer_personas_pg("%s/3" % RUTA, {"fields": "credito"})["credito"], 120)
        self.assertIsInstance(base.leer_personas_pg("%s/3" % RUTA, {"fields": "credito"})["credito"], int)
        self.assertEqual(base.leer_personas_pg("%s/2" % RUTA, {"fields": "credito"})["credito"], 25.5)


class TestListas(_Base):
    def test_L3_eq_sobre_telefono_devuelve_las_filas_que_cumplen(self):
        r = base.leer_personas_pg(RUTA, {"where": "(telefono,eq,8095550002)", "fields": "Id,credito"})
        self.assertEqual(self.ids_de(r["list"]), [2, 4])

    def test_L3_gt_sobre_credito_numerico(self):
        r = base.leer_personas_pg(RUTA, {"where": "(credito,gt,0)", "fields": "Id"})
        self.assertEqual(self.ids_de(r["list"]), [2, 3, 5])

    def test_L3_or_de_eq_como_leer_fichas(self):
        r = base.leer_personas_pg(RUTA, {"where": "(bsuid,eq,BS-A)~or(bsuid,eq,BS-E)", "fields": "Id,telefono,bsuid"})
        self.assertEqual(self.ids_de(r["list"]), [1, 5])

    def test_L3_orden_por_id_y_sin_filas_borradas(self):
        r = base.leer_personas_pg(RUTA, {"limit": 100, "fields": "Id"})
        self.assertEqual([f["Id"] for f in r["list"]], [1, 2, 3, 4, 5, 6, 7])

    def test_L4_pageInfo_y_paginas_juntan_todo_una_vez(self):
        juntas, desde = [], 0
        while True:
            r = base.leer_personas_pg(RUTA, {"limit": 2, "offset": desde, "fields": "Id"})
            juntas.extend(r["list"])
            info = r["pageInfo"]
            self.assertEqual(info["totalRows"], 7)
            if info["isLastPage"]:
                break
            desde += 2
        self.assertEqual([f["Id"] for f in juntas], [1, 2, 3, 4, 5, 6, 7])
        primera = base.leer_personas_pg(RUTA, {"limit": 1, "fields": "Id"})
        self.assertEqual(primera["pageInfo"]["totalRows"], 7)
        self.assertFalse(primera["pageInfo"]["isLastPage"])

    def test_L4_sin_limit_pide_25_como_nocodb(self):
        r = base.leer_personas_pg(RUTA, {"fields": "Id"})
        self.assertEqual(r["pageInfo"]["pageSize"], 25)
        self.assertEqual(r["pageInfo"]["page"], 1)
        self.assertEqual(len(r["list"]), 7)

    def test_L4_cuenta_con_where(self):
        r = base.leer_personas_pg(RUTA, {"where": "(credito,gt,0)", "limit": 1, "fields": "Id"})
        self.assertEqual(r["pageInfo"]["totalRows"], 3)

    def test_L4_lista_sin_filas_da_pageInfo_completo(self):
        r = base.leer_personas_pg(RUTA, {"where": "(telefono,eq,0000)", "fields": "Id"})
        self.assertEqual(r["list"], [])
        self.assertEqual(r["pageInfo"]["totalRows"], 0)
        self.assertTrue(r["pageInfo"]["isLastPage"])


class TestErroresYRuta(_Base):
    def test_L6_campo_que_no_existe_levanta(self):
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.leer_personas_pg(RUTA, {"fields": "columna_que_no_existe"})

    def test_L6_columna_de_respaldo_no_se_pide(self):
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.leer_personas_pg(RUTA, {"fields": "telefono_cife7czysaem43m_backup_mgbs1l"})

    def test_L6_operador_no_soportado_levanta(self):
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.leer_personas_pg(RUTA, {"where": "(nombre,like,%Ana%)"})

    def test_L6_mezcla_de_and_y_or_levanta(self):
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.leer_personas_pg(RUTA, {"where": "(Id,eq,1)~and(Id,eq,2)~or(Id,eq,3)"})

    def test_L6_parametro_ajeno_levanta(self):
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.leer_personas_pg(RUTA, {"sort": "Id"})

    def test_L6_valor_con_inyeccion_no_pasa_del_parametro(self):
        r = base.leer_personas_pg(RUTA, {"where": "(nombre,eq,x' OR '1'='1)", "fields": "Id"})
        self.assertEqual(r["list"], [])

    def test_L7_postgres_caido_no_es_404(self):
        os.environ["DATABASE_URL"] = "postgresql://nadie@127.0.0.1:1/no_existe?connect_timeout=2"
        base._pg_hilo.conn = None
        base._pg_meta["columnas"] = None
        with self.assertRaises(base.ErrorDeLecturaPg) as cm:
            base.leer_personas_pg("%s/1" % RUTA, {"fields": "Id"})
        self.assertNotIsInstance(cm.exception, base.ErrorDeNocodb)

    def test_L7_sin_database_url_levanta_sin_respaldo(self):
        os.environ.pop("DATABASE_URL", None)
        base._pg_hilo.conn = None
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.leer_personas_pg("%s/1" % RUTA, {"fields": "Id"})


class TestRutaSinRespaldo(_Base):
    def test_L8_lectura_de_personas_no_llega_a_nocodb(self):
        viejo = base._nc_directo
        llamadas = []

        def espia(method, path, body=None, query=None):
            llamadas.append((method, path))
            raise AssertionError("una lectura de personas llegó a NocoDB: %s %s" % (method, path))
        base._nc_directo = espia
        try:
            base.nc("GET", RUTA, query={"limit": 1, "fields": "Id"})
            base.nc("GET", "%s/1" % RUTA, query={"fields": "Id"})
            base.nc_list_all(TABLA_T, {"where": "(telefono,eq,8095550001)", "fields": "Id"})
        finally:
            base._nc_directo = viejo
        self.assertEqual(llamadas, [])

    def test_L8_lectura_de_otra_tabla_sigue_a_nocodb(self):
        viejo = base._nc_directo
        visto = []

        def doble(method, path, body=None, query=None):
            visto.append((method, path))
            return {"list": [], "pageInfo": {"isLastPage": True, "totalRows": 0}}
        base._nc_directo = doble
        try:
            base.nc("GET", "/api/v2/tables/%s/records" % base.T_BANDEJA_PERSONAS, query={"limit": 1})
        finally:
            base._nc_directo = viejo
        self.assertEqual(visto, [("GET", "/api/v2/tables/%s/records" % base.T_BANDEJA_PERSONAS)])

    def test_L8_escritura_a_personas_sigue_a_nocodb(self):
        viejo = base._nc_directo
        visto = []

        def doble(method, path, body=None, query=None):
            visto.append(method)
            return {}
        base._nc_directo = doble
        try:
            base.nc("PATCH", RUTA, body=[{"Id": 1, "caras": "x"}])
        finally:
            base._nc_directo = viejo
        self.assertEqual(visto, ["PATCH"])

    def test_L8_funciones_de_personas_leen_por_la_puerta(self):
        import personas
        viejo = base._nc_directo

        def prohibido(method, path, body=None, query=None):
            raise AssertionError("personas.py leyó por NocoDB: %s %s" % (method, path))
        base._nc_directo = prohibido
        try:
            self.assertEqual(personas.leer_ficha_para_lucy(1)["Id"], 1)
            self.assertIsNone(personas.leer_ficha_para_lucy(999))
            self.assertTrue(personas.hay_creditos_vivos())
            self.assertEqual(sorted(f["Id"] for f in personas.fichas_con_credito_vivo()), [2, 3, 5])
        finally:
            base._nc_directo = viejo

    def test_L9_ningun_llamador_de_personas_py_usa_nc_directo(self):
        """Los sitios que leen `personas` pasan por `nc()` (la puerta). Solo `nc()` llama a `_nc_directo`."""
        for archivo in ("base.py", "personas.py", "personas_equipo.py", "personas_lectura.py", "personas_servicio_rutas.py",
                        "personas_por_resolver.py", "personas_portal_escritura.py", "personas_entrada.py"):
            arbol = ast.parse((RAIZ / archivo).read_text(encoding="utf-8"))
            for nodo in ast.walk(arbol):
                if isinstance(nodo, ast.FunctionDef) and nodo.name != "nc":
                    for llamada in ast.walk(nodo):
                        if isinstance(llamada, ast.Call):
                            f = llamada.func
                            nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                            self.assertNotEqual(nombre, "_nc_directo", "%s:%s llama a _nc_directo (salta la puerta)" % (archivo, nodo.name))


if __name__ == "__main__":
    unittest.main()
