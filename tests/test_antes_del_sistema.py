# -*- coding: utf-8 -*-
"""Los datos de «antes del sistema» (la lista vieja `Maestro Clientes`) en la ficha, y los dos guiones que la pasan y la borran.

  J  cómo se juntan dos historias (`antes_del_sistema.juntar`), con las rarezas que hay de verdad (una fila escrita a mano).
  F  la ficha: la pantalla las enseña y no las escribe; las lecturas de los otros programas las entregan; unir suma y deshacer devuelve.
  P  `guiones/pasar_antes_del_sistema.py` contra un Postgres de verdad, como proceso aparte.
  B  `guiones/borrar_maestro_clientes.py`, igual.
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import antes_del_sistema as A  # noqa: E402
import base  # noqa: E402
import doble_nocodb  # noqa: E402
import personas  # noqa: E402
import personas_lectura  # noqa: E402
import personas_servicio_rutas  # noqa: E402
import pg_prueba  # noqa: E402
import test_ficha_union_pg as tu  # noqa: E402

PASAR = str(RAIZ / "guiones" / "pasar_antes_del_sistema.py")
BORRAR = str(RAIZ / "guiones" / "borrar_maestro_clientes.py")
E = base.PG_ESQUEMA
MANO = "2025: 01-ene, 02-feb(a); 2026: 03-mar"       # inventada, con la forma de la fila escrita a mano de la lista


class J_Juntar(unittest.TestCase):
    def test_J1_el_total_se_suma(self):
        self.assertEqual(A.juntar(A.TOTAL, ["1800", 2400, None, ""]), 4200)
        self.assertEqual(A.juntar(A.TOTAL, ["99999.0"]), 99999)
        self.assertIsNone(A.juntar(A.TOTAL, [None, ""]))
        with self.assertRaises(ValueError):
            A.juntar(A.TOTAL, ["mucho"])

    def test_J2_las_fechas_se_juntan_sin_repetir_y_lo_escrito_a_mano_se_conserva(self):
        r = A.juntar(A.FECHAS, ["2025-03-02, 2025-01-05", "2025-01-05, 2026-08-30", MANO])
        self.assertEqual(r, "2025-01-05, 2025-03-02, 2026-08-30 | " + MANO)
        self.assertEqual(A.juntar(A.FECHAS, [r]), r, "juntar lo ya juntado no cambia nada")
        self.assertEqual(A.juntar(A.FECHAS, [r, "2025-03-02"]), r)
        self.assertEqual(A.juntar(A.FECHAS, ["2025-13-40"]), "2025-13-40")

    def test_J3_los_servicios_se_juntan_sin_repetir_en_cualquier_orden(self):
        a, b = "Grabacion", "Ensayo + Grabacion"
        self.assertEqual(A.juntar(A.SERVICIOS, [a, b, a]), A.juntar(A.SERVICIOS, [b, a]))
        self.assertEqual(A.juntar(A.SERVICIOS, [a, b]), "Ensayo + Grabacion | Grabacion")
        self.assertIsNone(A.juntar(A.SERVICIOS, ["", None]))

    def test_J4_cabe_en(self):
        self.assertTrue(A.cabe_en(A.TOTAL, None, 1800))
        self.assertTrue(A.cabe_en(A.TOTAL, 1800, 4200))
        self.assertFalse(A.cabe_en(A.TOTAL, 4200, 1800))
        self.assertFalse(A.cabe_en(A.TOTAL, 1800, None))
        self.assertFalse(A.cabe_en(A.FECHAS, "2025-01-05, 2025-01-06", "2025-01-05"))
        self.assertFalse(A.cabe_en(A.SERVICIOS, "Otro", "Ensayo"))


def poner(c, pid, total, fechas, servicios):
    fila = next(x for x in c.doble.tablas[doble_nocodb.T_PERSONAS] if x["Id"] == pid)
    fila["antes_total_rd"], fila["antes_fechas_visita"], fila["antes_servicios"] = total, fechas, servicios


def tres(pid):
    f = tu.fila(pid)
    return tuple(f.get(k) for k in (A.TOTAL, A.FECHAS, A.SERVICIOS))


class F_Ficha(unittest.TestCase):
    def test_F1_la_pantalla_las_ensena_en_actividad_y_no_las_escribe(self):
        with tu.corrida() as c:
            poner(c, tu.FICHA, 4200, "2025-01-05", "Ensayo")
            personas.invalidate_portal_personas()
            ficha = personas.portal_persona_ficha(tu.FICHA)
            grupo = next(g for g in ficha["grupos"] if g["titulo"] == "Actividad (lo llena el sistema)")
            campos = {x["llave"]: x for x in grupo["campos"]}
            self.assertEqual([campos[k]["valor"] for k in (A.TOTAL, A.FECHAS, A.SERVICIOS)], [4200, "2025-01-05", "Ensayo"])
            self.assertIn("antes del sistema", campos[A.TOTAL]["etiqueta"].lower())
            self.assertIn("estimado", campos[A.TOTAL]["etiqueta"].lower())
            for k in (A.TOTAL, A.FECHAS, A.SERVICIOS):
                self.assertNotIn("forma", campos[k])
                self.assertNotIn(k, personas.PORTAL_EDITABLES)
            self.assertNotIn(A.TOTAL, ficha["edicion"]["campos"])
            self.assertFalse(set(A.COLUMNAS) & set(personas.portal_columnas_sin_clasificar(base.esquema_personas())))
            codigo, _ = personas.editar_persona_portal(
                tu.FICHA, {"id": tu.FICHA, "cambios": {A.TOTAL: "1"}, "base": {A.TOTAL: "4200"}}, tu.QUIEN)
            self.assertNotEqual(codigo, 200)
            self.assertEqual(tres(tu.FICHA)[0], 4200)

    def test_F2_las_lecturas_de_los_otros_programas_las_entregan(self):
        class S:
            T_PERSONAS = base.T_PERSONAS
        with tu.corrida() as c:
            poner(c, tu.FICHA, 4200, "2025-01-05", "Ensayo")
            _, todas = personas_lectura.fichas(S, {})
            _, una = personas_lectura.fichas(S, {"ids": [tu.FICHA]})
            _, por_id = personas_servicio_rutas.nombres_por_id(S, {"ids": [tu.FICHA]})
            _, lucy = personas_servicio_rutas.nombres_para_lucy(S, {"ids": [tu.FICHA]})
            for f in (next(x for x in todas if x["Id"] == tu.FICHA), una[0], por_id["personas"][0], lucy["personas"][0]):
                self.assertEqual((float(f[A.TOTAL]), f[A.FECHAS], f[A.SERVICIOS]), (4200.0, "2025-01-05", "Ensayo"))

    def test_F3_unir_suma_y_junta_y_deshacer_devuelve_cada_una(self):
        with tu.corrida() as c:
            poner(c, tu.FICHA, 1800, "2025-01-05", "Ensayo")
            poner(c, tu.OTRA, 2400, "2025-01-05, 2025-02-06", "Grabacion")
            codigo, rev = personas.revisar_union(tu.FICHA, tu.OTRA)
            self.assertEqual(codigo, 200, rev)
            de = {x["casilla"]: x for x in rev["casillas"]}
            for k in (A.TOTAL, A.FECHAS, A.SERVICIOS):
                self.assertEqual(de[k]["estado"], "suma", de[k])
                self.assertNotIn(k, rev["choques"])
            r = tu.unir()
            self.assertEqual(r[0], 200, r)
            queda = r[1]["queda"]
            self.assertEqual(tres(queda), (4200, "2025-01-05, 2025-02-06", "Ensayo | Grabacion"))
            self.assertEqual(tu.deshacer()[0], 200)
            self.assertEqual(tres(tu.FICHA), (1800, "2025-01-05", "Ensayo"))
            self.assertEqual(tres(tu.OTRA), (2400, "2025-01-05, 2025-02-06", "Grabacion"))

    def test_F4_solo_la_que_sobra_tiene_historia_y_no_se_pierde(self):
        with tu.corrida() as c:
            poner(c, tu.FICHA, None, None, None)
            poner(c, tu.OTRA, 2400, MANO, "Grabacion")
            r = tu.unir()
            self.assertEqual(r[0], 200, r)
            self.assertEqual(tres(r[1]["queda"]), (2400, MANO, "Grabacion"))

    def test_F5_sin_historia_en_ninguna_no_se_escribe_nada_de_eso(self):
        with tu.corrida() as c:
            codigo, rev = personas.revisar_union(tu.FICHA, tu.OTRA)
            for x in rev["casillas"]:
                if x["casilla"] in A.COLUMNAS:
                    self.assertEqual((x["resultado"], x["por_que"]), (None, "vacias"))
            antes = tres(tu.FICHA)
            r = tu.unir()
            self.assertEqual(tres(r[1]["queda"]), antes)
            self.assertFalse(any(antes))


# ── los guiones, contra un Postgres de verdad ──────────────────────────────────────────────────────

_N = [0]


class ConBase(unittest.TestCase):
    """Cada prueba, una base nueva con la tabla de fichas SIN las casillas nuevas (como producción antes) y la lista vieja."""

    def setUp(self):
        u = pg_prueba.url()
        if not u:
            self.skipTest("saltada: %s" % pg_prueba.motivo())
        import psycopg
        self.psycopg = psycopg
        _N[0] += 1
        self.nombre = "antes_%d_%d" % (os.getpid(), _N[0])
        self.admin = u
        with psycopg.connect(u, autocommit=True) as c:
            c.execute("DROP DATABASE IF EXISTS %s WITH (FORCE)" % self.nombre)
            c.execute("CREATE DATABASE %s" % self.nombre)
        self.addCleanup(self._tirar)
        partes = urllib.parse.urlsplit(u)
        self.url = urllib.parse.urlunsplit(partes._replace(path="/" + self.nombre))      # el banco trae otra base que «postgres»
        self.assertNotEqual(self.url, u)
        self.sql('CREATE SCHEMA %s' % E)
        self.sql('CREATE TABLE %s.personas (id serial PRIMARY KEY, __nc_deleted boolean, "Maestro_id" bigint, telefono varchar, '
                 'telefono_2 varchar, unida_a bigint, quitada_el text, "Visitas" bigint, notas text, updated_at timestamp)' % E)
        self.sql('CREATE TABLE %s."Maestro Clientes" (id serial PRIMARY KEY, __nc_deleted boolean, "Cliente" text, "Telefono" text, '
                 '"Total_RD" bigint, "Fechas_visita" text, "Servicios" text, "Visitas" bigint, "Cumpleanos_backup" date)' % E)
        # fichas: 1 por número; 2 unida a 3 (dos filas van a la 3); 4 solo por teléfono; 5 quitada; 6 sin fila
        self.ficha(1, maestro=1, notas="no tocar", visitas=7)
        self.ficha(2, maestro=2, unida_a=3)
        self.ficha(3, maestro=3)
        self.ficha(4, telefono="+1 (809) 555-0104")
        self.ficha(5, maestro=5, quitada="2026-10-01T00:00:00Z")
        self.ficha(6, visitas=1)
        self.fila(1, "8095550101", 99999, MANO, "Ensayo")
        self.fila(2, "8095550102", 1800, "2025-05-01, 2025-04-01", "Ensayo + Grabacion")
        self.fila(3, "8095550103", 2400, "2025-04-01, 2025-06-01", "Ensayo")
        self.fila(4, "809-555-0104", None, "2026-08-30", "Grabacion")
        self.fila(5, "8095550105", 1800, "2025-01-01", "Ensayo")
        self.fila(6, "", 2400, "2025-01-02", "Ensayo")             # sin ficha
        self.fila(7, None, None, None, "")                          # sin nada que pasar

    def _tirar(self):
        with self.psycopg.connect(self.admin, autocommit=True) as c:
            c.execute("DROP DATABASE IF EXISTS %s WITH (FORCE)" % self.nombre)

    def sql(self, consulta, args=None):
        with self.psycopg.connect(self.url, autocommit=True) as c:
            cur = c.execute(consulta, args)
            return cur.fetchall() if cur.description else None

    def ficha(self, pid, maestro=None, telefono=None, unida_a=None, quitada=None, notas=None, visitas=None):
        self.sql('INSERT INTO %s.personas (id, "Maestro_id", telefono, unida_a, quitada_el, notas, "Visitas") '
                 'VALUES (%%s,%%s,%%s,%%s,%%s,%%s,%%s)' % E, (pid, maestro, telefono, unida_a, quitada, notas, visitas))

    def fila(self, rid, tel, total, fechas, servicios):
        self.sql('INSERT INTO %s."Maestro Clientes" (id, "Cliente", "Telefono", "Total_RD", "Fechas_visita", "Servicios") '
                 'VALUES (%%s,%%s,%%s,%%s,%%s,%%s)' % E, (rid, "Cliente %d" % rid, tel, total, fechas, servicios))

    def correr(self, guion, *args, url=None):
        env = dict(os.environ, DATABASE_URL=url or self.url, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, "-B", guion] + list(args), env=env, capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def columnas(self):
        return {x[0] for x in self.sql("SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND "
                                       "table_name='personas'", (E,))}

    def fichas(self):
        if A.TOTAL not in self.columnas():
            return None
        return {r[0]: (None if r[1] is None else int(r[1]), r[2], r[3]) for r in self.sql(
            "SELECT id, antes_total_rd, antes_fechas_visita, antes_servicios FROM %s.personas ORDER BY id" % E)}

    def lo_demas(self):
        return self.sql('SELECT id, "Maestro_id", telefono, unida_a, quitada_el, notas, "Visitas", updated_at FROM %s.personas ORDER BY id' % E)

    def lista_existe(self):
        return self.sql("SELECT to_regclass(%s) IS NOT NULL", ('%s."Maestro Clientes"' % E,))[0][0]


ESPERADO = {
    1: (99999, MANO, "Ensayo"),
    2: (None, None, None),
    3: (4200, "2025-04-01, 2025-05-01, 2025-06-01", "Ensayo | Ensayo + Grabacion"),
    4: (None, "2026-08-30", "Grabacion"),
    5: (None, None, None),
    6: (None, None, None),
}


class P_Pasar(ConBase):
    def test_P1_sin_la_opcion_no_escribe_nada(self):
        antes = self.lo_demas()
        codigo, salida = self.correr(PASAR)
        self.assertEqual(codigo, 0, salida)
        self.assertNotIn(A.TOTAL, self.columnas())
        self.assertEqual(self.lo_demas(), antes)
        self.assertIn("filas SIN ficha (no se crean): 1 -> filas [6]", salida)
        self.assertIn("(por su número: 3, por teléfono: 1) a 3 fichas", salida)
        self.assertIn("No se escribió nada", salida)
        self.assertNotIn("Cliente ", salida)
        self.assertNotIn("8095550", salida)
        self.assertNotIn("99999", salida)

    def test_P2_escribir_dos_veces_no_duplica_y_no_toca_lo_demas(self):
        antes = self.lo_demas()
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 0, salida)
        self.assertIn("ESCRITO: 3 fichas", salida)
        self.assertIn("es la misma; casillas a las que les falta algo: 0", salida)
        self.assertEqual(self.fichas(), ESPERADO)
        self.assertEqual(self.lo_demas(), antes)
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 0, salida)
        self.assertIn("ESCRITO: 0 fichas", salida)
        self.assertEqual(self.fichas(), ESPERADO)

    def test_P3_cortado_a_la_mitad_no_queda_nada_y_se_vuelve_a_correr(self):
        # La base mata la conexión al escribir la ficha 3 (ya van escritas la 1): se deshace entero, casillas incluidas.
        self.sql("CREATE FUNCTION cortar() RETURNS trigger LANGUAGE plpgsql AS $f$ BEGIN IF NEW.id = 3 THEN "
                 "PERFORM pg_terminate_backend(pg_backend_pid()); END IF; RETURN NEW; END $f$")
        self.sql("CREATE TRIGGER cortar BEFORE UPDATE ON %s.personas FOR EACH ROW EXECUTE FUNCTION cortar()" % E)
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 1, salida)
        self.assertIn("NO se escribió nada", salida)
        self.assertNotIn(A.TOTAL, self.columnas())
        self.sql("DROP TRIGGER cortar ON %s.personas" % E)
        self.assertEqual(self.correr(PASAR, "--escribir")[0], 0)
        self.assertEqual(self.fichas(), ESPERADO)

    def test_P4_cortado_al_confirmar_dice_que_no_se_sabe(self):
        # Un disparador aplazado corre DENTRO del COMMIT: la conexión muere confirmando.
        self.sql("CREATE FUNCTION cortar() RETURNS trigger LANGUAGE plpgsql AS $f$ BEGIN "
                 "PERFORM pg_terminate_backend(pg_backend_pid()); RETURN NULL; END $f$")
        self.sql("CREATE CONSTRAINT TRIGGER cortar AFTER UPDATE ON %s.personas DEFERRABLE INITIALLY DEFERRED "
                 "FOR EACH ROW EXECUTE FUNCTION cortar()" % E)
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 1, salida)
        self.assertIn("NO SE SABE", salida)
        self.assertNotIn("ESCRITO", salida)

    def test_P5_base_caida_y_base_ocupada_no_escriben(self):
        codigo, salida = self.correr(PASAR, "--escribir", url=pg_prueba.URL_CAIDA)
        self.assertNotEqual(codigo, 0, salida)
        self.assertNotIn("ESCRITO", salida)
        with self.psycopg.connect(self.url) as otra:                  # alguien tiene la tabla tomada: no se cuelga
            otra.execute("LOCK TABLE %s.personas IN ACCESS SHARE MODE" % E)
            inicio = time.time()
            codigo, salida = self.correr(PASAR, "--escribir")
            self.assertEqual(codigo, 1, salida)
            self.assertIn("NO se escribió nada", salida)
            self.assertLess(time.time() - inicio, 60)
        self.assertNotIn(A.TOTAL, self.columnas())

    def test_P6_veinte_a_la_vez(self):
        salidas = []
        hilos = [threading.Thread(target=lambda: salidas.append(self.correr(PASAR, "--escribir"))) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(len(salidas), 20)
        self.assertEqual([c for c, _ in salidas], [0] * 20, salidas)
        self.assertEqual(sum("ESCRITO: 3 fichas" in s for _, s in salidas), 1, [s[-200:] for _, s in salidas])
        self.assertEqual(self.fichas(), ESPERADO)

    def test_P7_si_una_ficha_tiene_algo_que_se_perderia_no_se_escribe_nada(self):
        self.assertEqual(self.correr(PASAR, "--escribir")[0], 0)
        self.sql("UPDATE %s.personas SET antes_total_rd = 500000 WHERE id = 3" % E)
        self.sql("UPDATE %s.personas SET antes_servicios = NULL WHERE id = 1" % E)
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 1, salida)
        self.assertIn("se perdería", salida)
        self.assertEqual(self.fichas()[3][0], 500000)
        self.assertIsNone(self.fichas()[1][2], "ni siquiera lo que sí se podía escribir")

    def test_P8_una_ficha_con_solo_parte_se_completa(self):
        # la unión corrida con las casillas ya puestas y sin lo de una de las filas: lo que hay cabe en lo calculado
        self.assertEqual(self.correr(PASAR, "--escribir")[0], 0)
        self.sql("UPDATE %s.personas SET antes_total_rd = 1800, antes_servicios = 'Ensayo' WHERE id = 3" % E)
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(self.fichas(), ESPERADO)

    def test_P9_dos_fichas_distintas_no_se_adivina(self):
        self.ficha(8, telefono="8095550106")
        self.ficha(9, telefono="8095550106")
        self.sql('UPDATE %s."Maestro Clientes" SET "Telefono" = %%s WHERE id = 6' % E, ("8095550106",))
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 0, salida)
        self.assertIn("filas con dos fichas distintas (no se escriben): 1 -> [(6, [8, 9])]", salida)
        self.assertEqual(self.fichas()[8], (None, None, None))


class B_Borrar(ConBase):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.carpeta = os.path.join(d.name, "archivo", "tablas")
        self.ruta = os.path.join(self.carpeta, "Maestro_Clientes.json")

    def borrar(self, *args, **kw):
        return self.correr(BORRAR, "--filas", "7", "--archivo", self.carpeta, *args, **kw)

    def pasar(self):
        self.assertEqual(self.correr(PASAR, "--escribir")[0], 0)

    def test_B1_sin_la_opcion_no_guarda_ni_borra(self):
        self.pasar()
        codigo, salida = self.borrar()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(self.lista_existe())
        self.assertFalse(os.path.exists(self.carpeta))

    def test_B2_guarda_entera_con_600_y_borra_y_repetir_no_rompe(self):
        self.pasar()
        antes = self.sql('SELECT id, "Cliente", "Total_RD", "Fechas_visita" FROM %s."Maestro Clientes" ORDER BY id' % E)
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 0, salida)
        self.assertFalse(self.lista_existe())
        self.assertEqual(stat.S_IMODE(os.stat(self.ruta).st_mode), 0o600)
        with open(self.ruta, encoding="utf-8") as f:
            copia = json.load(f)
        self.assertEqual([(x["id"], x["Cliente"], x["Total_RD"], x["Fechas_visita"]) for x in copia["filas"]], [tuple(r) for r in antes])
        self.assertEqual(len(copia["columnas"]), 9)
        self.assertEqual(os.listdir(self.carpeta), ["Maestro_Clientes.json"])
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 0, salida)
        self.assertIn("ya no existe", salida)
        codigo, salida = self.correr(PASAR, "--escribir")
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(self.fichas(), ESPERADO)

    def test_B3_no_borra_si_no_se_paso(self):
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 1, salida)
        self.assertTrue(self.lista_existe())
        self.pasar()
        self.sql("UPDATE %s.personas SET antes_fechas_visita = '2025-04-01' WHERE id = 3" % E)
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 1, salida)
        self.assertTrue(self.lista_existe())
        self.assertFalse(os.path.exists(self.ruta))

    def test_B4_no_borra_si_las_filas_no_son_las_esperadas(self):
        self.pasar()
        codigo, salida = self.correr(BORRAR, "--borrar", "--archivo", self.carpeta)        # sin --filas: 561
        self.assertEqual(codigo, 1, salida)
        self.assertIn("561", salida)
        self.assertTrue(self.lista_existe())

    def test_B5_no_pisa_una_copia_distinta(self):
        self.pasar()
        os.makedirs(self.carpeta)
        with open(self.ruta, "w", encoding="utf-8") as f:
            f.write("otra cosa")
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 0, salida)
        with open(self.ruta, encoding="utf-8") as f:
            self.assertEqual(f.read(), "otra cosa")
        self.assertTrue(os.path.exists(os.path.join(self.carpeta, "2-Maestro_Clientes.json")))

    def test_B6_si_no_se_puede_guardar_no_borra(self):
        self.pasar()
        os.makedirs(os.path.dirname(self.carpeta))
        with open(self.carpeta, "w") as f:                  # donde va la carpeta hay un archivo
            f.write("x")
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 1, salida)
        self.assertIn("NO se borró", salida)
        self.assertTrue(self.lista_existe())

    def test_B7_cortado_al_borrar_o_al_confirmar(self):
        self.pasar()
        self.sql("CREATE FUNCTION cortar() RETURNS event_trigger LANGUAGE plpgsql AS $f$ BEGIN "
                 "PERFORM pg_terminate_backend(pg_backend_pid()); END $f$")
        self.sql("CREATE EVENT TRIGGER cortar ON sql_drop EXECUTE FUNCTION cortar()")
        codigo, salida = self.borrar("--borrar")
        self.assertEqual(codigo, 1, salida)
        self.assertIn("NO se borró", salida)
        self.assertTrue(self.lista_existe())
        self.sql("DROP EVENT TRIGGER cortar")
        codigo, salida = self.borrar("--borrar")              # la copia de la corrida cortada sirve
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(os.listdir(self.carpeta), ["Maestro_Clientes.json"])

    def test_B8_base_caida(self):
        codigo, salida = self.borrar("--borrar", url=pg_prueba.URL_CAIDA)
        self.assertNotEqual(codigo, 0, salida)
        self.assertNotIn("BORRADA", salida)


if __name__ == "__main__":
    unittest.main()
