# -*- coding: utf-8 -*-
"""Las cuatro tablas propias de Personas directo en Postgres (P3 de `disenos/cerrar-nocodb`, 19-dic-2026). Contra Postgres de verdad.

Lo que se prueba (`base.tabla_propia_pg`, la puerta de `bandeja_personas`, `personas_quitadas`, `uniones_personas`, `personas_anotaciones`):
  T1  POST: la fila queda con las columnas del cuerpo, `created_at`/`updated_at` en UTC y `created_by`/`updated_by` = `personas`;
      la respuesta trae la fila con los nombres de NocoDB (`Id`, `CreatedAt`, `UpdatedAt`).
  T2  PATCH: cambia solo las columnas del cuerpo; `updated_at`/`updated_by` se ponen; el resto queda igual. Un `null` vacía la columna.
  T3  Lectura: `where` (`eq`, `gt`, `~and`), `sort` por `Id` o `-Id`, `limit`/`offset` con `pageInfo`, y la fila borrada no sale.
  T4  Un `Id` que no existe: GET y PATCH son 404 («no existe»), no un vacío.
  T5  Lo que la puerta no escribe (columna que la base no tiene, `CreatedAt`, `created_by`, `Id` en el POST): 400 y no se guarda nada.
  T6  DELETE y rutas de enlace (`/links/`) en estas tablas: 400, nunca se ignoran.
  T7  Vacío y nulo: `""` en columna que no es texto es NULL; dict o lista se guardan como texto JSON.
  T8  Cuenta de escrituras de `base.py`: cada escritura suma 1; si la base no se abre, no salió y se descuenta; la falla se dice con 503.
  T9  Dos escrituras a la vez: dos POST dan dos filas distintas; dos PATCH de columnas distintas a la misma fila quedan los dos.
  T10 Los cuerpos que manda el programa (`personas.BANDEJA_COLUMNAS` y compañía) son columnas de la tabla propia: derivado de lo real.
  T11 Las lecturas de otras tablas (p. ej. `asistencias`) siguen yendo a NocoDB: no pasan por la puerta de Postgres.
  T12 Una lectura de estas tablas con Postgres caído es `ErrorDeLecturaPg` (no un vacío ni un 404).
  H2a-H2d  Una falla después de escribir deja la tabla como estaba (ROLLBACK); un PATCH a una fila borrada no la toca;
      la conexión de cada escritura se cierra.

Corre contra la base que da `pg_prueba` (la que levanta la prueba o `PERSONAS_PG_PRUEBA_URL`). Si falta, la prueba falla con el motivo.
"""
import os
import sys
import threading
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import pg_prueba  # noqa: E402
import doble_nocodb  # noqa: E402  (registra las cuatro tablas propias en pg_prueba)
import personas  # noqa: E402

PARES = {
    "bandeja_personas": ("T_BANDEJA_PERSONAS", doble_nocodb.T_BANDEJA),
    "personas_quitadas": ("T_PERSONAS_QUITADAS", doble_nocodb.T_QUITADAS),
    "uniones_personas": ("T_UNIONES_PERSONAS", doble_nocodb.T_UNIONES),
    "personas_anotaciones": ("T_PERSONAS_ANOTACIONES", doble_nocodb.TABLA_ANOTACIONES),
}
FILA_BANDEJA = dict(clave="clave-1", origen="por-resolver", estado="por_resolver", tipo_aviso=None, ficha_id=7, otra_ficha_id=None,
                    resultado='{"x": 1}', nombre="Ana Prueba")


def auditoria(tabla, rid):
    """Las columnas de auditoría de una fila, leídas directo de Postgres (la puerta no las muestra a NocoDB)."""
    import psycopg
    with psycopg.connect(pg_prueba.url(), autocommit=True) as c:
        with c.cursor() as cur:
            cur.execute('SELECT created_at, updated_at, created_by, updated_by FROM "%s"."%s" WHERE id = %%s' % (base.PG_ESQUEMA, tabla), (rid,))
            creado, actualizado, quien_c, quien_a = cur.fetchone()
    return {"created_at": creado, "updated_at": actualizado, "created_by": quien_c, "updated_by": quien_a}


class _Base(unittest.TestCase):
    """Pone los ids de las variables de `base` a los de la prueba y apunta `DATABASE_URL` al Postgres de prueba; al salir, restaura."""

    def setUp(self):
        self._viejo = {k: getattr(base, k) for k in ["T_BANDEJA_PERSONAS", "T_PERSONAS_QUITADAS", "T_UNIONES_PERSONAS",
                                                     "T_PERSONAS_ANOTACIONES"]}
        for nombre, (variable, tid) in PARES.items():
            setattr(base, variable, tid)
        self._url_viejo = os.environ.get("DATABASE_URL")
        url = pg_prueba.url()
        if url is None:
            self.fail("sin Postgres de prueba: " + pg_prueba.motivo())
        os.environ["DATABASE_URL"] = url
        base.estrenar_la_cuenta_de_escrituras()
        self.reiniciar({})

    def tearDown(self):
        for k, v in self._viejo.items():
            setattr(base, k, v)
        if self._url_viejo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self._url_viejo

    def reiniciar(self, filas_por_tabla):
        for nombre in PARES:
            pg_prueba.PROPIAS_POR_NOMBRE[nombre].reiniciar(list(filas_por_tabla.get(nombre, [])))

    def id_de(self, tabla):
        return dict(PARES)[tabla][1]

    def ruta(self, tabla, sufijo="/records"):
        return "/api/v2/tables/%s%s" % (self.id_de(tabla), sufijo)


class PuertaPropiaTests(_Base):
    def test_T1_post_queda_con_auditoria_y_forma_de_nocodb(self):
        antes = datetime.now(timezone.utc).replace(tzinfo=None)
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
        despues = datetime.now(timezone.utc).replace(tzinfo=None)
        self.assertIsInstance(fila["Id"], int)
        self.assertEqual(fila["clave"], "clave-1")
        self.assertEqual(fila["resultado"], '{"x": 1}')
        self.assertEqual(fila["ficha_id"], 7)
        self.assertIsNone(fila["otra_ficha_id"])
        guardada = auditoria("bandeja_personas", fila["Id"])
        self.assertEqual(guardada["created_by"], "personas")
        self.assertEqual(guardada["updated_by"], "personas")
        self.assertTrue(antes <= guardada["created_at"] <= despues, guardada["created_at"])
        self.assertTrue(antes <= guardada["updated_at"] <= despues, guardada["updated_at"])
        self.assertTrue(str(fila["CreatedAt"]).endswith("+00:00"), fila["CreatedAt"])

    def test_T2_patch_cambia_solo_lo_que_trae(self):
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
        base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": fila["Id"], "estado": "resuelto", "resuelto_por": "Tiziano"})
        leida = base.nc("GET", self.ruta("bandeja_personas", "/records/%d" % fila["Id"]))
        self.assertEqual(leida["estado"], "resuelto")
        self.assertEqual(leida["resuelto_por"], "Tiziano")
        self.assertEqual(leida["clave"], "clave-1")
        self.assertEqual(leida["ficha_id"], 7)
        base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": fila["Id"], "tipo_aviso": None})
        leida = base.nc("GET", self.ruta("bandeja_personas", "/records/%d" % fila["Id"]))
        self.assertIn("tipo_aviso", leida, "una lectura trae todas las columnas; la vacía sale en null (como NocoDB y como `personas`)")
        self.assertIsNone(leida["tipo_aviso"])
        lista = base.nc("GET", self.ruta("bandeja_personas"), query={"where": "(clave,eq,clave-1)"})["list"]
        self.assertEqual(len(lista), 1)
        self.assertIn("tipo_aviso", lista[0], "la lista también trae la columna vacía, con null")
        self.assertIsNone(lista[0]["tipo_aviso"])
        self.assertIsNone(lista[0]["acepta"], "`acepta` y `confirmada_cuando` son columnas de producción: salen en null")
        self.assertIsNone(lista[0]["confirmada_cuando"])
        self.assertEqual(auditoria("bandeja_personas", fila["Id"])["updated_by"], "personas")

    def test_T3_lista_where_sort_y_pagina(self):
        self.reiniciar({"bandeja_personas": [dict(Id=i, clave="c%d" % i, estado="contado" if i % 2 else "descartado", ficha_id=i)
                                             for i in range(1, 8)]})
        pagina = base.nc("GET", self.ruta("bandeja_personas"), query={"where": "(estado,eq,contado)~and(Id,gt,2)", "sort": "Id",
                                                                      "limit": 2, "fields": "Id,estado"})
        self.assertEqual([f["Id"] for f in pagina["list"]], [3, 5])
        self.assertEqual(pagina["pageInfo"]["totalRows"], 3)
        self.assertFalse(pagina["pageInfo"]["isLastPage"])
        self.assertEqual(set(pagina["list"][0]), {"Id", "estado"})
        desc = base.nc("GET", self.ruta("bandeja_personas"), query={"sort": "-Id", "limit": 3, "fields": "Id"})
        self.assertEqual([f["Id"] for f in desc["list"]], [7, 6, 5])
        ultima = base.nc("GET", self.ruta("bandeja_personas"), query={"where": "(estado,eq,contado)", "limit": 10, "offset": 0})
        self.assertTrue(ultima["pageInfo"]["isLastPage"])
        con_or = base.nc("GET", self.ruta("bandeja_personas"), query={"where": "(Id,eq,1)~or(Id,eq,2)", "fields": "Id"})
        self.assertEqual([f["Id"] for f in con_or["list"]], [1, 2])

    def test_T3b_fila_borrada_no_sale(self):
        self.reiniciar({"bandeja_personas": [dict(Id=1, clave="a", estado="contado"), dict(Id=2, clave="b", estado="contado")]})
        pg_prueba.PROPIAS_POR_NOMBRE["bandeja_personas"]._escribir_campo(2, "__nc_deleted", True)
        lista = base.nc("GET", self.ruta("bandeja_personas"), query={"fields": "Id"})
        self.assertEqual([f["Id"] for f in lista["list"]], [1])
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.nc("GET", self.ruta("bandeja_personas", "/records/2"))
        self.assertEqual(cm.exception.status, 404)

    def test_T4_id_que_no_existe_es_404(self):
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.nc("GET", self.ruta("bandeja_personas", "/records/999"))
        self.assertEqual(cm.exception.status, 404)
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": 999, "estado": "resuelto"})
        self.assertEqual(cm.exception.status, 404)

    def test_T5_lo_que_no_se_escribe_es_400_y_no_guarda_nada(self):
        for cuerpo in ({"clave": "x", "no_existe": 1}, {"clave": "x", "CreatedAt": "2026-01-01"}, {"clave": "x", "created_by": "yo"},
                       {"clave": "x", "Id": 5}):
            with self.assertRaises(base.ErrorDeNocodb) as cm:
                base.nc("POST", self.ruta("bandeja_personas"), body=cuerpo)
            self.assertEqual(cm.exception.status, 400, cuerpo)
        self.assertEqual(base.nc("GET", self.ruta("bandeja_personas"), query={"fields": "Id"})["list"], [])

    def test_T5b_acepta_true_es_400_claro_y_no_guarda(self):
        # H4: la bandeja guarda `acepta` como texto (esquema medido en producción; Natalia escribe «si» o «no»). Un True (booleano)
        # no es texto: la puerta lo rechaza con 400 y no escribe nada. Ningún caso antes lo pedía.
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.nc("POST", self.ruta("bandeja_personas"), body={"clave": "x", "acepta": True})
        self.assertEqual(cm.exception.status, 400)
        self.assertIn("acepta", str(cm.exception).lower() + "")
        self.assertEqual(base.nc("GET", self.ruta("bandeja_personas"), query={"fields": "Id"})["list"], [])

    def test_T6_delete_y_enlaces_son_400(self):
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
        for metodo, ruta in (("DELETE", self.ruta("bandeja_personas")),
                             ("GET", self.ruta("uniones_personas", "/links/x/records/1"))):
            with self.assertRaises(base.ErrorDeNocodb) as cm:
                base.nc(metodo, ruta, body=[{"Id": fila["Id"]}])
            self.assertEqual(cm.exception.status, 400, (metodo, ruta))
        self.assertEqual(base.nc("GET", self.ruta("bandeja_personas", "/records/%d" % fila["Id"]))["clave"], "clave-1")

    def test_T7_vacio_y_nulo_y_json(self):
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=dict(FILA_BANDEJA, ficha_id="", resultado={"a": [1, 2]}))
        self.assertIsNone(fila["ficha_id"])                       # número: «» es vacío
        self.assertEqual(fila["resultado"], '{"a": [1, 2]}')      # objeto: texto JSON
        base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": fila["Id"], "nombre": ""})
        self.assertEqual(base.nc("GET", self.ruta("bandeja_personas", "/records/%d" % fila["Id"]))["nombre"], "")

    def test_T8_cuenta_de_escrituras_y_caida(self):
        base.estrenar_la_cuenta_de_escrituras()
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
        base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": fila["Id"], "estado": "resuelto"})
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 2)
        base.nc("GET", self.ruta("bandeja_personas"))
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 2, "una lectura no cuenta")
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        base.estrenar_la_cuenta_de_escrituras()
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
        self.assertEqual(cm.exception.status, 503)
        self.assertEqual(base.escrituras_mandadas_en_este_pedido(), 0, "sin conexión no salió: se descuenta")
        self.assertEqual(base.marcar_fallo_tras_escribir(503, {"error": "x"}), {"error": "x"})

    def test_T9_dos_escrituras_a_la_vez(self):
        errores = []

        def alta(i):
            try:
                base.nc("POST", self.ruta("personas_anotaciones"), body=dict(ficha_id=i, clase="permiso", valor="si"))
            except Exception as e:  # noqa: BLE001
                errores.append(repr(e))
        hilos = [threading.Thread(target=alta, args=(i,)) for i in range(1, 9)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(errores, [])
        filas = base.nc("GET", self.ruta("personas_anotaciones"), query={"fields": "Id,ficha_id"})["list"]
        self.assertEqual(sorted(f["ficha_id"] for f in filas), list(range(1, 9)))
        self.assertEqual(len({f["Id"] for f in filas}), 8)
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)

        def cambiar(cuerpo):
            try:
                base.nc("PATCH", self.ruta("bandeja_personas"), body=dict(cuerpo, Id=fila["Id"]))
            except Exception as e:  # noqa: BLE001
                errores.append(repr(e))
        hilos = [threading.Thread(target=cambiar, args=({"estado": "resuelto"},)),
                 threading.Thread(target=cambiar, args=({"resuelto_por": "Tiziano"},))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(errores, [])
        leida = base.nc("GET", self.ruta("bandeja_personas", "/records/%d" % fila["Id"]))
        self.assertEqual((leida["estado"], leida["resuelto_por"]), ("resuelto", "Tiziano"))

    def test_T10_los_cuerpos_del_programa_son_columnas_de_la_tabla(self):
        cols = {"bandeja_personas": personas.BANDEJA_COLUMNAS, "personas_quitadas": personas.QUITAR_REGISTRO_COLUMNAS,
                "uniones_personas": personas.UNION_REGISTRO_COLUMNAS, "personas_anotaciones": personas.ANOTACIONES_COLUMNAS}
        for nombre, dic in cols.items():
            en_base = set(base._pg_columnas_de(nombre))
            self.assertTrue(set(dic) <= en_base, (nombre, set(dic) - en_base))
        cuerpo = personas._union_cuerpo_del_registro("c-1", 1, 2, {"a": 1}, {"b": 2}, "Tiziano")
        self.assertTrue(set(cuerpo) <= set(personas.UNION_REGISTRO_COLUMNAS), set(cuerpo) - set(personas.UNION_REGISTRO_COLUMNAS))
        fila = base.nc("POST", self.ruta("uniones_personas"), body=cuerpo)
        self.assertEqual(fila["estado"], "en_curso")
        self.assertEqual(fila["plan"], '{"a":1}')          # el JSON compacto que escribe el programa (`_union_json`)

    def test_T11_otras_tablas_siguen_a_nocodb(self):
        llamadas = []
        original = base._nc_directo

        def espia(method, path, body=None, query=None):
            llamadas.append((method, path))
            return {"list": [], "pageInfo": {"isLastPage": True}}
        base._nc_directo = espia
        try:
            base.nc("GET", "/api/v2/tables/%s/records" % base.T_ASISTENCIAS, query={"limit": 1})
            base.nc("GET", self.ruta("bandeja_personas"), query={"fields": "Id"})
        finally:
            base._nc_directo = original
        self.assertEqual(llamadas, [("GET", "/api/v2/tables/%s/records" % base.T_ASISTENCIAS)])

    def test_T12_postgres_caido_en_lectura_no_es_vacio(self):
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.nc("GET", self.ruta("bandeja_personas"), query={"fields": "Id"})


class EscriturasAMedias(_Base):
    """H2: lo que una escritura deja a medias o toca de más. Contra Postgres de verdad; las fallas se fuerzan con un parche de `base`
    (la lectura de la fila escrita, que va después del INSERT o del UPDATE dentro de la transacción) o con una fila borrada."""

    def crudo(self, tabla, donde, valores):
        import psycopg
        with psycopg.connect(pg_prueba.url(), autocommit=True) as c:
            with c.cursor() as cur:
                cur.execute('SELECT * FROM "%s"."%s" WHERE %s' % (base.PG_ESQUEMA, tabla, donde), valores)
                return [dict(zip([d.name for d in cur.description], f)) for f in cur.fetchall()]

    def test_H2a_falla_despues_del_alta_no_deja_fila(self):
        with mock.patch.object(base, "_fila_visible", side_effect=RuntimeError("falla despues de escribir")):
            with self.assertRaises(base.ErrorDeNocodb) as cm:
                base.nc("POST", self.ruta("bandeja_personas"), body=dict(FILA_BANDEJA, clave="falla-despues"))
        self.assertEqual(cm.exception.status, 503)
        self.assertEqual(self.crudo("bandeja_personas", "clave = %s", ("falla-despues",)), [],
                         "el INSERT ya se había hecho: la falla lo deshace (ROLLBACK), no queda una fila a medias")

    def test_H2b_falla_despues_del_cambio_no_cambia_la_fila(self):
        fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
        with mock.patch.object(base, "_fila_visible", side_effect=RuntimeError("falla despues de escribir")):
            with self.assertRaises(base.ErrorDeNocodb) as cm:
                base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": fila["Id"], "estado": "resuelto"})
        self.assertEqual(cm.exception.status, 503)
        guardada = self.crudo("bandeja_personas", "id = %s", (fila["Id"],))[0]
        self.assertEqual(guardada["estado"], "por_resolver", "el UPDATE ya se había hecho: la falla lo deshace")

    def test_H2c_cambio_a_fila_borrada_no_la_toca(self):
        self.reiniciar({"bandeja_personas": [dict(Id=1, clave="a", estado="contado"), dict(Id=2, clave="b", estado="contado")]})
        pg_prueba.PROPIAS_POR_NOMBRE["bandeja_personas"]._escribir_campo(2, "__nc_deleted", True)
        with self.assertRaises(base.ErrorDeNocodb) as cm:
            base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": 2, "estado": "resuelto"})
        self.assertEqual(cm.exception.status, 404, "una fila borrada no existe para el PATCH")
        self.assertEqual(self.crudo("bandeja_personas", "id = 2", ())[0]["estado"], "contado", "la fila borrada no cambia")
        self.assertEqual(self.crudo("bandeja_personas", "id = 1", ())[0]["estado"], "contado")

    def test_H2d_la_conexion_de_escritura_se_cierra(self):
        import psycopg
        abiertas = []
        original = psycopg.connect

        def grabar(*a, **k):
            c = original(*a, **k)
            if not k.get("autocommit"):                  # las de escritura (la lectura de columnas usa autocommit)
                abiertas.append(c)
            return c
        with mock.patch.object(psycopg, "connect", side_effect=grabar):
            fila = base.nc("POST", self.ruta("bandeja_personas"), body=FILA_BANDEJA)
            base.nc("PATCH", self.ruta("bandeja_personas"), body={"Id": fila["Id"], "estado": "resuelto"})
        self.assertEqual(len(abiertas), 2, "una conexión por escritura")
        self.assertTrue(all(c.closed for c in abiertas), "cada escritura cierra su conexión al terminar, salga bien o mal")


if __name__ == "__main__":
    unittest.main()
