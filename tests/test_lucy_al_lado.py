# -*- coding: utf-8 -*-
"""Lucy al lado en las pantallas de Personas (`disenos/lucy-al-lado/CONTRATO.md`, paso 4), contra el servidor de verdad y el Credenciales
falso de `test_barra`, que aquí contesta además la clave `lucy`. Solo datos inventados."""
from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_barra as tb  # noqa: E402
import test_pantallas as tp  # noqa: E402
import personas_pagina  # noqa: E402

LUCY = "https://lucy.prueba.invalid"
GUION = "/ui/lucy-al-lado.js"
ETIQUETA = '<script src="%s" data-lucy="%s" data-p="%d"></script>' % (GUION, LUCY, tb.TID)
FIN_DE_HOY = '<link rel="stylesheet" href="/ui/personas.css">\n</head>'
FIN_CON_LUCY = '<link rel="stylesheet" href="/ui/personas.css">\n' + ETIQUETA + "\n</head>"
CON_PERFIL = ("/", "/personas", "/personas/2", "/personas/borradas", "/personas/nueva", "/personas/por-resolver",
              "/personas/que-habria-hecho")
LISTA = tb.programas("inicio", "caja", "personas") + [{"id": "lucy", "nombre": "Lucy", "url": tb.BASE + "/entrar-lucy"}]


def lucy(habla=True, config="si", url=LUCY):
    return {"url": url, "habla": habla, "config": config}


class ConLucy(tb.ConCredenciales):
    def con_barra(self, pedir):
        """Repite `pedir()` -> (código, cabeceras, cuerpo) hasta que la página sale con la barra ya leída (las iniciales). La página la
        espera 0,6 s: con la máquina cargada la primera puede salir sin ella, y lo que se mira aquí es la página con la barra."""
        limite = time.monotonic() + 30
        while True:
            r = pedir()
            if b"gsb-ini" in r[2] or time.monotonic() > limite:
                return r
            time.sleep(0.2)

    def paginas(self, m, cookie):
        """Cada página con barra que se le puede dar a esa persona: las de `RUTAS_DE_PAGINA` y el aviso de «no existe»."""
        for ruta in CON_PERFIL:
            yield ruta, 200
        yield "/no-existe", 404

    def revisar(self, falso, fin, con_enlace):
        m, cookie = self.mundo(falso)
        self.con_barra(lambda: m.pedir("GET", "/personas", cookie))
        for ruta, esperado in self.paginas(m, cookie):
            codigo, cab, cuerpo = m.pedir("GET", ruta, cookie, cabeceras={"Accept": "text/html"})
            texto = cuerpo.decode("utf-8")
            self.assertEqual(codigo, esperado, ruta)
            self.assertIn('class="gsb"', texto, ruta)
            self.assertIn(fin, texto, ruta)
            self.assertEqual(texto.count("lucy-al-lado"), 1 if fin == FIN_CON_LUCY else 0, ruta)
            self.assertEqual([e[0] for e in tb.Lee(texto).enlaces["fila"]].count("Lucy"), con_enlace, ruta)
            self.assertNotIn("Content-Security-Policy", cab, ruta)
        return m, cookie


class Paginas(ConLucy):
    def test_la_lista_de_rutas_es_la_del_programa(self):
        for patron in personas_pagina.RUTAS_DE_PAGINA:
            self.assertTrue(any(__import__("re").fullmatch(patron, r) for r in CON_PERFIL), patron)

    def test_quien_puede_hablarle_lleva_el_guion_al_final_del_head(self):
        for config in ("si", "ver", None):
            self.revisar(tb.Credenciales(LISTA, lucy=lucy(config=config)), FIN_CON_LUCY, 0)

    def test_sin_la_clave_queda_como_hoy(self):
        self.revisar(tb.Credenciales(LISTA), FIN_DE_HOY, 1)

    def test_con_null_no_lleva_nada(self):
        self.revisar(tb.Credenciales(tb.programas("inicio", "caja", "personas"), lucy=None), FIN_DE_HOY, 0)

    def test_quien_no_puede_hablarle_no_lleva_el_guion(self):
        for valor in (lucy(habla=False), lucy(habla="si"), lucy(url="http://lucy.prueba.invalid")):
            self.revisar(tb.Credenciales(LISTA, lucy=valor), FIN_DE_HOY, 0)     # la pieza quita el enlace con la clave puesta

    def test_la_direccion_va_escapada(self):
        m, cookie = self.mundo(tb.Credenciales(LISTA, lucy=lucy(url='https://x.invalid/"><b>{{barra}}')))
        texto = self.con_barra(lambda: m.pedir("GET", "/personas", cookie))[2].decode("utf-8")
        self.assertNotIn("<b>", texto)
        self.assertEqual(texto.count('class="gsb"'), 1)

    def test_el_aviso_de_quien_no_tiene_personas_tambien_lo_lleva(self):
        """403 al entrar: la página tiene barra (se sabe quién es) y esa persona puede hablarle a Lucy."""
        falso = tb.Credenciales(LISTA, lucy=lucy())
        m, _ = self.mundo(falso)
        boleto = dict(m.sesiones.boletos[tp.BOLETO_OTRO_MODULO])

        def entrar():
            m.sesiones.boletos[tp.BOLETO_OTRO_MODULO] = dict(boleto)          # el boleto sirve una sola vez
            return m.pedir("GET", personas_pagina.RUTA_ENTRADA + "?c=" + tp.BOLETO_OTRO_MODULO)
        codigo, _, cuerpo = self.con_barra(entrar)
        texto = cuerpo.decode("utf-8")
        self.assertEqual(codigo, 403)
        self.assertIn('class="gsb"', texto)
        self.assertIn('data-lucy="%s" data-p="9"></script>\n</head>' % LUCY, texto)

    def test_un_aviso_sin_persona_no_lleva_nada(self):
        falso = tb.Credenciales(LISTA, lucy=lucy())
        m, _ = self.mundo(falso)
        codigo, _, cuerpo = m.pedir("GET", "/personas?de_entrada=1")
        self.assertEqual(codigo, 401)
        self.assertIn(FIN_DE_HOY, cuerpo.decode("utf-8"))
        self.assertEqual(falso.pedidos, [])

    def test_el_guion_se_sirve_sin_cookie_y_sin_datos(self):
        m, _ = self.mundo(tb.Credenciales(LISTA, lucy=lucy()))
        codigo, cab, cuerpo = m.pedir("GET", GUION)
        self.assertEqual((codigo, cab["Content-Type"]), (200, "application/javascript; charset=utf-8"))
        self.assertEqual(cuerpo, (tp.RAIZ / "pagina" / "lucy-al-lado.js").read_bytes())
        self.assertIn(b"window.LucyAlLado", cuerpo)


class Fallas(ConLucy):
    """Credenciales caída, cortada, con basura o lenta: la página sale sin botón, como sin la clave."""
    def test_caida_cortada_basura(self):
        for modo in ("caida", "cortada", "basura"):
            falso = tb.Credenciales(LISTA, modo=modo, lucy=lucy())
            m, cookie = self.mundo(falso)
            texto = self.pagina(m, cookie)
            self.assertIn(FIN_DE_HOY, texto, modo)
            self.assertNotIn("lucy-al-lado", texto, modo)
            self.assertEqual(len(falso.pedidos), 1, modo)

    def test_apagada(self):
        falso = tb.Credenciales(LISTA, lucy=lucy())
        m, cookie = self.mundo(falso)
        falso.servidor.shutdown()
        falso.servidor.server_close()
        falso.parar = lambda: None
        self.assertIn(FIN_DE_HOY, self.pagina(m, cookie))

    def test_lenta_se_pregunta_una_vez_y_no_frena(self):
        falso = tb.Credenciales(LISTA, demora=4.0, lucy=lucy())
        m, cookie = self.mundo(falso)
        t0 = time.monotonic()
        texto = self.pagina(m, cookie)
        self.assertLess(time.monotonic() - t0, 1.1)          # una sola espera de 0,6 s, no dos
        self.assertNotIn("lucy-al-lado", texto)
        self.assertEqual(len(falso.pedidos), 1)

    def test_veinte_a_la_vez(self):
        """Se le pregunta a Credenciales una sola vez y cada página sale entera: con nombre y etiqueta, o sin ninguno (la que no alcanzó
        a esperar la respuesta, con la máquina cargada)."""
        falso = tb.Credenciales(LISTA, lucy=lucy())
        m, cookie = self.mundo(falso)
        salidas, candado = [], threading.Lock()

        def una():
            for _ in range(100):                     # la cola de conexiones del servidor es corta: la rechazada se vuelve a pedir
                try:
                    codigo, _, cuerpo = m.pedir("GET", "/personas", cookie)
                    break
                except OSError:
                    time.sleep(0.05)
            with candado:
                salidas.append((codigo, cuerpo.decode("utf-8")))

        hilos = [threading.Thread(target=una) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual([c for c, _ in salidas], [200] * 20)
        for _, texto in salidas:
            self.assertEqual(texto.count(ETIQUETA), 1 if "gsb-ini" in texto else 0)
            self.assertEqual(texto.count("lucy-al-lado"), texto.count(ETIQUETA))
        self.assertIn(ETIQUETA, self.pagina(m, cookie))
        self.assertEqual(len(falso.pedidos), 1)


if __name__ == "__main__":
    unittest.main()
