# -*- coding: utf-8 -*-
"""El driver que corre los pasos de un escenario en una copia `git archive` de la App de registro, contra el doble. Lo usa
`tools/generar_memoria_de_la_app.py` (`correr_escenario`). No se corre solo.

La App se corre en UN proceso por escenario, con su `Handler.portal_personas` (el mismo despacho que usa `do_POST`, que incluye el
`una_vez`, el 400 por cuerpo ilegible y los 500 con sus textos) y un objeto de prueba que hace de handler: se le ponen las cabeceras y
el cuerpo, y se le da la identidad que la App pondría (`firma_escrita` y `quien_del_cambio` devuelven el `quien` del paso). Lo que NO
ejercita: la puerta de sesión (`veredicto().entra` y `entra_personas`, que se dan por buenos) y la de permiso de borrar
(`puede_borrar_fichas`: el DRIVER la da por buena). Los pasos van uno a uno: el driver avisa tras cada uno (`PASO …`) y se anotan los
pedidos que llegaron al doble en ese paso. Si el doble recibe un pedido que no conoce, o la App no responde, se para.
"""
import base64
import json
import pathlib
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))              # el programa (`personas`, que el doble usa para las columnas de la unión)
sys.path.insert(0, str(RAIZ / "tests"))
import doble_escrituras  # noqa: E402
import escenarios_portal_escrituras as esc  # noqa: E402

# La App, un escenario por proceso. Lee los pasos por la entrada, los corre con su `Handler.portal_personas` y avisa tras cada uno.
DRIVER = (
    "import base64, io, json, os, sys, types\n"
    "sys.path.insert(0, os.getcwd())\n"
    "import server\n"
    "import personas\n"
    "sys.path.insert(0, '@TESTS@')\n"
    "import reloj\n"
    "reloj.fijar('@DIA@', server, personas)\n"   # el día de hoy de la App, fijado igual que el del programa (tests/reloj.py)
    "server.puerta = types.SimpleNamespace(buscar=lambda *a, **k: None)\n"   # la puerta de programas: no es parte de estas respuestas
    "class Pedido(server.Handler):\n"
    "    def __init__(self, ruta, quien, datos):\n"
    "        self.path = ruta\n"
    "        self.command = 'POST'\n"   # la App (`_con_cuenta_de_personas`, desde 18b2966) lee el método; las escrituras del portal son POST
    "        self.headers = {'Content-Length': str(len(datos)), 'Content-Type': 'application/json'}\n"
    "        self.rfile = io.BytesIO(datos)\n"
    "        self.wfile = io.BytesIO()\n"
    "        self.close_connection = False\n"
    "        self.codigo = None\n"
    "        self._quien = quien\n"
    "    def send_response(self, codigo, mensaje=None):\n"
    "        self.codigo = codigo\n"
    "    def send_header(self, *a):\n"
    "        pass\n"
    "    def end_headers(self):\n"
    "        pass\n"
    "    def veredicto(self):\n"
    "        return server.credencial.Veredicto(server.credencial.INDIVIDUAL, 1, 'Administracion de prueba', '', rol='admin')\n"
    # Parte 7: las guardas de `do_POST` y `do_PATCH` (sesión, freno, alcance, conteo, cuerpo) no son parte de la respuesta de las rutas de
    # sesión: se dan por buenas aquí, como la puerta de sesión de `portal_personas`.
    "    def parse(self):\n"
    "        return self.path, {}\n"
    "    def cuerpo_rechazado(self, path):\n"
    "        return False\n"
    "    def frenado(self, path):\n"
    "        return False\n"
    "    def fuera_de_alcance(self, path, metodo):\n"
    "        return False\n"
    "    def falta_el_conteo(self, path, metodo):\n"
    "        return False\n"
    "    def autorizado(self):\n"
    "        return True\n"
    "    def puede_borrar_fichas(self):\n"
    "        return True\n"   # parte 5: la puerta de permiso (`puede_borrar_fichas`) no se copia: se da por buena, como la de sesión
    "    def firma_escrita(self, tecleado=''):\n"
    "        return self._quien\n"
    "    def quien_del_cambio(self):\n"
    "        return self._quien\n"
    "for linea in sys.stdin:\n"
    "    paso = json.loads(linea)\n"
    "    p = Pedido(paso['ruta'], paso['quien'], base64.b64decode(paso['datos_b64']))\n"
    "    server.estrenar_la_cuenta_de_escrituras()\n"
    "    server.estrenar_el_historial_del_pedido(p.quien_del_cambio)\n"
    "    if paso['metodo'] == 'PATCH':\n"
    "        server.Handler.do_PATCH(p)\n"
    "    elif paso['ruta'].startswith('/api/portal-personas'):\n"
    "        server.Handler.portal_personas(p, paso['ruta'], {}, 'POST')\n"
    "    else:\n"
    "        server.Handler.do_POST(p)\n"
    "    cuerpo = json.loads(p.wfile.getvalue().decode('utf-8'))\n"
    "    sys.stdout.write('PASO ' + json.dumps({'status': p.codigo, 'respuesta': cuerpo}, ensure_ascii=False) + '\\n')\n"
    "    sys.stdout.flush()\n"
)
DRIVER = DRIVER.replace("@DIA@", esc.reloj.DIA_FIJO).replace("@TESTS@", str(RAIZ / "tests"))


def correr_escenario(copia, pasos, caidas, caidas_una_vez=(), union=False, entorno_extra=None, columnas_personas=(), caidas_fila=()):
    """Corre los pasos de un escenario en la App y devuelve, por paso, `{status, respuesta, pedidos}`. `columnas_personas` y
    `caidas_fila` (P8a-1): columnas extra de `personas` y caída de la lectura de una fila (vacíos = el doble de siempre)."""
    doble = doble_escrituras.DobleEscrituras(caidas=caidas, caidas_una_vez=caidas_una_vez, union=union,
                                             columnas_personas=columnas_personas, caidas_fila=caidas_fila)
    url_doble = doble.arrancar()
    entorno = {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
        "NOCODB_BASE": url_doble, "NOCODB_TOKEN": "token-de-prueba", "APP_PIN": "pin-de-prueba",
        "NOCODB_T_PERSONAS_ANOTACIONES": esc.ENTORNO_BASE["NOCODB_T_PERSONAS_ANOTACIONES"],
        "NOCODB_T_PERSONAS_QUITADAS": esc.ENTORNO_BASE["NOCODB_T_PERSONAS_QUITADAS"],
        "NOCODB_T_BANDEJA_PERSONAS": esc.ENTORNO_BASE["NOCODB_T_BANDEJA_PERSONAS"],
    }
    entorno.update(entorno_extra or {})
    entrada = "".join(json.dumps({
        "ruta": p["ruta"], "quien": p["quien"], "metodo": p.get("metodo", "POST"),
        "datos_b64": base64.b64encode(esc.datos_del_paso(p)).decode("ascii")}, ensure_ascii=False) + "\n" for p in pasos)
    proceso = subprocess.Popen([sys.executable, "-I", "-B", "-c", DRIVER], cwd=str(copia), env=entorno, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        proceso.stdin.write(entrada)
        proceso.stdin.close()
        resultados, antes = [], 0
        for linea in proceso.stdout:
            if not linea.startswith("PASO "):
                continue
            dato = json.loads(linea[len("PASO "):])
            # el doble es de ESTE proceso: cuando la App avisa, lo que llegó al doble en el paso ya está anotado
            resultados.append({"status": dato["status"], "respuesta": esc.normalizar(dato["respuesta"]),
                               "pedidos": esc.normalizar(doble.pedidos[antes:])})
            antes = len(doble.pedidos)
        codigo = proceso.wait(timeout=300)
        if codigo != 0 or len(resultados) != len(pasos):
            raise SystemExit("la App no contestó a todos los pasos (código %s, %d de %d): %s"
                             % (codigo, len(resultados), len(pasos), proceso.stderr.read()[-800:]))
    finally:
        if proceso.poll() is None:
            proceso.kill()
        doble.parar()
    if doble.errores:
        raise SystemExit("el doble recibió un pedido que no conoce: %s" % doble.errores)
    return resultados
