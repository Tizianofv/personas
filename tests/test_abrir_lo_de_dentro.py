# -*- coding: utf-8 -*-
"""Abrir lo de dentro (`disenos/pantallas-y-enlaces/ABRIR-LO-DE-DENTRO.md`), la parte de Personas. Todo por HTTP contra el programa,
con el canje de Credenciales falso de `test_pantallas`.

  D1  la entrada con `a`/`id` de la tabla manda a esa página; la tabla es la de Credenciales (`boletos.PAGINAS_DE_DENTRO`, leída de
      su árbol si está en esta máquina).
  D2  lo que no vale cae en la lista, y ningún valor del pedido se vuelve una dirección.
  D3  una página pedida sin sesión manda a la entrada con su `a` e `id`; de vuelta y sin sesión (sin galletas) no hay otra vuelta.
  D4  cada aviso a una persona es una página con logo o barra, un título, una frase si hace falta y un botón, y cada frase sale solo
      donde es cierta; `/api/…` y `/ui/api/…` siguen en JSON.
"""
import ast
import re
import sys
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pantallas as tp  # noqa: E402
import personas_pagina  # noqa: E402

PUBLICA = "https://credenciales.prueba.invalid"
ENTRADA = PUBLICA + "/entrar-personas"
BOLETOS = Path(__file__).resolve().parents[1].parent.parent / "credenciales" / "boletos.py"
if not BOLETOS.is_file():                                            # corriendo desde una copia: la ruta de la sala
    BOLETOS = Path("/Users/controlroom/Documents/IA CDS/credenciales/boletos.py")

# (lo que va en la dirección, a dónde llega)
BUENOS = [("a=ficha&id=2", "/personas/2"), ("a=ficha&id=123456789", "/personas/123456789"),
          ("a=por-resolver", "/personas/por-resolver"), ("a=borradas", "/personas/borradas"), ("a=borradas&id=7", "/personas/borradas")]
MALOS = ["", "a=ficha", "a=ficha&id=0", "a=ficha&id=-1", "a=ficha&id=abc", "a=ficha&id=12345678901", "a=ficha&id=2%2F..",
         "a=ficha&id=2%0d%0aSet-Cookie:x", "a=ficha&id=%D9%A2", "a=ficha&id=2&id=3", "a=ficha&a=borradas&id=2", "a=//malo.invalid",
         "a=https://malo.invalid", "a=nueva", "next=https://malo.invalid", "url=//malo.invalid&a=cuentas", "a=%2F%2Fmalo.invalid&id=2"]


class Entrada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = tp.Mundo({"RAILWAY_SERVICE_CREDENCIALES_URL": "credenciales.prueba.invalid"})

    @classmethod
    def tearDownClass(cls):
        cls.m.cerrar()

    def canjear(self, consulta):
        self.m.sesiones.boletos["uno"] = {"tecnico_id": 7, "nombre": "Persona de Prueba", "permisos": ["personas"]}
        return self.m.pedir("GET", "/entrar-personas?c=uno" + ("&" + consulta if consulta else ""))

    def test_d1_cada_pagina_de_la_tabla_llega(self):
        for consulta, destino in BUENOS:
            codigo, cab, _ = self.canjear(consulta)
            self.assertEqual((codigo, cab["Location"]), (302, destino + "?de_entrada=1"), consulta)
            cookie = cab["Set-Cookie"].split(";")[0]
            self.assertEqual(self.m.pedir("GET", cab["Location"], cookie)[0], 200, consulta)

    @unittest.skipUnless(BOLETOS.is_file(), "sin el árbol de Credenciales")
    def test_d1b_las_a_son_las_que_manda_credenciales(self):
        arbol = ast.parse(BOLETOS.read_text(encoding="utf-8"))
        nodo = next(n.value for n in ast.walk(arbol) if isinstance(n, ast.Assign)
                    and any(getattr(t, "id", "") == "PAGINAS_DE_DENTRO" for t in n.targets))
        claves = next(v for k, v in zip(nodo.keys, nodo.values) if k.value == "personas")
        suyas = {k.value: getattr(v, "id", "") == "_CON_ID" for k, v in zip(claves.keys, claves.values)}
        self.assertEqual(suyas, {a: con_id for a, (_, con_id) in personas_pagina.PAGINAS_DE_DENTRO.items()})

    def test_d2_lo_que_no_vale_cae_en_la_lista(self):
        for consulta in MALOS:
            codigo, cab, _ = self.canjear(consulta)
            self.assertEqual((codigo, cab["Location"]), (302, "/personas?de_entrada=1"), consulta)
            self.assertEqual(len(cab.get_all("Set-Cookie")), 1, consulta)

    def test_d3_sin_sesion_va_a_la_entrada_con_lo_pedido(self):
        casos = [("/", ""), ("/personas", ""), ("/personas/10", "a=ficha&id=10"), ("/personas/por-resolver", "a=por-resolver"),
                 ("/personas/borradas", "a=borradas"), ("/personas/nueva", ""), ("/personas/que-habria-hecho", ""),
                 ("/personas/0", ""), ("/personas/10?next=https://malo.invalid", "a=ficha&id=10")]
        for ruta, consulta in casos:
            codigo, cab, cuerpo = self.m.pedir("GET", ruta)
            self.assertEqual((codigo, cab["Location"], cuerpo), (302, ENTRADA + ("?" + consulta if consulta else ""), b""), ruta)
            self.assertIsNone(cab.get("Set-Cookie"))

    def test_d3b_de_vuelta_y_sin_sesion_no_hay_otra_vuelta(self):
        # El recorrido de un navegador que no guarda galletas: entrada -> página sin cookie. Ahí se para.
        _, cab, _ = self.canjear("a=ficha&id=2")
        codigo, cab2, cuerpo = self.m.pedir("GET", cab["Location"])
        self.assertEqual((codigo, cab2.get("Location")), (401, None))
        self.assertIn('href="%s?a=ficha&amp;id=2"' % ENTRADA, cuerpo.decode())
        self.assertIn(">Entrar otra vez</a>", cuerpo.decode())
        self.assertIn("<h1>Este navegador no guardó tu entrada</h1>", cuerpo.decode())      # de vuelta y sin ninguna cookie

    def aviso(self, respuesta, codigo, titulo, frase, boton, href, inicio=False):
        c, cab, cuerpo = respuesta
        t = cuerpo.decode()
        self.assertEqual(c, codigo, t[:200])
        self.assertIn("text/html", cab["Content-Type"])
        self.assertIn('alt="Caribbean Dream Studios"', t)
        self.assertIn("<h1>%s</h1>" % titulo, t)
        self.assertEqual(re.findall(r"<p>([^<]*)</p>", t), [frase] if frase else [])
        self.assertEqual(re.findall(r'<a class="btn prim" href="([^"]*)">([^<]*)</a>', t), [(href, boton)])
        self.assertEqual(re.findall(r'<a class="btn" href="([^"]*)">Ir a Inicio</a>', t), [PUBLICA + "/"] if inicio else [])
        self.assertNotIn("{{", t)
        self.assertNotRegex(t.lower(), "boleto|desde sesiones|la app")
        return t

    def test_d4_cada_aviso_es_una_pagina_con_boton(self):
        vencido = "Ese enlace ya venció"
        t = self.aviso(self.m.pedir("GET", "/entrar-personas?c=no-existe&a=ficha&id=4"), 401, vencido,
                       "Entra otra vez y llegas a la misma página.", "Entrar otra vez", ENTRADA + "?a=ficha&amp;id=4")
        self.aviso(self.m.pedir("GET", "/entrar-personas?c=no-existe"), 401, vencido, "Entra otra vez y llegas a la misma página.",
                   "Entrar otra vez", ENTRADA)
        # Un destino que la entrada no sabe volver a pedir: no se promete la misma página.
        self.aviso(self.m.pedir("GET", "/entrar-personas?c=no-existe&a=nueva"), 401, vencido, "Entra otra vez para seguir.",
                   "Entrar otra vez", ENTRADA)
        self.aviso(self.m.pedir("GET", "/entrar-personas"), 401, "No se pudo entrar con ese enlace", "", "Entrar otra vez", ENTRADA)
        self.assertNotIn("gsb-links", t)                              # no se sabe quién es: solo el logo
        self.m.sesiones.boletos["otro"] = {"tecnico_id": 9, "nombre": "Sin Personas", "permisos": ["mercadeo"]}
        t = self.aviso(self.m.pedir("GET", "/entrar-personas?c=otro&a=borradas"), 403, "Tu acceso no incluye Personas",
                       "Si lo necesitas, pídeselo a Rosi o a Tiziano.", "Ir a Inicio", PUBLICA + "/")
        self.m.sesiones.boletos["raro"] = {"tecnico_id": 9, "permisos": "personas"}
        self.aviso(self.m.pedir("GET", "/entrar-personas?c=raro"), 403, "No se pudo comprobar tu acceso",
                   "No quiere decir que no lo tengas. Inténtalo otra vez en un momento.", "Volver a intentar", ENTRADA, inicio=True)
        self.assertIn("gsb-links", t)                                 # se sabe quién es: la barra
        cookie = self.canjear("")[1]["Set-Cookie"].split(";")[0]
        for ruta in ("/personas/abc", "/favicon.ico", "/personas/1234567890"):
            t = self.aviso(self.m.pedir("GET", ruta, cookie), 404, "Esa página no existe", "", "Ir a Personas", "/personas")
            self.assertIn("gsb-links", t, ruta)
        self.aviso(self.m.pedir("GET", "/nada"), 404, "Esa página no existe", "", "Ir a Personas", "/personas")

    def test_d4d_con_una_cookie_que_no_vale_es_sesion_cerrada(self):
        casos = [("/personas/2?de_entrada=1", "Entra otra vez y sigues donde estabas.", ENTRADA + "?a=ficha&amp;id=2"),
                 ("/personas?de_entrada=1", "Entra otra vez y sigues donde estabas.", ENTRADA),
                 ("/personas/nueva?de_entrada=1", "Entra otra vez para seguir.", ENTRADA)]
        for ruta, frase, href in casos:
            self.aviso(self.m.pedir("GET", ruta, "personas_sesion=vieja.mala"), 401, "Tu sesión se cerró", frase, "Entrar otra vez", href)

    def test_d4e_si_no_se_le_pudo_preguntar_a_credenciales_no_dice_que_vencio(self):
        for url in ("http://127.0.0.1:1", "no-es-una-direccion"):
            m = tp.Mundo({"RAILWAY_SERVICE_CREDENCIALES_URL": "credenciales.prueba.invalid", "CREDENCIALES_CANJE_URL": url})
            self.addCleanup(m.cerrar)
            self.aviso(m.pedir("GET", "/entrar-personas?c=algo&a=borradas"), 401, "No se pudo comprobar tu acceso",
                       "No quiere decir que no lo tengas. Inténtalo otra vez en un momento.", "Volver a intentar",
                       ENTRADA + "?a=borradas", inicio=True)

    def test_d4b_lo_de_programas_y_pantalla_sigue_en_json(self):
        for ruta in ("/api/nada", "/api/portal-personas/abc"):
            c, _, cuerpo = self.m.pedir("GET", ruta)
            self.assertEqual((c, tp.json_de(cuerpo)), (404, {"error": "ruta no existe"}), ruta)
        c, _, cuerpo = self.m.pedir("GET", "/ui/api/portal-personas")
        self.assertEqual((c, tp.json_de(cuerpo)), (401, {"error": "Tu sesión se cerró."}))

    def test_d4c_la_pagina_lleva_la_direccion_para_volver_a_entrar(self):
        cookie = self.canjear("")[1]["Set-Cookie"].split(";")[0]
        for ruta, consulta in (("/personas/2", "?a=ficha&amp;id=2"), ("/personas", ""), ("/personas/borradas", "?a=borradas")):
            _, _, cuerpo = self.m.pedir("GET", ruta, cookie)
            self.assertIn('<body data-entrar="%s%s">' % (ENTRADA, consulta), cuerpo.decode(), ruta)


class SinConfigurar(unittest.TestCase):
    def test_sin_llave_el_aviso_no_manda_a_la_entrada(self):
        m = tp.Mundo({"RAILWAY_SERVICE_CREDENCIALES_URL": "credenciales.prueba.invalid", "PERSONAS_LLAVE_SESION": ""})
        self.addCleanup(m.cerrar)
        for ruta in ("/personas/2", "/entrar-personas?c=x"):
            c, cab, cuerpo = m.pedir("GET", ruta)
            self.assertEqual((c, cab.get("Location")), (503, None), ruta)
            self.assertIn("<h1>No se puede entrar a Personas ahora</h1><p>Inténtalo en un rato.</p>", cuerpo.decode())


if __name__ == "__main__":
    unittest.main()
