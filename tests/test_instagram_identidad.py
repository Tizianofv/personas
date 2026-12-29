# -*- coding: utf-8 -*-
"""Quien escribe por Instagram (`ig:<id>`, casilla `igsid`), contra Postgres de verdad (`pg_prueba`). Datos inventados.

  I1  asegurar crea UNA ficha solo con `{igsid}` y la vuelve a encontrar; 20 a la vez dejan una; `fb:` no escribe.
  I2  contacto sin id: nace con igsid, teléfono, correo y nombre; 20 a la vez dejan una; repetir da `existia`.
  I3  El número que ya es de otra ficha (una o dos; en `telefono` o `telefono_2`): `existia`, `encontrada_por` telefono, nada escrito,
      con `numero_confirmado` o sin él, haya o no ficha propia.
  I4  contacto con el id de una ficha que no lleva ese `igsid` no escribe.
  I5  El correo de otra ficha no la encuentra ni la toca: nace la suya.
  I6  contacto con su id: completa; el número nuevo de nadie reemplaza; el que es su `telefono_2` no cambia de casilla; no toca `bsuid`.
  I7  completar: `igsid` se escribe si nadie más lo lleva; en una ficha con `igsid` el número de otra sale en `distinto`.
  I8  El número de una identidad `ig:` (reglas, identidad, baja, foto) sale de su ficha; sin número, la baja igual encuentra la ficha.
  I9  Borrar cuenta la conversación `ig:`; devolver no duplica un `igsid` que ya lleva otra ficha.
  I10 Una ficha que solo tiene Instagram: texto, lista, búsqueda, ficha, unir y contactos de Google no se rompen ni salen vacíos.
  I11 La base caída: 503 y no se dice «guardado». La conexión cortada tras escribir sin confirmar: no queda nada a medias.
"""
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_natalia_escritura as base_nat  # noqa: E402
from test_natalia_escritura import pn, personas, personas_lectura

import base as s_base  # noqa: E402

IG = "17841400000000077"
IDENT = "ig:" + IG
TEL = "18295550123"


def pedido(rid=None, identidad=IDENT, telefono=TEL, bsuid="", nombre="Ana Ig", email="ana.ig@ejemplo.test", confirmado=False):
    return {"id": rid, "identidad": identidad, "telefono": telefono, "bsuid": bsuid, "nombre": nombre, "email": email,
            "numero_confirmado": confirmado}


def veinte(funcion, cuerpo):
    salida, barrera = [], threading.Barrier(20)

    def llamar():
        barrera.wait()
        salida.append(funcion(dict(cuerpo))[1])

    hilos = [threading.Thread(target=llamar) for _ in range(20)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return salida


class _Base(base_nat._Base):
    def filas(self):
        return [dict(f) for f in self.ficha]

    def de_ig(self, ig=IG):
        return [f for f in self.filas() if f.get("igsid") == ig]

    def poner(self, **campos):
        fila = dict({"Id": 20, "nombre": "", "telefono": "", "telefono_2": "", "bsuid": None, "igsid": "", "email": "", "notas": "",
                     "unida_a": None, "quitada_el": None}, **campos)
        self.ficha.reiniciar(self.filas() + [fila])
        return fila["Id"]


class Asegurar(_Base):
    def test_I1_crea_y_encuentra(self):
        c, r = pn.asegurar({"identidad": IDENT})
        self.assertEqual((c, r["accion"], r["ficha"]["igsid"], r["ficha"]["telefono"], r["ficha"]["bsuid"]), (200, "creada", IG, None, None))
        c, r2 = pn.asegurar({"identidad": IDENT})
        self.assertEqual((r2["accion"], r2["ficha"]["Id"], r2["encontrada_por"]), ("existia", r["ficha"]["Id"], "igsid"))

    def test_I1_veinte_a_la_vez(self):
        r = veinte(pn.asegurar, {"identidad": IDENT})
        self.assertEqual(sorted(x["accion"] for x in r).count("creada"), 1, r)
        self.assertEqual(len(self.de_ig()), 1)

    def test_I1_fb_y_mal_formados_no_escriben(self):
        antes = self.filas()
        for ident in ("fb:123", "ig:", "ig:abc", "IG:123", "ig:1 2"):
            self.assertEqual(pn.asegurar({"identidad": ident})[1]["accion"], "error", ident)
        self.assertEqual(self.filas(), antes)


class Contacto(_Base):
    def test_I2_nace_completa(self):
        c, r = pn.contacto(pedido())
        self.assertEqual((c, r["accion"], r["ajenas"]), (200, "creada", 0))
        f, = self.de_ig()
        self.assertEqual((f["telefono"], f["email"], f["nombre"], f["bsuid"]), (TEL, "ana.ig@ejemplo.test", "Ana Ig", None))
        c, r2 = pn.contacto(pedido())
        self.assertEqual((r2["accion"], r2["encontrada_por"], r2["ficha"]["Id"]), ("existia", "igsid", f["Id"]))

    def test_I2_veinte_a_la_vez(self):
        r = veinte(pn.contacto, pedido())
        self.assertEqual([x["accion"] for x in r].count("creada"), 1, [x["accion"] for x in r])
        self.assertEqual(len(self.de_ig()), 1)
        self.assertEqual(len(self.filas()), len(base_nat.BASE) + 1)

    def test_I3_numero_de_otro_no_se_escribe_ni_se_crea(self):
        for numero, cuantas in (("18097770001", 1), ("18297770009", 1)):         # en telefono y en telefono_2
            for confirmado in (False, True):
                antes = self.filas()
                c, r = pn.contacto(pedido(telefono=numero, confirmado=confirmado))
                self.assertEqual((r["accion"], r["encontrada_por"], r["escrito"], r["ajenas"]), ("existia", "telefono", [], cuantas))
                self.assertEqual(self.filas(), antes)

    def test_I3_dos_fichas_con_el_numero(self):
        self.poner(telefono="18097770001")
        antes = self.filas()
        c, r = pn.contacto(pedido(telefono="18097770001"))
        self.assertEqual((r["accion"], r["ajenas"]), ("existia", 2))
        self.assertEqual(self.filas(), antes)

    def test_I3_con_ficha_propia(self):
        rid = pn.asegurar({"identidad": IDENT})[1]["ficha"]["Id"]
        antes = self.filas()
        c, r = pn.contacto(pedido(rid=rid, telefono="18097770001", confirmado=True))
        self.assertEqual((r["accion"], r["encontrada_por"], r["ficha"]["Id"], r["escrito"]), ("existia", "telefono", 1, []))
        self.assertEqual(self.filas(), antes)

    def test_I4_id_de_otra_ficha(self):
        for rid, numero in ((1, "18097770001"), (7, TEL), (3, TEL)):        # la 3 lleva OTRO igsid y bsuid
            antes = self.filas()
            c, r = pn.contacto(pedido(rid=rid, telefono=numero, email="gabi@ejemplo.test", confirmado=True))
            self.assertEqual((r["accion"], r["escrito"]), ("existia", []), rid)
            self.assertIn(r["encontrada_por"], ("telefono", "correo", None))
            self.assertEqual(self.filas(), antes)

    def test_I5_el_correo_de_otro_no_une(self):
        antes = self.filas()
        c, r = pn.contacto(pedido(email="ana@ejemplo.test"))
        self.assertEqual(r["accion"], "creada")
        self.assertNotIn(r["ficha"]["Id"], [f["Id"] for f in antes])
        self.assertEqual([f for f in self.filas() if f["Id"] in [a["Id"] for a in antes]], antes)

    def test_I6_completa_la_suya(self):
        rid = pn.contacto(pedido(telefono="", nombre="", email=""))[1]["ficha"]["Id"]
        c, r = pn.contacto(pedido(rid=rid, bsuid="US.1349120865530274"))
        self.assertEqual((r["accion"], r["encontrada_por"]), ("actualizada", "igsid"))
        f, = self.de_ig()
        self.assertEqual((f["telefono"], f["email"], f["nombre"], f["bsuid"]), (TEL, "ana.ig@ejemplo.test", "Ana Ig", None))
        c, r = pn.contacto(pedido(rid=rid, telefono="18295550999", nombre="Otro", email="otro@ejemplo.test"))
        f, = self.de_ig()
        self.assertEqual((f["telefono"], f["email"], f["nombre"]), ("18295550999", "ana.ig@ejemplo.test", "Ana Ig"))

    def test_I6_su_segundo_numero_no_cambia_de_casilla(self):
        rid = self.poner(igsid=IG, telefono="18295550001", telefono_2=TEL)
        c, r = pn.contacto(pedido(rid=rid))
        f, = self.de_ig()
        self.assertEqual((r["accion"], f["telefono"], f["telefono_2"]), ("actualizada", "18295550001", TEL))

    def test_whatsapp_sigue_igual(self):
        rid = self.poner(igsid=IG, telefono=TEL)
        c, r = pn.asegurar({"identidad": TEL})                               # el número de Meta encuentra la ficha de Instagram
        self.assertEqual((r["accion"], r["ficha"]["Id"]), ("existia", rid))


class Completar(_Base):
    def test_I7_igsid_y_telefono(self):
        c, r = pn.completar({"id": 7, "campos": {"igsid": IDENT}})
        self.assertEqual((r["escrito"], r["ficha"]["igsid"]), (["igsid"], IG))
        c, r = pn.completar({"id": 7, "campos": {"igsid": IDENT}})
        self.assertEqual(r["ya_estaba"], ["igsid"])
        c, r = pn.completar({"id": 2, "campos": {"igsid": IDENT}})            # ya lo lleva la 7
        self.assertEqual((r["distinto"], bool(r["ficha"]["igsid"])), (["igsid"], False))
        c, r = pn.completar({"id": 2, "campos": {"igsid": IG}})               # sin «ig:» no es una identidad
        self.assertEqual(r["rechazado"], ["igsid"])
        c, r = pn.completar({"id": 7, "campos": {"telefono": "18097770001", "nombre": "Zeta"}})
        self.assertEqual((sorted(r["distinto"]), r["accion"], r["encontrada_por"]), (["nombre", "telefono"], "existia", "telefono"))
        self.assertFalse(r["ficha"]["telefono"])
        c, r = pn.completar({"id": 7, "campos": {"telefono": TEL}})
        self.assertEqual((r["escrito"], r["ficha"]["telefono"]), (["telefono"], TEL))


class Lecturas(_Base):
    def test_I8_el_numero_de_una_identidad_de_instagram(self):
        self.poner(igsid=IG, telefono=TEL)
        sin = "17841400000000088"
        self.poner(Id=21, igsid=sin)
        ids = [IDENT, "ig:" + sin, "ig:999", "DO.0000000000000001", "18097770001"]
        c, r = personas_lectura.reglas(_S, {"identidades": ids})
        self.assertEqual((c, r["numeros"][IDENT], r["numeros"]["ig:" + sin], r["numeros"]["ig:999"]), (200, TEL, None, None), r)
        c, r = personas_lectura.identidad(_S, {"identidad": IDENT})
        self.assertEqual((c, r["numero"]), (200, TEL), r)
        self.assertEqual(personas.numeros_de_identidades([IDENT])[IDENT], TEL)
        self.assertEqual(personas._baja_fichas_de(IDENT), [20])
        self.assertEqual(personas._baja_fichas_de("ig:" + sin), [21])
        self.assertEqual(personas._baja_fichas_de("ig:999"), [])

    def test_I9_borrar_cuenta_la_conversacion_ig(self):
        pedidas = []

        def contar(ident):
            pedidas.append(ident)
            return 3

        with mock.patch.object(personas, "_contar_conversaciones", contar):
            self.assertEqual(personas._borrar_mensajes({"igsid": IG}, []), 3)
            self.assertEqual(pedidas, [IDENT])
        with mock.patch.object(personas, "_contar_conversaciones", lambda i: None):
            self.assertIsNone(personas._borrar_mensajes({"igsid": IG}, []))
        self.assertIn("igsid", personas.BORRAR_CAMPOS_DE_LA_FICHA)

    def test_I9_devolver_no_duplica_el_igsid(self):
        antes = {c: None for c in personas.UNION_COLUMNAS_QUE_SE_VACIAN}
        antes["igsid"] = IG
        self.assertIsNone(personas._devolver_ocupado(99, antes))
        self.poner(igsid=IG)
        self.assertEqual(personas._devolver_ocupado(99, antes), 20)
        self.assertIsNone(personas._devolver_ocupado(20, antes))


class SoloInstagram(_Base):
    def test_I10_no_sale_vacia_ni_rompe(self):
        rid = pn.asegurar({"identidad": IDENT})[1]["ficha"]["Id"]
        import personas_servicio_rutas
        c, r = personas_servicio_rutas.texto_por_id(_S, {"ids": [rid]})
        self.assertEqual((c, r["personas"][0]["texto"], r["personas"][0]["numero"]),
                         (200, "Sin nombre en la ficha · escribe por Instagram", None), r)
        filas = {f["publica"]["Id"]: f["publica"] for f in map(personas._portal_preparar, personas._portal_leer_todas())}
        self.assertIs(filas[rid]["por_instagram"], True)
        self.assertNotIn("igsid", filas[rid])
        self.assertNotIn("por_instagram", filas[1])
        self.assertIn(rid, [f["Id"] for f in personas._portal_leer_todas_estricta()])
        c, r = personas_servicio_rutas.buscar(_S, {"q": "Ana", "limite": 12})
        self.assertEqual(c, 200, r)
        d = personas.portal_persona_ficha(rid)
        self.assertTrue(d["ok"], d)
        import google_contactos
        self.assertFalse(google_contactos._tiene_dato(self.de_ig()[0]))       # sin número ni correo no nace contacto vacío
        codigo, d = personas.revisar_union(7, rid)
        self.assertEqual(codigo, 200, d)
        self.assertTrue(d["unible"], d)


class Fallas(_Base):
    def test_I11_base_caida(self):
        with mock.patch.dict("os.environ", {"DATABASE_URL": "postgresql://x@127.0.0.1:1/x"}):
            for f, cuerpo in ((pn.asegurar, {"identidad": IDENT}), (pn.contacto, pedido())):
                c, r = f(cuerpo)
                self.assertEqual((c, r["ok"]), (503, False), r)
        self.assertEqual(self.de_ig(), [])

    def test_I11_cortada_antes_de_confirmar(self):
        def cortar(*a, **k):
            raise ConnectionError("cortada")

        with mock.patch.object(pn, "_fila", cortar):                          # después del INSERT, antes del COMMIT
            c, r = pn.contacto(pedido())
        self.assertEqual(c, 503)
        self.assertEqual(self.de_ig(), [])
        self.assertEqual(pn.contacto(pedido())[1]["accion"], "creada")


class _S:
    T_PERSONAS = s_base.T_PERSONAS


if __name__ == "__main__":
    unittest.main()
