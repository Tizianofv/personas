# -*- coding: utf-8 -*-
"""El saldo de crédito que Personas LEE sale de la vista de Caja `caja_credito_saldo`, no de la casilla `personas.credito`
(paso 2 de `disenos/credito-a-caja`, aprobado por Tiziano el 24-dic-2026). Contra Postgres de verdad (`pg_prueba`).

La vista de estas pruebas suma una tabla de movimientos propia (la forma que tendrá en el paso 4), con números DISTINTOS de
los de la casilla: así cada lectura dice de dónde sacó el suyo.

  V1  cada lectura da el número de la vista: ficha, lista (las dos), /credito, /creditos-vivos, buscar de Lucy, fichas, nombres,
      identidad y correo de Natalia, asegurar, buscar-texto, cambio de teléfono, unir y borrar.
  V2  la vista no está, no se puede leer por permiso o tarda más del tope: «no se sabe» (nunca 0 ni la casilla); las rutas
      de crédito dan 502; unir y borrar no se dejan y no escriben nada.
  V3  la conexión se muere a mitad de la lectura: es un fallo de lectura, no un saldo.
  V4  con la vista caída, lo que Natalia crea queda creado (la lectura no rompe la transacción); el tope no se queda puesto.
  V5  20 lecturas a la vez dan todas el mismo número.
  V6  fuera de la puerta, solo las escrituras nombran la tabla de fichas.
  V7  la pantalla enseña «no se sabe» (se ejecuta `dinero` de `pagina/personas.js` con el JavaScript de macOS).
"""
import ast
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import asistencias_sesiones  # noqa: E402
import base  # noqa: E402
import pagos_caja  # noqa: E402
import personas  # noqa: E402
import personas_lectura  # noqa: E402
import personas_natalia as pn  # noqa: E402
import personas_servicio_rutas as rutas  # noqa: E402

E = '"%s"' % base.PG_ESQUEMA
NO = "no se sabe"
CLAVE = "clave-credito-0001"
#   id: (casilla, teléfono, unida_a)     movimientos                              saldo según la vista
FICHAS = {1: (111, "18090000001", None),   # 500 propios + 40 de la 4, unida a ella        540
          2: (0, "18090000002", None),     # 300                                            300
          3: (999, "18090000003", None),   # ninguno                                          0
          4: (50, "18090000004", 1),       # 40 (cuentan en la 1)                             0
          5: (0, "18090000005", None)}     # ninguno                                          0
MOVIMIENTOS = ((1, 500), (2, 300), (4, 40))
SALDOS = {1: 540, 2: 300, 3: 0, 4: 0, 5: 0}
VISTA = ("WITH RECURSIVE arbol(persona_id, ficha_id) AS ("
         " SELECT id, id FROM {E}.personas WHERE unida_a IS NULL"
         " UNION SELECT a.persona_id, p.id FROM {E}.personas p JOIN arbol a ON p.unida_a = a.ficha_id) "
         "SELECT a.persona_id::bigint AS persona_id, COALESCE(sum(m.monto), 0)::numeric {extra} AS saldo "
         "FROM arbol a LEFT JOIN {E}.mov_prueba m ON m.persona_id = a.ficha_id GROUP BY a.persona_id")


def sql(orden, *valores):
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
        cur.execute(orden.replace("{E}", E), valores or None)
        return cur.fetchall() if cur.description else None


def vista(extra=""):
    sql("DROP VIEW IF EXISTS {E}.caja_credito_saldo")
    sql("CREATE VIEW {E}.caja_credito_saldo AS " + VISTA.replace("{extra}", extra))


def sin_vista():
    sql("DROP VIEW {E}.caja_credito_saldo")


class _Base(unittest.TestCase):
    def setUp(self):
        if pg_prueba.url() is None:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        self.parche(mock.patch.dict(os.environ, {"DATABASE_URL": pg_prueba.url()}))
        pg_prueba.FichasPG().reiniciar([{"Id": i, "nombre": "Prueba %d" % i, "telefono": t, "credito": c, "unida_a": u,
                                         "email": "p%d@prueba.test" % i} for i, (c, t, u) in FICHAS.items()])
        pg_prueba.TablaPropiaPG("uniones_personas", "clave text, estado text, queda_id bigint, sobra_id bigint, plan text, "
                                "antes text, creada_por text, creada_en text", {}).reiniciar([])
        sql("CREATE TABLE {E}.mov_prueba (persona_id bigint, monto numeric)")
        for p, m in MOVIMIENTOS:
            sql("INSERT INTO {E}.mov_prueba VALUES (%s, %s)", p, m)
        vista()
        base._pg_cortar_conexion()
        base._pg_meta["columnas"] = None
        personas._union_tirar_caches()
        self.addCleanup(personas._union_tirar_caches)
        self.addCleanup(base._pg_cortar_conexion)
        self.parche(mock.patch.object(asistencias_sesiones, "leer_todas", return_value=[]))
        self.parche(mock.patch.object(asistencias_sesiones, "leer_de_persona", return_value=[]))
        for nombre, valor in (("_borrar_reservas", ([], [])), ("_visitas_de_ficha", 0), ("_borrar_mensajes", 0),
                              ("_borrar_envios_vivos_de", []), ("_permiso_de_la_ficha_sin_levantar", {"sabido": True, "permiso": "si"}),
                              ("_contar_conversaciones", 0), ("anotaciones_de_la_ficha", None)):
            self.parche(mock.patch.object(personas, nombre, return_value=valor))
        self.parche(mock.patch.object(pagos_caja, "leer", return_value=[]))
        self.parche(mock.patch.object(personas, "_reservas_de_telefonos", side_effect=lambda ts: dict.fromkeys(ts, 0)))

    def parche(self, p):
        p.start()
        self.addCleanup(p.stop)

    # ── cada lectura, por el camino de producción: {Id: credito} ──
    def lecturas(self):
        s = base
        salida = {}
        salida["tabla"] = {f["Id"]: f["credito"] for f in personas._anotaciones_leer_tabla(base.T_PERSONAS)}
        salida["lista"] = {f["Id"]: f["credito"] for f in personas._portal_leer_todas()}
        salida["lista_estricta"] = {f["Id"]: f["credito"] for f in personas._portal_leer_todas_estricta()}
        personas._union_tirar_caches()
        salida["pantalla_lista"] = {f["Id"]: f["credito"] for f in personas.portal_personas_pagina("", "asc", 0, 50)["filas"]}
        salida["ficha"] = {}
        for i in (1, 2, 3, 5):
            grupos = personas.portal_persona_ficha(i)["grupos"]
            salida["ficha"][i] = [c["valor"] for g in grupos for c in g["campos"] if c["llave"] == "credito"][0]
        salida["fichas"] = {f["Id"]: f["credito"] for f in personas_lectura.fichas(s, {})[1]}
        salida["nombres"] = {f["id"]: f.get("credito") for f in rutas.nombres_por_id(s, {"ids": [1, 2, 3, 5]})[1]["personas"]}
        salida["buscar"] = {f["Id"]: f["credito"] for f in rutas.buscar_para_lucy(s, {"q": "Prueba", "limite": 20})[1]["personas"]}
        tels = [t for _, t, u in FICHAS.values() if u is None]
        r = pn.leer_identidades({"identidades": tels})
        self.assertEqual(r[0], 200, r)
        salida["identidad"] = {f["Id"]: f["credito"] for v in r[1]["resultados"].values() for f in v}
        salida["correo"] = {f["Id"]: f["credito"] for i in (1, 2, 3)
                            for f in pn.leer_correo({"correo": "p%d@prueba.test" % i})[1]["fichas"]}
        salida["correo_unidas"] = {f["Id"]: f["credito"]
                                   for f in pn.leer_correo({"correo": "p4@prueba.test", "unidas": True})[1]["unidas"]}
        salida["asegurar"] = {i: pn.asegurar({"identidad": FICHAS[i][1]})[1]["ficha"]["credito"] for i in (1, 2, 3)}
        salida["buscar_texto"] = {f["Id"]: f["credito"] for f in pn.buscar_texto({"q": "Prueba"})[1]["personas"]}
        return salida


class V1_Sale_de_la_vista(_Base):
    def test_cada_lectura(self):
        for nombre, dado in self.lecturas().items():
            self.assertTrue(dado, nombre)
            self.assertEqual(dado, {i: SALDOS[i] for i in dado}, nombre)

    def test_las_rutas_de_credito(self):
        self.assertEqual(rutas.credito(base, {"telefono": "8090000001"}), (200, {"credito": 540.0, "persona_id": 1}))
        self.assertEqual(rutas.credito(base, {"telefono": "8090000003"}), (200, {"credito": 0.0, "persona_id": 3}))
        codigo, datos = rutas.creditos_vivos(base, {})
        self.assertEqual((codigo, [(f["Id"], f["credito"]) for f in datos["fichas"]]), (200, [(1, 540), (2, 300)]))
        self.assertEqual(personas.fichas_con_credito_vivo(), datos["fichas"])
        self.assertTrue(personas.hay_creditos_vivos())
        self.assertEqual(personas.credito_de_cliente("809-000-0002"), (300.0, 2))

    def test_cambio_de_telefono_union_y_borrado(self):
        fila = personas._union_leer_ficha(2, ["telefono", "credito"])
        self.assertEqual(personas.medir_atado_al_telefono("18090000002", fila)["credito"], 300)
        codigo, datos = personas.revisar_union(3, 2)                 # casillas 999 y 0; la vista: 0 y 300
        self.assertEqual((codigo, datos["unible"], datos["queda"]["id"], datos["por_que_queda"]), (200, True, 2, "credito"))
        codigo, datos = personas.revisar_union(1, 2)
        self.assertEqual((datos["unible"], [m["motivo"] for m in datos["motivos"]]), (False, ["credito_en_las_dos"]))
        paradas = personas.revisar_borrado(2)[1]["paradas"]
        self.assertEqual([(p["motivo"], p["texto"]) for p in paradas], [("credito_a_favor", "Tiene RD$ 300.00 a su favor.")])
        self.assertEqual(personas.revisar_borrado(3)[1]["puede"], True)          # casilla 999, saldo 0

    def test_lo_que_natalia_escribe_sigue_en_la_casilla(self):
        codigo, datos = pn.credito({"id": 2, "credito": 75, "antes": 0})
        self.assertEqual((codigo, datos["guardado"], datos["credito"]), (200, True, 75))
        self.assertEqual(float(sql("SELECT credito FROM {E}.personas WHERE id = 2")[0][0]), 75)


class V2_No_se_sabe(_Base):
    def no_se_sabe(self):
        for nombre, dado in self.lecturas().items():
            self.assertTrue(dado, nombre)
            self.assertEqual(set(dado.values()), {NO}, nombre)
        self.assertEqual(rutas.credito(base, {"telefono": "8090000001"})[0], 502)
        self.assertEqual(rutas.creditos_vivos(base, {})[0], 502)
        with self.assertRaises(ValueError):
            personas.credito_de_cliente("8090000001")
        fila = personas._union_leer_ficha(2, ["telefono", "credito"])
        self.assertIsNone(personas.medir_atado_al_telefono("18090000002", fila)["credito"])
        codigo, datos = personas.revisar_union(3, 5)
        self.assertEqual((datos["unible"], [m["motivo"] for m in datos["motivos"]]), (False, ["credito_ilegible"]))
        borrado = personas.revisar_borrado(3)[1]
        self.assertEqual((borrado["puede"], [p["texto"] for p in borrado["paradas"]]),
                         (False, ["No se pudo medir: crédito. Inténtalo otra vez."]))
        antes = sql("SELECT * FROM {E}.personas ORDER BY id")
        self.assertEqual(personas.unir_fichas(3, 5, {}, CLAVE, "Prueba")[0], 409)
        with mock.patch.object(personas, "no_son_la_misma", return_value=False):
            self.assertNotEqual(personas._union_sola_decidir({"clave": None}, 3, 5, "correo", False)["estado"], "unida")
        with mock.patch.object(base, "T_PERSONAS_QUITADAS", "quitadas-de-prueba"), \
                mock.patch.object(personas, "_quitar_registros", return_value=[]):
            codigo, datos = personas.quitar_ficha(3, CLAVE, "Prueba")
        self.assertEqual((codigo, datos["motivo"]), (409, "paradas"))
        self.assertEqual(sql("SELECT * FROM {E}.personas ORDER BY id"), antes)
        self.assertEqual(sql("SELECT count(*) FROM {E}.uniones_personas"), [(0,)])

    def test_la_vista_no_esta(self):
        sin_vista()
        self.no_se_sabe()

    def test_sin_permiso_sobre_la_vista(self):
        sql("DROP ROLE IF EXISTS sin_vista")
        sql("CREATE ROLE sin_vista LOGIN")
        self.addCleanup(sql, "DROP ROLE sin_vista")
        self.addCleanup(sql, "DROP OWNED BY sin_vista")
        sql("GRANT USAGE ON SCHEMA {E} TO sin_vista")
        sql("GRANT SELECT, INSERT, UPDATE ON {E}.personas, {E}.uniones_personas TO sin_vista")
        url = pg_prueba.url().replace("//postgres@", "//sin_vista@")
        self.assertNotEqual(url, pg_prueba.url())
        with mock.patch.dict(os.environ, {"DATABASE_URL": url}):
            base._pg_cortar_conexion()
            self.no_se_sabe()
            base._pg_cortar_conexion()

    def test_la_vista_tarda_mas_que_el_tope(self):
        vista("+ length(pg_sleep(1)::text)")
        with mock.patch.object(base, "CREDITO_TOPE_MS", 150):
            t = time.time()
            self.assertEqual(rutas.credito(base, {"telefono": "8090000001"})[0], 502)
            self.assertEqual(personas._union_leer_ficha(1, ["credito"])["credito"], NO)
            self.assertEqual(pn.leer_identidades({"identidades": ["18090000001"]})[1]["resultados"]["18090000001"][0]["credito"], NO)
            self.assertLess(time.time() - t, 3)


class V3_Cortada(_Base):
    def test_la_conexion_muere_leyendo_el_saldo(self):
        vista("+ (CASE WHEN pg_terminate_backend(pg_backend_pid()) THEN 0 ELSE 0 END)")
        with self.assertRaises(base.ErrorDeLecturaPg):
            personas._union_leer_ficha(1, ["credito"])
        self.assertEqual(rutas.credito(base, {"telefono": "8090000001"})[0], 502)
        self.assertEqual(rutas.creditos_vivos(base, {})[0], 502)
        self.assertEqual(pn.leer_identidades({"identidades": ["18090000001"]})[0], 503)
        self.assertEqual(pn.asegurar({"identidad": "18090000077"})[0], 503)
        self.assertEqual(sql("SELECT count(*) FROM {E}.personas"), [(5,)])


class V4_La_transaccion_de_quien_llama(_Base):
    def test_asegurar_con_la_vista_caida_deja_la_ficha_creada(self):
        sin_vista()
        codigo, datos = pn.asegurar({"identidad": "18090000077"})
        self.assertEqual((codigo, datos["accion"], datos["ficha"]["credito"]), (200, "creada", NO))
        self.assertEqual(sql("SELECT count(*) FROM {E}.personas WHERE telefono = '18090000077'"), [(1,)])

    def test_asegurar_con_la_vista_bien_la_ficha_nueva_sale_en_cero(self):
        codigo, datos = pn.asegurar({"identidad": "18090000077"})
        self.assertEqual((codigo, datos["accion"], datos["ficha"]["credito"]), (200, "creada", 0))

    def test_el_tope_no_se_queda_puesto(self):
        personas._union_leer_ficha(1, ["credito"])
        with base._pg_conexion().cursor() as cur:
            cur.execute("SHOW statement_timeout")
            self.assertEqual(cur.fetchone(), ("0",))
        con = pn._conectar()
        self.addCleanup(con.close)
        with con.cursor() as cur:                       # la lectura como primera orden: no cierra la transacción de quien llama
            pn._filas(cur, ["id", "credito"], __import__("psycopg").sql.SQL("ORDER BY id"), ())
            self.assertEqual(con.info.transaction_status.name, "INTRANS")
            con.rollback()
            cur.execute("SET statement_timeout = '7s'")
            pn._filas(cur, ["id", "credito"], __import__("psycopg").sql.SQL("ORDER BY id"), ())
            cur.execute("SHOW statement_timeout")
            self.assertEqual(cur.fetchone(), ("7s",))


class V5_A_la_vez(_Base):
    def test_20_lecturas(self):
        salidas = []
        hilos = [threading.Thread(target=lambda: salidas.append(rutas.credito(base, {"telefono": "8090000001"}))) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(60)
        self.assertEqual(salidas, [(200, {"credito": 540.0, "persona_id": 1})] * 20)


class V6_Una_sola_puerta(unittest.TestCase):
    def test_solo_estas_funciones_nombran_la_tabla_de_fichas(self):
        """Sacadas del código de verdad: una lectura nueva que arme su propio SELECT sobre `personas` sale aquí en rojo."""
        usan = set()
        for ruta in sorted(RAIZ.glob("*.py")):
            arbol = ast.parse(ruta.read_text(encoding="utf-8"))
            for f in [n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef)]:
                for n in ast.walk(f):
                    if getattr(n, "id", getattr(n, "attr", None)) == "PG_TABLA_PERSONAS":
                        usan.add("%s:%s" % (ruta.stem, f.name))
        self.assertEqual(usan, {
            "base:_fuente_de_personas", "base:_pg_columnas", "base:_pg_columnas_de", "base:leer_personas_pg", "base:_leer_tabla_pg",
            "base:escribir_columnas_de_ficha", "base:escribir_ficha_de_puerta",
            "personas_natalia:_columnas_visibles", "personas_natalia:_insertar", "personas_natalia:_actualizar",
            "personas_natalia:_saldo_de"})          # `_saldo_de`: la casilla que Natalia manda escribir (antes, después)


class V7_La_pantalla(unittest.TestCase):
    def test_dinero_ensena_no_se_sabe(self):
        js = (RAIZ / "pagina" / "personas.js").read_text(encoding="utf-8")
        desde = js.index("  var NO_SE_SABE")
        trozo = js[desde:js.index("\n  }\n", desde) + 4]
        programa = trozo + "JSON.stringify([dinero(%s), dinero(0), dinero(540), dinero(null)])" % json.dumps(base.CREDITO_NO_SE_SABE)
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", programa], capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(r.stdout), [NO, "", "RD$540", ""], r.stderr)


if __name__ == "__main__":
    unittest.main()
