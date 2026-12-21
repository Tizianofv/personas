# -*- coding: utf-8 -*-
"""Lo que Personas lee de los dueños por su ruta (P7 de «Personas sin NocoDB»): sesiones por teléfono (Sesiones) y envíos de Mercadeo.

Lo que vigilan estas pruebas (con el doble `doble_duenos`, que contesta como el contrato y puede fallar a propósito):
  R1  sesiones: la respuesta trae filas completas y el conteo por teléfono; el teléfono va en el cuerpo, no en la dirección.
  R2  sin llave, sin dirección o con llave mala: no se lee nada y la lectura levanta (nunca lista vacía).
  R3  base caída (503), conexión cortada, respuesta lenta, puerto cerrado (caída): levantan; nunca lista vacía ni 0.
  R4  forma mala (lista como texto, conteo sin una clave): levanta.
  R5  más de 20 teléfonos: se piden en trozos; sin teléfonos, no se llama.
  R6  veinte pedidos a la vez: todos iguales, ninguno se pierde.
  R7  mercadeo: envíos completos; la ficha 8 no trae la 18 (valor exacto); llave mala y tabla sin configurar levantan.
  R8  mercadeo: fichas que no se pueden pedir (vacío aparte, 0, booleano, más de 200) no llegan a la red.
  P1  Personas: `medir_atado_al_telefono` y `_union_contacto` cuentan reservas por Sesiones; si Sesiones falla, «no medido» (None), nunca 0.
  P2  Personas: `_borrar_reservas` y `_borrar_envios_vivos_de` leen por la ruta; si falla, levantan (quien llama lo cuenta como no medido).
  P3  Personas: `_visitas_de_ficha` y `_portal_leer_asistencias(persona)` leen por Sesiones; si falla, None o levantan.
  P4  Personas: ninguna de esas lecturas toca NocoDB (tablas de sesiones, asistencias y mercadeo_envios).
"""
import concurrent.futures
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base  # noqa: E402
import lecturas_duenos  # noqa: E402
import asistencias_sesiones  # noqa: E402
import personas  # noqa: E402
import doble_duenos  # noqa: E402
from doble_duenos import DobleDuenos, LLAVE_MERCADEO, LLAVE_SESIONES, clave, puerto_cerrado  # noqa: E402

TABLA_TEST_MERCADEO_ENVIOS = "tm-envios-p7-prueba"


def sesion(Id, telefono, fecha="2999-01-01", estado="Reservada"):
    return {"Id": Id, "telefono_cliente": telefono, "fecha": fecha, "estado": estado, "titulo": "t%d" % Id}


def envio(Id, fichas, estado="pendiente"):
    return {"Id": Id, "ficha_ids": fichas, "estado": estado}


SESIONES_PRUEBA = [sesion(1, "18095550001"), sesion(2, "18095550001"), sesion(3, "18095550003", fecha="2000-01-01", estado="Terminada")]
ENVIOS_PRUEBA = [envio(1, "8, 9", "aceptado"), envio(2, "18", "pendiente"), envio(3, "8", "quitado"), envio(4, "8", "aprobado")]


class Entorno(unittest.TestCase):
    """Un doble levantado y las variables de Personas apuntadas a él. El NocoDB se vigila: ninguna lectura de esas tablas debe salir."""

    def setUp(self):
        self.doble = DobleDuenos(SESIONES_PRUEBA, ENVIOS_PRUEBA, pausa=1.0).start()
        self.addCleanup(self.doble.stop)
        self.llamadas_nocodb = []
        self.parches = [
            mock.patch.object(base, "SESIONES_BASE", self.doble.direccion),
            mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", LLAVE_SESIONES),
            mock.patch.object(base, "MERCADEO_URL", self.doble.direccion),
            mock.patch.object(base, "MERCADEO_ENVIOS_PERSONAS_LLAVE", LLAVE_MERCADEO),
            mock.patch.object(base, "T_MERCADEO_ENVIOS", TABLA_TEST_MERCADEO_ENVIOS),
            mock.patch.object(lecturas_duenos, "TOPE_SEG", 5),
            mock.patch.object(base, "nc", side_effect=self._espia_nc),
            mock.patch.object(base, "nc_list_all", side_effect=self._espia_lista),
        ]
        for p in self.parches:
            p.start()
            self.addCleanup(p.stop)

    def _espia_nc(self, method, path, body=None, query=None):
        self.llamadas_nocodb.append(path)
        return {"list": [], "pageInfo": {"totalRows": 0, "isLastPage": True}}

    def _espia_lista(self, table, query=None):
        self.llamadas_nocodb.append(table)
        return []

    def tablas_vigiladas_tocadas(self):
        vigiladas = (base.T_SESIONES, base.T_ASISTENCIAS, TABLA_TEST_MERCADEO_ENVIOS)
        return [x for x in self.llamadas_nocodb if any(t in str(x) for t in vigiladas)]


class LaRutaDeSesiones(Entorno):
    def test_R1_filas_y_conteo_y_telefono_en_el_cuerpo(self):
        filas, conteo = lecturas_duenos.sesiones_de_telefonos(["18095550001", "18095550002"])
        self.assertEqual(sorted(f["Id"] for f in filas), [1, 2])
        self.assertEqual(conteo, {"18095550001": 2, "18095550002": 0})
        ruta, llave_ok, cuerpo = self.doble.pedidos[-1]
        self.assertEqual(ruta, lecturas_duenos.SESIONES_RUTA)
        self.assertTrue(llave_ok)
        self.assertEqual(cuerpo, {"telefonos": ["18095550001", "18095550002"]})

    def test_R2_sin_llave_no_llama(self):
        with mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", ""):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                lecturas_duenos.sesiones_de_telefonos(["18095550001"])
        self.assertEqual(self.doble.pedidos, [])

    def test_R2_llave_mala_levanta_con_el_codigo(self):
        with mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", "llave-de-otra-puerta"):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo) as caso:
                lecturas_duenos.sesiones_de_telefonos(["18095550001"])
        self.assertEqual(caso.exception.codigo, 401)

    def test_R3_base_caida_503_no_es_lista_vacia(self):
        self.doble.modo_sesiones = "503"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo) as caso:
            lecturas_duenos.sesiones_de_telefonos(["18095550001"])
        self.assertEqual(caso.exception.codigo, 503)

    def test_R3_caida_puerto_cerrado_levanta(self):
        with mock.patch.object(base, "SESIONES_BASE", "http://127.0.0.1:%d" % puerto_cerrado()):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                lecturas_duenos.sesiones_de_telefonos(["18095550001"])

    def test_R3_conexion_cortada_levanta(self):
        self.doble.modo_sesiones = "cortada"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            lecturas_duenos.sesiones_de_telefonos(["18095550001"])

    def test_R3_lenta_pasa_el_tope_y_levanta(self):
        self.doble.modo_sesiones = "lenta"
        self.doble.pausa = 1.0
        with mock.patch.object(lecturas_duenos, "TOPE_SEG", 0.3):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                lecturas_duenos.sesiones_de_telefonos(["18095550001"])

    def test_R4_forma_mala_levanta(self):
        self.doble.modo_sesiones = "forma_mala"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            lecturas_duenos.sesiones_de_telefonos(["18095550001"])

    def test_R4_conteo_sin_una_clave_levanta(self):
        self.doble.modo_sesiones = "conteo_falta"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            lecturas_duenos.sesiones_de_telefonos(["18095550001"])

    def test_R5_sin_telefonos_no_llama(self):
        self.assertEqual(lecturas_duenos.sesiones_de_telefonos([]), ([], {}))
        self.assertEqual(self.doble.pedidos, [])

    def test_R5_mas_de_20_se_piden_en_trozos(self):
        telefonos = ["1809555%04d" % i for i in range(25)]
        filas, conteo = lecturas_duenos.sesiones_de_telefonos(telefonos)
        self.assertEqual(len(self.doble.pedidos), 2)
        self.assertEqual([len(c["telefonos"]) for _r, _l, c in self.doble.pedidos], [20, 5])
        self.assertEqual(sorted(conteo), sorted(clave(t) for t in telefonos))

    def test_R6_veinte_a_la_vez_todos_iguales(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            resultados = list(pool.map(lambda _i: lecturas_duenos.sesiones_de_telefonos(["18095550001"]), range(20)))
        self.assertEqual(len({str(r) for r in resultados}), 1)
        self.assertEqual(resultados[0][1], {"18095550001": 2})
        self.assertEqual(len(self.doble.pedidos), 20)


class LaRutaDeEnvios(Entorno):
    def test_R7_envios_completos_y_valor_exacto(self):
        filas = lecturas_duenos.envios_de_fichas([8])
        self.assertEqual(sorted(f["Id"] for f in filas), [1, 3, 4])      # el 2 es de la ficha 18: no sale
        ruta, llave_ok, cuerpo = self.doble.pedidos[-1]
        self.assertEqual(ruta, lecturas_duenos.MERCADEO_RUTA)
        self.assertTrue(llave_ok)
        self.assertEqual(cuerpo, {"fichas": [8]})

    def test_R2_sin_llave_cerrada(self):
        with mock.patch.object(base, "MERCADEO_ENVIOS_PERSONAS_LLAVE", ""):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                lecturas_duenos.envios_de_fichas([8])
        self.assertEqual(self.doble.pedidos, [])

    def test_R2_llave_de_otra_puerta_levanta(self):
        with mock.patch.object(base, "MERCADEO_ENVIOS_PERSONAS_LLAVE", "llave-de-PERSONAS_MERCADEO"):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo) as caso:
                lecturas_duenos.envios_de_fichas([8])
        self.assertEqual(caso.exception.codigo, 401)

    def test_R3_503_y_tabla_sin_configurar_levantan(self):
        for modo in ("503", "sin_tabla"):
            with self.subTest(modo=modo):
                self.doble.modo_envios = modo
                with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                    lecturas_duenos.envios_de_fichas([8])

    def test_R3_caida_cortada_lenta_levantan(self):
        with mock.patch.object(base, "MERCADEO_URL", "http://127.0.0.1:%d" % puerto_cerrado()):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                lecturas_duenos.envios_de_fichas([8])
        self.doble.modo_envios = "cortada"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            lecturas_duenos.envios_de_fichas([8])
        self.doble.modo_envios = "lenta"
        with mock.patch.object(lecturas_duenos, "TOPE_SEG", 0.3):
            with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                lecturas_duenos.envios_de_fichas([8])

    def test_R4_ok_falso_levanta(self):
        self.doble.modo_envios = "forma_mala"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            lecturas_duenos.envios_de_fichas([8])

    def test_R8_fichas_que_no_se_pueden_pedir_no_llegan_a_la_red(self):
        for malas in ([0], [True], [-3], ["8"], list(range(1, 202))):
            with self.subTest(fichas=malas[:3]):
                with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
                    lecturas_duenos.envios_de_fichas(malas)
        self.assertEqual(lecturas_duenos.envios_de_fichas([]), [])
        self.assertEqual(self.doble.pedidos, [])

    def test_R6_veinte_a_la_vez(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            resultados = list(pool.map(lambda _i: lecturas_duenos.envios_de_fichas([8]), range(20)))
        self.assertEqual(len({str(r) for r in resultados}), 1)
        self.assertEqual(len(self.doble.pedidos), 20)


class EnPersonas(Entorno):
    def test_P1_medir_reservas_por_sesiones(self):
        fila = {"credito": 0}
        atado = personas.medir_atado_al_telefono("8095550001", fila)
        self.assertEqual(atado["reservas"], 2)
        self.assertEqual(self.tablas_vigiladas_tocadas(), [])

    def test_P1_medir_con_sesiones_caidas_no_es_cero(self):
        self.doble.modo_sesiones = "503"
        atado = personas.medir_atado_al_telefono("8095550001", {"credito": 0})
        self.assertIsNone(atado["reservas"])

    def test_P1_union_contacto_choque_con_reservas(self):
        q = {"telefono": "8095550001", "telefono_2": "8095550002"}
        s = {"telefono": "8095550003"}
        salida = personas._union_contacto("telefonos", q, s)
        self.assertEqual(salida["estado"], "choque")
        por_valor = {o["valor"]: o["reservas"] for o in salida["opciones"]}
        self.assertEqual(por_valor, {"8095550001": 2, "8095550002": 0, "8095550003": 1})
        self.assertEqual(self.tablas_vigiladas_tocadas(), [])

    def test_P1_union_contacto_con_sesiones_caidas_da_none(self):
        self.doble.modo_sesiones = "cortada"
        q = {"telefono": "8095550001", "telefono_2": "8095550002"}
        salida = personas._union_contacto("telefonos", q, {"telefono": "8095550003"})
        self.assertTrue(all(o["reservas"] is None for o in salida["opciones"]))

    def test_P2_borrar_reservas_por_venir_y_fallo(self):
        todas, por_venir = personas._borrar_reservas(["18095550001"])
        self.assertEqual(len(todas), 2)
        self.assertEqual(len(por_venir), 2)                       # fecha futura, no terminal
        self.doble.modo_sesiones = "503"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            personas._borrar_reservas(["18095550001"])

    def test_P2_envios_vivos_de_la_ficha(self):
        vivos = personas._borrar_envios_vivos_de(8)
        self.assertEqual(sorted(f["Id"] for f in vivos), [4])    # 1 aceptado y 3 quitado son finales; 2 es de la ficha 18
        self.doble.modo_envios = "503"
        with self.assertRaises(lecturas_duenos.LecturaNoSeSupo):
            personas._borrar_envios_vivos_de(8)

    def test_P2_envios_que_trae_mercadeo_de_mas_no_cuentan(self):
        # Si Mercadeo devolviera filas que solo CONTIENEN el número (el 18 para la ficha 8), Personas las descarta por valor exacto.
        self.doble.modo_envios = "like"
        vivos = personas._borrar_envios_vivos_de(8)
        self.assertEqual(sorted(f["Id"] for f in vivos), [4])

    def test_P3_visitas_por_sesiones(self):
        with mock.patch.object(asistencias_sesiones, "leer_de_persona", return_value=[{"Id": 1}, {"Id": 2}, {"Id": 3}]):
            self.assertEqual(personas._visitas_de_ficha(5), 3)
        with mock.patch.object(asistencias_sesiones, "leer_de_persona", side_effect=asistencias_sesiones.SesionesNoContesto("x")):
            self.assertIsNone(personas._visitas_de_ficha(5))
        self.assertEqual(self.tablas_vigiladas_tocadas(), [])

    def test_P3_asistencias_de_una_ficha_por_sesiones(self):
        filas = [{"Id": 1, "persona_id": 5, "checkin_at": "2026-12-01T12:00:00Z"}]
        with mock.patch.object(asistencias_sesiones, "leer_de_persona", return_value=filas) as leer:
            self.assertEqual(personas._portal_leer_asistencias(5), filas)
        leer.assert_called_once_with(5)
        self.assertEqual(self.tablas_vigiladas_tocadas(), [])

    def test_P3_asistencias_de_una_ficha_con_falla_levanta(self):
        with mock.patch.object(asistencias_sesiones, "leer_de_persona", side_effect=asistencias_sesiones.SesionesRechazo(503, None)):
            with self.assertRaises(asistencias_sesiones.SesionesRechazo):
                personas._portal_leer_asistencias(5)


if __name__ == "__main__":
    unittest.main()
