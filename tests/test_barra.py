# -*- coding: utf-8 -*-
"""La barra de arriba en las pantallas de Personas y su «Salir» (`disenos/barra-interfaz/CONTRATO.md`), contra el servidor de verdad y
un Credenciales falso que contesta `POST /barra` con la forma de `credenciales_servicio.responder_barra`. Solo datos inventados."""
from __future__ import annotations

import hashlib
import hmac
import html.parser
import http.server
import json
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_pantallas as tp  # noqa: E402  el mundo de las pantallas (dobles, servidor, boletos)
import personas_pagina  # noqa: E402

PUBLICA = "credenciales.prueba.invalid"
BASE = "https://" + PUBLICA
TID = 7                                   # el `tecnico_id` del boleto bueno de `test_pantallas`


def programas(*ids):
    nombres = {"inicio": "Inicio", "sesiones": "Sesiones", "caja": "Caja", "personas": "Personas", "finanzas": "Finanzas"}
    return [{"id": i, "nombre": nombres[i], "url": BASE + ("/" if i == "inicio" else "/entrar-" + i)} for i in ids]


class Credenciales:
    """`POST /barra`. `modo`: ok, caida (503), lenta (contesta después de la espera de la página) o basura."""
    def __init__(self, lista, nombre="Ana Pérez", iniciales="AP", modo="ok", demora=0.0, **extra):
        self.lista, self.nombre, self.iniciales, self.modo, self.demora = lista, nombre, iniciales, modo, demora
        self.pedidos = []
        self.extra = extra                 # claves de más en la respuesta (`lucy`)
        dueno = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                cuerpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                dueno.pedidos.append((self.path, self.headers.get("X-Credenciales-Llave"), cuerpo))
                time.sleep(dueno.demora)
                codigo, datos = 200, {"v": 1, "nombre": dueno.nombre, "iniciales": dueno.iniciales, "programas": dueno.lista,
                                 **dueno.extra}
                if dueno.modo == "caida":
                    codigo, datos = 503, {"error": "no_se_pudo_verificar"}
                bruto = b"<html>" if dueno.modo == "basura" else json.dumps(datos).encode()
                self.send_response(codigo)
                self.send_header("Content-Length", str(len(bruto)))
                if dueno.modo == "cortada":                      # promete el cuerpo entero y muere a mitad
                    bruto = bruto[:len(bruto) // 2]
                    self.close_connection = True
                self.end_headers()
                try:
                    self.wfile.write(bruto)
                except OSError:
                    pass

        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.servidor.server_address[1]
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def parar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


class Lee(html.parser.HTMLParser):
    """Los enlaces de la barra por sitio (`fila`, `menu`, `derecha`) y sus textos."""
    def __init__(self, texto):
        super().__init__()
        self.sitio, self.enlaces, self._a, self.ini, self._ini = None, {"fila": [], "menu": [], "derecha": []}, None, [], False
        self.casa, self.logo, self.clases_salir = None, None, []
        self.feed(texto)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        c = a.get("class") or ""
        if tag == "nav":
            self.sitio = "fila" if c == "gsb-links" else "menu"
        elif c == "gsb-der":
            self.sitio = "derecha"
        elif tag == "a" and c == "gsb-casa":
            self.casa = a["href"]
        elif tag == "img" and c == "gsb-logo":
            self.logo = a["src"]
        elif tag == "a" and self.sitio:
            self._a = [None, a["href"], a.get("aria-current")]
            if self.sitio == "derecha":
                self.clases_salir.append(c)
        elif "gsb-ini" in c.split():
            self._ini = True

    def handle_data(self, d):
        if self._a:
            self._a[0] = d
        if self._ini:
            self.ini.append(d)

    def handle_endtag(self, tag):
        self._ini = False
        if tag == "a" and self._a:
            self.enlaces[self.sitio].append(tuple(self._a))
            self._a = None
        if tag in ("nav", "header"):
            self.sitio = None


def t_de(tid):
    return hmac.new(tp.LLAVE_CANJE.encode(), ("salir:%d" % tid).encode(), hashlib.sha256).hexdigest()


class ConCredenciales(unittest.TestCase):
    def mundo(self, falso):
        """La pieza usa `CREDENCIALES_CANJE_URL` para el canje y para `/barra`: el canje falso de `test_pantallas` reenvía `/barra` a `falso`."""
        m = tp.Mundo({"RAILWAY_SERVICE_CREDENCIALES_URL": PUBLICA})
        self.addCleanup(m.cerrar)
        m.sesiones.barra = falso.url
        self.addCleanup(falso.parar)
        return m, m.entrar(tp.BOLETO_BUENO)

    def pagina(self, m, cookie, ruta="/personas"):
        codigo, _, cuerpo = m.pedir("GET", ruta, cookie)
        self.assertEqual(codigo, 200)
        return cuerpo.decode("utf-8")

    def nombres(self, p, sitio="fila"):
        return [e[0] for e in p.enlaces[sitio]]


class Barra(ConCredenciales):
    def test_quien_ve_todo(self):
        falso = Credenciales(programas("inicio", "sesiones", "caja", "personas", "finanzas"))
        m, cookie = self.mundo(falso)
        texto = self.pagina(m, cookie)
        p = Lee(texto)
        self.assertEqual(self.nombres(p), ["Inicio", "Sesiones", "Caja", "Personas", "Finanzas"])
        self.assertEqual(p.enlaces["menu"], p.enlaces["fila"])
        self.assertEqual([e[1] for e in p.enlaces["fila"]], [x["url"] for x in falso.lista])
        self.assertEqual([e[0] for e in p.enlaces["fila"] if e[2] == "page"], ["Personas"])
        self.assertEqual(p.casa, BASE + "/")
        self.assertEqual(p.ini, ["AP", "AP"])
        salir = personas_pagina.RUTA_SALIR + "?t=" + t_de(TID)
        self.assertEqual([e[1] for e in p.enlaces["derecha"]], [salir, salir])
        self.assertEqual(falso.pedidos, [("/barra", tp.LLAVE_CANJE, {"persona": TID})])
        self.assertNotIn(tp.LLAVE_CANJE, texto)
        self.assertNotIn("{{", texto)
        for fuera in ('class="cab"', ">Sesiones</a></nav></header>"):
            self.assertNotIn(fuera, texto)
        codigo, cab, cuerpo = m.pedir("GET", p.logo)
        self.assertEqual((codigo, cab["Content-Type"], cuerpo[:4]), (200, "image/png", b"\x89PNG"))
        self.assertTrue(m.sin_tocar_nocodb())

    def test_quien_ve_dos_y_la_lista_sin_el_actual(self):
        m, cookie = self.mundo(Credenciales(programas("inicio", "caja")))
        p = Lee(self.pagina(m, cookie, "/personas/2"))
        self.assertEqual(self.nombres(p), ["Inicio", "Caja", "Personas"])
        self.assertEqual(p.enlaces["fila"][-1][1:], ("/personas", "page"))

    def test_sin_permisos_leidos_caida_basura(self):
        for falso in (Credenciales([], nombre="", iniciales=""), Credenciales(programas("inicio", "caja"), modo="caida"),
                      Credenciales(programas("inicio", "caja"), modo="basura")):
            m, cookie = self.mundo(falso)
            texto = self.pagina(m, cookie)
            p = Lee(texto)
            self.assertEqual(self.nombres(p), ["Inicio", "Personas"], falso.modo)
            self.assertEqual(p.enlaces["fila"][0][1], BASE + "/")
            self.assertEqual(p.ini, [])
            self.assertNotIn("?</", texto)
            self.assertNotIn("gsb-cuenta", texto)
            self.assertEqual(p.clases_salir, ["gsb-btn"])          # sin `gsb-com`: se ve también en el celular
            self.assertEqual(p.enlaces["derecha"][0][1], personas_pagina.RUTA_SALIR + "?t=" + t_de(TID))

    def test_credenciales_lenta_no_frena_la_pagina(self):
        m, cookie = self.mundo(Credenciales(programas("inicio", "caja", "personas"), demora=4.0))
        t0 = time.monotonic()
        p = Lee(self.pagina(m, cookie))
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(self.nombres(p), ["Inicio", "Personas"])

    def test_los_nombres_van_escapados(self):
        raro = '<script>"x"</script>'
        lista = [{"id": "inicio", "nombre": raro, "url": BASE + '/"><b>'}]
        m, cookie = self.mundo(Credenciales(lista, nombre=raro, iniciales="<i"))
        texto = self.pagina(m, cookie)
        self.assertNotIn(raro, texto)
        self.assertNotIn("<b>", texto)
        self.assertNotIn("<i<", texto)
        self.assertEqual(Lee(texto).enlaces["fila"][0][:2], (raro, BASE + '/"><b>'))

    def test_sin_entrada_lleva_a_la_direccion_publica(self):
        falso = Credenciales([])
        m, _ = self.mundo(falso)
        codigo, cab, _ = m.pedir("GET", "/personas")
        self.assertEqual((codigo, cab["Location"]), (302, BASE + "/entrar-personas"))   # la pública: la interna no abre en el navegador
        codigo, _, cuerpo = m.pedir("GET", "/personas?de_entrada=1")
        self.assertEqual(codigo, 401)
        self.assertIn('href="%s/"' % BASE, cuerpo.decode())    # el logo lleva a Inicio
        self.assertIn('href="%s/entrar-personas"' % BASE, cuerpo.decode())
        self.assertNotIn(m.sesiones.url, cuerpo.decode())
        self.assertEqual(falso.pedidos, [])                    # sin persona no se pregunta nada


class Salir(ConCredenciales):
    def test_con_el_t_bueno_borra_la_cookie_y_va_a_credenciales(self):
        m, cookie = self.mundo(Credenciales([]))
        codigo, cab, _ = m.pedir("GET", "/personas/salir?t=" + t_de(TID), cookie)
        self.assertEqual((codigo, cab["Location"]), (302, BASE + "/salir?t=" + t_de(TID)))
        borra = cab["Set-Cookie"]
        self.assertTrue(borra.startswith("personas_sesion=;"), borra)
        for trozo in ("Path=/", "Max-Age=0", "HttpOnly"):
            self.assertIn(trozo, borra)
        self.assertNotIn(t_de(TID), m.salida())

    def test_sin_el_t_de_esa_persona_no_borra_nada(self):
        m, cookie = self.mundo(Credenciales([]))
        for consulta, destino in (("", BASE + "/salir"), ("?t=" + t_de(TID + 1), BASE + "/salir?t=" + t_de(TID + 1)),
                                  ("?t=%0d%0aX-Malo:%201", BASE + "/salir?t=%0D%0AX-Malo%3A+1")):
            codigo, cab, _ = m.pedir("GET", "/personas/salir" + consulta, cookie)
            self.assertEqual((codigo, cab["Location"], cab.get("Set-Cookie"), cab.get("X-Malo")), (302, destino, None, None), consulta)

    def test_sin_cookie(self):
        m, _ = self.mundo(Credenciales([]))
        codigo, cab, _ = m.pedir("GET", "/personas/salir?t=" + t_de(TID))
        self.assertEqual((codigo, cab["Location"], cab.get("Set-Cookie")), (302, BASE + "/salir?t=" + t_de(TID), None))


if __name__ == "__main__":
    unittest.main()
