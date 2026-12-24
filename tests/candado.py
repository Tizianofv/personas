# -*- coding: utf-8 -*-
"""Dónde se usa el candado de «envío hecho» (`una_vez` y `escribir_una_vez` de `personas_portal_escritura.py`) en el programa. Lo usan las
pruebas B1 y HU1 de `test_portal_escrituras.py`.
"""
import ast

NOMBRES = ("una_vez", "escribir_una_vez")


def _es_rama_de_accion(nodo):
    return isinstance(nodo, ast.If) and isinstance(nodo.test, ast.Compare) and isinstance(nodo.test.left, ast.Name) \
        and nodo.test.left.id == "nombre" and isinstance(nodo.test.ops[0], ast.Eq)


def usos_y_sitios(raiz):
    """Recorre TODOS los `.py` del programa (fuera de `tests/`, `tools/` y de las carpetas que empiezan por punto) y busca cada
    uso de `una_vez` o `escribir_una_vez`. VE: `Name`, `Attribute`, `alias` y `FunctionDef`. NO VE los accesos por cadena
    (`globals()["una_vez"]`, `getattr(..., "una_vez")`, `vars`, `__dict__`): no son un `Name`, y pasan (frontera declarada; la
    burla GA, medida por el testigo, pasa B1). Lo permitido es SOLO:
      - la definición de `una_vez` y de `escribir_una_vez` en `personas_portal_escritura.py`, y la llamada a `escribir_una_vez`
        dentro de `una_vez`;
      - una llamada directa `una_vez(...)` dentro de la rama `if nombre == "<acción>"` de `_ejecutar` (un sitio).
    Devuelve `(violaciones, sitios)`: violaciones = [(archivo, línea, forma)], sitios = [(ámbito, acción, archivo, línea)]."""
    violaciones, sitios = [], []
    for ruta in sorted(raiz.rglob("*.py")):
        partes = ruta.relative_to(raiz).parts
        if partes[0] in ("tests", "tools") or any(p.startswith(".") for p in partes):
            continue
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        permitidos = set()
        if ruta.name == "personas_portal_escritura.py":
            for nodo in arbol.body:
                if isinstance(nodo, ast.FunctionDef) and nodo.name == "escribir_una_vez":
                    permitidos.add(id(nodo))
                if isinstance(nodo, ast.FunctionDef) and nodo.name == "una_vez":
                    permitidos.add(id(nodo))
                    for x in ast.walk(nodo):
                        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "escribir_una_vez":
                            permitidos.add(id(x.func))
            ejecutar = [n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name == "_ejecutar"]
            for rama in ([x for x in ast.walk(ejecutar[0]) if _es_rama_de_accion(x)] if ejecutar else []):
                accion = rama.test.comparators[0].value
                for x in ast.walk(rama):
                    if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "una_vez" and x.args \
                            and isinstance(x.args[0], ast.Constant):
                        permitidos.add(id(x.func))
                        sitios.append((x.args[0].value, accion, str(ruta.relative_to(raiz)), x.lineno))
        for x in ast.walk(arbol):
            forma = None
            if isinstance(x, ast.Name) and x.id in NOMBRES:
                forma = "nombre"
            elif isinstance(x, ast.Attribute) and x.attr in NOMBRES:
                forma = "atributo"
            elif isinstance(x, ast.alias) and (x.name in NOMBRES or x.asname in NOMBRES):
                forma = "import"
            elif isinstance(x, ast.FunctionDef) and x.name in NOMBRES:
                forma = "definición"
            if forma and id(x) not in permitidos:
                violaciones.append((str(ruta.relative_to(raiz)), getattr(x, "lineno", 0), forma))
    return violaciones, sitios
