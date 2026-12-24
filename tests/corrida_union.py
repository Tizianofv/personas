# -*- coding: utf-8 -*-
"""La unión y el deshacer contra dobles, para las pruebas que los usan: `Corrida` (dobles de NocoDB, Sesiones y los dueños, con reloj fijo),
`correr_union`, `CorridaDeshacer` (con la bandeja y una falla opcional) y sus constantes. No tiene pruebas propias."""
import copy
import json
import re
from unittest import mock

import base
import doble_duenos
import doble_escrituras
import doble_nocodb
import doble_sesiones
import personas
import personas_portal_escritura
import pg_prueba

QUIEN = "Prueba"
FECHA = "2026-11-10"
AHORA = "2026-11-10T12:00:00+00:00"
CLAVE = "union-prueba-0001"
RUTA = "/api/portal-personas/11/unir"
RUTA_UNIR = RUTA
METODOS_ESCRITURA = ("POST", "PATCH", "PUT", "DELETE")
T_U = doble_escrituras.T_UNIONES
T_BANDEJA = doble_nocodb.T_BANDEJA
NOMBRE_DE_TABLA = {base.T_PERSONAS: "personas", base.T_ASISTENCIAS: "asistencias", T_U: "uniones",
                   base.T_SESIONES: "sesiones",
                   doble_nocodb.T_BANDEJA: "bandeja"}      # (deshacer, P11-6f: el apunte de la puerta)
NOMBRE_DE_ENLACE = {valor: "enlace:" + nombre for nombre, valor in vars(base).items()
                    if nombre.startswith("L_") and isinstance(valor, str) and valor}
RE_ENLACE = re.compile(r"/api/v2/tables/([^/]+)/links/([^/]+)/records/(\d+)")
RE_TABLA = re.compile(r"/api/v2/tables/([^/]+)/records")

# Enlaces que NocoDB guarda en sus dos lados (el doble los liga y desliga juntos).
PAREJAS = {(base.T_SESIONES, base.L_MUSICOS): (base.T_PERSONAS, base.L_PERSONA_SESIONES)}
ASISTENCIA = {"titulo": "Sesión de prueba", "checkin_at": "2026-10-01T10:00:00Z", "registrado_por": "Prueba"}


def asistencias(*pares):
    """Asistencias de prueba: (Id, persona, sesión)."""
    return [dict(ASISTENCIA, Id=i, persona_id=p, sesion_id=s) for i, p, s in pares]

# Las funciones de invalidar, guardadas al cargar el módulo: la prueba de cachés las parchea, y limpiar antes de cada corrida no debe contar.
_INVALIDAR = (personas.invalidate_personas, personas.invalidate_portal_personas, base.invalidate_caras)


def _limpiar_caches():
    for invalidar in _INVALIDAR:
        invalidar()


class Corrida:
    """Un doble de NocoDB en modo de unión, con el estado de partida del escenario, y el apuntado de la base hacia él. Reloj fijo y
    cachés limpias."""

    def __init__(self, enlaces=None, tablas=None, caidas=(), sesiones_kw=None):
        self.doble = doble_escrituras.DobleEscrituras(union=True, enlaces=enlaces, caidas=caidas, parejas=PAREJAS)
        for tabla, filas in (tablas or {}).items():
            self.doble.tablas[tabla] = copy.deepcopy(filas)
        self.url = self.doble.arrancar()
        # Las asistencias son de Sesiones (P6): su doble guarda en la MISMA lista que NocoDB usa para `asistencias`.
        self.sesiones = doble_sesiones.DobleSesiones(self.doble.tablas[base.T_ASISTENCIAS], self._anotar_sesiones,
                                                     caidas=tuple(m for m in caidas if m == "GET"), **(sesiones_kw or {}))
        self.url_sesiones = self.sesiones.arrancar()
        self.doble.sesiones = self.sesiones      # `_con_falla` (las pruebas de cortes) apunta a Sesiones cuando la falla es de asistencias
        # Los dueños (P7): Sesiones sirve también las rutas de sesiones por teléfono y de envíos de Mercadeo, sobre las mismas tablas.
        self.sesiones.duenos = doble_duenos.DobleDuenos(self.doble.tablas[doble_nocodb.T_SESIONES], self.doble.tablas[doble_nocodb.T_MERCADEO_ENVIOS],
                                                        llave_sesiones=doble_sesiones.LLAVE_LECTURA)
        self.parches = [
            mock.patch.object(base, "SESIONES_BASE", self.url_sesiones),
            mock.patch.object(base, "MERCADEO_URL", self.url_sesiones),
            mock.patch.object(base, "MERCADEO_ENVIOS_PERSONAS_LLAVE", doble_duenos.LLAVE_MERCADEO),
            mock.patch.object(base, "PERSONAS_LECTURA_LLAVE", doble_sesiones.LLAVE_LECTURA),
            mock.patch.object(base, "PERSONAS_REGISTRO_ESCRITURA_LLAVE", doble_sesiones.LLAVE_ESCRITURA),
            # el tope de producción (10 s), para que una máquina cargada no se vea como «Sesiones no contestó»; solo con el doble lento
            # se acorta a 2 s (el doble tarda 3 s).
            mock.patch.object(base, "SESIONES_TOPE_SEG", 2 if (sesiones_kw or {}).get("lenta") else 10),
            mock.patch.object(base, "T_UNIONES_PERSONAS", T_U),
            mock.patch.object(base, "hoy_str", lambda: FECHA),
            mock.patch.object(personas, "_ahora_utc", lambda: AHORA),
        ]
    def __enter__(self):
        for p in self.parches:
            p.start()
        _limpiar_caches()
        return self

    def __exit__(self, *a):
        for p in reversed(self.parches):
            p.stop()
        self.sesiones.parar()
        self.doble.parar()
        _limpiar_caches()
        return False

    def _anotar_sesiones(self, metodo, ruta, cuerpo, codigo):
        """Una escritura de Sesiones, en la forma de NocoDB que lee `escrituras()` (la tabla de asistencias, sin enlace)."""
        if ruta == doble_sesiones.RUTA + "/enlaces":
            # El enlace persona↔sesión, por Sesiones: un pedido con todos los cambios. `escrituras()` los lee uno por uno, con la forma
            # de un enlace de NocoDB, que es como lo dice `escrituras()`.
            for x in (cuerpo["cambios"] if codigo == 200 else []):
                self.doble.pedidos.append({"metodo": "POST" if x["accion"] == "ligar" else "DELETE", "ruta": "puente_sesiones", "query": {},
                                           "cuerpo": None, "origen": "puente", "persona": x["persona_id"], "sesion": x["sesion_id"]})
            return
        self.doble.pedidos.append({"metodo": metodo, "ruta": ruta, "query": {}, "cuerpo": cuerpo, "origen": "sesiones", "codigo": codigo})

    def escrituras(self):
        """Lo que salió a NocoDB como escritura, en la forma de la App: una fila por registro (sin `Id`); un enlace, una fila por pedido
        con su registro y sus ligados. Solo mira las tablas y enlaces que `unir` toca (el mapa de nombres de arriba)."""
        filas = []
        for p in self.doble.pedidos:
            if p["metodo"] not in METODOS_ESCRITURA:
                continue
            if p.get("origen") == "caja":            # los pagos: un pedido a la puerta de Caja, con sus cambios
                filas.append({"tabla": "pagos", "metodo": "POST", "enlace": "caja:pagos", "valores": {"cambios": p["cuerpo"]}})
                continue
            if p.get("origen") == "puente":          # el enlace persona↔sesión (pedido a Sesiones), con la forma del enlace de NocoDB
                filas.append({"tabla": NOMBRE_DE_TABLA[base.T_SESIONES], "metodo": p["metodo"], "enlace": NOMBRE_DE_ENLACE[base.L_MUSICOS],
                              "valores": {"registro": p["sesion"], "ligados": [p["persona"]]}})
                continue
            if p.get("origen") == "sesiones":        # Sesiones (P6): la misma tabla de asistencias, con la forma de la App (sin Id)
                valores = {} if p["metodo"] == "DELETE" else {k: v for k, v in p["cuerpo"].items() if k != "Id"}
                filas.append({"tabla": NOMBRE_DE_TABLA[base.T_ASISTENCIAS], "metodo": p["metodo"], "enlace": None, "valores": valores})
                continue
            m = RE_ENLACE.fullmatch(p["ruta"])
            if m:
                filas.append({"tabla": NOMBRE_DE_TABLA[m.group(1)], "metodo": p["metodo"], "enlace": NOMBRE_DE_ENLACE[m.group(2)],
                              "valores": {"registro": int(m.group(3)), "ligados": sorted(int(f["Id"]) for f in p["cuerpo"])}})
                continue
            m = RE_TABLA.fullmatch(p["ruta"])
            cuerpos = p["cuerpo"] if isinstance(p["cuerpo"], list) else [p["cuerpo"]]
            for f in cuerpos:
                filas.append({"tabla": NOMBRE_DE_TABLA[m.group(1)], "metodo": p["metodo"], "enlace": None,
                              "valores": {k: v for k, v in f.items() if k != "Id"}})
        return filas


def correr_union(cuerpo, enlaces=None, tablas=None, caidas=(), sesiones_kw=None):
    """La unión de verdad (`responder` del portal, con la escritura), contra un doble. Devuelve `(código, cuerpo, corrida)`."""
    with Corrida(enlaces=enlaces, tablas=tablas, caidas=caidas, sesiones_kw=sesiones_kw) as c:
        codigo, datos = personas_portal_escritura.responder("unir", RUTA, ("11",), json.dumps(cuerpo).encode(), QUIEN)
        return codigo, datos, c


def escrituras_de(corrida):
    return [p for p in corrida.doble.pedidos if p["metodo"] in METODOS_ESCRITURA]


def enlaces_con_puente(enlaces_del_doble):
    """Los enlaces del doble, con los de sesiones tomados del puente de Postgres ahora (P5: el doble ya no los guarda). Sirve de estado de
    partida de otra corrida: el doble siembra el puente desde estas claves."""
    salida = {k: set(v) for k, v in enlaces_del_doble.items() if v and k[1] not in (base.L_MUSICOS, base.L_PERSONA_SESIONES)}
    for persona, sesion in pg_prueba.puente():
        salida.setdefault((base.T_PERSONAS, base.L_PERSONA_SESIONES, persona), set()).add(sesion)
    return {k: sorted(v) for k, v in salida.items()}
RUTA_DESHACER = "/api/portal-personas/11/unir/deshacer"
RUTA_PERSONAS = r"/api/v2/tables/%s/records" % re.escape(base.T_PERSONAS)


def _con_falla(doble, metodo, patron, cuantas):
    """La `cuantas`-ésima vez que llega `metodo` a una ruta que casa con `patron`, la base no contesta (500). El pedido queda apuntado.
    Las asistencias son de Sesiones (P6): su falla de escritura va a ese doble."""
    if metodo in ("POST", "PATCH") and re.search(patron, "/api/v2/tables/%s/records" % base.T_ASISTENCIAS) and getattr(doble, "sesiones", None):
        doble.sesiones.falla_en = (metodo, cuantas)
        return
    original = doble.responder
    cuenta = [0]
    # La lectura de Personas ya no pasa por el doble: su falla es la de la puerta de Postgres (`base.leer_personas_pg`), con la misma cuenta.
    if metodo == "GET" and re.search(patron, "/api/v2/tables/%s/records" % base.T_PERSONAS):
        original_lectura = base.leer_personas_pg
        cuenta_lectura = [0]

        def lectura(ruta, query):
            cuenta_lectura[0] += 1
            if cuenta_lectura[0] == cuantas:
                raise base.ErrorDeLecturaPg("falla a propósito en la lectura de Personas (la base no contesta)")
            return original_lectura(ruta, query)
        base.leer_personas_pg = lectura
        doble._al_parar.append(lambda: setattr(base, "leer_personas_pg", original_lectura))
        return

    def responder(metodo_, ruta, query, cuerpo):
        if metodo_ == metodo and re.search(patron, ruta):
            cuenta[0] += 1
            if cuenta[0] == cuantas:
                with doble._cerrojo:
                    doble.pedidos.append({"metodo": metodo_, "ruta": ruta, "query": dict(sorted(query.items())), "cuerpo": cuerpo})
                return 500, {"msg": "doble: la base no contesta (a propósito)"}
        return original(metodo_, ruta, query, cuerpo)
    doble.responder = responder
    original_decidir = doble.decidir_escritura

    def decidir(datos):
        if datos.get("metodo") == metodo and re.search(patron, str(datos.get("ruta") or "")):
            cuenta[0] += 1
            if cuenta[0] == cuantas:
                return {"accion": "falla"}
        return original_decidir(datos)
    doble.decidir_escritura = decidir


class CorridaDeshacer(Corrida):
    """La corrida de `Corrida`, con la bandeja apuntada al doble (la unión y el deshacer del apunte la usan) y una falla opcional
    `falla=(método, patrón de ruta, cuál vez)`."""

    def __init__(self, falla=None, **kw):
        super().__init__(**kw)
        self.parches.append(mock.patch.object(base, "T_BANDEJA_PERSONAS", T_BANDEJA))
        if falla:
            _con_falla(self.doble, *falla)
