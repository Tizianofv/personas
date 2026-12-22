# -*- coding: utf-8 -*-
"""La llave de Finanzas (`PERSONAS_BUSCAR_LLAVE`, 10-dic-2026) abre `POST /api/servicio/personas/buscar` y NINGUNA otra ruta.

  F1  la llave de Finanzas, en la cabecera de Registro, abre `buscar` (200) y no lee nada que no sea GET.
  F2  con ESA llave puesta en TODAS las cabeceras de llave que el código conoce, TODAS las demás rutas del servidor contestan 401: cada
      ruta sale de las tablas reales de `servidor.py` (lecturas, escrituras, Mercadeo, Proyectos, textos, entrada, memoria, equipo,
      portal GET, escrituras del portal POST y PATCH, aprendizaje, cálculo) y las cabeceras y variables salen de leer el código fuente.
      Ninguna escritura llegó al doble (`no_get` vacío) y no se leyó NocoDB.
  F3  la llave de Registro sigue abriendo `buscar` y las otras tres de Registro; la de Finanzas en una cabecera que no es la de
      Registro no abre `buscar`; una llave mala o la variable vacía con cabecera vacía, 401.
Frontera declarada: las rutas de `/api/ui/` (cookie de Sesiones, otra puerta) y las páginas GET sin llave no se recorren aquí.
"""
import json
import re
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
import test_contrato_rutas as ctr  # noqa: E402

import os  # noqa: E402
os.environ.setdefault("NOCODB_BASE", "http://127.0.0.1:9")
import servidor  # noqa: E402

LLAVE_FINANZAS = "llave-de-prueba-solo-buscar-finanzas"
CABECERA_REGISTRO = "X-Personas-Registro-Llave"
BUSCAR = "/api/servicio/personas/buscar"
FUENTES = [RAIZ / "servidor.py"] + sorted(RAIZ.glob("personas_*.py"))


def _texto_fuentes():
    return "\n".join(p.read_text(encoding="utf-8") for p in FUENTES)


def cabeceras_de_llave():
    """Todas las cabeceras `X-Personas-...-Llave` que aparecen en el código del programa."""
    return sorted(set(re.findall(r"X-Personas-[A-Za-z-]*Llave", _texto_fuentes())))


def variables_de_llave():
    """Todas las variables `PERSONAS_...LLAVE...` que el código lee (más las del equipo, una por lector)."""
    nombres = set(re.findall(r'"(PERSONAS_[A-Z_]*LLAVE[A-Z_]*)"', _texto_fuentes()))
    nombres |= {"PERSONAS_EQUIPO_LLAVE_" + lector.upper() for lector in personas_equipo.LECTORES}
    return sorted(nombres)


def _concreta(patron):
    return re.sub(r"\((?:[^()]|\\\()*\)", "1", patron)


def rutas_del_servidor():
    """`(verbo, ruta)` de TODO lo que el servidor sirve con llave, salido de sus tablas. Sin `buscar`."""
    rutas = set()
    for ruta in servidor.LECTURA_POST:
        rutas.add(("POST", ruta))
    for ruta in servidor.ESCRITURA_RUTAS:
        rutas.add(("POST", ruta))
    for ruta in servidor.MERCADEO_RUTAS:
        rutas.add(("POST", ruta))
    for ruta in (servidor.PROYECTOS_BUSCAR_RUTA, servidor.PROYECTOS_NOMBRES_RUTA, servidor.TEXTOS_RUTA, servidor.ENTRADA_RUTA,
                 servidor.BUSCAR_TEXTO_RUTA, servidor.OPCIONES_RUTA, servidor.COLUMNAS_RUTA,
                 servidor.MEMORIA_RUTA, personas_equipo.EQUIPO_MIEMBROS_RUTA, personas_equipo.EQUIPO_CHAT_RUTA,
                 personas_equipo.EQUIPO_BUSCAR_RUTA, personas_equipo.EQUIPO_ACCESO_RUTA):
        rutas.add(("POST", ruta))
    for verbo, patron, _ in servidor.escrituras_del_portal():
        rutas.add((verbo, _concreta(patron)))
    for patron in servidor.APRENDIZAJE_ESCRITURA:
        rutas.add(("POST", _concreta(patron)))
    for patron in servidor.PORTAL_LECTURA:
        rutas.add(("GET", _concreta(patron)))
    rutas.add(("GET", servidor.CONFIG_RUTA))
    rutas.add(("POST", servidor.CALCULO_PREFIJO + "algo"))
    rutas.discard(("POST", BUSCAR))
    return sorted(rutas)


def _pedir(puerto, verbo, ruta, cuerpo, cabeceras):
    datos = None if verbo == "GET" else json.dumps(cuerpo).encode()
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), data=datos, method=verbo,
                                 headers=dict({"Content-Type": "application/json"}, **cabeceras))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


class LaLlaveDeFinanzas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        entorno = {v: "valor-distinto-%d" % i for i, v in enumerate(variables_de_llave())}
        entorno["PERSONAS_REGISTRO_LLAVE"] = ctr.LLAVE_REGISTRO
        entorno["PERSONAS_LECTURA_LLAVE"] = doble_mod.LLAVE_LECTURA
        entorno["PERSONAS_BUSCAR_LLAVE"] = LLAVE_FINANZAS
        cls.proceso, cls.puerto, cls.doble = ctr._arrancar(entorno)

    @classmethod
    def tearDownClass(cls):
        ctr._parar(cls.proceso, cls.doble)

    def test_F0_las_listas_reales_no_estan_vacias(self):
        self.assertIn("PERSONAS_BUSCAR_LLAVE", variables_de_llave())
        self.assertIn(CABECERA_REGISTRO, cabeceras_de_llave())
        self.assertGreaterEqual(len(cabeceras_de_llave()), 8)
        self.assertGreaterEqual(len(rutas_del_servidor()), 40)
        verbos = {v for v, _ in rutas_del_servidor()}
        self.assertEqual(verbos, {"GET", "POST", "PATCH"})

    def test_F1_abre_buscar(self):
        codigo, cuerpo = _pedir(self.puerto, "POST", BUSCAR, {"q": "prueba", "limite": 3}, {CABECERA_REGISTRO: LLAVE_FINANZAS})
        self.assertEqual(codigo, 200, cuerpo)
        self.assertEqual(self.doble.no_get, [])

    def test_F2_no_abre_ninguna_otra_ruta_aunque_vaya_en_todas_las_cabeceras(self):
        cabeceras = {c: LLAVE_FINANZAS for c in cabeceras_de_llave()}
        cabeceras["X-Personas-Portal-Quien"] = "alguien"
        cabeceras["X-Personas-Portal-Tipo"] = "A"
        cabeceras["X-Personas-Cuenta-Quien"] = "alguien"
        cabeceras["X-Personas-Natalia-Quien"] = "alguien"
        lecturas = self.doble.lecturas
        malas = []
        for verbo, ruta in rutas_del_servidor():
            codigo, _ = _pedir(self.puerto, verbo, ruta, {"q": "prueba", "ids": [1], "fila": 1}, cabeceras)
            if codigo != 401:
                malas.append((verbo, ruta, codigo))
        self.assertEqual(malas, [], "rutas que la llave de Finanzas no debía abrir")
        self.assertEqual(self.doble.lecturas, lecturas, "una ruta cerrada leyó NocoDB")
        self.assertEqual(self.doble.no_get, [], "una escritura llegó al doble")

    def test_F3a_las_otras_tres_de_registro_no_abren_con_la_de_finanzas(self):
        for nombre in servidor.REGISTRO_NOMBRES:
            if nombre == "buscar":
                continue
            ruta = [r for r, n in servidor.LECTURA_POST.items() if n == nombre][0]
            codigo, _ = _pedir(self.puerto, "POST", ruta, {}, {CABECERA_REGISTRO: LLAVE_FINANZAS})
            self.assertEqual(codigo, 401, nombre)

    def test_F3b_buscar_con_otras_cabeceras_o_llave_mala_da_401(self):
        for cab in [c for c in cabeceras_de_llave() if c != CABECERA_REGISTRO]:
            self.assertEqual(_pedir(self.puerto, "POST", BUSCAR, {"q": "prueba"}, {cab: LLAVE_FINANZAS})[0], 401, cab)
        for valor in ("", "llave-mala", LLAVE_FINANZAS + "x"):
            self.assertEqual(_pedir(self.puerto, "POST", BUSCAR, {"q": "prueba"}, {CABECERA_REGISTRO: valor})[0], 401)
        self.assertEqual(_pedir(self.puerto, "POST", BUSCAR, {"q": "prueba"}, {})[0], 401)

    def test_F3c_la_de_registro_sigue_abriendo_buscar(self):
        self.assertEqual(_pedir(self.puerto, "POST", BUSCAR, {"q": "prueba", "limite": 3}, {CABECERA_REGISTRO: ctr.LLAVE_REGISTRO})[0], 200)


class ConLaVariableVacia(unittest.TestCase):
    def test_F4_variable_vacia_con_cabecera_vacia_no_abre(self):
        proceso, puerto, doble = ctr._arrancar({"PERSONAS_BUSCAR_LLAVE": ""})
        try:
            for valor in ("", "llave-mala"):
                self.assertEqual(_pedir(puerto, "POST", BUSCAR, {"q": "prueba"}, {CABECERA_REGISTRO: valor})[0], 401)
            self.assertEqual(doble.lecturas, 0)
        finally:
            ctr._parar(proceso, doble)


if __name__ == "__main__":
    unittest.main()
