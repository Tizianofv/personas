# -*- coding: utf-8 -*-
"""El crédito al unir y al quitar la unión, y la casilla fuera del programa (paso 8 de `disenos/credito-a-caja`). Contra Postgres de
verdad (`pg_prueba`). Caja es su doble (`doble_caja`), con `separar` como lo dice `CONTRATO-CAJA.md` sobre los movimientos de prueba.

  U1  dos fichas con crédito se unen: la que queda ve la suma y no se mueve ni un movimiento.
  U2  quitar la unión devuelve a cada una lo suyo, dos veces seguidas y con tres fichas en cadena; con parte gastada el total no cambia.
  U3  Caja caída antes de empezar: no se toca nada. Caja que falla, corta o tarda al repartir: se dice, queda `deshaciendo` y repetir
      lo termina sin mover dos veces. 20 a la vez: un solo reparto. Base caída: no se llama a Caja para escribir.
  U4  la casilla `personas.credito` borrada: las mismas lecturas, unir, quitar, crear y editar.
  U5  las rutas de crédito no existen.
  U6  lo que dice la pantalla (se ejecutan las funciones de `pagina/personas.js`).
"""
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

import asistencias_sesiones  # noqa: E402
import base  # noqa: E402
import doble_caja  # noqa: E402
import pagos_caja  # noqa: E402
import personas  # noqa: E402
import personas_natalia as pn  # noqa: E402
import personas_portal_escritura  # noqa: E402
import pg_prueba  # noqa: E402
import test_credito_de_caja as tc  # noqa: E402

E, sql = tc.E, tc.sql
COLUMNAS_UNION = ("clave text, estado text, queda_id bigint, sobra_id bigint, plan text, antes text, creada_por text, creada_en text, "
                  "terminada_en text, deshecha_por text, deshecha_en text")


def saldo(i):
    f = sql("SELECT saldo FROM {E}.caja_credito_saldo WHERE persona_id = %s", i)
    return float(f[0][0]) if f else 0.0


def movimientos():
    return sorted((p, float(m), k) for p, m, k in sql("SELECT persona_id, monto, llave FROM {E}.mov_prueba"))


def gasta(ficha, cuanto):
    sql("INSERT INTO {E}.mov_prueba (persona_id, monto) VALUES (%s, %s)", ficha, -cuanto)


class _Caja(tc._Base):
    """Fichas 1 (900), 2 (50) y 3 (200), ninguna unida."""
    SIN_COLUMNA = False

    def setUp(self):
        super().setUp()
        pg_prueba.FichasPG().reiniciar([{"Id": i, "nombre": "Prueba %d" % i, "telefono": "1809000000%d" % i if i < 3 else "", "credito": 7777}
                                        for i in (1, 2, 3, 4)])
        pg_prueba.TablaPropiaPG("uniones_personas", COLUMNAS_UNION, {}).reiniciar([])
        sql("CREATE TABLE {E}.mov_prueba (persona_id bigint, monto numeric, llave text UNIQUE)")
        for p, m in ((1, 900), (2, 50), (3, 200)):
            sql("INSERT INTO {E}.mov_prueba (persona_id, monto) VALUES (%s, %s)", p, m)
        tc.vista()
        if self.SIN_COLUMNA:
            sql("ALTER TABLE {E}.personas DROP COLUMN credito")
        base._pg_cortar_conexion()
        base._pg_meta["columnas"] = None
        personas._union_tirar_caches()
        self.caja = doble_caja.DobleCaja({})
        self.caja.al_separar = self.separar_como_caja
        self.addCleanup(doble_caja.activar_en_personas(self.caja))
        self.parche(mock.patch.object(asistencias_sesiones, "cambiar_enlaces", return_value=set()))
        self.n = 0

    def separar_como_caja(self, c):
        q, v, k = c["persona_id"], c["devuelta_id"], c["idempotencia"]
        if not c.get("quien"):
            return 400, {"ok": False, "motivo": "pedido_malo"}
        previo = sql("SELECT monto FROM {E}.mov_prueba WHERE llave = %s", k + ":queda")
        if previo:
            return 200, {"ok": True, "guardado": True, "movido": float(previo[0][0]), "saldo_queda": saldo(q), "saldo_vuelve": saldo(v),
                         "ya": True}
        if any(r[0] for r in sql("SELECT unida_a FROM {E}.personas WHERE id IN (%s, %s)", q, v)):
            return 409, {"ok": False, "guardado": False, "motivo": "sigue_unida"}
        falta = -saldo(q)
        if falta <= 0:
            return 200, {"ok": True, "guardado": False, "movido": 0.0, "saldo_queda": saldo(q), "saldo_vuelve": saldo(v), "ya": False}
        if saldo(v) < falta:
            return 409, {"ok": False, "guardado": False, "motivo": "insuficiente"}
        sql("INSERT INTO {E}.mov_prueba VALUES (%s, %s, %s), (%s, %s, %s)", q, falta, k + ":queda", v, -falta, k + ":vuelve")
        return 200, {"ok": True, "guardado": True, "movido": falta, "saldo_queda": saldo(q), "saldo_vuelve": saldo(v), "ya": False}

    def unir(self, a, b):
        self.n += 1
        personas._union_tirar_caches()
        codigo, d = personas.unir_fichas(a, b, {"nombre": "queda"}, "clave-union-%04d" % self.n, "Prueba")
        self.assertEqual((codigo, d.get("estado")), (200, "unida"), d)
        return d

    def quitar(self, ficha):
        personas._union_tirar_caches()
        return personas.deshacer_union(ficha, "Prueba")

    def quitada(self, ficha):
        codigo, d = self.quitar(ficha)
        self.assertEqual((codigo, d.get("estado")), (200, "deshecha"), d)
        return d

    def foto(self):
        return (sql("SELECT * FROM {E}.personas ORDER BY id"), sql("SELECT * FROM {E}.uniones_personas ORDER BY id"), movimientos())

    def estado(self):
        return [r[0] for r in sql("SELECT estado FROM {E}.uniones_personas ORDER BY id")]

    def total(self):
        return sum(saldo(i) for i in (1, 2, 3, 4))


class U1_Unir(_Caja):
    def test_revisar_dice_cuanto_hay_y_cuanto_queda(self):
        codigo, d = personas.revisar_union(2, 1)
        self.assertEqual((codigo, d["unible"], d["motivos"], d["queda"]["id"]), (200, True, [], 1), d)
        self.assertEqual(d["credito"], {"queda": 900, "sobra": 50, "junto": 950})
        self.assertNotIn("credito", [c["casilla"] for c in d["casillas"]])

    def test_sin_credito_no_dice_nada_de_credito(self):
        sql("DELETE FROM {E}.mov_prueba")
        personas._union_tirar_caches()
        d = personas.revisar_union(1, 2)[1]
        self.assertEqual((d["unible"], "credito" in d), (True, False), d)

    def test_suma_sin_mover_ni_un_movimiento(self):
        antes = movimientos()
        self.unir(1, 2)
        self.assertEqual((saldo(1), saldo(2)), (950, 0))
        self.assertEqual(movimientos(), antes)
        self.assertEqual(self.caja.separaciones, [])


class U2_Quitar(_Caja):
    def test_dos_veces_cada_una_vuelve_con_lo_suyo(self):
        antes = movimientos()
        for _ in range(2):
            self.unir(1, 2)
            d = self.quitada(1)
            self.assertEqual(d["credito"], {"queda": 900, "sobra": 50, "movido": 0})
            self.assertEqual((saldo(1), saldo(2), movimientos()), (900, 50, antes))
        llaves = {c["idempotencia"] for c in self.caja.separaciones}
        self.assertEqual(llaves, {"personas:separar:1", "personas:separar:2"})

    def test_gastado_de_mas_sale_de_la_que_vuelve(self):
        self.unir(1, 2)
        gasta(1, 940)
        d = self.quitada(1)
        self.assertEqual(d["credito"], {"queda": 0, "sobra": 10, "movido": 40})
        self.assertEqual((saldo(1), saldo(2)), (0, 10))

    def test_tres_en_cadena(self):
        self.unir(2, 3)
        self.assertEqual(saldo(2), 250)
        self.unir(1, 2)
        self.assertEqual((saldo(1), saldo(2), saldo(3)), (1150, 0, 0))
        gasta(1, 1140)
        self.assertEqual(self.total(), 10 + 0)
        self.quitada(1)
        self.assertEqual((saldo(1), saldo(2), self.total()), (0, 10, 10))
        self.quitada(2)
        self.assertEqual((self.total(), min(saldo(i) for i in (1, 2, 3))), (10, 0))

    def test_ya_estaba_deshecha_dice_los_saldos_de_hoy(self):
        uid = self.unir(1, 2)["union_id"]
        self.quitada(1)
        llamadas = len(self.caja.separaciones)
        codigo, d = personas.deshacer_union(1, "Prueba", union_visto=uid)
        self.assertEqual((codigo, d["ya_estaba"], d["credito"]), (200, True, {"queda": 900, "sobra": 50}), d)
        self.assertEqual(len(self.caja.separaciones), llamadas)


class U3_Fallas(_Caja):
    def preparar(self):
        self.unir(1, 2)
        gasta(1, 940)

    def nada_tocado(self):
        antes = self.foto()
        codigo, d = self.quitar(1)
        self.assertEqual((codigo, d["motivo"], d["puede_deshacer"]), (503, "caja_no_contesto", True), d)
        self.assertIn("No se tocó nada", d["error"])
        self.assertEqual(self.foto(), antes)

    def test_caja_caida_desde_el_principio(self):
        self.preparar()
        self.caja.caida = True
        self.nada_tocado()

    def test_caja_cerrada(self):
        self.preparar()
        self.caja.al_separar = lambda c: (503, {"ok": False, "guardado": False, "motivo": "no_abierta"})
        self.nada_tocado()

    def test_sin_llave_configurada(self):
        self.preparar()
        with mock.patch.object(base, "PERSONAS_CAJA_LLAVE", ""):
            self.nada_tocado()

    def falla_al_repartir(self, falla, guardo):
        """La primera llamada (la pregunta) contesta bien; la segunda (el reparto) falla con `falla`."""
        self.preparar()
        veces = []
        self.soltar = threading.Event()

        def al_separar(c):
            veces.append(1)
            return falla(c) if len(veces) == 2 else self.separar_como_caja(c)

        self.caja.al_separar = al_separar
        codigo, d = self.quitar(1)
        self.assertEqual((codigo, d["motivo"], d["puede_deshacer"]), (503, "credito_sin_repartir", True), d)
        self.assertIn("no se confirmó el reparto", d["error"])
        self.assertEqual(self.estado(), ["deshaciendo"])
        self.assertEqual(self.total(), 210)          # 10 de las dos y 200 de la tercera ficha
        self.soltar.set()                            # la que se quedó esperando guarda ahora, cuando ya se le dejó de esperar
        for _ in range(600 if guardo else 0):
            if (saldo(1), saldo(2)) == (0, 10):
                break
            time.sleep(0.1)
        self.assertEqual((saldo(1), saldo(2)), (0, 10) if guardo else (-40, 50))
        self.caja.corte_tras_guardar = False
        d = self.quitada(1)
        self.assertEqual(d["credito"], {"queda": 0, "sobra": 10, "movido": 40})
        self.assertEqual((saldo(1), saldo(2), self.estado()), (0, 10, ["deshecha"]))
        self.assertEqual(len([m for m in movimientos() if m[2]]), 2)

    def test_caja_falla_al_repartir(self):
        self.falla_al_repartir(lambda c: (503, {"ok": False, "guardado": False, "motivo": "sin_base"}), False)

    def test_respuesta_perdida_despues_de_guardar(self):
        def falla(c):
            self.separar_como_caja(c)
            return 500, {"ok": False, "guardado": "no_se_sabe", "motivo": "no_se_sabe"}
        self.falla_al_repartir(falla, True)

    def test_caja_tarda_mas_que_el_tope(self):
        def falla(c):
            self.soltar.wait(60)                     # Caja no contesta hasta que Personas ya contestó: más lenta que cualquier tope
            return self.separar_como_caja(c)
        self.parche(mock.patch.object(base, "CAJA_TOPE_SEG", 3))
        self.falla_al_repartir(falla, True)

    def test_la_que_vuelve_no_alcanza(self):
        self.preparar()
        veces = []

        def al_separar(c):
            veces.append(1)
            if len(veces) == 2:
                return 409, {"ok": False, "guardado": False, "motivo": "insuficiente"}
            return self.separar_como_caja(c)

        self.caja.al_separar = al_separar
        codigo, d = self.quitar(1)
        self.assertEqual((codigo, d["motivo"], self.estado()), (503, "credito_sin_repartir", ["deshaciendo"]), d)
        self.assertIn("Avisa a Tiziano", d["error"])
        self.assertEqual(self.total(), 210)

    def test_20_a_la_vez(self):
        self.preparar()
        salidas = []

        def uno():
            salidas.append(personas.deshacer_union(1, "Prueba", union_visto=1))

        hilos = [threading.Thread(target=uno) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(120)
        self.assertEqual([(c, d["estado"]) for c, d in salidas], [(200, "deshecha")] * 20)
        self.assertEqual((saldo(1), saldo(2)), (0, 10))
        self.assertEqual(len([m for m in movimientos() if m[2]]), 2)

    def test_base_caida(self):
        self.preparar()
        antes = self.foto()
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://postgres@127.0.0.1:1/nada?connect_timeout=2"}):
            base._pg_cortar_conexion()
            codigo, d = self.quitar(1)
            self.assertEqual((codigo, d["motivo"]), (502, "no_se_pudo_comprobar"), d)
        base._pg_cortar_conexion()
        self.assertEqual((self.foto(), self.caja.separaciones), (antes, []))


class U4_SinLaCasilla(tc.V1_Sale_de_la_vista):
    """Todo lo de V1 (cada lectura sale de la vista), con la casilla borrada de la tabla."""

    def setUp(self):
        super().setUp()
        sql("ALTER TABLE {E}.personas DROP COLUMN credito")
        base._pg_cortar_conexion()
        base._pg_meta["columnas"] = None
        personas._union_tirar_caches()

    def test_crear_y_editar(self):
        codigo, d = pn.asegurar({"identidad": "18090000077"})
        self.assertEqual((codigo, d["accion"], d["ficha"]["credito"]), (200, "creada", 0), d)
        fila = base.escribir_ficha_de_puerta("POST", {"nombre": "Nueva"})
        self.assertNotIn("credito", fila)
        self.assertNotIn("credito", base.escribir_ficha_de_puerta("PATCH", {"Id": fila["Id"], "nombre": "Otra"}))


class U4_UnirSinLaCasilla(U1_Unir):
    SIN_COLUMNA = True


class U4_QuitarSinLaCasilla(U2_Quitar):
    SIN_COLUMNA = True


class U4_LaCasillaNoSeToca(_Caja):
    def test_con_la_casilla_puesta_nadie_la_lee_ni_la_escribe(self):
        self.assertEqual(personas._union_leer_ficha(1, ["credito"])["credito"], 900)      # la casilla dice 7777
        self.unir(1, 2)
        self.quitada(1)
        pn.asegurar({"identidad": "18090000077"})
        self.assertEqual([float(r[0]) if r[0] is not None else None for r in sql("SELECT credito FROM {E}.personas ORDER BY id")],
                         [7777, 7777, 7777, 7777, None])
        for metodo, cuerpo in (("POST", {"credito": 5}), ("PATCH", {"Id": 1, "credito": 5})):
            with self.assertRaises(base.ErrorDeNocodb):
                base.escribir_ficha_de_puerta(metodo, cuerpo)
        with self.assertRaises(base.ErrorDeLecturaPg):
            base.nc("GET", "/api/v2/tables/%s/records" % base.T_PERSONAS, query={"where": "(credito,gt,0)", "fields": "Id"})


class U5_RutasFuera(unittest.TestCase):
    def test_no_hay_ruta_de_credito(self):
        import servidor
        rutas = set(servidor.LECTURA_POST) | set(servidor.NATALIA_ESCRITURA_RUTAS) | set(servidor.ESCRITURA_RUTAS)
        self.assertEqual([r for r in rutas if "credito" in r], [])
        self.assertEqual([n for n in dir(servidor) if "FINANZAS_PERSONAS" in n], [])


class U6_Pantalla(unittest.TestCase):
    def js(self, expresion):
        texto = (RAIZ / "pagina" / "personas.js").read_text(encoding="utf-8")
        partes = []
        for desde, hasta in (("  var NO_SE_SABE", "\n  }\n"), ("  function montoCredito", "  // La nota del crédito pasa")):
            i = texto.index(desde)
            j = texto.index(hasta, i)
            partes.append(texto[i:j + (len(hasta) if hasta == "\n  }\n" else 0)])
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", "".join(partes) + "JSON.stringify(%s)" % expresion],
                           capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout)

    def test_al_unir(self):
        self.assertEqual(self.js('avisoDeUnirCredito(950, 900, 50)'),
                         "Su crédito será RD$950: RD$900 de esta y RD$50 de la otra.")

    def test_al_quitar(self):
        self.assertEqual(self.js('notaCredito({queda: 1, sobra: 2, credito: {queda: 0, sobra: 10, movido: 40}})'),
                         " Crédito: la ficha 1 queda con RD$0 y la ficha 2 con RD$10. RD$40 del crédito junto ya se había gastado: "
                         "se descontaron de la ficha 2.")
        self.assertEqual(self.js('[notaCredito({queda: 1, sobra: 2, credito: {queda: 900, sobra: 50, movido: 0}}), notaCredito({})]'),
                         [" Crédito: la ficha 1 queda con RD$900 y la ficha 2 con RD$50.", ""])


if __name__ == "__main__":
    unittest.main()
