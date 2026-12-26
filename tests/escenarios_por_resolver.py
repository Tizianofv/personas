# -*- coding: utf-8 -*-
"""La bandeja y las fichas de prueba de `por_resolver` (datos inventados: nada de clientes) y cómo se arranca el servidor con el doble.

Un caso de cada clase de `personas_por_resolver` y los que caen en `otra`. Los tipos de aviso que no se tecleaban a mano
(`PUERTA_AVISOS`) se recorren de lo real en la prueba.

  `FICHAS`  las fichas del doble (tabla de personas).
  `BANDEJA` las filas de la bandeja: datos `por_resolver`, avisos rojos, y las que NO se deben tocar.
  `ESPERADO` (tipo del choque, fichas) -> clase que tiene que dar `decisiones`.
"""
import copy
import hashlib
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ))
import pg_prueba
import doble_escrituras  # noqa: E402
import doble_nocodb  # noqa: E402
import escenarios_escrituras  # noqa: E402

LLAVE = "llave-de-prueba-lucy-personas"
CABECERA = "X-Personas-Lucy-Llave"
RUTA_DECISIONES = "/api/servicio/personas/por-resolver/decisiones"
RUTA_CERRAR = "/api/servicio/personas/por-resolver/cerrar"
T_BANDEJA = doble_nocodb.T_BANDEJA           # el id fijo que usa el programa
T_PERSONAS = doble_nocodb.T_PERSONAS
ENTORNO_TABLAS = {"NOCODB_T_BANDEJA_PERSONAS": T_BANDEJA, "NOCODB_T_UNIONES_PERSONAS": doble_nocodb.T_UNIONES,
                  "NOCODB_T_PERSONAS_QUITADAS": doble_nocodb.T_QUITADAS, "NOCODB_T_PERSONAS_ANOTACIONES": doble_nocodb.TABLA_ANOTACIONES}


def ficha(Id, nombre, telefono, email="", quitada=None):
    return {"Id": Id, "nombre": nombre, "nombre_whatsapp": "", "telefono": telefono, "telefono_2": "", "bsuid": None, "email": email,
            "email_2": "", "instagram": "", "credito": 0, "quitada_el": quitada, "unida_a": None, "CreatedAt": "2026-09-01T10:00:00Z"}


FICHAS = [
    ficha(1, "Ana Maria Perez Gil", "18095550001", "ana@ejemplo.test"),
    ficha(2, "Luis", "18095550002"),
    ficha(3, "Marta Rosa", "18095550003"),
    ficha(4, "Pedro Diaz", "18095550004"),
    ficha(5, "Elena Soto", "18095550005", "elena@ejemplo.test"),
    ficha(6, "Elena Soto", "", "otra@ejemplo.test"),
    ficha(7, "Raul Pena", "18095550007", quitada="2026-10-01T00:00:00Z"),
    ficha(8, "Sofia Vega", "18095550008"),
    ficha(9, "Lia Mora", "18095550009"),
    ficha(10, "Nora Paz", "18095550010"),
    ficha(11, "Eva Cruz", "18095550011"),
    ficha(12, "Tito Lara", "18095550012"),
    ficha(13, "Ivan Gil", "18095550013"),
    ficha(14, "Hugo Rey", "18095550014"),
    ficha(15, "Paz Luna", "18095550015"),
]

_VALOR = {"motivo": None, "en": None}


def _resultado_dato(avisos, no_guardado=("nombre",), claros=("telefono_meta",)):
    valores = {c: dict(_VALOR, resultado="ya_estaba") for c in claros}
    valores.update({c: dict(_VALOR, resultado="no_guardado", motivo="otro_valor") for c in no_guardado})
    return json.dumps({"modo": "escribir", "estado": "por_resolver", "accion": "sin_cambios", "caso": "telefono_meta:sin_cambios", "crearia": False,
                       "union": None, "valores": valores, "avisos": [{"tipo": t, "ficha_id": f, "otra_ficha_id": o} for t, f, o in avisos]},
                      sort_keys=True, ensure_ascii=True)


def dato(Id, nombre, avisos, ficha_tel=None, estado="por_resolver", origen="reserva", no_guardado=("nombre",), resultado=None, creada="2026-10-27T10:00:00Z"):
    """Una fila de dato de la entrada: el aviso rojo que su resultado lleva es `avisos`. `ficha_tel`: el teléfono por el que entró."""
    f0, o0 = (avisos[0][1], avisos[0][2]) if avisos else (None, None)
    return {"Id": Id, "clave": "wa-%d" % Id, "origen": origen, "estado": estado, "tipo_aviso": None, "ficha_id": f0, "otra_ficha_id": o0,
            "resultado": resultado if resultado is not None else _resultado_dato(avisos, no_guardado), "nombre": nombre, "telefono_meta": ficha_tel,
            "telefono_dicho": None, "id_whatsapp": None, "correo": None, "CreatedAt": creada}


def aviso(Id, tipo, ficha_id, otra, nombre, estado="por_resolver", no_guardado=("nombre",), tel=None):
    """La fila de aviso que escribe la puerta (`_bandeja_fila`): su `resultado` lleva los valores como texto solo."""
    clave = "aviso-" + hashlib.sha256(("%s|%s|%s|%s" % (tipo, ficha_id, otra, nombre)).encode("utf-8")).hexdigest()[:40]
    valores = {c: "no_guardado" for c in no_guardado}
    return {"Id": Id, "clave": clave, "origen": "reserva", "estado": estado, "tipo_aviso": tipo, "ficha_id": ficha_id, "otra_ficha_id": otra,
            "resultado": json.dumps({"estado": estado, "accion": "sin_cambios", "valores": valores}, sort_keys=True), "nombre": nombre,
            "telefono_meta": tel, "telefono_dicho": None, "id_whatsapp": None, "correo": None, "CreatedAt": "2026-10-27T10:00:01Z"}


def bandeja():
    """Las filas de la bandeja. Los `Id` de los avisos empiezan en 500."""
    filas = [
        # ficha 1: dos filas de dato con el nombre CONTENIDO (una con tilde y mayúsculas) y su aviso -> cubierto
        dato(1, "ana perez", [("otro_valor", 1, None)], "18095550001"),
        dato(2, "ANÁ MARÍA", [("otro_valor", 1, None)], "18095550001"),
        aviso(500, "otro_valor", 1, None, "ana perez", tel="18095550001"),
        # ficha 2: el dato trae el nombre entero y entró por el teléfono de la ficha -> completar
        dato(3, "Luis Alberto Mota", [("otro_valor", 2, None)], "18095550002"),
        aviso(501, "otro_valor", 2, None, "Luis Alberto Mota", tel="18095550002"),
        # ficha 3: igual, pero el teléfono por el que entró NO es el de la ficha -> otra (completar exige el teléfono)
        dato(4, "Marta Rosa Linares", [("otro_valor", 3, None)], "18095559999"),
        # ficha 4: otro nombre -> elegir_nombre
        dato(5, "Juan Carlos Lora", [("otro_valor", 4, None)], "18095550004"),
        aviso(502, "otro_valor", 4, None, "Juan Carlos Lora", tel="18095550004"),
        # fichas 5 y 6: el correo dictado ya es de otra ficha -> misma_persona (dos tipos de aviso)
        dato(6, "Elena Soto", [("misma_persona", 5, 6)], "18095550005", no_guardado=("correo",)),
        aviso(503, "misma_persona", 5, 6, "Elena Soto", no_guardado=("correo",), tel="18095550005"),
        dato(7, "Elena Soto", [("llave_repetida", 5, 6)], "18095550005", no_guardado=("correo",)),
        # ficha 7 no está viva (guardada aparte) -> otra, aunque el nombre esté contenido
        dato(8, "raul", [("otro_valor", 7, None)], "18095550007"),
        # ficha 8: dos filas del mismo choque de clases distintas (una contenida, otra de otro nombre) -> otra
        dato(9, "sofia", [("otro_valor", 8, None)], "18095550008"),
        dato(10, "Sofia Marin", [("otro_valor", 8, None)], "18095550008"),
        # ficha 9: la fila de dato está contenida pero un aviso abierto del MISMO choque es de otro nombre -> otra
        dato(11, "lia", [("otro_valor", 9, None)], "18095550009"),
        aviso(504, "otro_valor", 9, None, "Lia Torres", tel="18095550009"),
        # ficha 10: lo sin guardar es el nombre Y el correo -> otra
        dato(12, "nora", [("otro_valor", 10, None)], "18095550010", no_guardado=("nombre", "correo")),
        # ficha 11: un tipo de aviso que la entrada no reconoció (la entrada lo escribe «fuera_del_conjunto») -> otra
        dato(13, "eva", [("fuera_del_conjunto", 11, None)], "18095550011"),
        # ficha 12: «otra ficha» es la misma ficha -> otra
        dato(14, "Tito Lara", [("misma_persona", 12, 12)], "18095550012", no_guardado=("correo",)),
        # resultado que no se lee -> otra, sin choque
        dato(15, "ivan", [], "18095550013", resultado="{esto no es json"),
        # ficha 14: nombre contenido y SIN fila de aviso -> cubierto con 0 avisos
        dato(16, "hugo", [("otro_valor", 14, None)], "18095550014"),
        # fichas 7 (no viva) y 15: «misma persona» con una ficha que no está viva -> otra
        dato(17, "Raul Pena", [("misma_persona", 7, 15)], "18095550007", no_guardado=("correo",)),
        # una fila con DOS avisos rojos (dos choques) -> otra, aunque el nombre esté contenido
        dato(18, "paz", [("otro_valor", 15, None), ("telefono_ajeno", None, 6)], "18095550015"),
        # lo que NO se lee ni se toca
        dato(30, "ana", [("otro_valor", 1, None)], "18095550001", estado="aplicado"),
        dato(31, "ana", [("otro_valor", 1, None)], "18095550001", estado="pendiente"),
        {"Id": 32, "clave": "resuelto-" + "0" * 40, "origen": "por-resolver", "estado": "por_resolver", "tipo_aviso": "misma_persona", "ficha_id": 1,
         "otra_ficha_id": 2, "resultado": None, "nombre": None, "telefono_meta": None, "telefono_dicho": None, "id_whatsapp": None, "correo": None,
         "CreatedAt": "2026-10-01T10:00:00Z"},
        aviso(505, "otro_valor", 1, None, "ana", estado="informativo"),
        # ficha 13: un aviso rojo ABIERTO SIN fila de dato (la forma de los 43 avisos de Google del 27-oct) -> cubierto, decisión propia
        aviso(506, "otro_valor", 13, None, "Ivan"),
        # una fila `por_resolver` que no es dato, ni aviso abierto, ni marca (origen de otra cosa) -> otra, nunca en silencio
        {"Id": 33, "clave": "ajena-" + "1" * 40, "origen": "portal", "estado": "por_resolver", "tipo_aviso": None, "ficha_id": None,
         "otra_ficha_id": None, "resultado": None, "nombre": "suelta", "telefono_meta": None, "telefono_dicho": None, "id_whatsapp": None,
         "correo": None, "CreatedAt": "2026-10-02T10:00:00Z"},
    ]
    return copy.deepcopy(filas)


# (tipo del choque, fichas) -> clase. `sin_aviso` es el choque de una fila cuyo resultado no se lee o cuyo tipo de aviso no está en `PUERTA_AVISOS`
# (las filas 13 y 15).
ESPERADO = {
    ("otro_valor", (1,)): "cubierto",
    ("otro_valor", (2,)): "completar",
    ("otro_valor", (3,)): "otra",
    ("otro_valor", (4,)): "elegir_nombre",
    ("misma_persona", (5, 6)): "misma_persona",
    ("llave_repetida", (5, 6)): "misma_persona",
    ("otro_valor", (7,)): "otra",
    ("otro_valor", (8,)): "otra",
    ("otro_valor", (9,)): "otra",
    ("otro_valor", (10,)): "otra",
    ("misma_persona", (12, 12)): "otra",
    ("sin_aviso", ()): "otra",
    ("misma_persona", (7, 15)): "otra",
    ("otro_valor", (15,)): "otra",
    ("otro_valor", (14,)): "cubierto",
    ("otro_valor", (13,)): "cubierto",                  # aviso sin fila de dato
    ("sin_clasificar", ()): "otra",                     # fila suelta (origen ajeno, sin aviso)
}


def _puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Servidor:
    """El servidor del repo (`servidor.py`) contra un doble de NocoDB que escribe. `with Servidor(...) as s:`."""

    def __init__(self, llave=LLAVE, entorno_extra=None, doble=None, filas=None, fichas=None, comando=None):
        self.doble = doble or doble_escrituras.DobleEscrituras()
        self.doble.tablas[T_BANDEJA] = copy.deepcopy(filas if filas is not None else bandeja())
        self.doble.tablas[T_PERSONAS] = copy.deepcopy(fichas if fichas is not None else FICHAS)
        # la columna `notas` (LongText en NocoDB, la que `completar` anota) no está en las fichas de prueba: se declara aquí, con su valor vacío
        for ficha_de_prueba in self.doble.tablas[T_PERSONAS]:
            ficha_de_prueba.setdefault("notas", "")
        if not any(c["title"] == "notas" for c in self.doble.meta[T_PERSONAS]):
            self.doble.meta[T_PERSONAS] = list(self.doble.meta[T_PERSONAS]) + [{"title": "notas", "uidt": "LongText", "system": False}]
        self.llave = llave
        self.entorno_extra = entorno_extra or {}
        self.comando = comando or [sys.executable, "-B", str(RAIZ / "servidor.py")]
        self.cwd = str(RAIZ)

    def __enter__(self):
        url = self.url = self.doble.arrancar()
        self.puerto = _puerto_libre()
        entorno = dict(escenarios_escrituras.ENTORNO_MINIMO)
        entorno.update(ENTORNO_TABLAS)
        entorno.update({"HOST": "127.0.0.1", "PORT": str(self.puerto), "NOCODB_BASE": url, "NOCODB_TOKEN": "token-de-prueba",
                        "PERSONAS_LUCY_LLAVE": self.llave})
        entorno.update(self.entorno_extra)
        self.salida = tempfile.TemporaryFile()
        entorno = pg_prueba.con_url(entorno)
        self.proceso = subprocess.Popen(self.comando, cwd=self.cwd, env=entorno, stdin=subprocess.DEVNULL, stdout=self.salida, stderr=subprocess.DEVNULL)
        try:
            escenarios_escrituras._esperar_arriba(self.puerto, self.proceso)
        except Exception:
            self.__exit__(None, None, None)
            raise
        self.doble.pedidos.clear()
        return self

    def __exit__(self, *exc):
        if self.proceso.poll() is None:
            self.proceso.terminate()
            self.proceso.wait(timeout=10)
        self.doble.parar()
        self.salida.close()

    def registro(self):
        """Lo que el servidor imprimió hasta ahora."""
        self.salida.flush()
        self.salida.seek(0)
        return self.salida.read().decode("utf-8", "replace")

    def post(self, ruta, cuerpo=None, cabeceras=None, crudo=None):
        """POST; devuelve (código, cuerpo ya leído como JSON o texto)."""
        datos = crudo if crudo is not None else json.dumps(cuerpo).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.puerto, ruta), data=datos, method="POST",
                                     headers=dict({"Content-Type": "application/json"}, **(cabeceras if cabeceras is not None else {CABECERA: self.llave})))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                codigo, texto = r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            codigo, texto = e.code, e.read().decode("utf-8")
        try:
            return codigo, json.loads(texto)
        except ValueError:
            return codigo, texto

    def decisiones(self):
        codigo, cuerpo = self.post(RUTA_DECISIONES, {})
        assert codigo == 200, (codigo, cuerpo)
        return cuerpo

    def fila(self, Id):
        return next(f for f in self.doble.tablas[T_BANDEJA] if f["Id"] == Id)

    def escrituras(self):
        """Los pedidos al doble que no son lecturas, sin la hora de la última pasada de Lucy (`personas_resolver.anotar_paso`), que se
        apunta al pedir `decisiones` y no es un dato de nadie (`test_por_resolver_pantalla.Paso` mira que se apunte)."""
        return [p for p in self.doble.pedidos if p["metodo"] != "GET" and not es_el_paso(p)]


def es_el_paso(pedido):
    return isinstance(pedido.get("cuerpo"), dict) and pedido["cuerpo"].get("clave") == "lucy-paso"


def llave_de(cuerpo, tipo, fichas):
    """La decisión de `decisiones` con ese tipo de choque y esas fichas."""
    for d in cuerpo["decisiones"]:
        if d["tipo"] == tipo and tuple(f["id"] for f in d["fichas"]) == tuple(fichas):
            return d
    raise AssertionError("no hay decisión %s %s" % (tipo, fichas))
