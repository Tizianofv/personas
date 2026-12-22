# -*- coding: utf-8 -*-
"""DOBLE DE NOCODB QUE ESCRIBE, para las pruebas de las escrituras de Personas (paso 5b).

Sirve en 127.0.0.1 copias en memoria de las tablas de `doble_nocodb` (sus datos ficticios), y deja que se escriban:
  GET   /api/v2/tables/<t>/records            lista (where, fields, limit, offset)
  GET   /api/v2/tables/<t>/records/<id>       una fila; 404 si no existe
  PATCH /api/v2/tables/<t>/records            cuerpo: una fila o una lista; cada una por su Id; 404 si el Id no existe
  POST  /api/v2/tables/<t>/records            cuerpo: una fila o una lista; el Id nuevo es el mayor + 1
  GET   /api/v2/meta/tables/<t>               solo lectura: las columnas que el doble declara
Cualquier otro pedido se apunta en `errores` y responde 500 (la prueba lo ve).

`pedidos`: cada pedido que llega, en orden, con método, ruta, query (ordenada) y cuerpo. La cabecera NO se apunta: ahí va la
llave y `xc-token`, y ninguna de las dos debe quedar en un registro. `caidas`: métodos que responden 500 SIEMPRE (la base no
contesta para esa operación); el pedido se apunta igual, para que la prueba vea que salió y no se escribió.

MODO DE UNIÓN (`union=True`, paso 5c parte 4): las fichas son `UNION_PERSONAS` (dos fichas que se pueden unir: sin
columna inventada, sin crédito, sin unir ni borrar), hay una tabla vacía de uniones (`T_UNIONES`) y los enlaces de NocoDB
(`/api/v2/tables/<t>/links/<enlace>/records/<Id>`) contestan una lista VACÍA. Es decir: el doble declara que ninguna ficha
tiene nada enlazado (sesiones, proyectos, pagos, inscripciones). Una unión que tuviera que mover algo (un enlace o una
asistencia) da 500 y queda en `errores`: la prueba lo ve. Fuera del modo de unión, el doble es el de siempre.

Lo que NO ve (declarado): no imita los errores de NocoDB real (ni sus códigos ni sus textos); solo que una operación cae o
no cae. Solo 127.0.0.1. No toca NocoDB real.
"""
import copy
import http.server
import json
import re
import threading
import urllib.parse

import base
import doble_caja
import doble_nocodb
import pg_prueba
import doble_natalia as _doble_natalia

SIRVE_PERSONAS = doble_nocodb.SIRVE_PERSONAS
import os

T_UNIONES = doble_nocodb.T_UNIONES
# Dos fichas para la unión (datos ficticios, solo para el modo `union=True`). Sus columnas son las que el programa clasifica
# (`personas.UNION_CLASES`, leídas al armar el doble): sin columna inventada, sin enlaces, sin crédito, sin nada que chocar.
UNION_FICHAS = [
    {"Id": 11, "nombre": "Union Uno", "telefono": "18090001101", "CreatedAt": "2026-10-11T10:00:00Z"},
    {"Id": 12, "nombre": "Union Uno", "telefono": "18090001102", "CreatedAt": "2026-10-12T10:00:00Z"},
]
_VACIO_POR_CLASE = {"visitas": 0, "credito": 0, "numero": None, "caras": None, "id_whatsapp": None}


def union_personas():
    """Las filas de la unión: cada columna que el programa clasifica (`personas.UNION_CLASES`) con su valor vacío, más `unida_a` y
    `quitada_el` (nulas), y las dos fichas por encima. Se importa `personas` aquí y no al cargar el módulo."""
    import personas  # noqa: E402  (la lista de columnas de la unión es la del programa; la App tiene la suya, y la foto la compara)
    vacia = {c: _VACIO_POR_CLASE.get(clase, "") for c, clase in personas.UNION_CLASES.items()}
    vacia.update({"unida_a": None, "quitada_el": None, "CreatedAt": None})
    return [dict(vacia, **f) for f in UNION_FICHAS]
_CONDICION = re.compile(r"\((\w+),(eq|neq|gt|gte|lt|lte|like),([^)]*)\)")
_QUERY_PERMITIDA = {"fields", "where", "limit", "offset", "sort"}
_METODOS_CON_CUERPO = ("POST", "PATCH", "PUT", "DELETE")


TOPE_PARAR_S = 10   # tope de `DobleEscrituras.parar()`: ver ahí


class DobleEscrituras:
    def __init__(self, caidas=(), caidas_una_vez=(), union=False, columnas_personas=(), caidas_fila=(), enlaces=None, parejas=None):
        self.caidas_fila = set(caidas_fila)
        # `enlaces` (P11-6f, `unir`): {(tabla, enlace, registro): [Id ligados]} de partida. Un POST de enlace liga, un DELETE desliga, y el
        # GET los devuelve: así un movimiento de enlaces de la unión se ve de verdad. Sin `enlaces`, los enlaces salen vacíos como antes.
        self.enlaces = {tuple(k): set(v) for k, v in (enlaces or {}).items()}
        # P5: el enlace persona↔sesión vive en el puente de Postgres (no en NocoDB): su estado de partida son los pares de `enlaces`
        # (lado de la ficha o lado de la sesión, la misma relación). Se pone antes del reinicio del esquema, que lo crea.
        import base  # noqa: E402
        pares = set()
        for (t, enl, reg), ids in self.enlaces.items():
            if (t, enl) == (doble_nocodb.T_PERSONAS, base.L_PERSONA_SESIONES):
                pares |= {(reg, i) for i in ids}
            elif (t, enl) == (doble_nocodb.T_SESIONES, base.L_MUSICOS):
                pares |= {(i, reg) for i in ids}
        pg_prueba.poner_puente_inicial(pares)
        pg_prueba.reiniciar_puente()
        # `parejas` (P11-6f): {(tabla, enlace): (tabla, enlace)} de los enlaces que NocoDB guarda en sus dos lados. Un POST o un DELETE
        # de uno también liga o desliga su pareja (el lado de la otra tabla). Eso es lo que NocoDB hace según se leyó, declarado: sin medir contra NocoDB real.
        self.parejas = dict(parejas or {})
        # Las tablas: `personas` va a Postgres de prueba (esquema limpio por doble: vuelve a las filas de partida de `doble_nocodb`).
        self.tablas = pg_prueba.Tablas()
        # `personas` primero: su primer reinicio borra el esquema y con él las tablas propias (P3); las semillas de esas van después.
        self.tablas[doble_nocodb.T_PERSONAS] = copy.deepcopy(doble_nocodb.PERSONAS)
        for t, filas in doble_nocodb.TABLAS.items():
            if t != doble_nocodb.T_PERSONAS:
                self.tablas[t] = pg_prueba.semilla_de(t, filas)
        # Con una caída de GET, la base de Personas no contesta (la lectura de Personas es de Postgres, no de este doble).
        os.environ["DATABASE_URL"] = pg_prueba.URL_CAIDA if "GET" in set(caidas) else (pg_prueba.url() or "")
        self.meta = dict(doble_nocodb.COLUMNAS_META)
        self.union = union
        if union:
            import personas  # noqa: E402
            self.tablas[doble_nocodb.T_PERSONAS] = union_personas()
            self.tablas[T_UNIONES] = []
            self.meta[doble_nocodb.T_PERSONAS] = ([{"title": c, "uidt": "SingleLineText", "system": False} for c in personas.UNION_CLASES]
                                                  + [{"title": "Id", "uidt": "Number", "system": True},
                                                     {"title": "CreatedAt", "uidt": "DateTime", "system": True},
                                                     {"title": "UpdatedAt", "uidt": "DateTime", "system": True}])
        # `columnas_personas` (P8a-1): columnas de `personas` que no están en las filas del doble (la memoria de Natalia). Sin ellas, la
        # App y el programa dicen «la columna no existe». Solo se agregan las que no están ya; las filas las tienen en `None`.
        if columnas_personas:
            existentes = {c["title"] for c in self.meta[doble_nocodb.T_PERSONAS]}
            nuevas = [c for c in columnas_personas if c["title"] not in existentes]
            self.meta[doble_nocodb.T_PERSONAS] = list(self.meta[doble_nocodb.T_PERSONAS]) + nuevas
            for fila in self.tablas[doble_nocodb.T_PERSONAS]:
                for c in nuevas:
                    fila.setdefault(c["title"], None)
        self.caidas_una_vez = set(caidas_una_vez)     # métodos que fallan UNA sola vez (la siguiente vez contestan bien)
        self.pedidos = []
        self.errores = []
        self.caidas = set(caidas)
        self.servidor = None
        self._al_parar = []
        pg_prueba.espiar_lecturas(self)
        pg_prueba.espiar_tablas_propias(self)
        pg_prueba.espiar_ficha_directa(self)
        pg_prueba.espiar_puerta_de_fichas(self)
        self._cerrojo = threading.Lock()

    def _filas(self, tabla, where):
        filas = list(self.tablas[tabla])
        if not where:
            return filas
        partes = _CONDICION.findall(where)
        separadores = set(re.findall(r"~(and|or)", where))
        residuo = re.sub(r"~(and|or)", "", _CONDICION.sub("", where))
        if residuo.strip() or len(separadores) > 1:
            raise ValueError("where con forma no soportada")
        modo = separadores.pop() if separadores else "and"

        def cumple(fila):
            resultados = []
            for campo, op, valor in partes:
                v = fila.get(campo)
                v = "" if v is None else str(v)
                if op == "eq":
                    resultados.append(v == valor)
                elif op == "neq":
                    resultados.append(v != valor)
                elif op == "like":
                    resultados.append(valor.strip("%").lower() in v.lower())
                elif op in ("gt", "gte", "lt", "lte"):          # numéricos (el `Id` de la bandeja, p. ej.): sin número, el doble se queja
                    a, b = float(v), float(valor)
                    resultados.append({"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op])
                else:
                    raise ValueError("operador no soportado en el doble de escrituras: " + op)
            return all(resultados) if modo == "and" else any(resultados)
        return [f for f in filas if cumple(f)]

    @staticmethod
    def _con_campos(fila, fields):
        if not fields:
            return dict(fila)
        campos = [c.strip() for c in fields.split(",") if c.strip()]
        return {c: fila[c] for c in campos if c in fila}

    def _buscar(self, tabla, id_fila):
        for fila in self.tablas[tabla]:
            if fila.get("Id") == id_fila:
                return fila
        return None

    def decidir_escritura(self, datos):
        """Qué pasa con una escritura de una tabla propia (P3, que va a Postgres): "normal" (se escribe), "falla" (no se escribe y
        el código recibe un 500) o "miente" (no se escribe y el código recibe un 200). Lo decide la prueba que lo necesite."""
        if datos.get("metodo") in self.caidas:          # la base no contesta a ese método (`caidas`)
            return {"accion": "falla"}
        if datos.get("metodo") in self.caidas_una_vez:  # la base no contesta una sola vez (`caidas_una_vez`)
            self.caidas_una_vez.discard(datos.get("metodo"))
            return {"accion": "falla"}
        return {"accion": "normal"}

    def _espiado(self, cuerpo):
        """Un proceso de la prueba leyó Personas por su puerta: queda como el GET que NocoDB habría recibido (ver espia_proceso/)."""
        with self._cerrojo:
            self.pedidos.append({"metodo": cuerpo.get("metodo", "GET"), "ruta": cuerpo.get("ruta"),
                                 "query": {k: str(v) for k, v in (cuerpo.get("query") or {}).items()}, "cuerpo": cuerpo.get("cuerpo")})
            if cuerpo.get("fallo"):
                self.caidas_servidas = getattr(self, "caidas_servidas", 0) + 1

    def responder(self, metodo, ruta, query, cuerpo):
        if ruta == "/prueba/esquema-personas":      # no es NocoDB: lo pide el lanzador de las pruebas (`reloj.py`); no se anota
            return 200, list(self.meta.get(doble_nocodb.T_PERSONAS, []))
        if pg_prueba.es_ruta_de_tabla_propia(ruta):      # H3: una tabla propia va por Postgres (base.tabla_propia_pg), no por aquí
            with self._cerrojo:
                self.errores.append("%s: %s %s" % (pg_prueba.ERROR_PROPIA_POR_HTTP, metodo, ruta))
            return 500, {"msg": "doble: la tabla propia va por Postgres"}
        if metodo == "POST" and ruta == "/__decision_escritura":     # una escritura de una tabla propia (P3) pregunta qué hacer (espia_proceso/)
            return 200, self.decidir_escritura(cuerpo if isinstance(cuerpo, dict) else {})
        if metodo == "POST" and ruta == "/__espia":
            self._espiado(cuerpo if isinstance(cuerpo, dict) else {})
            return 200, {}
        with self._cerrojo:
            self.pedidos.append({"metodo": metodo, "ruta": ruta, "query": dict(sorted(query.items())), "cuerpo": cuerpo})
            if metodo in self.caidas:
                return 500, {"msg": "doble: la base no contesta"}
            # `caidas_fila` (P8a-1): el método cae solo al leer UNA fila por Id (`/records/<id>`), no la metadata ni las listas.
            if metodo in self.caidas_fila and re.fullmatch(r"/api/v2/tables/[^/]+/records/\d+", ruta):
                return 500, {"msg": "doble: la base no contesta a esta fila"}
            if metodo in self.caidas_una_vez:
                self.caidas_una_vez.discard(metodo)
                return 500, {"msg": "doble: la base no contesta (una vez)"}
            # La tabla de Personas no se lee por aquí: va por `base.leer_personas_pg` (Postgres). Si llega una lectura, es un atajo del código.
            # Solo la foto de código VIEJO (PERSONAS_GOLDEN_CODIGO_VIEJO=1) puede leer Personas por aquí: ese código lee NocoDB.
            if metodo == "GET" and not SIRVE_PERSONAS and re.fullmatch(r"/api/v2/tables/%s/records(?:/\d+)?" % doble_nocodb.T_PERSONAS, ruta):
                self.errores.append("lectura de personas por el doble (debe ir por Postgres): %s" % ruta)
                return 500, {"msg": "doble: la lectura de personas va por Postgres"}
            if metodo == "GET":
                meta = re.fullmatch(r"/api/v2/meta/tables/([^/]+)", ruta)
                if meta:
                    if meta.group(1) not in self.tablas:
                        self.errores.append("metadatos de tabla desconocida: %s" % ruta)
                        return 404, {"msg": "doble: tabla desconocida"}
                    return 200, {"id": meta.group(1), "columns": self.meta.get(meta.group(1), [])}
            enlace = re.fullmatch(r"/api/v2/tables/([^/]+)/links/([^/]+)/records/(\d+)", ruta)
            if enlace and enlace.group(2) in (base.L_PERSONA_PAGOS, base.L_PERSONA_INSCRIPCIONES):
                self.errores.append("pagos o inscripciones pedidos a NocoDB (los pagos son de Caja): %s %s" % (metodo, ruta))
                return 500, {"msg": "doble: eso ya no va por NocoDB"}
            if metodo in ("POST", "DELETE") and enlace:
                # P11-6f: un enlace se liga (POST) o se desliga (DELETE) con una lista de {"Id": n}; lo que quede es lo que el GET devuelve.
                registro = int(enlace.group(3))
                conjunto = self.enlaces.setdefault((enlace.group(1), enlace.group(2), registro), set())
                ids = [f.get("Id") for f in (cuerpo if isinstance(cuerpo, list) else [cuerpo]) if isinstance(f, dict)]
                if metodo == "POST":
                    conjunto.update(ids)
                else:
                    conjunto.difference_update(ids)
                pareja = self.parejas.get((enlace.group(1), enlace.group(2)))
                for i in ids:
                    if pareja:
                        lado = self.enlaces.setdefault((pareja[0], pareja[1], i), set())
                        lado.add(registro) if metodo == "POST" else lado.discard(registro)
                return 200, {}
            if metodo == "GET" and enlace:
                # Enlaces VACÍOS si el doble no tiene nada de partida (parte 5: `revisar_borrado` los lee y la ficha del doble no tiene nada
                # enlazado). Con `enlaces`, cada lista sale con lo que tiene (P11-6f).
                ligados = sorted(self.enlaces.get((enlace.group(1), enlace.group(2), int(enlace.group(3))), set()))
                return 200, {"list": [{"Id": i} for i in ligados], "pageInfo": {"totalRows": len(ligados), "page": 1, "pageSize": 200,
                                                                              "isLastPage": True}}
            m = re.fullmatch(r"/api/v2/tables/([^/]+)/records(?:/(\d+))?", ruta)
            if not m or m.group(1) not in self.tablas:
                self.errores.append("tabla o ruta desconocida: %s %s" % (metodo, ruta))
                return 404, {"msg": "doble: tabla desconocida"}
            if set(query) - _QUERY_PERMITIDA:
                self.errores.append("query no soportada: %s" % sorted(set(query) - _QUERY_PERMITIDA))
                return 500, {"msg": "doble: query no soportada"}
            tabla, id_ruta = m.group(1), m.group(2)
            if metodo == "GET" and id_ruta is not None:
                fila = self._buscar(tabla, int(id_ruta))
                if fila is None:
                    return 404, {"msg": "doble: no existe el registro"}
                return 200, self._con_campos(fila, query.get("fields"))
            if metodo == "GET" and id_ruta is None:
                try:
                    filas = self._filas(tabla, query.get("where"))
                except ValueError as e:
                    self.errores.append(str(e))
                    return 500, {"msg": "doble: %s" % e}
                filas = [self._con_campos(f, query.get("fields")) for f in filas]
                limite = int(query.get("limit", 25))
                desde = int(query.get("offset", 0))
                pagina = filas[desde:desde + limite]
                total = len(filas)
                return 200, {"list": pagina, "pageInfo": {"totalRows": total, "page": desde // max(limite, 1) + 1,
                                                         "pageSize": limite, "isLastPage": desde + len(pagina) >= total}}
            if metodo == "PATCH" and id_ruta is None:
                filas = cuerpo if isinstance(cuerpo, list) else [cuerpo]
                salida = []
                for entrada in filas:
                    fila = self._buscar(tabla, entrada.get("Id") if isinstance(entrada, dict) else None)
                    if fila is None:
                        return 404, {"msg": "doble: no existe el registro para el PATCH"}
                    fila.update({k: v for k, v in entrada.items() if k != "Id"})
                    salida.append(dict(fila))
                return 200, salida if isinstance(cuerpo, list) else salida[0]
            if metodo == "POST" and id_ruta is None:
                entradas = cuerpo if isinstance(cuerpo, list) else [cuerpo]
                salida = []
                for entrada in entradas:
                    if not isinstance(entrada, dict):
                        return 400, {"msg": "doble: el POST pide un objeto"}
                    nuevo_id = max([f.get("Id") or 0 for f in self.tablas[tabla]] + [0]) + 1
                    fila = {k: v for k, v in entrada.items() if k != "Id"}
                    fila = dict(fila, Id=nuevo_id)
                    self.tablas[tabla].append(fila)
                    salida.append(dict(fila))
                return 200, salida if isinstance(cuerpo, list) else salida[0]
            if metodo == "DELETE" and id_ruta is None:
                # P11-6f: la unión quita asistencias de la ficha que sobra (un DELETE de filas por su Id, en una lista o una sola fila; que NocoDB real acepte una lista de {Id} es declarado, sin medir contra NocoDB)
                ids = {f.get("Id") for f in (cuerpo if isinstance(cuerpo, list) else [cuerpo]) if isinstance(f, dict)}
                # En el mismo objeto de la lista (no una lista nueva): el doble de Sesiones (P6) guarda las asistencias en esa misma lista.
                self.tablas[tabla][:] = [f for f in self.tablas[tabla] if f.get("Id") not in ids]
                return 200, {}
            self.errores.append("método no soportado en el doble de escrituras: %s %s" % (metodo, ruta))
            return 405, {"msg": "doble: método no soportado"}

    def _anotar_caja(self, cambios):
        """Un cambio de pagos que Caja guardó, entre los pedidos del doble y en su orden."""
        self.pedidos.append({"metodo": "POST", "ruta": "caja_pagos", "query": {}, "cuerpo": cambios, "origen": "caja"})

    def arrancar(self):
        # El conteo de conversaciones lo pide Personas a Natalia (no a NocoDB): este doble apunta Personas a un Natalia sin filas,
        # que cuenta lo mismo que la tabla vacía de antes.
        self._natalia = _doble_natalia.DobleNatalia()
        self._deshacer_natalia = _doble_natalia.activar_en_personas(self._natalia.arrancar())
        self.caja = doble_caja.DobleCaja(self.enlaces, self._anotar_caja)
        self.caja.caida = "GET" in self.caidas
        self._deshacer_caja = doble_caja.activar_en_personas(self.caja)
        doble = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _cuerpo(self):
                largo = int(self.headers.get("Content-Length") or 0)
                crudo = self.rfile.read(largo) if largo else b""
                if not crudo:
                    return None
                try:
                    return json.loads(crudo.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    return {"__no_json__": crudo.decode("utf-8", "replace")}

            def _atender(self, metodo):
                url = urllib.parse.urlsplit(self.path)
                query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query, keep_blank_values=True).items()}
                cuerpo = self._cuerpo() if metodo in _METODOS_CON_CUERPO else None
                codigo, datos = doble.responder(metodo, url.path, query, cuerpo)
                self._enviar(codigo, datos)

            def do_GET(self):
                self._atender("GET")

            def do_POST(self):
                self._atender("POST")

            def do_PATCH(self):
                self._atender("PATCH")

            def do_PUT(self):
                self._atender("PUT")

            def do_DELETE(self):
                self._atender("DELETE")

            def _enviar(self, codigo, cuerpo):
                datos = json.dumps(cuerpo).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        threading.Thread(target=self.servidor.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        url_doble = "http://127.0.0.1:%d" % self.servidor.server_address[1]
        pg_prueba.fijar_espia(url_doble, caida_fila="GET" in self.caidas_fila)
        return url_doble

    def parar(self):
        if getattr(self, "_deshacer_caja", None):
            self._deshacer_caja()
        if getattr(self, "_deshacer_natalia", None):
            self._deshacer_natalia()
            self._natalia.parar()
        """Apaga el servidor. `shutdown()` de socketserver espera SIN TOPE a que `serve_forever` termine: se corre en un hilo con tope de
        `TOPE_PARAR_S` segundos; si no termina, la prueba sale roja con un mensaje (no se queda esperando)."""
        for deshacer in self._al_parar:
            deshacer()
        pg_prueba.quitar_espia()
        os.environ["DATABASE_URL"] = pg_prueba.url() or ""
        if self.servidor:
            fin = threading.Thread(target=self.servidor.shutdown, daemon=True)
            fin.start()
            fin.join(TOPE_PARAR_S)
            if fin.is_alive():
                raise AssertionError("el doble de NocoDB no se apagó en %d s (serve_forever no terminó)" % TOPE_PARAR_S)
            self.servidor.server_close()
        pg_prueba.exigir_sin_propias_por_http(self.errores)
