# -*- coding: utf-8 -*-
"""Cada constante que `base.py` copia de la App de registro tiene el MISMO valor que en la App (el commit que dice `constantes_app.json`).

Las ids de las tablas propias de Personas no se copian: van fijas en `base.py` (`FIJOS`), con los valores de producción.

Los valores de la App están en `constantes_app.json` (el origen y el comando que los sacó están dentro del archivo).
La prueba importa `base` en un proceso aparte, con entorno limpio, y compara nombre por nombre. Sin `skip`: si falta un
nombre, o un valor cambió, la prueba sale roja y dice cuál.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO = RAIZ / "constantes_app.json"
ENTORNO_LIMPIO = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}

# Igual que en el generador (la normalización es la misma de los dos lados).
CODIGO_DE_BASE = r'''
import json, sys
sys.path.insert(0, ".")
import base
def norm(v):
    if type(v).__name__ == "object":
        return "<sentinela>"
    if isinstance(v, (tuple, list)):
        return [norm(x) for x in v]
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)
nombres = json.loads(sys.argv[1])
salida = {}
for n in nombres:
    salida[n] = norm(getattr(base, n))
print(json.dumps(salida, ensure_ascii=False, sort_keys=True))
'''


# Ids de las tablas propias de Personas: fijas en base.py, iguales a las de producción. La App las tiene por variable en su entorno;
# el archivo de la App las guarda vacías (la foto se saca con el entorno limpio), así que no se comparan contra él.
FIJOS = {"T_BANDEJA_PERSONAS": "m7nvyimvxky528o", "T_UNIONES_PERSONAS": "mpsc4pvux3tz2jb",
         "T_PERSONAS_QUITADAS": "mmq4jcvsoluyeiz", "T_PERSONAS_ANOTACIONES": "mvwveewawqnzjb6"}


class ElValorEsElDeLaApp(unittest.TestCase):
    def test_cada_constante_copiada_tiene_el_valor_de_la_app(self):
        doc = json.loads(ARCHIVO.read_text(encoding="utf-8"))
        esperados = doc["valores"]
        r = subprocess.run([sys.executable, "-B", "-c", CODIGO_DE_BASE, json.dumps(sorted(esperados))],
                           cwd=str(RAIZ), env=ENTORNO_LIMPIO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, "base.py no se pudo importar o le falta un nombre: " + r.stderr[-400:])
        reales = json.loads(r.stdout.strip().splitlines()[-1])
        distintos = sorted(n for n in esperados if reales.get(n) != esperados[n])
        self.assertEqual(distintos, [], "constantes que no son las de la App (commit %s)" % doc["origen"][:60])

    def test_las_ids_de_las_tablas_propias_son_las_fijas(self):
        r = subprocess.run([sys.executable, "-B", "-c", CODIGO_DE_BASE, json.dumps(sorted(FIJOS))],
                           cwd=str(RAIZ), env=ENTORNO_LIMPIO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, "base.py no se pudo importar: " + r.stderr[-400:])
        reales = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual({n: reales[n] for n in FIJOS}, FIJOS)

    def test_mercadeo_envios_ya_no_es_constante_de_base(self):
        doc = json.loads(ARCHIVO.read_text(encoding="utf-8"))
        self.assertNotIn("T_MERCADEO_ENVIOS", doc["valores"])
        r = subprocess.run([sys.executable, "-B", "-c", "import sys; sys.path.insert(0, '.'); import base; print(hasattr(base, 'T_MERCADEO_ENVIOS'))"],
                           cwd=str(RAIZ), env=ENTORNO_LIMPIO, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "False", r.stderr[-300:])

    def test_el_archivo_declara_su_origen_y_su_comando(self):
        doc = json.loads(ARCHIVO.read_text(encoding="utf-8"))
        # El origen dice el commit de la App de donde sale la foto (40 caracteres hexadecimales); el comando, el generador que la escribe.
        self.assertRegex(doc["origen"], r"commit [0-9a-f]{40}\b")
        self.assertIn("tools/generar_constantes.py", doc["comando"])
        self.assertTrue((RAIZ / "tools" / "generar_constantes.py").is_file(), "el generador que nombra el archivo no existe")
        self.assertGreater(len(doc["valores"]), 30)


if __name__ == "__main__":
    unittest.main()
