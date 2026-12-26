# -*- coding: utf-8 -*-
"""Todo lo que el servidor sirve, salido de sus tablas: lo usan las pruebas de «esta llave no abre nada más».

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

import personas_equipo  # noqa: E402
import personas_pagina  # noqa: E402
import personas_por_resolver  # noqa: E402
import personas_resolver  # noqa: E402
import personas_proveedores  # noqa: E402
import personas_reconocimiento  # noqa: E402
import servidor  # noqa: E402
import test_buscar_finanzas as fin  # noqa: E402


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


def rutas_con_llave():
    """Todo lo que pide llave o cookie, salido de las tablas y constantes del servidor."""
    rutas = set(fin.rutas_del_servidor())
    rutas.add(("POST", fin.BUSCAR))
    rutas.add(("POST", servidor.PROYECTOS_FICHAS_TELEFONO_RUTA))
    for ruta in (list(servidor.POR_RESOLVER_RUTAS) + list(servidor.LUCY_SERVICIO_RUTAS) + list(personas_reconocimiento.RUTAS)
                 + list(servidor.NATALIA_ESCRITURA_RUTAS)):
        rutas.add(("POST", ruta))
    rutas |= {("GET", r) for r in servidor.UI_RESOLVER_LECTURAS} | {("POST", r) for r in servidor.UI_RESOLVER_ESCRITURAS}
    rutas.add(("GET", personas_proveedores.RUTA))
    rutas.add(("POST", fin._concreta(personas_proveedores.RUTA_PRECIO.replace(r"\d{1,9}", "1"))))
    rutas.add(("GET", personas_pagina.UI_YO))
    for patron, (nombre, _, _) in servidor.PORTAL_LECTURA.items():
        if nombre in personas_pagina.UI_LECTURAS:
            rutas.add(("GET", personas_pagina.UI_PREFIJO + fin._concreta(patron)))
    for patron, (nombre, _, _) in servidor.PORTAL_ESCRITURA.items():
        if nombre in personas_pagina.UI_ESCRITURAS:
            rutas.add(("POST", personas_pagina.UI_PREFIJO + fin._concreta(patron)))
    return sorted(rutas)


def rutas_sin_llave():
    """Lo que el servidor contesta sin llave: salud, entrada por pase, «Salir», páginas y un estático."""
    rutas = [servidor.SALUD_RUTA, personas_pagina.RUTA_ENTRADA, personas_pagina.RUTA_SALIR, "/no-existe"]
    rutas += [fin._concreta(p.replace(r"\d{1,9}", "1")) for p in personas_pagina.RUTAS_DE_PAGINA]
    rutas += sorted(personas_pagina.ESTATICOS)
    return [("GET", r) for r in rutas]


class Recorrido(unittest.TestCase):
    def test_C6_toda_ruta_declarada_esta_en_el_recorrido(self):
        recorridas = [r for _, r in rutas_con_llave() + rutas_sin_llave()]
        declaradas = {n.value for n in ast.walk(ast.parse((RAIZ / "servidor.py").read_text(encoding="utf-8")))
                      if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith(("/", "r/"))
                      and " " not in n.value}
        for modulo in (personas_equipo, personas_por_resolver, personas_resolver, personas_proveedores, personas_reconocimiento, personas_pagina):
            declaradas |= {v for k, v in vars(modulo).items() if k.startswith(("RUTA", "EQUIPO_", "UI_")) and isinstance(v, str)
                           and v.startswith("/")}
        self.assertGreaterEqual(len(declaradas), 30)
        # las que el programa declara que NO sirve (contestan 404)
        declaradas -= set(servidor.PORTAL_ESCRITURA_FUERA_DEL_PROGRAMA)
        fuera = []
        for d in sorted(declaradas):
            concreta = fin._concreta(d.replace(r"\d{1,9}", "1").replace(r"\d+", "1")
                                     .replace(r"[A-Za-z]{2}\.[A-Za-z0-9]{1,128}", "x"))
            # un prefijo (`/ui`, `/ui/api/`) vale si alguna ruta recorrida empieza por él
            if not any(r == concreta or (d.endswith("/") or d == "/ui") and r.startswith(concreta) for r in recorridas):
                fuera.append(d)
        self.assertEqual(fuera, [])


if __name__ == "__main__":
    unittest.main()
