# -*- coding: utf-8 -*-
"""Corre el juego completo de Personas, un proceso por archivo `tests/test_*.py`, con la red cerrada.

    PERSONAS_APP_RAMA=<carpeta de la App de registro> /usr/bin/python3 -B tests/correr_todo.py <carpeta de salidas> [módulo ...]

Sin módulos corre todos. `CORRER_A_LA_VEZ` (4) dice cuántos a la vez. Sale 0 solo si cada archivo corrió al menos una prueba, sin
rojas y sin saltos. Deja `<módulo>.txt` por archivo y `resumen.txt` en la carpeta de salidas, que va fuera del árbol.
"""
import glob
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPE_POR_ARCHIVO = 1200     # segundos


def cerca():
    """La carpeta `herramientas/banco/registro/cerrada` de IA CDS, buscada hacia arriba desde el árbol."""
    d = RAIZ
    while os.path.dirname(d) != d:
        c = os.path.join(d, "herramientas", "banco", "registro", "cerrada")
        if os.path.isdir(c):
            return c
        d = os.path.dirname(d)
    return None


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    salidas = os.path.abspath(argv[0])
    app = os.environ.get("PERSONAS_APP_RAMA", "")
    if not os.path.isfile(os.path.join(app, "server.py")):
        print("PERSONAS_APP_RAMA tiene que apuntar a la App de registro: sin ella hay pruebas que se saltan")
        return 2
    red = os.environ.get("CORRER_CERCA") or cerca()
    if not red:
        print("no está la cerca de red (herramientas/banco/registro/cerrada; o CORRER_CERCA): no corro con la red abierta")
        return 2
    os.makedirs(salidas, exist_ok=True)
    entorno = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", ""), "LC_ALL": "en_US.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": red, "PERSONAS_APP_RAMA": app,
               "BANCO_LOG_RED": os.path.join(salidas, "red.txt")}
    modulos = argv[1:] or sorted(os.path.basename(r)[:-3] for r in glob.glob(os.path.join(RAIZ, "tests", "test_*.py")))

    def correr(m):
        with open(os.path.join(salidas, m + ".txt"), "wb") as f:
            try:
                codigo = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "tests." + m], cwd=RAIZ, env=entorno,
                                        stdout=f, stderr=subprocess.STDOUT, timeout=TOPE_POR_ARCHIVO).returncode
            except subprocess.TimeoutExpired:
                codigo = "tope"
        texto = open(os.path.join(salidas, m + ".txt"), encoding="utf-8", errors="replace").read()
        corridas = re.findall(r"^Ran (\d+) tests? in ([\d.]+)s", texto, re.M)
        n, seg = (int(corridas[-1][0]), float(corridas[-1][1])) if corridas else (0, 0.0)
        finales = re.findall(r"^(?:OK|FAILED)(?: \(.*\))?$", texto, re.M)     # tras el resumen pueden salir avisos al apagarse
        cola = finales[-1] if finales else "sin resumen (código %s)" % codigo
        saltos = sum(int(x) for x in re.findall(r"skipped=(\d+)", cola))
        bien = codigo == 0 and n > 0 and saltos == 0
        linea = "%s %s: %d pruebas, %.0f s, saltos %d, %s" % ("bien" if bien else "MAL ", m, n, seg, saltos, cola)
        print(linea, flush=True)
        return bien, n, linea

    with ThreadPoolExecutor(int(os.environ.get("CORRER_A_LA_VEZ", "4"))) as grupo:
        res = list(grupo.map(correr, modulos))
    total = "TOTAL: %d archivos, %d pruebas, %d archivos mal" % (len(res), sum(r[1] for r in res), sum(not r[0] for r in res))
    with open(os.path.join(salidas, "resumen.txt"), "a", encoding="utf-8") as f:
        f.write("".join(r[2] + "\n" for r in res) + total + "\n")
    print(total)
    return 0 if all(r[0] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
