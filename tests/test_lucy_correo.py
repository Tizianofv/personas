# -*- coding: utf-8 -*-
"""La ruta de Lucy para los correos de clientes (E2, contrato C1): `personas_lucy_correo.ficha_de_correo`, contra Postgres de verdad
(`pg_prueba`), con la puerta de fichas de producción (`personas.recibir`). Un servidor aparte para la llave y la línea de registro.

  Se prueba: crea; completa solo lo vacío; lo distinto no pisa; correo en dos fichas = por resolver; teléfono de otra ficha no une;
  `confirmado` falso no escribe en una ficha que ya existe (y crea si no hay ninguna); el equipo no se toca; `es_cliente` solo sube a
  «si»; lo que no tiene columna o no cabe va a `datos_de_correo`; pedido malo = 400 y nada se guarda; repetido = misma respuesta y una
  sola ficha; veinte a la vez = una ficha; corte después de escribir y antes de escribir; base caída = 502; llave (503, 401) y línea.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import personas  # noqa: E402
import personas_lucy_correo as L  # noqa: E402
import pg_prueba  # noqa: E402
import doble_nocodb  # noqa: E402,F401  (registra las tablas propias: la bandeja que la puerta consulta)

MIGRACION = RAIZ / "tools" / "columnas_correo.sql"
CORREO_1 = "ana.cliente@ejemplo.invalid"
FILAS = [
    dict(Id=1, nombre="Ana Prueba", telefono="8095550001", caras="", equipo_miembro=False, equipo_activo=False,
         equipo_perfiles=None, equipo_chat=None, credito=0, unida_a=None, quitada_el=None),
]
LLAVE = "llave-de-lucy-prueba"


def _pedido(**kw):
    p = {"mensaje_id": "m-base", "clase": "cliente", "confirmado": True, "fecha": "2027-01-01T10:00:00-04:00",
         "correo": CORREO_1, "nombre": "Ana Prueba", "telefono": "8095550101", "datos": {}}
    p.update(kw)
    return p


class _Base(unittest.TestCase):
    def setUp(self):
        self._viejo = os.environ.get("DATABASE_URL")
        url = pg_prueba.url()
        if url is None:
            self.fail("sin Postgres de prueba: " + pg_prueba.motivo())
        os.environ["DATABASE_URL"] = url
        base._pg_hilo.conn = None
        pg_prueba.STORE.reiniciar([dict(f) for f in FILAS])
        for propia in pg_prueba.PROPIAS:
            propia.reemplazar([])
        base.estrenar_la_cuenta_de_escrituras()
        self._ejecutar('DROP TABLE IF EXISTS "%s"."datos_de_correo"' % base.PG_ESQUEMA)
        self._ejecutar(MIGRACION.read_text(encoding="utf-8"))

    def tearDown(self):
        base._pg_cortar_conexion()
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def _ejecutar(self, sql, params=None):
        import psycopg
        with psycopg.connect(pg_prueba.url(), autocommit=True) as c, c.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else None

    def _ficha(self, fid):
        return base.leer_personas_pg("/api/v2/tables/%s/records/%d" % (base.T_PERSONAS, fid),
                                     {"fields": "Id,nombre,telefono,email,empresa,cargo,rnc,direccion,web,idioma,recomendado_por,es_cliente,"
                                                "equipo_miembro"})

    def _fichas_con(self, correo):
        return self._ejecutar("SELECT count(*) FROM \"%s\".\"personas\" WHERE lower(email) = %%s" % base.PG_ESQUEMA,
                                (correo.lower(),))[0][0]

    def _total(self):
        return self._ejecutar("SELECT count(*) FROM \"%s\".\"personas\"" % base.PG_ESQUEMA)[0][0]

    def _sembrar_ficha(self, fid, nombre, telefono=None, email=None, **cols):
        self._ejecutar('INSERT INTO "%s"."personas" (id, nombre, telefono, email) VALUES (%%s, %%s, %%s, %%s)' % base.PG_ESQUEMA,
                       (fid, nombre, telefono, email))
        if cols:
            self._ejecutar('UPDATE "%s"."personas" SET %s WHERE id = %%s' % (base.PG_ESQUEMA,
                                                                           ", ".join('%s = %%s' % c for c in cols)),
                           tuple(cols.values()) + (fid,))

    def _fila_correo(self, mid):
        r = self._ejecutar('SELECT ficha_id, datos FROM "%s"."datos_de_correo" WHERE mensaje_id = %%s' % base.PG_ESQUEMA, (mid,))
        return r[0] if r else None


class TestFichaDeCorreo(_Base):
    def test_C1_crea_ficha_nueva_de_cliente_con_sus_datos_y_es_cliente_si(self):
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-1", datos={"empresa": "Estudio Prueba SRL", "cargo": "Gerente"}))
        self.assertEqual(codigo, 200, r)
        self.assertEqual(r["estado"], "aplicado")
        self.assertTrue(r["creada"])
        self.assertIsInstance(r["ficha_id"], int)
        f = self._ficha(r["ficha_id"])
        self.assertEqual((f["empresa"], f["cargo"], f["es_cliente"], f["email"]), ("Estudio Prueba SRL", "Gerente", "si", CORREO_1))

    def test_C2_clase_otro_en_ficha_nueva_es_cliente_no(self):
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-2", clase="otro", correo="otra.persona@ejemplo.invalid", telefono=None))
        self.assertEqual((codigo, r["estado"], r["creada"]), (200, "aplicado", True))
        self.assertEqual(self._ficha(r["ficha_id"])["es_cliente"], "no")

    def test_C3_completa_lo_vacio_y_lo_distinto_no_se_pisa(self):
        self._sembrar_ficha(2, "Ana Prueba", "8095550101", CORREO_1, empresa="Vieja SRL")
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-3", datos={"empresa": "Nueva SRL", "cargo": "Gerente"}))
        self.assertEqual((codigo, r["estado"], r["ficha_id"], r["creada"]), (200, "aplicado", 2, False))
        f = self._ficha(2)
        self.assertEqual(f["empresa"], "Vieja SRL")
        self.assertEqual(f["cargo"], "Gerente")
        self.assertIn("empresa", r["distinto"])
        self.assertNotIn("cargo", r["distinto"])

    def test_C4_es_cliente_solo_sube_de_no_a_si(self):
        self._sembrar_ficha(3, "Carla", "8095550301", "carla@ejemplo.invalid", es_cliente="no")
        self._sembrar_ficha(4, "Dario", "8095550401", "dario@ejemplo.invalid", es_cliente="si")
        self._sembrar_ficha(5, "Eva", "8095550501", "eva@ejemplo.invalid")
        _, r3 = L.ficha_de_correo(_pedido(mensaje_id="m-4a", correo="carla@ejemplo.invalid", telefono="8095550301"))
        _, r4 = L.ficha_de_correo(_pedido(mensaje_id="m-4b", clase="otro", correo="dario@ejemplo.invalid", telefono="8095550401"))
        _, r5 = L.ficha_de_correo(_pedido(mensaje_id="m-4c", clase="otro", correo="eva@ejemplo.invalid", telefono="8095550501"))
        self.assertEqual(self._ficha(3)["es_cliente"], "si")
        self.assertEqual(self._ficha(4)["es_cliente"], "si")
        self.assertIsNone(self._ficha(5)["es_cliente"])

    def test_C5_correo_en_dos_fichas_es_por_resolver_y_no_escribe(self):
        self._sembrar_ficha(6, "Uno", "8095550601", "doble@ejemplo.invalid")
        self._sembrar_ficha(7, "Dos", "8095550701", "doble@ejemplo.invalid")
        antes = self._total()
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-5", correo="doble@ejemplo.invalid", telefono=None, datos={"empresa": "X"}))
        self.assertEqual((codigo, r["estado"], r["ficha_id"]), (200, "por_resolver", None))
        self.assertEqual(self._total(), antes)
        self.assertIsNone(self._ficha(6)["empresa"])

    def test_C6_telefono_de_otra_ficha_no_une(self):
        self._sembrar_ficha(8, "Telefono", "8095550801", "tel@ejemplo.invalid")
        self._sembrar_ficha(9, "Correo", "8095550901", "mail@ejemplo.invalid")
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-6", correo="mail@ejemplo.invalid", telefono="8095550801", datos={"empresa": "Z"}))
        self.assertEqual((codigo, r["estado"], r["ficha_id"]), (200, "por_resolver", None))
        self.assertIsNone(self._ficha(8)["empresa"])
        self.assertIsNone(self._ficha(9)["empresa"])

    def test_C7_confirmado_falso_no_escribe_en_ficha_que_existe(self):
        self._sembrar_ficha(10, "Existe", "8095551001", "existe@ejemplo.invalid")
        antes = self._total()
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-7", confirmado=False, correo="existe@ejemplo.invalid",
                                              telefono=None, datos={"empresa": "No se pone"}))
        self.assertEqual((codigo, r["estado"], r["ficha_id"], r["creada"]), (200, "sin_confirmar", 10, False))
        self.assertIsNone(self._ficha(10)["empresa"])
        self.assertEqual(self._total(), antes)

    def test_C8_confirmado_falso_sin_ficha_si_crea(self):
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-8", confirmado=False, correo="nuevo.sin@ejemplo.invalid", telefono=None))
        self.assertEqual((codigo, r["estado"], r["creada"]), (200, "aplicado", True))
        self.assertEqual(self._fichas_con("nuevo.sin@ejemplo.invalid"), 1)

    def test_C9_la_ficha_del_equipo_no_se_completa_ni_cambia(self):
        self._sembrar_ficha(11, "Del Equipo", "8095551101", "equipo@ejemplo.invalid", equipo_miembro=True)
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-9", correo="equipo@ejemplo.invalid", telefono=None, datos={"empresa": "X"}))
        self.assertEqual((codigo, r["estado"], r["ficha_id"]), (200, "sin_confirmar", 11))
        self.assertIsNone(self._ficha(11)["empresa"])

    def test_C10_a_quien_representa_va_a_datos_y_marca_falta_confirmar(self):
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-10", datos={"a_quien_representa": "Estudio Vecino",
                                                                       "que_hace": "Pide cotización"}))
        self.assertEqual((codigo, r["falta_confirmar_representacion"]), (200, True))
        ficha_id, datos = self._fila_correo("m-10")
        self.assertEqual(datos["datos"]["datos"]["a_quien_representa"], "Estudio Vecino")
        self.assertEqual(datos["datos"]["datos"]["que_hace"], "Pide cotización")
        self.assertEqual(ficha_id, r["ficha_id"])
        cols = {c for (c,) in self._ejecutar("SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND "
                                            "table_name='personas'", (base.PG_ESQUEMA,))}
        self.assertFalse({"a_quien_representa", "que_hace"} & cols)

    def test_C11_otros_telefonos_redes_solo_en_datos(self):
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-11", datos={"otros_telefonos": ["8095559999"],
                                                                       "otros_correos": ["otro@ejemplo.invalid"],
                                                                       "redes": {"instagram": "@x"}}))
        self.assertEqual((codigo, r["estado"]), (200, "aplicado"))
        _, datos = self._fila_correo("m-11")
        self.assertEqual(datos["datos"]["datos"]["otros_telefonos"], ["8095559999"])
        self.assertEqual(datos["datos"]["datos"]["redes"], {"instagram": "@x"})

    def test_C12_dato_que_no_cabe_no_tumba_lo_demas(self):
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-12", datos={"empresa": 123, "cargo": "Gerente", "web": "x" * 300,
                                                                       "rnc": "1\n2"}))
        self.assertEqual((codigo, r["estado"]), (200, "aplicado"))
        f = self._ficha(r["ficha_id"])
        self.assertEqual(f["cargo"], "Gerente")
        self.assertIsNone(f["empresa"])
        self.assertIsNone(f["web"])
        self.assertIsNone(f["rnc"])
        _, datos = self._fila_correo("m-12")
        self.assertEqual(datos["datos"]["datos"]["empresa"], 123)

    def test_C13_pedido_malo_da_400_y_no_guarda(self):
        antes = self._total()
        malos = [{"clase": "cliente"}, _pedido(mensaje_id=""), _pedido(clase="otra"), _pedido(confirmado="si"),
                 _pedido(datos=["lista"])]
        for cuerpo in malos:
            with self.subTest(cuerpo=cuerpo):
                codigo, r = L.ficha_de_correo(cuerpo)
                self.assertEqual(codigo, 400)
                self.assertFalse(r["ok"])
        self.assertEqual(self._total(), antes)
        self.assertEqual(self._ejecutar('SELECT count(*) FROM "%s"."datos_de_correo"' % base.PG_ESQUEMA)[0][0], 0)

    def test_C14_sin_identidad_es_rechazado_y_no_crea(self):
        antes = self._total()
        codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-14", correo=None, telefono=None, nombre="Sin Datos"))
        self.assertEqual((codigo, r["estado"]), (200, "rechazado"))
        self.assertEqual(self._total(), antes)

    def test_C15_repetido_da_la_misma_respuesta_y_no_duplica(self):
        c1, r1 = L.ficha_de_correo(_pedido(mensaje_id="m-15", datos={"empresa": "Uno SRL"}))
        c2, r2 = L.ficha_de_correo(_pedido(mensaje_id="m-15", datos={"empresa": "Uno SRL"}))
        self.assertEqual((c1, c2), (200, 200))
        self.assertEqual(r1, r2)
        self.assertEqual(self._fichas_con(CORREO_1), 1)

    def test_C16_veinte_a_la_vez_una_ficha_y_una_respuesta(self):
        resultados = []
        barrera = threading.Barrier(20)

        def llamar():
            barrera.wait()
            resultados.append(L.ficha_de_correo(_pedido(mensaje_id="m-16", correo="veinte@ejemplo.invalid", telefono=None,
                                                       datos={"empresa": "Veinte SRL"})))
        hilos = [threading.Thread(target=llamar) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(60)
        self.assertEqual(len(resultados), 20)
        self.assertTrue(all(c == 200 for c, _ in resultados))
        self.assertEqual(len({json.dumps(r, sort_keys=True) for _, r in resultados}), 1)
        self.assertEqual(self._fichas_con("veinte@ejemplo.invalid"), 1)

    def test_C17_corte_despues_de_escribir_la_repeticion_termina_igual(self):
        original = L._marcar_aplicado
        llamadas = {"n": 0}

        def cortar_una_vez(v, r):
            llamadas["n"] += 1
            if llamadas["n"] == 1:
                raise ConnectionError("se cortó después de guardar")
            return original(v, r)
        L._marcar_aplicado = cortar_una_vez
        try:
            c1, r1 = L.ficha_de_correo(_pedido(mensaje_id="m-17", correo="corte@ejemplo.invalid", telefono=None))
        finally:
            L._marcar_aplicado = original
        self.assertEqual(c1, 502)
        self.assertEqual(self._fichas_con("corte@ejemplo.invalid"), 1)
        c2, r2 = L.ficha_de_correo(_pedido(mensaje_id="m-17", correo="corte@ejemplo.invalid", telefono=None))
        c3, r3 = L.ficha_de_correo(_pedido(mensaje_id="m-17", correo="corte@ejemplo.invalid", telefono=None))
        self.assertEqual((c2, c3), (200, 200))
        self.assertEqual(r2, r3)
        self.assertTrue(r2["creada"])
        self.assertEqual(self._fichas_con("corte@ejemplo.invalid"), 1)

    def test_C18_corte_antes_de_escribir_la_repeticion_termina_igual(self):
        original = personas.recibir
        fallo = {"una": True}

        def recibir_que_corta(dato, solo_contar=False, antes_de_escribir=None):
            if not solo_contar and fallo["una"]:
                fallo["una"] = False
                raise ConnectionError("se cortó antes de escribir")
            return original(dato, solo_contar=solo_contar, antes_de_escribir=antes_de_escribir)
        personas.recibir = recibir_que_corta
        try:
            c1, _ = L.ficha_de_correo(_pedido(mensaje_id="m-18", correo="antes@ejemplo.invalid", telefono=None))
        finally:
            personas.recibir = original
        self.assertEqual(c1, 502)
        self.assertEqual(self._fichas_con("antes@ejemplo.invalid"), 0)
        c2, r2 = L.ficha_de_correo(_pedido(mensaje_id="m-18", correo="antes@ejemplo.invalid", telefono=None))
        self.assertEqual((c2, r2["estado"], r2["creada"]), (200, "aplicado", True))
        self.assertEqual(self._fichas_con("antes@ejemplo.invalid"), 1)

    def test_C20_lenta_y_el_reintento_de_Lucy_no_duplica(self):
        original = personas.recibir

        def lenta(dato, solo_contar=False, antes_de_escribir=None):
            if not solo_contar:
                time.sleep(1.5)                        # la puerta contesta más tarde que Lucy espera
            return original(dato, solo_contar=solo_contar, antes_de_escribir=antes_de_escribir)
        personas.recibir = lenta
        resultados = []
        try:
            primero = threading.Thread(target=lambda: resultados.append(
                L.ficha_de_correo(_pedido(mensaje_id="m-20", correo="lenta@ejemplo.invalid", telefono=None))))
            primero.start()
            time.sleep(0.3)
            reintento = L.ficha_de_correo(_pedido(mensaje_id="m-20", correo="lenta@ejemplo.invalid", telefono=None))
            primero.join(60)
        finally:
            personas.recibir = original
        self.assertEqual(len(resultados), 1)
        self.assertEqual(resultados[0], reintento)
        self.assertEqual(reintento[0], 200)
        self.assertEqual(self._fichas_con("lenta@ejemplo.invalid"), 1)

    def test_C21_repetido_ya_aplicado_no_llama_a_la_puerta(self):
        c1, r1 = L.ficha_de_correo(_pedido(mensaje_id="m-21", correo="repite@ejemplo.invalid", telefono=None))
        original = personas.recibir

        def no_se_llama(dato, solo_contar=False, antes_de_escribir=None):
            raise AssertionError("el repetido ya aplicado no debe llamar a la puerta")
        personas.recibir = no_se_llama
        try:
            c2, r2 = L.ficha_de_correo(_pedido(mensaje_id="m-21", correo="repite@ejemplo.invalid", telefono=None))
        finally:
            personas.recibir = original
        self.assertEqual((c1, c2), (200, 200))
        self.assertEqual(r1, r2)

    def test_C19_base_caida_da_502_y_no_escribe(self):
        viejo = os.environ["DATABASE_URL"]
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        try:
            codigo, r = L.ficha_de_correo(_pedido(mensaje_id="m-19", correo="caida@ejemplo.invalid", telefono=None))
        finally:
            os.environ["DATABASE_URL"] = viejo
        self.assertEqual(codigo, 502)
        self.assertEqual(self._fichas_con("caida@ejemplo.invalid"), 0)


class TestArreglos(_Base):
    def _corto(self, mid, **kw):
        """Deja el pedido a medias: se corta antes de escribir la ficha."""
        original = L._continuar
        L._continuar = lambda v, r: (_ for _ in ()).throw(ConnectionError("corte"))
        try:
            self.assertEqual(L.ficha_de_correo(_pedido(mensaje_id=mid, **kw))[0], 502)
        finally:
            L._continuar = original

    def test_A1_correo_nuevo_con_telefono_de_otra_ficha_queda_sin_ficha(self):
        self._sembrar_ficha(20, "Duenno", "8095552001")
        antes = self._total()
        apuntados = []
        original = L._apuntar
        L._apuntar = lambda v, a: (apuntados.append(a), original(v, a))
        try:
            for mid, conf, estado in (("a-1", True, "por_resolver"), ("a-1b", False, "sin_confirmar")):
                c, r = L.ficha_de_correo(_pedido(mensaje_id=mid, confirmado=conf, correo="ajeno@ejemplo.invalid", nombre="Otra",
                                                 telefono="8095552001", datos={"empresa": "Ajena SRL"}))
                self.assertEqual((c, r["estado"], r["ficha_id"], r["creada"], r["distinto"]), (200, estado, None, False, []))
        finally:
            L._apuntar = original
        f = self._ficha(20)
        self.assertEqual((f["email"], f["empresa"], f["es_cliente"], self._total()), (None, None, None, antes))
        self.assertEqual([[x["tipo"] for x in a] for a in apuntados], [["telefono_ajeno"]])
        filas = base.nc("GET", "/api/v2/tables/%s/records" % base.T_BANDEJA_PERSONAS,
                        query={"where": "(tipo_aviso,eq,telefono_ajeno)", "fields": "Id,estado,otra_ficha_id", "limit": 5})["list"]
        self.assertEqual([(x["estado"], x["otra_ficha_id"]) for x in filas], [("por_resolver", 20)])

    def test_A2_correo_en_dos_fichas_con_telefono_de_una_no_escribe(self):
        self._sembrar_ficha(21, "Uno", "8095552101", "par@ejemplo.invalid")
        self._sembrar_ficha(22, "Dos", "8095552201", "par@ejemplo.invalid")
        c, r = L.ficha_de_correo(_pedido(mensaje_id="a-2", correo="par@ejemplo.invalid", telefono="8095552101",
                                         datos={"empresa": "Par SRL"}))
        self.assertEqual((c, r["estado"], r["ficha_id"]), (200, "por_resolver", None))
        self.assertIsNone(self._ficha(21)["empresa"])

    def test_A3_corregir_la_clase_sube_a_si_y_no_toca_nada_mas(self):
        kw = dict(mensaje_id="a-3", correo="clase@ejemplo.invalid", telefono=None)
        _, r1 = L.ficha_de_correo(_pedido(clase="otro", **kw))
        total = self._total()
        c2, r2 = L.ficha_de_correo(_pedido(clase="cliente", datos={"empresa": "No entra"}, **kw))
        self.assertEqual((c2, r2), (200, r1))
        f = self._ficha(r1["ficha_id"])
        self.assertEqual((f["es_cliente"], f["empresa"], self._total()), ("si", None, total))
        L.ficha_de_correo(_pedido(clase="otro", **kw))
        self.assertEqual(self._ficha(r1["ficha_id"])["es_cliente"], "si")
        self._ejecutar('UPDATE "%s"."personas" SET es_cliente = %%s WHERE id = %%s' % base.PG_ESQUEMA, ("no", r1["ficha_id"]))
        L.ficha_de_correo(_pedido(clase="cliente", **kw))               # ya anotado: no vuelve a pisar lo puesto a mano
        self.assertEqual(self._ficha(r1["ficha_id"])["es_cliente"], "no")

    def test_A4_corregir_la_clase_de_una_ficha_que_se_unio_sube_la_que_quedo(self):
        _, r1 = L.ficha_de_correo(_pedido(mensaje_id="a-4", clase="otro", correo="union@ejemplo.invalid", telefono=None))
        self._sembrar_ficha(23, "Quedo", es_cliente="no")
        self._ejecutar('UPDATE "%s"."personas" SET unida_a = 23 WHERE id = %%s' % base.PG_ESQUEMA, (r1["ficha_id"],))
        c, _ = L.ficha_de_correo(_pedido(mensaje_id="a-4", correo="union@ejemplo.invalid", telefono=None))
        self.assertEqual((c, self._ficha(23)["es_cliente"]), (200, "si"))

    def test_A5_a_medias_y_la_ficha_paso_al_equipo_termina(self):
        self._sembrar_ficha(24, "Eq", "8095552401", "pasa@ejemplo.invalid")
        self._corto("a-5", correo="pasa@ejemplo.invalid", telefono=None, datos={"empresa": "X"})
        self._ejecutar('UPDATE "%s"."personas" SET equipo_miembro = true WHERE id = 24' % base.PG_ESQUEMA)
        c, r = L.ficha_de_correo(_pedido(mensaje_id="a-5", correo="pasa@ejemplo.invalid", telefono=None, datos={"empresa": "X"}))
        self.assertEqual((c, r["estado"], r["ficha_id"]), (200, "sin_confirmar", 24))
        self.assertIsNone(self._ficha(24)["empresa"])

    def test_A6_lo_puesto_a_mano_entre_el_calculo_y_la_escritura_no_se_pisa(self):
        self._sembrar_ficha(25, "Mano", "8095552501", "mano@ejemplo.invalid", es_cliente="no")
        original = personas.recibir
        una = {"falta": True}

        def a_mano_antes(dato, solo_contar=False, antes_de_escribir=None):
            if not solo_contar and una["falta"]:
                una["falta"] = False
                self._ejecutar('UPDATE "%s"."personas" SET empresa = %%s WHERE id = 25' % base.PG_ESQUEMA, ("A mano",))
            return original(dato, solo_contar=solo_contar, antes_de_escribir=antes_de_escribir)
        personas.recibir = a_mano_antes
        try:
            c, r = L.ficha_de_correo(_pedido(mensaje_id="a-6", correo="mano@ejemplo.invalid", telefono=None,
                                             datos={"empresa": "Del correo", "cargo": "Gerente"}))
        finally:
            personas.recibir = original
        f = self._ficha(25)
        self.assertEqual((c, f["empresa"], f["cargo"], f["es_cliente"]), (200, "A mano", "Gerente", "si"))
        self.assertIn("empresa", r["distinto"])
        self.assertFalse(personas._candado_de_ficha(25).locked())


class TestServidor(unittest.TestCase):
    """La ruta de punta a punta: llave (503 y 401 antes de leer el cuerpo), 200, y UNA línea por pedido sin datos."""

    @classmethod
    def setUpClass(cls):
        cls.url = pg_prueba.url()
        if cls.url is None:
            raise unittest.SkipTest("sin Postgres de prueba: " + pg_prueba.motivo())

    def _arrancar(self, llave):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
        s.close()
        entorno = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                   "HOME": os.path.expanduser("~"), "HOST": "127.0.0.1", "PORT": str(puerto), "PERSONAS_LUCY_LLAVE": llave,
                   "NOCODB_BASE": "http://127.0.0.1:1", "NOCODB_TOKEN": "x"}
        entorno = pg_prueba.con_url(entorno)
        self._salida = open(os.path.join(self._dir, "salida-%d.txt" % puerto), "w+b")
        proc = subprocess.Popen([sys.executable, "-B", str(RAIZ / "servidor.py")], cwd=str(RAIZ), env=entorno,
                                stdout=self._salida, stderr=subprocess.DEVNULL)
        for _ in range(1000):
            if proc.poll() is not None:
                break
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/healthz" % puerto, timeout=5).close()
                return proc, puerto
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("el servidor no levantó")

    def setUp(self):
        import tempfile
        self._dir = tempfile.mkdtemp(prefix="lucy-correo-")
        self._viejo = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = self.url
        base._pg_hilo.conn = None
        pg_prueba.STORE.reiniciar([dict(f) for f in FILAS])
        for propia in pg_prueba.PROPIAS:
            propia.reemplazar([])
        import psycopg
        with psycopg.connect(self.url, autocommit=True) as c:
            c.execute('DROP TABLE IF EXISTS "%s"."datos_de_correo"' % base.PG_ESQUEMA)
            c.execute(MIGRACION.read_text(encoding="utf-8"))

    def tearDown(self):
        base._pg_cortar_conexion()
        if self._viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._viejo

    def _post(self, puerto, cuerpo, llave):
        cab = {"Content-Type": "application/json"}
        if llave is not None:
            cab["X-Personas-Lucy-Llave"] = llave
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, L.RUTA), data=json.dumps(cuerpo).encode("utf-8"),
                                     method="POST", headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_S1_sin_variable_503_con_cualquier_llave(self):
        proc, puerto = self._arrancar("")
        try:
            self.assertEqual(self._post(puerto, _pedido(mensaje_id="s-1"), LLAVE)[0], 503)
            self.assertEqual(self._post(puerto, _pedido(mensaje_id="s-1"), None)[0], 503)
        finally:
            proc.terminate()
            proc.wait(10)

    def test_S2_llave_mala_o_ausente_401_y_no_escribe(self):
        proc, puerto = self._arrancar(LLAVE)
        try:
            self.assertEqual(self._post(puerto, _pedido(mensaje_id="s-2"), "otra")[0], 401)
            self.assertEqual(self._post(puerto, _pedido(mensaje_id="s-2"), None)[0], 401)
        finally:
            proc.terminate()
            proc.wait(10)

    def test_S3_llave_buena_200_y_una_linea_sin_datos(self):
        proc, puerto = self._arrancar(LLAVE)
        try:
            codigo, r = self._post(puerto, _pedido(mensaje_id="s-3", correo="servidor@ejemplo.invalid", telefono=None), LLAVE)
            self.assertEqual((codigo, r["estado"], r["creada"]), (200, "aplicado", True))
        finally:
            proc.terminate()
            proc.wait(10)
        salida = open(os.path.join(self._dir, "salida-%d.txt" % puerto), encoding="utf-8", errors="replace").read()
        lineas = [x for x in salida.splitlines() if "[LUCY-FICHA-CORREO]" in x]
        self.assertEqual(len(lineas), 1, salida)
        self.assertIn("codigo=200", lineas[0])
        self.assertNotIn("servidor@", salida)
        self.assertNotIn("8095", salida)


if __name__ == "__main__":
    unittest.main()
