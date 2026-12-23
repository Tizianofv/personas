# -*- coding: utf-8 -*-
"""La llave de solo leer de Finanzas (`FINANZAS_PERSONAS_LLAVE`, cabecera `X-Finanzas-Personas-Llave`) abre
`POST /api/servicio/personas/creditos-vivos` y NINGUNA otra ruta.

  C1  variable ausente, vacía o en blancos: sin cabecera, vacía, mala o cualquier valor da 401; la de Registro sigue abriendo.
  C2  con la variable puesta: sin llave, vacía, mala y casi-buena dan 401; la buena da lo mismo que da la de Registro.
  C3  la llave solo vale en SU cabecera, y la de Registro no vale en la de Finanzas.
  C4  la base no contesta: 502 con las dos llaves, nunca una lista vacía.
  C5  con la llave de Finanzas en todas las cabeceras, ninguna otra ruta del servidor la acepta: las de llave dan 401 y las que no
      piden llave (páginas, estáticos, salud, entrada por pase) contestan igual que sin ella.
  C6  ninguna ruta declarada en el código se queda fuera de ese recorrido.
"""
import ast
import json
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))

import doble_nocodb as doble_mod  # noqa: E402
import personas_equipo  # noqa: E402
import personas_pagina  # noqa: E402
import personas_por_resolver  # noqa: E402
import personas_proveedores  # noqa: E402
import personas_reconocimiento  # noqa: E402
import servidor  # noqa: E402
import test_buscar_finanzas as fin  # noqa: E402
import test_contrato_rutas as ctr  # noqa: E402

LLAVE = "llave-de-prueba-finanzas-solo-leer"
VARIABLE = "FINANZAS_PERSONAS_LLAVE"
CABECERA = "X-Finanzas-Personas-Llave"
REGISTRO = "X-Personas-Registro-Llave"
RUTA = "/api/servicio/personas/creditos-vivos"
MALAS = (None, "", "llave-mala", LLAVE + "x", LLAVE[:-1])


def _crudo(puerto, verbo, ruta, cabeceras, cuerpo=None):
    """(código, bytes) tal cual, sin seguir redirecciones."""
    class SinSeguir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    datos = None if verbo == "GET" else json.dumps({} if cuerpo is None else cuerpo).encode()
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=datos, method=verbo,
                                 headers=dict({"Content-Type": "application/json"}, **cabeceras))
    try:
        with urllib.request.build_opener(SinSeguir).open(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _pedir(puerto, valor, cabecera=CABECERA, cuerpo=None):
    codigo, datos = _crudo(puerto, "POST", RUTA, {} if valor is None else {cabecera: valor}, cuerpo)
    return codigo, json.loads(datos)


def rutas_con_llave():
    """Todo lo que pide llave o cookie, salido de las tablas y constantes del servidor. Sin `creditos-vivos`."""
    rutas = set(fin.rutas_del_servidor())
    rutas.add(("POST", fin.BUSCAR))
    rutas.add(("POST", servidor.PROYECTOS_FICHAS_TELEFONO_RUTA))
    for ruta in (list(servidor.POR_RESOLVER_RUTAS) + list(servidor.LUCY_SERVICIO_RUTAS) + list(personas_reconocimiento.RUTAS)
                 + list(servidor.NATALIA_ESCRITURA_RUTAS)):
        rutas.add(("POST", ruta))
    rutas.add(("GET", personas_proveedores.RUTA))
    rutas.add(("POST", fin._concreta(personas_proveedores.RUTA_PRECIO.replace(r"\d{1,9}", "1"))))
    rutas.add(("GET", personas_pagina.UI_YO))
    for patron, (nombre, _, _) in servidor.PORTAL_LECTURA.items():
        if nombre in personas_pagina.UI_LECTURAS:
            rutas.add(("GET", personas_pagina.UI_PREFIJO + fin._concreta(patron)))
    for patron, (nombre, _, _) in servidor.PORTAL_ESCRITURA.items():
        if nombre in personas_pagina.UI_ESCRITURAS:
            rutas.add(("POST", personas_pagina.UI_PREFIJO + fin._concreta(patron)))
    rutas.discard(("POST", RUTA))
    return sorted(rutas)


def rutas_sin_llave():
    """Lo que el servidor contesta sin llave: salud, entrada por pase, «Salir», páginas y un estático."""
    rutas = [servidor.SALUD_RUTA, personas_pagina.RUTA_ENTRADA, personas_pagina.RUTA_SALIR, "/no-existe"]
    rutas += [fin._concreta(p.replace(r"\d{1,9}", "1")) for p in personas_pagina.RUTAS_DE_PAGINA]
    rutas += sorted(personas_pagina.ESTATICOS)
    return [("GET", r) for r in rutas]


def _entorno(**cambios):
    entorno = {v: "valor-distinto-%d" % i for i, v in enumerate(fin.variables_de_llave())}
    entorno["COMPRAS_LLAVE_SERVICIO"] = "valor-distinto-compras"
    entorno["PERSONAS_REGISTRO_LLAVE"] = ctr.LLAVE_REGISTRO
    entorno["PERSONAS_LECTURA_LLAVE"] = doble_mod.LLAVE_LECTURA
    entorno[VARIABLE] = LLAVE
    entorno.update(cambios)
    return {k: v for k, v in entorno.items() if v is not None}


class SinVariable(unittest.TestCase):
    def test_C1_ausente_vacia_o_en_blancos_no_abre(self):
        for valor in (None, "", "   "):
            proceso, puerto, doble = ctr._arrancar(_entorno(**{VARIABLE: valor}))
            try:
                for enviada in (None, "", "   ", "llave-mala", LLAVE):
                    self.assertEqual(_pedir(puerto, enviada)[0], 401, (valor, enviada))
                self.assertEqual(_pedir(puerto, ctr.LLAVE_REGISTRO, REGISTRO)[0], 200, valor)
            finally:
                ctr._parar(proceso, doble)


class ConLaLlave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proceso, cls.puerto, cls.doble = ctr._arrancar(_entorno())

    @classmethod
    def tearDownClass(cls):
        ctr._parar(cls.proceso, cls.doble)

    def test_C2_sin_llave_o_mala_401_y_la_buena_igual_que_registro(self):
        for valor in MALAS:
            self.assertEqual(_pedir(self.puerto, valor), (401, servidor.ERROR_LLAVE), valor)
        nueva = _pedir(self.puerto, LLAVE)
        self.assertEqual(nueva[0], 200, nueva)
        self.assertTrue(nueva[1]["fichas"], "sin fichas no se compara nada")
        self.assertEqual(nueva, _pedir(self.puerto, ctr.LLAVE_REGISTRO, REGISTRO))
        self.assertEqual(_pedir(self.puerto, LLAVE, cuerpo={"x": 1})[0], 400)

    def test_C3_cada_llave_en_su_cabecera(self):
        for cabecera in fin.cabeceras_de_llave():
            if cabecera != CABECERA:
                self.assertEqual(_pedir(self.puerto, LLAVE, cabecera)[0], 401, cabecera)
        self.assertEqual(_pedir(self.puerto, ctr.LLAVE_REGISTRO)[0], 401)

    def test_C5_no_abre_ninguna_otra_ruta(self):
        cabeceras = {c: LLAVE for c in fin.cabeceras_de_llave()}
        cabeceras.update({"Authorization": "Bearer " + LLAVE, "X-Personas-Ui": "1", "X-Personas-Portal-Quien": "alguien",
                          "X-Personas-Portal-Tipo": "A", "X-Personas-Cuenta-Quien": "alguien", "X-Personas-Natalia-Quien": "alguien"})
        self.assertIn(CABECERA, cabeceras)
        rutas = rutas_con_llave()
        self.assertGreaterEqual(len(rutas), 70)
        lecturas = self.doble.lecturas
        malas = []
        for verbo, ruta in rutas:
            codigo, _ = _crudo(self.puerto, verbo, ruta, cabeceras, {"q": "prueba", "ids": [1], "fila": 1})
            if codigo != 401:
                malas.append((verbo, ruta, codigo))
        self.assertEqual(malas, [], "rutas que la llave de Finanzas no debía abrir")
        for verbo, ruta in rutas_sin_llave():
            self.assertEqual(_crudo(self.puerto, verbo, ruta, cabeceras), _crudo(self.puerto, verbo, ruta, {}), ruta)
        self.assertEqual(self.doble.lecturas, lecturas)
        self.assertEqual(self.doble.no_get, [])


class Recorrido(unittest.TestCase):
    def test_C6_toda_ruta_declarada_esta_en_el_recorrido(self):
        recorridas = [r for _, r in rutas_con_llave() + rutas_sin_llave()] + [RUTA]
        declaradas = {n.value for n in ast.walk(ast.parse((RAIZ / "servidor.py").read_text(encoding="utf-8")))
                      if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith(("/", "r/"))
                      and " " not in n.value}
        for modulo in (personas_equipo, personas_por_resolver, personas_proveedores, personas_reconocimiento, personas_pagina):
            declaradas |= {v for k, v in vars(modulo).items() if k.startswith(("RUTA", "EQUIPO_", "UI_")) and isinstance(v, str)
                           and v.startswith("/")}
        self.assertGreaterEqual(len(declaradas), 30)
        # las que el programa declara que NO sirve (contestan 404)
        declaradas -= set(servidor.PORTAL_ESCRITURA_FUERA_DEL_PROGRAMA)
        fuera = []
        for d in sorted(declaradas):
            concreta = fin._concreta(d.replace(r"\d{1,9}", "1").replace(r"\d+", "1")
                                     .replace(r"[A-Za-z]{2}\.[A-Za-z0-9]{1,128}", "x"))
            # un prefijo (`/calcular/`, `/ui`, `/ui/api/`) vale si alguna ruta recorrida empieza por él
            if not any(r == concreta or (d.endswith("/") or d == "/ui") and r.startswith(concreta) for r in recorridas):
                fuera.append(d)
        self.assertEqual(fuera, [])


class BaseCaida(unittest.TestCase):
    def test_C4_base_caida_502_con_las_dos(self):
        proceso, puerto, doble = ctr._arrancar(_entorno(), caidas=("GET",))
        try:
            nueva = _pedir(puerto, LLAVE)
            self.assertEqual(nueva[0], 502, nueva)
            self.assertNotIn("fichas", nueva[1])
            self.assertEqual(nueva, _pedir(puerto, ctr.LLAVE_REGISTRO, REGISTRO))
        finally:
            ctr._parar(proceso, doble)


if __name__ == "__main__":
    unittest.main()
