# -*- coding: utf-8 -*-
"""Las filas `por_resolver` para Lucy (pieza 1 de `disenos/fichas-por-resolver-lucy`): `decisiones`, `cerrar` con `cubierto` y la llave.

Todo por el camino real: `servidor.py` en su proceso, contra el doble de NocoDB que escribe (`tests/doble_escrituras.py`, datos inventados).

  L1  `PERSONAS_LUCY_LLAVE` vacía: 503 en las dos rutas con cualquier cabecera, y NocoDB no recibe ni un pedido.
  L2  sin cabecera, vacía, mala, o con el valor de CUALQUIER otra llave de Personas: 401 aunque el cuerpo esté roto (la llave va antes del
      cuerpo), y NocoDB no recibe ni un pedido.
  L3  la pareja: con la llave de Lucy en TODAS las cabeceras de llave del programa, ninguna otra ruta POST (sacadas de lo real) contesta 2xx ni lee NocoDB.
  C1  la clasificación: un caso de cada clase y los de `otra`; el total por clase cuadra con las filas.
  C2  los hermanos: cada tipo de `PUERTA_AVISOS` (sacado de `personas.py`) que no sea de nombre ni de persona cae en `otra`, y el desconocido también.
  C3  `decisiones` no escribe; no ensucia el registro con nombres; no trae teléfonos ni correos completos.
  C4  lo que no es una fila de dato `por_resolver` (aplicada, pendiente, la marca de «Por resolver», avisos informativos) no entra.
  D1  `cerrar` `cubierto`: filas a `aplicado`, avisos a `resuelto` con quién, el nombre `ya_estaba`, `cierre` en el resultado, las fichas intactas,
      nada a `pendiente`, ninguna otra fila tocada.
  D2  `contar: true` dice exactamente lo que `cerrar` escribe y no escribe nada.
  D3  versión vieja, decisión que no existe o clase que no es `cubierto`: 409 y no escribe (todas las decisiones no cubiertas, sacadas de lo real).
  D4  una acción que no es `cubierto` (las del diseño y una inventada): 400 y no escribe.
  D5  repetir: 409 `ya_no_aplica` y no escribe. Un corte a medias se termina en la repetición sin dejar un aviso abierto sin decisión.
  D6  la relectura: si la base dice que sí y no aplica, 502 `sin_confirmar` (no dice cerrada).
  D7  pedidos mal formados: 400 y no escribe.
  D8  el `resultado` cerrado lo lee la entrada (`_entrada_leer_resultado`) sin levantar.
  G1  el guion `tools/contar_por_resolver.py`: cuenta lo mismo y no manda ni una escritura.
"""
import os
import copy
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))
import doble_escrituras  # noqa: E402
import escenarios_por_resolver as E  # noqa: E402
import personas  # noqa: E402
import personas_entrada  # noqa: E402
import personas_equipo  # noqa: E402
import personas_por_resolver as por_resolver  # noqa: E402
import personas_resolver  # noqa: E402
import doble_nocodb  # noqa: E402
import pg_prueba  # noqa: E402

GUION = RAIZ / "tools" / "contar_por_resolver.py"
TIPOS_QUE_LA_REGLA_CONOCE = ("otro_valor", "misma_persona", "llave_repetida")
ACCIONES_DEL_DISENO = ("queda_ficha", "queda_dato", "unir", "no_misma", "aparte")   # las de la pieza 4 (`completar` ya es de la pieza 2)


def _entorno_de_las_otras_llaves():
    """Una llave distinta para cada variable de llave del programa que no es la de Lucy (las `PERSONAS_EQUIPO_LLAVE_<LECTOR>` salen de `LECTORES`)."""
    variables, _ = _llaves_del_programa()
    nombres = {v for v in variables if v != "PERSONAS_LUCY_LLAVE"} | {"PERSONAS_EQUIPO_LLAVE_" + lector.upper() for lector in personas_equipo.LECTORES}
    return {v: "valor-de-%s" % v.lower() for v in nombres if not v.endswith("LLAVE_")}


def _llaves_del_programa():
    """Los nombres de variable de llave y las cabeceras de llave que el código del programa nombra (leídos de los `.py`, no tecleados)."""
    texto = "".join(p.read_text(encoding="utf-8") for p in sorted(RAIZ.glob("*.py")))
    variables = sorted(set(re.findall(r'"(PERSONAS_[A-Z_]*LLAVE[A-Z_]*)"', texto)))
    cabeceras = sorted(set(re.findall(r'"(X-Personas-[A-Za-z-]*Llave)"', texto)))
    return variables, cabeceras


def _rutas_post_del_programa():
    texto = "".join(p.read_text(encoding="utf-8") for p in sorted(RAIZ.glob("*.py")) if p.name != "personas_por_resolver.py")
    rutas = set(re.findall(r'"(/api/servicio/personas/[a-z0-9/_-]+)"', texto))
    return sorted(r for r in rutas if r not in (E.RUTA_DECISIONES, E.RUTA_CERRAR) + personas_resolver.RUTAS)


def _pedidos_de_lectura_de_bandeja(s):
    return [p for p in s.doble.pedidos if p["metodo"] == "GET"]


class TestLlave(unittest.TestCase):
    def test_L1_variable_vacia_503_y_sin_nocodb(self):
        with E.Servidor(llave="") as s:
            for ruta in (E.RUTA_DECISIONES, E.RUTA_CERRAR) + personas_resolver.RUTAS:
                for cab in ({}, {E.CABECERA: ""}, {E.CABECERA: "cualquier-cosa"}):
                    with self.subTest(ruta=ruta, cab=cab):
                        codigo, _ = s.post(ruta, {}, cabeceras=cab)
                        self.assertEqual(codigo, 503)
            self.assertEqual(s.doble.pedidos, [], "la ruta cerrada leyó NocoDB")

    def test_L2_sin_llave_buena_401_antes_del_cuerpo(self):
        entorno = _entorno_de_las_otras_llaves()
        ajenas = sorted(entorno.values())
        self.assertGreaterEqual(len(ajenas), 6, "no se encontraron las otras llaves del programa")
        with E.Servidor(entorno_extra=entorno) as s:
            malas = [{}, {E.CABECERA: ""}, {E.CABECERA: "mala"}, {E.CABECERA: E.LLAVE + "x"}, {E.CABECERA: E.LLAVE[:-1]}] + [{E.CABECERA: a} for a in ajenas]
            for ruta in (E.RUTA_DECISIONES, E.RUTA_CERRAR) + personas_resolver.RUTAS:
                for cab in malas:
                    # Un cuerpo que no es JSON: si la llave se mirara después del cuerpo, saldría 400 y no 401.
                    with self.subTest(ruta=ruta, cab=list(cab.values())):
                        codigo, _ = s.post(ruta, crudo=b"esto no es json", cabeceras=cab)
                        self.assertEqual(codigo, 401)
            self.assertEqual(s.doble.pedidos, [], "una llave mala llegó a NocoDB")

    def test_L3_la_llave_de_lucy_no_abre_ninguna_otra_ruta(self):
        _, cabeceras = _llaves_del_programa()
        rutas = _rutas_post_del_programa()
        self.assertGreaterEqual(len(rutas), 12, "no se encontraron las rutas del programa")
        entorno = _entorno_de_las_otras_llaves()
        todas = {c: E.LLAVE for c in cabeceras}
        with E.Servidor(entorno_extra=entorno) as s:
            for ruta in rutas:
                with self.subTest(ruta=ruta):
                    codigo, _ = s.post(ruta, {}, cabeceras=todas)
                    self.assertIn(codigo, (400, 401, 404), "la llave de Lucy abrió %s con %s" % (ruta, codigo))
            self.assertEqual([p for p in s.doble.pedidos if p["metodo"] != "GET"], [])
            self.assertEqual(s.doble.pedidos, [], "la llave de Lucy hizo leer NocoDB en otra ruta")
            self.assertIn("X-Personas-Equipo-Llave", todas)


class TestClasificacion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = E.Servidor().__enter__()
        cls.cuerpo = cls.s.decisiones()
        cls.pedidos = list(cls.s.doble.pedidos)
        cls.registro = cls.s.registro()

    @classmethod
    def tearDownClass(cls):
        cls.s.__exit__(None, None, None)

    def test_C1_un_caso_de_cada_clase(self):
        obtenido = {(d["tipo"], tuple(f["id"] for f in d["fichas"])): d["clase"] for d in self.cuerpo["decisiones"]}
        self.assertEqual(obtenido, E.ESPERADO)
        self.assertEqual(set(E.ESPERADO.values()), {"cubierto", "completar", "elegir_nombre", "misma_persona", "otra"})
        total = self.cuerpo["total"]
        # toda fila por_resolver que no es marca de «Por resolver» ni aviso cuenta: la de dato y la suelta
        filas_de_dato = [f for f in E.bandeja() if f["estado"] == "por_resolver" and f["origen"] != "por-resolver" and not f["tipo_aviso"]]
        self.assertEqual(total["filas"], len(filas_de_dato))
        self.assertEqual(sum(c["filas"] for c in total["por_clase"].values()), len(filas_de_dato))
        self.assertEqual(total["por_clase"]["cubierto"], {"decisiones": 3, "filas": 3, "avisos": 2})
        self.assertEqual(total["por_clase"]["completar"], {"decisiones": 1, "filas": 1, "avisos": 1})

    def test_C2_los_tipos_de_aviso_se_sacan_de_la_puerta(self):
        otros = [t for t in personas.PUERTA_AVISOS if t not in TIPOS_QUE_LA_REGLA_CONOCE]
        self.assertGreaterEqual(len(otros), 5)
        self.assertEqual(set(TIPOS_QUE_LA_REGLA_CONOCE) - set(personas.PUERTA_AVISOS), set(), "la regla nombra un tipo que la puerta no tiene")
        self.assertNotIn("tipo_que_nadie_conoce", personas.PUERTA_AVISOS)
        filas = E.bandeja()
        for i, tipo in enumerate(otros + ["tipo_que_nadie_conoce"]):
            # con el nombre contenido y el teléfono de la ficha: lo único que lo separa de `cubierto` es el TIPO de aviso
            filas.append(E.dato(100 + i, "ana", [(tipo, 1, 2)], "18095550001"))
        with E.Servidor(filas=filas) as s:
            cuerpo = s.decisiones()
            rojos = [t for t in otros if personas.PUERTA_AVISOS[t][0] is False]
            self.assertGreaterEqual(len(rojos), 2)
            for tipo in rojos:                          # los rojos de otro tipo salen como su propia decisión y son `otra`
                clases = [d["clase"] for d in cuerpo["decisiones"] if d["tipo"] == tipo]
                self.assertEqual(clases, ["otra"], tipo)
            for d in cuerpo["decisiones"]:              # y ninguna decisión de un tipo que no es de la regla es otra cosa
                if d["tipo"] not in TIPOS_QUE_LA_REGLA_CONOCE:
                    self.assertEqual(d["clase"], "otra", d["tipo"])
            sin_aviso = E.llave_de(cuerpo, "sin_aviso", ())      # los informativos y el desconocido no son un choque: quedan juntos, como `otra`
            self.assertEqual(sin_aviso["clase"], "otra")
            self.assertEqual(sin_aviso["filas"], 2 + len([t for t in otros if t not in rojos]) + 1)
            # el cubierto de la ficha 1 NO se contagia de los tipos que no son suyos
            self.assertEqual(E.llave_de(cuerpo, "otro_valor", (1,))["clase"], "cubierto")

    def test_C3_decisiones_no_escribe_ni_ensucia_el_registro(self):
        self.assertEqual([p for p in self.pedidos if p["metodo"] != "GET" and not E.es_el_paso(p)], [])
        for linea in self.registro.splitlines():
            self.assertRegex(linea, r"^\[POR-RESOLVER\] ruta=decisiones codigo=200 ms=\d+$")
        self.assertEqual(len(self.registro.splitlines()), 1)
        todo = json.dumps(self.cuerpo, ensure_ascii=False)
        for f in E.FICHAS:
            if f["telefono"]:
                self.assertNotIn(f["telefono"], todo)
            if f["email"]:
                self.assertNotIn(f["email"], todo)
        self.assertEqual(E.llave_de(self.cuerpo, "otro_valor", (1,))["fichas"][0]["telefono_ultimas4"], "0001")
        self.assertEqual(E.llave_de(self.cuerpo, "otro_valor", (1,))["fichas"][0]["correo_dominio"], "ejemplo.test")
        self.assertEqual(E.llave_de(self.cuerpo, "otro_valor", (7,))["fichas"][0], {"id": 7, "viva": False})

    def test_C4_lo_que_no_es_dato_por_resolver_no_entra(self):
        total = self.cuerpo["total"]
        # las filas 30 (aplicada), 31 (pendiente) y el aviso informativo 505 no cuentan; la marca de Por resolver (32) no entra: se cuenta aparte.
        # Cuentan las 18 de dato y la suelta 33 (origen ajeno, por_resolver: tiene que salir como `otra`, no desaparecer).
        self.assertEqual(total["filas"], 19)
        self.assertEqual(total["avisos"], 6)             # los avisos abiertos 500 a 504 y el 506 (sin fila de dato); el 505 es informativo
        self.assertEqual(total["marcas_fuera"], 1)       # la 32 (marca de «Por resolver»)

    def test_C5_la_decision_cambia_de_version_cuando_cambia_la_ficha(self):
        otra = copy.deepcopy(E.FICHAS)
        otra[0]["nombre"] = "Ana Maria Perez Gil de Soto"
        with E.Servidor(fichas=otra) as s2:
            nueva = s2.decisiones()
        a, b = E.llave_de(self.cuerpo, "otro_valor", (1,)), E.llave_de(nueva, "otro_valor", (1,))
        self.assertEqual(a["decision"], b["decision"])
        self.assertNotEqual(a["version"], b["version"])


class TestCerrar(unittest.TestCase):
    def _cubierto(self, s, ficha=1):
        d = E.llave_de(s.decisiones(), "otro_valor", (ficha,))
        self.assertEqual(d["clase"], "cubierto")
        return d

    def _pedido(self, d, **extra):
        return dict({"decision": d["decision"], "version": d["version"], "accion": "cubierto", "quien_pidio": "Rosi"}, **extra)

    def test_D1_cubierto_cierra_sin_tocar_nada_mas(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            antes = copy.deepcopy(s.doble.tablas)
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d))
            self.assertEqual((codigo, r["estado"], r["filas_de_dato"], r["avisos"]), (200, "cerrada", 2, 1), r)
            # solo PATCH a la bandeja, tres: el aviso primero y luego las dos filas de dato
            esc = s.escrituras()
            self.assertEqual([(p["metodo"], p["ruta"]) for p in esc], [("PATCH", "/api/v2/tables/%s/records" % E.T_BANDEJA)] * 3)
            self.assertEqual([p["cuerpo"]["Id"] for p in esc], [500, 1, 2])
            self.assertFalse(any(p["cuerpo"].get("estado") == "pendiente" for p in esc), "devolvió algo a pendiente")
            self.assertEqual(s.doble.tablas[E.T_PERSONAS], antes[E.T_PERSONAS], "una ficha cambió")
            for i in (1, 2):
                f = s.fila(i)
                self.assertEqual(f["estado"], "aplicado")
                res = json.loads(f["resultado"])
                self.assertEqual(res["valores"]["nombre"]["resultado"], "ya_estaba")
                self.assertEqual(res["valores"]["telefono_meta"]["resultado"], "ya_estaba")
                self.assertEqual(res["estado"], "aplicado")
                self.assertEqual(res["cierre"]["por"], "Lucy (por Rosi)")
                self.assertEqual((res["cierre"]["accion"], res["cierre"]["regla"]), ("cubierto", "nombre_contenido_en_la_ficha"))
                self.assertTrue(res["cierre"]["cuando"])
                self.assertEqual(f["nombre"], {1: "ana perez", 2: "ANÁ MARÍA"}[i], "el dato de la fila cambió")
            av = s.fila(500)
            self.assertEqual((av["estado"], av["resuelto_por"]), ("resuelto", "Lucy (por Rosi)"))
            self.assertTrue(av["resuelto_en"])
            # todo lo demás de la bandeja, igual
            for fila in antes[E.T_BANDEJA]:
                if fila["Id"] not in (1, 2, 500):
                    self.assertEqual(s.fila(fila["Id"]), fila, "tocó la fila %s" % fila["Id"])
            # y esa decisión ya no sale
            self.assertFalse(any(x["decision"] == d["decision"] for x in s.decisiones()["decisiones"]))
            for linea in s.registro().splitlines():
                self.assertRegex(linea, r"^\[POR-RESOLVER\] ruta=(decisiones|cerrar) codigo=\d+ ms=\d+$")

    def test_D1b_sin_fila_de_aviso_tambien_cierra(self):
        with E.Servidor() as s:
            d = self._cubierto(s, ficha=14)
            self.assertEqual((d["filas"], d["avisos"]), (1, 0))
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d, quien_pidio="regla"))
            self.assertEqual((codigo, r["avisos"]), (200, 0))
            self.assertEqual(s.fila(16)["estado"], "aplicado")
            self.assertEqual(json.loads(s.fila(16)["resultado"])["cierre"]["por"], "Lucy (por regla)")

    def test_D2_contar_dice_lo_que_escribiria_y_no_escribe(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            s.doble.pedidos.clear()
            codigo, contado = s.post(E.RUTA_CERRAR, self._pedido(d, contar=True))
            self.assertEqual(codigo, 200)
            self.assertEqual(s.escrituras(), [], "contar escribió")
            self.assertEqual((contado["contar"], contado["estado"]), (True, "contado"))
            codigo, real = s.post(E.RUTA_CERRAR, self._pedido(d))
            self.assertEqual(codigo, 200)
            self.assertEqual(contado["escribiria"], len(s.escrituras()))
            for k in ("decision", "filas_de_dato", "avisos", "filas_quedan", "avisos_quedan"):
                self.assertEqual(contado[k], real[k], k)

    def test_D3_version_vieja_inexistente_o_clase_que_no_es_cubierto(self):
        with E.Servidor() as s:
            cuerpo = s.decisiones()
            d = self._cubierto(s)
            s.doble.pedidos.clear()
            casos = [("versión vieja", dict(self._pedido(d), version="0" * 40)), ("no existe", dict(self._pedido(d), decision="f" * 40))]
            no_cubiertas = [x for x in cuerpo["decisiones"] if x["clase"] != "cubierto"]
            self.assertEqual(len(no_cubiertas), len(cuerpo["decisiones"]) - 3)      # tres `cubierto` en el doble (fichas 1, 13 y 14)
            casos += [("clase %s" % x["clase"], self._pedido(x)) for x in no_cubiertas]
            for nombre, pedido in casos:
                with self.subTest(nombre):
                    codigo, r = s.post(E.RUTA_CERRAR, pedido)
                    self.assertEqual(codigo, 409, r)
                    self.assertIn(r["estado"], ("ya_no_aplica", "clase_no_permite"))
            self.assertEqual(s.escrituras(), [], "un 409 escribió")

    def test_D3b_la_ficha_cambio_despues_de_pedir_las_decisiones(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            s.doble.tablas[E.T_PERSONAS][0]["nombre"] = "Otra Persona Distinta"     # el nombre de la ficha ya no contiene al del dato
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d))
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"))
            self.assertEqual(s.escrituras(), [])

    def test_D4_las_otras_acciones_no_estan_en_esta_pieza(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            s.doble.pedidos.clear()
            for accion in ACCIONES_DEL_DISENO + ("accion_inventada", "CUBIERTO", ""):
                with self.subTest(accion):
                    codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d, accion=accion))
                    self.assertEqual(codigo, 400, r)
            self.assertEqual(s.escrituras(), [])

    def test_D5_repetir_no_escribe_y_un_corte_se_termina(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            self.assertEqual(s.post(E.RUTA_CERRAR, self._pedido(d))[0], 200)
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d))
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"))
            self.assertEqual(s.escrituras(), [])
        # corte a medias: la tercera escritura (la última, una fila de dato) falla; la repetición termina
        doble = _DobleQueSeCorta(corta_en=3)
        with E.Servidor(doble=doble) as s:
            d = self._cubierto(s)
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d))
            self.assertEqual((codigo, r["estado"]), (502, "sin_confirmar"), r)
            self.assertEqual(s.fila(500)["estado"], "resuelto")
            self.assertEqual(s.fila(2)["estado"], "por_resolver")
            nuevo = self._cubierto(s)               # la decisión sigue saliendo (su fila de dato sigue `por_resolver`)
            self.assertNotEqual(nuevo["version"], d["version"])
            self.assertEqual((nuevo["filas"], nuevo["avisos"]), (1, 0))
            self.assertEqual(s.post(E.RUTA_CERRAR, self._pedido(d))[1]["estado"], "ya_no_aplica")   # con la versión vieja no escribe
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(nuevo))
            self.assertEqual((codigo, r["estado"]), (200, "cerrada"), r)
            self.assertEqual([s.fila(i)["estado"] for i in (1, 2, 500)], ["aplicado", "aplicado", "resuelto"])
            avisos_abiertos = [f for f in s.doble.tablas[E.T_BANDEJA] if f["Id"] == 500 and f["estado"] != "resuelto"]
            self.assertEqual(avisos_abiertos, [], "quedó un aviso abierto sin decisión")

    def test_D6_si_la_base_dice_si_y_no_aplica_no_se_dice_cerrada(self):
        doble = _DobleQueIgnora()
        with E.Servidor(doble=doble) as s:
            d = self._cubierto(s)
            codigo, r = s.post(E.RUTA_CERRAR, self._pedido(d))
            self.assertEqual((codigo, r["estado"]), (502, "sin_confirmar"), r)
            self.assertNotEqual(r.get("estado"), "cerrada")

    def test_D7_pedidos_mal_formados(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            s.doble.pedidos.clear()
            ok = self._pedido(d)
            malos = [{}, [], "texto", None, {k: v for k, v in ok.items() if k != "version"}, {k: v for k, v in ok.items() if k != "quien_pidio"},
                     dict(ok, extra=1), dict(ok, contar="si"), dict(ok, contar=1), dict(ok, decision=5), dict(ok, version=""), dict(ok, accion=None),
                     dict(ok, quien_pidio=""), dict(ok, quien_pidio="   "), dict(ok, quien_pidio="x" * 61), dict(ok, quien_pidio=7),
                     dict(ok, quien_pidio="Ro\nsi")]
            for pedido in malos:
                with self.subTest(pedido=str(pedido)[:60]):
                    self.assertEqual(s.post(E.RUTA_CERRAR, pedido)[0], 400)
            self.assertEqual(s.post(E.RUTA_CERRAR, crudo=b"no es json")[0], 400)
            self.assertEqual(s.escrituras(), [])
            for malo in ([], {"contar": 1}, {"otra": True}, "x"):
                self.assertEqual(s.post(E.RUTA_DECISIONES, malo)[0], 400)

    def test_D8_la_entrada_lee_el_resultado_cerrado(self):
        with E.Servidor() as s:
            d = self._cubierto(s)
            s.post(E.RUTA_CERRAR, self._pedido(d))
            resumen = personas_entrada._entrada_leer_resultado(s.fila(1)["resultado"])
            self.assertEqual(resumen["valores"]["nombre"]["resultado"], "ya_estaba")


class TestGuion(unittest.TestCase):
    def test_G1_el_guion_cuenta_y_no_escribe(self):
        with E.Servidor() as s:
            entorno = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "HOME": os.path.expanduser("~")}
            entorno = pg_prueba.con_url(entorno)      # todo se lee de Postgres (DATABASE_URL)
            antes = copy.deepcopy(s.doble.tablas)
            s.doble.pedidos.clear()
            p = subprocess.run([sys.executable, "-B", str(GUION)], env=entorno, capture_output=True, text=True, timeout=120, cwd=str(RAIZ))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("cubierto, modo que solo cuenta: cerraría 3 de 3 filas de dato y 2 avisos; escribiría 5 escrituras; 0 decisiones sin contar", p.stdout)
            self.assertIn("completar, modo que solo cuenta: cerraría 1 de 1 filas de dato y 1 avisos; escribiría 3 escrituras; 0 decisiones sin contar", p.stdout)
            self.assertIn("total: cerraría 4 filas de dato (estado aplicado) y 3 avisos (estado resuelto); escribiría 8 escrituras; 0 decisiones sin contar", p.stdout)
            self.assertEqual(s.escrituras(), [])
            self.assertEqual(s.doble.tablas, antes)
            for f in E.FICHAS:
                self.assertNotIn(f["nombre"], p.stdout)
            self.assertNotRegex(p.stdout, r"\d{9,}")
            # Las conexiones del guion no pueden escribir: con el guion importado, Postgres rechaza una escritura.
            escribe = ("import sys, runpy; runpy.run_path(%r); import base\n"
                       "try:\n    base.escribir_columnas_de_ficha({'Id': 1, 'caras': '[]'}); print('ESCRIBIO')\n"
                       "except base.ErrorDeNocodb as e:\n    print('RECHAZADA', type(e.__cause__).__name__)\n" % str(GUION))
            q = subprocess.run([sys.executable, "-B", "-c", escribe], env=entorno, capture_output=True, text=True, timeout=60, cwd=str(RAIZ))
            self.assertIn("RECHAZADA ReadOnlySqlTransaction", q.stdout, q.stdout + q.stderr[-600:])


class _DobleQueSeCorta(doble_escrituras.DobleEscrituras):
    """Su PATCH número `corta_en` a la bandeja contesta 500 (una vez): un corte a medias de `cerrar`."""

    def __init__(self, corta_en, **kw):
        super().__init__(**kw)
        self.corta_en, self.parches = corta_en, 0

    def _toca_el_corte(self):
        self.parches += 1                  # cuenta los PATCH de todas las tablas, como antes: la ficha, el aviso, la fila de dato...
        return self.parches == self.corta_en

    def responder(self, metodo, ruta, query, cuerpo):
        if metodo == "PATCH" and self._toca_el_corte():
            with self._cerrojo:
                self.pedidos.append({"metodo": metodo, "ruta": ruta, "query": {}, "cuerpo": cuerpo})
            return 500, {"msg": "doble: corte a medias"}
        return super().responder(metodo, ruta, query, cuerpo)

    def decidir_escritura(self, datos):    # las filas de las tablas propias (P3) van a Postgres: su PATCH también cuenta
        if datos.get("metodo") == "PATCH" and self._toca_el_corte():
            return {"accion": "falla"}
        return {"accion": "normal"}


class _DobleQueIgnora(doble_escrituras.DobleEscrituras):
    """El PATCH contesta 200 con la fila y no la cambia: la base que dice que sí y no aplica."""

    def responder(self, metodo, ruta, query, cuerpo):
        if metodo == "PATCH":
            with self._cerrojo:
                self.pedidos.append({"metodo": metodo, "ruta": ruta, "query": {}, "cuerpo": cuerpo})
            return 200, cuerpo
        return super().responder(metodo, ruta, query, cuerpo)

    def decidir_escritura(self, datos):
        return {"accion": "miente" if datos.get("metodo") == "PATCH" else "normal"}


if __name__ == "__main__":
    unittest.main()


class TestCompletar(unittest.TestCase):
    """La acción `completar` (pieza 2): escribe el nombre del dato en la ficha por la puerta del portal, anota la línea en `Notas` y cierra.
      K1  el cierre real: nombre de la ficha = el del dato, una sola línea en `Notas` con el nombre de antes, el resto de la ficha intacto, filas
          `aplicado` con `cierre` (accion, antes, ahora), aviso `resuelto`; la entrada lee bien la fila cerrada.
      K2  `contar: true` dice exactamente lo que se escribe: su huella es la de las escrituras que salen de verdad; no escribe nada.
      K3  repetir con la misma versión: 409 `ya_no_aplica`, nada se escribe, la línea de `Notas` no se duplica.
      K4  la decisión cambió entre leer y cerrar (la ficha cambió de nombre, o una fila ya se cerró a mano): 409, nada se escribe.
      K5  un corte a medias (la ficha ya tiene el nombre y la fila no se cerró): la repetición la ve como `cubierto` y la termina sin
          duplicar la línea de `Notas`.
      K6  la acción `completar` solo sale en una decisión de clase `completar` (una `cubierto` la rechaza sin escribir).
    """

    FICHA = 2                  # «Luis», con el teléfono del dato: clase `completar`
    DATO_FILAS = (3,)          # la fila de dato «Luis Alberto Mota»
    AVISO = 501

    def _d(self, s):
        d = E.llave_de(s.decisiones(), "otro_valor", (self.FICHA,))
        self.assertEqual(d["clase"], "completar", d)
        return d

    def _ped(self, d, accion="completar", **extra):
        return dict({"decision": d["decision"], "version": d["version"], "accion": accion, "quien_pidio": "Tiziano"}, **extra)

    def _ficha(self, s, Id=FICHA):
        return next(f for f in s.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == Id)

    def _escrituras_reales(self, s):
        """Las escrituras que salieron al doble, como (tabla, método, cuerpo): lo que `contar` tiene que haber dicho."""
        return [{"tabla": p["ruta"].split("/")[4], "metodo": p["metodo"], "cuerpo": p["cuerpo"]} for p in s.escrituras()]

    def test_K1_cierre_real_nombre_notas_y_filas(self):
        with E.Servidor() as s:
            antes = copy.deepcopy(self._ficha(s))
            d = self._d(s)
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(d))
            self.assertEqual((codigo, r["estado"]), (200, "cerrada"), r)
            despues = self._ficha(s)
            self.assertEqual(despues["nombre"], "Luis Alberto Mota")
            linea = [x for x in str(despues.get("notas") or "").split("\n") if "nombre completado por Lucy" in x]
            self.assertEqual(len(linea), 1, despues.get("notas"))
            self.assertIn("antes: «Luis»", linea[0])
            self.assertNotIn("18095550002", linea[0])
            for campo in ("telefono", "telefono_2", "email", "email_2", "nombre_whatsapp", "credito", "quitada_el"):
                self.assertEqual(despues.get(campo), antes.get(campo), campo)
            self.assertEqual(s.fila(3)["estado"], "aplicado")
            self.assertEqual(s.fila(self.AVISO)["estado"], "resuelto")
            cierre = json.loads(s.fila(3)["resultado"])["cierre"]
            self.assertEqual((cierre["accion"], cierre["nombre_antes"], cierre["nombre_ahora"]), ("completar", "Luis", "Luis Alberto Mota"))
            self.assertIsNotNone(personas_entrada._entrada_leer_resultado(s.fila(3)["resultado"]))

    def test_K2_contar_dice_lo_que_escribe_y_no_escribe(self):
        with E.Servidor() as s:
            d = self._d(s)
            codigo, c = s.post(E.RUTA_CERRAR, self._ped(d, contar=True))
            self.assertEqual((codigo, c["estado"], c["contar"]), (200, "contado", True), c)
            self.assertEqual(s.escrituras(), [], "contar escribió algo")
            self.assertEqual(self._ficha(s)["nombre"], "Luis")
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(d))
            self.assertEqual((codigo, r["estado"]), (200, "cerrada"), r)
            reales = self._escrituras_reales(s)
            self.assertEqual(c["escribiria"], len(reales), (c, reales))
            self.assertEqual(r["escritas"], len(reales))
            # la huella de lo que salió de verdad (tabla, método y cuerpo) es la que contó el modo que solo cuenta
            self.assertEqual(por_resolver._huella(reales), c["huella"])
            self.assertEqual(r["huella"], c["huella"])

    def test_K3_repetir_no_escribe_ni_duplica_la_linea(self):
        with E.Servidor() as s:
            d = self._d(s)
            self.assertEqual(s.post(E.RUTA_CERRAR, self._ped(d))[0], 200)
            notas_1 = self._ficha(s)["notas"]
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(d))
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"), r)
            self.assertEqual(s.escrituras(), [])
            self.assertEqual(self._ficha(s)["notas"], notas_1)
            self.assertEqual(str(notas_1).count("nombre completado por Lucy"), 1)

    def test_K4_la_decision_cambio_entre_leer_y_cerrar_no_se_escribe(self):
        # a) la ficha cambió de nombre después de leer
        with E.Servidor() as s:
            d = self._d(s)
            self._ficha(s)["nombre"] = "Luis Mota"
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(d))
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"), r)
            self.assertEqual(s.escrituras(), [])
            self.assertEqual(self._ficha(s)["nombre"], "Luis Mota")
        # b) alguien cerró la fila a mano en Sesiones después de leer
        with E.Servidor() as s:
            d = self._d(s)
            s.fila(3)["estado"] = "aplicado"
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(d))
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"), r)
            self.assertEqual(s.escrituras(), [])
            self.assertEqual(self._ficha(s)["nombre"], "Luis")

    def test_K5_corte_a_medias_se_termina_sin_duplicar(self):
        # PATCH 1 = la ficha (la puerta), PATCH 2 = el aviso, PATCH 3 = la fila de dato: el corte cae en la fila
        doble = _DobleQueSeCorta(corta_en=3)
        with E.Servidor(doble=doble) as s:
            d = self._d(s)
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(d))
            self.assertEqual((codigo, r["estado"]), (502, "sin_confirmar"), r)
            self.assertEqual(self._ficha(s)["nombre"], "Luis Alberto Mota")
            self.assertEqual(s.fila(3)["estado"], "por_resolver")
            nueva = E.llave_de(s.decisiones(), "otro_valor", (self.FICHA,))
            self.assertEqual(nueva["clase"], "cubierto")      # ya tiene el nombre: lo que queda se cierra como `cubierto`
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(nueva, accion="cubierto"))
            self.assertEqual((codigo, r["estado"]), (200, "cerrada"), r)
            self.assertEqual(s.fila(3)["estado"], "aplicado")
            self.assertEqual(s.fila(self.AVISO)["estado"], "resuelto")
            self.assertEqual(str(self._ficha(s)["notas"]).count("nombre completado por Lucy"), 1)

    def test_K6_completar_solo_en_su_clase(self):
        with E.Servidor() as s:
            cubierta = E.llave_de(s.decisiones(), "otro_valor", (1,))
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, self._ped(cubierta, accion="completar"))
            self.assertEqual((codigo, r["estado"]), (409, "clase_no_permite"), r)
            self.assertEqual(s.escrituras(), [])


def _aviso_de_produccion(Id=600, ficha_id=2, nombre="Luis Alberto Mota", telefono_dicho="18095550002", extra_valores=None):
    """Un aviso SIN fila de dato, con la forma de los 15 de producción (medida el 12-dic, solo GET): `nombre` y `telefono_dicho` llenos,
    `telefono_meta` vacío, `resultado` con `accion`, `estado` y `valores` (nombre no guardado; teléfono ya estaba)."""
    valores = {"nombre": "no_guardado", "telefono": "ya_estaba"}
    valores.update(extra_valores or {})
    return {"Id": Id, "clave": "aviso-" + "b" * 40, "origen": "google", "estado": "por_resolver", "tipo_aviso": "otro_valor",
            "ficha_id": ficha_id, "otra_ficha_id": None,
            "resultado": json.dumps({"accion": "sin_cambios", "estado": "por_resolver", "valores": valores,
                                     "avisos": [{"tipo": "otro_valor", "ficha_id": ficha_id, "otra_ficha_id": None}]}, sort_keys=True),
            "nombre": nombre, "telefono_meta": None, "telefono_dicho": telefono_dicho, "id_whatsapp": None, "correo": None,
            "CreatedAt": "2026-10-27T10:00:01Z"}


class TestCompletarSoloAviso(unittest.TestCase):
    """`completar` de una decisión que nace SOLO de un aviso (sin fila de dato): el nombre sale del aviso (`nombre`), el teléfono que
    se compara sale de `telefono_dicho`. Pruebas por el camino real (servidor y doble).
      A1  `contar` dice lo que escribiría (2: la ficha y el aviso) y no escribe nada; la huella es la de lo que sale de verdad.
      A2  el cierre real: nombre de la ficha = el del aviso, una línea en `Notas` con el de antes, el aviso `resuelto` con `cierre`.
      A3  repetir: 409 `ya_no_aplica`, nada se escribe.
      A4  seguridad: si el teléfono dictado es de OTRA ficha, la decisión sale `otra` y `completar` da 409 sin escribir.
      A5  seguridad: si el nombre de la ficha no está contenido en el del aviso, sale `elegir_nombre` y `completar` da 409.
      A6  seguridad: si la ficha cambió de nombre después de leer, 409 `ya_no_aplica` y nada se escribe.
    """

    def _s(self, filas):
        return E.Servidor(filas=filas)

    def test_A1_contar_dice_lo_que_escribe(self):
        with self._s([_aviso_de_produccion()]) as s:
            d = E.llave_de(s.decisiones(), "otro_valor", (2,))
            self.assertEqual(d["clase"], "completar", d)
            self.assertEqual((d["filas"], d["avisos"]), (0, 1))
            codigo, c = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "Tiziano", "contar": True})
            self.assertEqual((codigo, c["estado"], c["escribiria"]), (200, "contado", 2), c)
            self.assertEqual(s.escrituras(), [])
            self.assertEqual(next(f for f in s.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == 2)["nombre"], "Luis")
            codigo, r = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "Tiziano"})
            self.assertEqual((codigo, r["estado"]), (200, "cerrada"), r)
            reales = [{"tabla": p["ruta"].split("/")[4], "metodo": p["metodo"], "cuerpo": p["cuerpo"]} for p in s.escrituras()]
            self.assertEqual(len(reales), c["escribiria"])
            self.assertEqual(por_resolver._huella(reales), c["huella"])

    def test_A2_cierre_real_con_rastro(self):
        with self._s([_aviso_de_produccion()]) as s:
            d = E.llave_de(s.decisiones(), "otro_valor", (2,))
            codigo, r = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "Tiziano"})
            self.assertEqual((codigo, r["estado"]), (200, "cerrada"), r)
            ficha = next(f for f in s.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == 2)
            self.assertEqual(ficha["nombre"], "Luis Alberto Mota")
            lineas = [x for x in str(ficha.get("notas") or "").split("\n") if "nombre completado por Lucy" in x]
            self.assertEqual(len(lineas), 1)
            self.assertIn("antes: «Luis»", lineas[0])
            self.assertEqual(ficha["telefono"], "18095550002")
            aviso = s.fila(600)
            self.assertEqual(aviso["estado"], "resuelto")
            cierre = json.loads(aviso["resultado"])["cierre"]
            self.assertEqual((cierre["accion"], cierre["nombre_antes"], cierre["nombre_ahora"]), ("completar", "Luis", "Luis Alberto Mota"))

    def test_A3_repetir_no_escribe(self):
        with self._s([_aviso_de_produccion()]) as s:
            d = E.llave_de(s.decisiones(), "otro_valor", (2,))
            self.assertEqual(s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "T"})[0], 200)
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "T"})
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"), r)
            self.assertEqual(s.escrituras(), [])

    def test_A4_telefono_de_otra_ficha_sale_como_otra(self):
        with self._s([_aviso_de_produccion(telefono_dicho="18095550009")]) as s:     # 9 es de la ficha 9
            d = E.llave_de(s.decisiones(), "otro_valor", (2,))
            self.assertEqual(d["clase"], "otra")
            codigo, r = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "T"})
            self.assertEqual((codigo, r["estado"]), (409, "clase_no_permite"), r)
            self.assertEqual(s.escrituras(), [])

    def test_A5_nombre_que_no_contiene_al_de_la_ficha_sale_elegir(self):
        with self._s([_aviso_de_produccion(nombre="Ana Maria")]) as s:
            d = E.llave_de(s.decisiones(), "otro_valor", (2,))
            self.assertEqual(d["clase"], "elegir_nombre")
            codigo, r = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "T"})
            self.assertEqual((codigo, r["estado"]), (409, "clase_no_permite"), r)
            self.assertEqual(s.escrituras(), [])

    def test_A6_la_ficha_cambio_despues_de_leer(self):
        with self._s([_aviso_de_produccion()]) as s:
            d = E.llave_de(s.decisiones(), "otro_valor", (2,))
            next(f for f in s.doble.tablas[doble_nocodb.T_PERSONAS] if f["Id"] == 2)["nombre"] = "Luis Mota"
            s.doble.pedidos.clear()
            codigo, r = s.post(E.RUTA_CERRAR, {"decision": d["decision"], "version": d["version"], "accion": "completar", "quien_pidio": "T"})
            self.assertEqual((codigo, r["estado"]), (409, "ya_no_aplica"), r)
            self.assertEqual(s.escrituras(), [])
