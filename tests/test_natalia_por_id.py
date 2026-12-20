# -*- coding: utf-8 -*-
"""Lo que Natalia le pide a Personas en su propio programa (encargo natalia-por-id, contrato en la carpeta de la sala):
leer fichas por Id y escribir un campo de identidad aprobado. Contra Postgres de verdad (`pg_prueba`); datos inventados.

  F1  fichas con `{}`: igual que antes (todas las filas).
  F2  fichas con `{"ids": [...]}`: solo esas, con las filas crudas; las unidas y las quitadas salen con sus marcas.
  F3  un id que no existe no sale; los repetidos cuentan una vez.
  F4  tope de 100 ids distintos: 101 → 400; 100 → 200.
  F5  forma mala de `ids` o de cuerpo → 400.
  I1  campo: escribe el valor aprobado, sobrescribe el que había, deja `updated_by` = personas y relee la fila.
  I2  campo: repetir el mismo pedido → `ya_estaba`, no escribe, no imprime, no falla.
  I3  campo: si el valor cambió desde la propuesta → 409 `valor_antes_cambio` con los dos valores, sin escribir.
  I4  campo: ficha unida o quitada → 409 `no_viva`, sin escribir; id que no existe → 404.
  I5  campo: forma mala (campo que no es de identidad, id, quien vacío, correo mal hecho, claves de más) → 400, sin escribir.
  I6  campo: el correo se guarda en minúsculas y casa sin importar mayúsculas (`ya_estaba`).
  I6c campo: un correo que la ficha ya tiene con mayúsculas casa con el pedido en minúsculas (`ya_estaba`).
  I7  campo: dos escrituras a la vez en el mismo campo: una gana y la otra recibe `valor_antes_cambio`; la base queda con la ganadora.
  I8  campo: el registro de la escritura (`[NATALIA-CAMPO]`) dice quién y qué campo, no el valor; la bandeja de avisos no cambia.
  I9  campo: solo toca la columna pedida.
  I10 campo: toma el candado de la ficha y espera a quien lo tenga (no solo el de teléfono).
  H1  HTTP campo: sin llave, con llave mala o con la de lectura: 401 y la ficha no cambia.
  H2  HTTP campo: con la llave buena: 200 y escribe.
  H3  HTTP campo: variable vacía: 401 aunque la cabecera venga vacía.
  H4  HTTP fichas con `ids`: sin llave de lectura 401; con ella 200 con las filas pedidas.
"""
import contextlib
import io
import os
import sys
import threading
import types
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import pg_prueba  # noqa: E402
import personas_lectura  # noqa: E402
import personas_natalia as pn  # noqa: E402
import test_natalia_escritura as tne  # noqa: E402  (la base de pruebas, `_Base`, la tabla de la bandeja y `_arrancar`)

S = types.SimpleNamespace(T_PERSONAS=pn._base.T_PERSONAS)
CABECERA_ESCRITURA = pn.CABECERA_LLAVE
CABECERA_LECTURA = "X-Personas-Lectura-Llave"
LLAVE_ESCRITURA = "llave-de-prueba-natalia-por-id"
LLAVE_LECTURA = "lectura-de-prueba"


def _fila_pg(rid):
    import psycopg
    with psycopg.connect(pg_prueba.url(), connect_timeout=10) as c, c.cursor() as cur:
        cur.execute('SELECT nombre, email, nombre_whatsapp, telefono, updated_by, updated_at FROM "%s"."personas" WHERE id = %%s'
                    % pn._base.PG_ESQUEMA, (rid,))
        f = cur.fetchone()
    return {"nombre": f[0], "email": f[1], "nombre_whatsapp": f[2], "telefono": f[3], "updated_by": f[4], "updated_at": f[5]}


def _poner(rid, columna, valor):
    import psycopg
    assert columna in ("email", "nombre"), columna
    with psycopg.connect(pg_prueba.url(), connect_timeout=10) as c, c.cursor() as cur:
        cur.execute('UPDATE "%s"."personas" SET "%s" = %%s WHERE id = %%s' % (pn._base.PG_ESQUEMA, columna), (valor, rid))


def _filas_bandeja():
    import psycopg
    with psycopg.connect(pg_prueba.url(), connect_timeout=10) as c, c.cursor() as cur:
        cur.execute('SELECT count(*) FROM "%s"."bandeja_personas"' % pn._base.PG_ESQUEMA)
        return cur.fetchone()[0]


def _pedido(**kw):
    base = {"id": 1, "campo": "nombre", "valor": "Ana Nueva", "quien": "Tiziano", "valor_antes": "Ana Prueba"}
    base.update(kw)
    return base


class _Base(tne._Base):
    """La base de `test_natalia_escritura` (Postgres de prueba, tabla `personas` con las fichas BASE de partida)."""


class FichasPorIdTest(_Base):
    def test_F1_sin_ids_igual_que_antes(self):
        c, filas = personas_lectura.fichas(S, {})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), list(range(1, 9)))

    def test_F2_ids_trae_solo_esas_con_unidas_y_quitadas(self):
        c, filas = personas_lectura.fichas(S, {"ids": [4, 5, 1]})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), [1, 4, 5])
        por_id = {f["Id"]: f for f in filas}
        self.assertEqual(por_id[4]["unida_a"], 1)
        self.assertTrue(por_id[5]["quitada_el"])

    def test_F3_id_inexistente_no_sale_y_repetidos_cuentan_una_vez(self):
        c, filas = personas_lectura.fichas(S, {"ids": [1, 1, 999]})
        self.assertEqual(c, 200)
        self.assertEqual([f["Id"] for f in filas], [1])
        c, filas = personas_lectura.fichas(S, {"ids": [999]})
        self.assertEqual((c, filas), (200, []))

    def test_F4_tope_de_100(self):
        c, r = personas_lectura.fichas(S, {"ids": list(range(1, 102))})
        self.assertEqual(c, 400)
        self.assertIn("100", r["error"])
        c, filas = personas_lectura.fichas(S, {"ids": list(range(1, 101))})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), list(range(1, 9)))

    def test_F5_forma_mala_da_400(self):
        malos = ["x", ["ids"], None, {"ids": "1"}, {"ids": [0]}, {"ids": [-3]}, {"ids": [True]}, {"ids": [1.0]},
                 {"ids": [1], "otra": 1}, {"otra": [1]}]
        for cuerpo in malos:
            c, _r = personas_lectura.fichas(S, cuerpo)
            self.assertEqual(c, 400, cuerpo)


class CampoIdentidadTest(_Base):
    def test_I1_escribe_sobrescribe_y_deja_quien_del_servidor(self):
        c, r = pn.campo_identidad(_pedido())
        self.assertEqual((c, r["estado"]), (200, "guardado"))
        self.assertEqual(r["ficha"]["nombre"], "Ana Nueva")
        f = _fila_pg(1)
        self.assertEqual(f["nombre"], "Ana Nueva")
        self.assertEqual(f["updated_by"], "personas")
        self.assertIsNotNone(f["updated_at"])

    def test_I2_repetir_no_cambia_ni_falla(self):
        pn.campo_identidad(_pedido())
        antes = _fila_pg(1)
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            c, r = pn.campo_identidad(_pedido())
        self.assertEqual((c, r["estado"]), (200, "ya_estaba"))
        self.assertEqual(salida.getvalue(), "")
        self.assertEqual(_fila_pg(1), antes)

    def test_I3_valor_cambiado_desde_la_propuesta_da_409_y_no_escribe(self):
        pn.campo_identidad(_pedido(valor="Ana Nueva"))                   # la ficha ya lleva «Ana Nueva»
        antes = _fila_pg(1)
        c, r = pn.campo_identidad(_pedido(valor="Ana Tres", valor_antes="Ana Prueba"))
        self.assertEqual((c, r["estado"]), (409, "valor_antes_cambio"))
        self.assertEqual(r["valor_antes"], "Ana Prueba")
        self.assertEqual(r["valor_actual"], "Ana Nueva")
        self.assertEqual(_fila_pg(1), antes)

    def test_I4_unida_quitada_y_inexistente(self):
        antes1, antes5 = _fila_pg(1), _fila_pg(5)
        c, r = pn.campo_identidad(_pedido(id=4, valor="Dani X", valor_antes="Dani Prueba"))
        self.assertEqual((c, r["estado"]), (409, "no_viva"))
        self.assertEqual(r["viva"]["Id"], 1)
        c, r = pn.campo_identidad(_pedido(id=5, valor="Eva X", valor_antes="Eva Prueba"))
        self.assertEqual((c, r["estado"]), (409, "no_viva"))
        self.assertIsNone(r["viva"])
        self.assertEqual(_fila_pg(1), antes1)
        self.assertEqual(_fila_pg(5), antes5)
        c, r = pn.campo_identidad(_pedido(id=999))
        self.assertEqual(c, 404)

    def test_I5_forma_mala_da_400_sin_escribir(self):
        antes = _fila_pg(1)
        malos = [
            {"id": 1, "campo": "nombre", "valor": "X", "quien": "T"},                       # faltan claves
            _pedido(extra=1),                                                              # clave de más
            _pedido(id=0), _pedido(id=True), _pedido(id="1"),
            _pedido(campo="telefono"), _pedido(campo="bsuid"),
            _pedido(quien="   "), _pedido(quien=None),
            _pedido(valor="   "), _pedido(valor=None),
            _pedido(valor_antes=5),
            _pedido(campo="email", valor="no-es-correo", valor_antes=""),
        ]
        for cuerpo in malos:
            c, _r = pn.campo_identidad(cuerpo)
            self.assertEqual(c, 400, cuerpo)
        self.assertEqual(_fila_pg(1), antes)

    def test_I6_correo_en_minusculas_y_casa_sin_mayusculas(self):
        c, r = pn.campo_identidad(_pedido(id=2, campo="email", valor="ANA@Ejemplo.TEST", valor_antes=""))
        self.assertEqual((c, r["estado"]), (200, "guardado"))
        self.assertEqual(_fila_pg(2)["email"], "ana@ejemplo.test")
        c, r = pn.campo_identidad(_pedido(id=2, campo="email", valor="Ana@ejemplo.test", valor_antes=""))
        self.assertEqual((c, r["estado"]), (200, "ya_estaba"))

    def test_I6b_nombre_whatsapp_sin_valor_previo(self):
        c, r = pn.campo_identidad(_pedido(id=3, campo="nombre_whatsapp", valor="Carla W", valor_antes=None))
        self.assertEqual((c, r["estado"]), (200, "guardado"))
        self.assertEqual(_fila_pg(3)["nombre_whatsapp"], "Carla W")

    def test_I6c_correo_guardado_con_mayusculas_casa_con_el_pedido_en_minusculas(self):
        _poner(2, "email", "Mayus@Ejemplo.test")
        antes = _fila_pg(2)
        c, r = pn.campo_identidad(_pedido(id=2, campo="email", valor="mayus@ejemplo.test", valor_antes="Mayus@Ejemplo.test"))
        self.assertEqual((c, r["estado"]), (200, "ya_estaba"))
        self.assertEqual(_fila_pg(2), antes)

    def test_I10_espera_el_candado_de_la_ficha(self):
        candado = pn._personas._candado_de_ficha(1)
        resultado = []
        hilo = threading.Thread(target=lambda: resultado.append(pn.campo_identidad(_pedido(valor="Ana Lock"))))
        candado.acquire()
        try:
            hilo.start()
            hilo.join(0.5)
            self.assertTrue(hilo.is_alive(), "campo_identidad no esperó el candado de la ficha")
            self.assertEqual(_fila_pg(1)["nombre"], "Ana Prueba")
        finally:
            candado.release()
        hilo.join(10)
        self.assertEqual(resultado[0][1]["estado"], "guardado")

    def test_I7_dos_escrituras_a_la_vez_una_gana_y_la_otra_da_409(self):
        resultados = []
        barrera = threading.Barrier(2)

        def llamar(valor):
            barrera.wait()
            resultados.append(pn.campo_identidad(_pedido(valor=valor, valor_antes="Ana Prueba")))

        hilos = [threading.Thread(target=llamar, args=(v,)) for v in ("Ana Hilo A", "Ana Hilo B")]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        estados = sorted((c, r["estado"]) for c, r in resultados)
        self.assertEqual(estados, [(200, "guardado"), (409, "valor_antes_cambio")])
        ganadora = [r["valor"] for c, r in resultados if c == 200][0]
        self.assertEqual(_fila_pg(1)["nombre"], ganadora)

    def test_I8_registro_con_quien_y_campo_sin_valor_y_sin_avisos(self):
        antes_bandeja = _filas_bandeja()
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            c, _r = pn.campo_identidad(_pedido())
        self.assertEqual(c, 200)
        linea = [l for l in salida.getvalue().splitlines() if l.startswith("[NATALIA-CAMPO]")]
        self.assertEqual(linea, ["[NATALIA-CAMPO] persona_id=1 quien=Tiziano campo=nombre"])
        self.assertNotIn("Ana Nueva", salida.getvalue())
        self.assertEqual(_filas_bandeja(), antes_bandeja)

    def test_I9_solo_toca_la_columna_pedida(self):
        antes = _fila_pg(1)
        pn.campo_identidad(_pedido())
        despues = _fila_pg(1)
        for col in ("email", "nombre_whatsapp", "telefono"):
            self.assertEqual(despues[col], antes[col], col)


class LlavesCampoHTTPTest(unittest.TestCase):
    """El servidor del repo como proceso aparte. La llave de escritura se mira ANTES del cuerpo y de la base."""
    RUTA_CAMPO = "/api/servicio/personas/natalia/campo"
    RUTA_FICHAS = "/api/servicio/personas/fichas"

    @classmethod
    def setUpClass(cls):
        if not pg_prueba.url():
            raise unittest.SkipTest("saltada: %s" % pg_prueba.motivo())
        cls.antes_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = pg_prueba.url()
        cls.ficha = pg_prueba.FichasPG()
        cls.ficha.reiniciar([dict(f) for f in tne.BASE])
        cls.procesos = []
        cls.puerto = tne._arrancar(cls, LLAVE_ESCRITURA, "llave-memoria-de-prueba")

    @classmethod
    def tearDownClass(cls):
        for p in cls.procesos:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=10)
        if cls.antes_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = cls.antes_url

    def _post(self, ruta, cuerpo, cab, puerto=None):
        import json
        import urllib.error
        import urllib.request
        cab = dict(cab, **{"Content-Type": "application/json"})
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto or self.puerto, ruta),
                                     data=json.dumps(cuerpo).encode("utf-8"), method="POST", headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_H1_sin_llave_mala_o_de_lectura_da_401_y_no_escribe(self):
        antes = _fila_pg(1)
        for cab in ({}, {CABECERA_ESCRITURA: "otra"}, {CABECERA_LECTURA: LLAVE_LECTURA}):
            c, _r = self._post(self.RUTA_CAMPO, _pedido(), cab)
            self.assertEqual(c, 401, cab)
        self.assertEqual(_fila_pg(1), antes)

    def test_H2_con_la_llave_buena_escribe(self):
        c, r = self._post(self.RUTA_CAMPO, _pedido(valor="Ana Por HTTP", valor_antes="Ana Prueba"),
                          {CABECERA_ESCRITURA: LLAVE_ESCRITURA})
        self.assertEqual((c, r["estado"]), (200, "guardado"))
        self.assertEqual(_fila_pg(1)["nombre"], "Ana Por HTTP")

    def test_H3_variable_vacia_nace_cerrada(self):
        c, _r = self._post(self.RUTA_CAMPO, _pedido(), {CABECERA_ESCRITURA: ""}, puerto=self.puerto_vacio)
        self.assertEqual(c, 401)

    def test_H4_fichas_con_ids_pide_la_llave_de_lectura(self):
        c, _r = self._post(self.RUTA_FICHAS, {"ids": [1]}, {})
        self.assertEqual(c, 401)
        c, filas = self._post(self.RUTA_FICHAS, {"ids": [1, 4]}, {CABECERA_LECTURA: LLAVE_LECTURA})
        self.assertEqual(c, 200)
        self.assertEqual(sorted(f["Id"] for f in filas), [1, 4])


if __name__ == "__main__":
    unittest.main()
