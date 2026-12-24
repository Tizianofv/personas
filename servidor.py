# -*- coding: utf-8 -*-
"""EL PROGRAMA DE PERSONAS: el servidor de sus rutas de LECTURA y de las tres ESCRITURAS de Registro (paso 5 de
`disenos/personas-programa-aparte/DISENO.md`, partes 1 y 2).

Rutas de lectura, con las mismas llaves y las mismas respuestas que la App de registro en `0b48b5d` (`PERSONAS_LECTURA_POST` y
`personas_lectura_config` de su `server.py`):
  POST /api/servicio/personas/identidad, /fichas, /pagina, /anotaciones   cabecera X-Personas-Lectura-Llave  (PERSONAS_LECTURA_LLAVE)
       /fichas trae todas las fichas (unidas y quitadas incluidas, con `unida_a` y `quitada_el`); no lee `?fuera`.
  POST /api/servicio/personas/credito, /buscar, /bandeja, /creditos-vivos cabecera X-Personas-Registro-Llave (PERSONAS_REGISTRO_LLAVE)
       /creditos-vivos acepta además X-Finanzas-Personas-Llave (FINANZAS_PERSONAS_LLAVE), que no abre ninguna otra ruta.
       Con `?fuera=1` (solo /buscar y /textos, con sus mismas llaves) salen también las fichas unidas y las quitadas, cada una con
       `unida_a` (número o null) y `quitada_el` (fecha o null). Sin el parámetro (o con `fuera=0`), la respuesta es la de siempre.
       Otro valor, o más de uno: 400 sin leer NocoDB (`fuera_de_la_consulta`).
  POST /api/servicio/personas/por-resolver/decisiones y /cerrar  cabecera X-Personas-Lucy-Llave (PERSONAS_LUCY_LLAVE): las filas por_resolver para Lucy
  (`personas_por_resolver.py`).
  POST /api/servicio/personas/lucy/buscar  {"q", "limite": 1 a 20}  cabecera X-Personas-Lucy-Llave (PERSONAS_LUCY_LLAVE): la misma búsqueda
       que `/buscar` (`buscar_para_lucy`), tope 20; cada ficha trae todas las columnas de la tabla MENOS las de la marca de equipo, con `Id`.
  POST /api/servicio/personas/lucy/fichas-por-id  {"ids": [...]}  misma llave: la ficha con todas las columnas de la tabla MENOS las de equipo, y `estado` (`nombres_para_lucy`); «no_existe»
       si el id no existe; 502 si no se pudo leer. Con esa llave se abren solo estas cuatro rutas de Lucy: estas dos y `por-resolver/decisiones` y `por-resolver/cerrar`.
  POST /api/servicio/personas/proyectos/buscar  cabecera X-Personas-Proyectos-Llave (PERSONAS_PROYECTOS_LLAVE). Es la búsqueda de la
       página de Proyectos: mismo pedido y misma regla que `/buscar`, pero la respuesta trae solo {id, nombre}. Variable vacía: 503.
       Ni la llave de Registro abre esta ruta ni la de Proyectos abre las de Registro.
  POST /api/servicio/personas/proyectos/fichas-por-telefono  {"telefono": "<texto>"} misma llave (PERSONAS_PROYECTOS_LLAVE). De quién es
       un teléfono: {"fichas": [{id, estado «viva»|«quitada»|«unida»}]}, una por ficha distinta; compara `telefono` y `telefono_2`
       (`personas.clave_telefono`). Ver `fichas_por_telefono` en `personas_servicio_rutas.py`. Lectura directa de Postgres; 502 si falla.
  POST /api/servicio/personas/proyectos/nombres  {"ids": [...]} misma llave (PERSONAS_PROYECTOS_LLAVE). Lee nombres por id:
       {"personas": [...]}: UNA entrada por cada id pedido distinto, en el orden pedido: la ficha completa con `estado` («viva»,
       «quitada») o {id, estado «no_existe»}. Una ficha unida sale como la que quedó (`id`), con `unida_desde` = el id pedido (orden de
       Tiziano, 18-dic-2026: «Persona debe pasar todos los datos a quien sea que se los pida»); tope de 50 ids (`NOMBRES_IDS_MAX`).
  POST /api/servicio/personas/equipo/miembros, /equipo/chat   cabecera X-Personas-Equipo-Llave (llave por lector:
       PERSONAS_EQUIPO_LLAVE_PROYECTOS, _LUCY, _NATALIA, _REGISTRO, _RECONOCIMIENTO, _FINANZAS: las dos últimas solo abren `miembros`). Pieza 1 del equipo en Personas (`personas_equipo.py`): solo lectura
       de las fichas con la marca de miembro. Con todas vacías: 503; llave mala o vacía: 401, y no se lee NocoDB.
  POST /api/servicio/personas/reconocimiento/buscar, /fichas-por-id, /crear   cabecera X-Personas-Reconocimiento-Llave
       (PERSONAS_RECONOCIMIENTO_LLAVE; no abre nada más): `personas_reconocimiento.py`. Vacía o mala: 401, sin leer el cuerpo.
  POST /api/servicio/personas/equipo/buscar, /equipo/acceso   misma cabecera, SOLO la llave de Registro (lector «registro»); otra llave: 401.
       Credenciales busca fichas por nombre (`buscar`) y cambia la marca, el activo y los perfiles de una ficha que existe (`acceso`).
       Ninguna otra escritura: no crea fichas ni toca nombre, teléfono, chat ni notas (`personas_equipo.py`).
  GET  /api/servicio/personas/config                                     cabecera X-Personas-Lectura-Llave
  POST /api/servicio/personas/opciones  {}                               cabecera X-Personas-Lectura-Llave: los campos de selección de la
       ficha con sus opciones y si aceptan varias (`personas_lectura.opciones`).
  POST /api/servicio/personas/columnas  {}                               cabecera X-Personas-Lectura-Llave: todas las columnas de la
       ficha con su tipo (`personas_lectura.columnas`).
  POST /api/servicio/personas/reglas, /permisos, /con-actividad y /api/servicio/mercadeo/personas   cabecera X-Personas-Lectura-Llave:
       lo que Mercadeo pedía a la App, con las mismas respuestas (`personas_lectura.py`). Sin cuerpo vale por `{}`, como en la App.
  GET  /api/personas/proveedores   cabecera X-Compras-Llave (COMPRAS_LLAVE_SERVICIO) e identidad firmada con ella: la lista de
       proveedores para Compras, como la App (`personas_proveedores.py`).
  POST /api/personas/<id>/precio-referencia   las mismas cabeceras: Compras guarda el precio de referencia, con el pedido y las
       respuestas de la App; escribe por la puerta de fichas del portal (`personas_proveedores.precio_de_referencia`).
  GET  /healthz                                                          sin llave: 200 {"ok": true}, sin tocar NocoDB (para verificar despliegues)

🔴 Cada ruta de lectura valida SU llave ANTES de leer el cuerpo. Sin la llave de su grupo, con otra, o con la variable vacía: 401
y no se lee nada. Ninguna ruta de lectura escribe.

ESCRITURAS PARA REGISTRO (paso 5b, `personas_escritura_rutas.py`), con las mismas respuestas que la App (`personas_escritura_post`):
  POST /api/servicio/personas/cara, /nueva, /editar   cabecera X-Personas-Registro-Escritura-Llave  (PERSONAS_REGISTRO_ESCRITURA_LLAVE)
🔴 Su llave se mira ANTES de leer el cuerpo y no abre ninguna lectura, ni la de Mercadeo ni la de Registro. Sin ella, con otra o con
la variable vacía: 401, y no se escribe nada.

LECTURAS DEL PORTAL, DE SESIÓN Y DE GOOGLE (paso 5c, partes 1, 2, 5 y 6; parte 8 para la de tipo D): las GET de la tabla `PORTAL_LECTURA` de
abajo. Tipo «A»: las del portal (lista, ficha, nueva, borradas, por-resolver, unir/revisar y borrar/revisar). Tipo «C»: las que la App
contesta bajo `autorizado()` (`GET /api/personas?q=`, el buscador, y `GET /api/persona-instrumentos`). Tipo «D» (parte 8): `GET
/api/google/contactos/conteo`, que la App contesta solo al PIN de administración. Cabecera X-Personas-Portal-Llave
(PERSONAS_PORTAL_LLAVE), más la identidad que pone la App: X-Personas-Portal-Quien (quien pide, no vacío) y X-Personas-Portal-Tipo (= el
tipo de la ruta, «A», «C» o «D»).
🔴 La llave del portal se mira PRIMERO: sin ella, con otra (la de Mercadeo y la de Registro incluidas) o con la variable vacía: 401,
y no se lee NocoDB. Con la llave bien pero sin identidad, o con un tipo que no es el de la ruta: 400, y no se lee NocoDB. La cabecera
de identidad que venga del navegador no decide nada si la llave no es la del portal. La App mira la puerta de sesión antes de
reenviar; este programa no la ve. Las respuestas: `personas_portal_lectura.py` (copia de la App, `594ec12`), con la foto de
`contrato/portal_lectura.json`. De las GET del portal y de sesión que la App contesta, ninguna se queda fuera desde la pieza 3c: `entrada/cuadro` la sirve
`personas_cuadro` (`PORTAL_FUERA_DEL_PROGRAMA` queda vacía). Las GET de proveedores no están en esta tabla: van con Compras (decisión 3 del diseño).
La de Google (tipo «D») usa las tres variables `GOOGLE_CONTACTOS_*` de `google_contactos.VARIABLES`: sin ellas, 503 con sus nombres.

ESCRITURAS DEL PORTAL (paso 5c, partes 3 a 5): las POST del portal en la tabla `PORTAL_ESCRITURA` (crear, editar, permiso, resolver,
reabrir, las de unir: unir, unir/continuar y unir/deshacer, y borrar y devolver).
Misma cabecera de llave (X-Personas-Portal-Llave) y la misma identidad que las lecturas, más el `quien` que pone la App en
X-Personas-Portal-Quien: es el que queda escrito, y el `quien` del cuerpo no se lee. La llave se mira antes que el cuerpo. Las
respuestas: `personas_portal_escritura.py` (copia de `Handler.portal_personas_post` de la App, `594ec12`, sin su puerta de sesión).
🔴 Borrar y devolver piden en la App el permiso `puede_borrar_fichas` (`Handler.puede_borrar_fichas`), y el programa NO lo mira: la App
lo mira antes de reenviar. Quien tenga la llave del portal puede borrar y devolver sin ese permiso, igual que puede escribir con
cualquier `quien`. Esa frontera está declarada aquí y en `el-programa-personas.md`. La App no se toca.

ESCRITURAS DE SESIÓN DEL CHECK-IN (paso 5c, parte 7, tipo «C»): `POST /api/personas` (crear, fila de `PORTAL_ESCRITURA`) y
`PATCH /api/personas/<id>` (editar, fila de `PORTAL_ESCRITURA_PATCH`). Misma llave e identidad que el portal, con `X-Personas-Portal-Tipo`
= `C`. Ninguna de las dos escribe `quien` (la App tampoco). Las respuestas: `personas_portal_escritura.py`, con los errores de la App para
estas rutas (`do_POST` y `do_PATCH`: 400 con el texto de la excepción, 500 con `str(e)`). FUERA, con su motivo en
`PORTAL_ESCRITURA_FUERA_DEL_PROGRAMA`: `POST /api/personas/parecidas` y `POST /api/personas/<id>/cara` (dependen de la memoria de caras de la App).
La paridad con la App (la foto) vale con `PROGRAMA_REGISTRO_ESCRITURAS_PERSONAS` APAGADA, que es su valor por defecto: con ella encendida,
la App manda crear, editar y cara al servicio de Personas por red, y este programa no replica ese camino.

LA ENTRADA DE NATALIA (P5a + P5b, `personas_entrada.py`): `POST /api/servicio/personas/entrada` con `{"fila": n}`, cabecera
X-Personas-Entrada-Llave (PERSONAS_ENTRADA_LLAVE). La llave se mira ANTES del cuerpo: sin ella, con otra o con la variable vacía, 401 y
ningún pedido a NocoDB. La respuesta y las escrituras en la bandeja y en las fichas son las de `POST /api/fichas/entrada` de la App. Su
modo lo da `FICHAS_ENTRADA_MODO` de este proceso (`escribir` escribe; cualquier otra cosa, cuenta).

LA FICHA DEL APRENDIZAJE (P6, tipo «C»): `POST /api/aprendizaje/fichas/<id>/editar` (tabla `APRENDIZAJE_ESCRITURA`). Misma llave del portal
(`PERSONAS_PORTAL_LLAVE`) e identidad (`X-Personas-Portal-Quien` = el `quien` que calcula la App, `X-Personas-Portal-Tipo` = `C`). El
`quien` del cuerpo no se lee. Las respuestas son las de `do_POST` de la App (400 con el texto de la excepción, 500 con `str(e)`) y la
función es `personas.editar_ficha_cliente`, la misma de la App. Lo que la App mira antes de reenviar (`entra_aprendizaje()`, la sesión)
no lo ve el programa. El reenvío desde la App NO está hecho: es otra pieza, y la App sigue atendiendo esta ruta.

NO PORTADO: `GET /api/proveedores` (la de sesión). El cuadro de la entrada (`entrada/cuadro`)
lo porta `personas_cuadro.py` desde la pieza 3c (`CuadroPersonas`, `cuadro_renglon`, `CUADRO_*`), leyendo la bandeja de Personas.

MERCADEO HACIA PERSONAS (P7, `personas_mercadeo.py`): `POST /api/servicio/personas/mercadeo/baja` y `POST /api/servicio/personas/mercadeo/foto`,
con la cabecera X-Personas-Mercadeo-Llave (PERSONAS_MERCADEO_LLAVE), mirada antes del cuerpo. Son las funciones `baja_de_natalia` y
`foto_de_natalia` de la App (`Handler.mercadeo_baja` y `Handler.mercadeo_foto` en `8c9d21a`); las anotaciones de baja, foto y permiso las
escribe `anotar_permiso` / `anotar_foto`. Respuestas y escrituras: `contrato_dorado/mercadeo.json`. El programa Mercadeo pide por ficha, con
la llave MERCADEO_ENVIOS_PERSONAS_LLAVE (misma cabecera) y X-Personas-Mercadeo-Quien: `.../mercadeo/ficha/baja`, `.../ficha/quitar-baja` y `.../ficha/foto`. Desde el 22-dic-2026 Natalia
 tiene PERSONAS_MERCADEO_LLAVE y pide la baja directo en las dos primeras; las de ficha no le abren.

LA MEMORIA DE NATALIA (P8a-1, `personas_memoria.py`): `POST /api/servicio/personas/memoria` con `{"id", "base", "cambios"}`, cabecera
X-Personas-Natalia-Llave (PERSONAS_NATALIA_LLAVE) y X-Personas-Natalia-Quien (la identidad; el `quien` del cuerpo no se lee). La llave se
mira ANTES del cuerpo y de NocoDB: sin ella, con otra o con la variable vacía, 401 y cero pedidos. Sin identidad, 400 y cero pedidos.
Escribe solo los 12 campos de `personas_memoria.MEMORIA_CAMPOS` (no identidad), con la puerta de la edición del portal
(`personas.editar_memoria_de_natalia`). Respuestas y escrituras: `contrato_dorado/memoria.json`. Nadie la llama todavía (P8a-2).

EL CÁLCULO DEL MODO QUE SOLO CUENTA (P11-5, `personas_cuenta.py`): `POST /calcular/<nombre>` con cabecera X-Personas-Cuenta-Llave
(PERSONAS_CUENTA_LLAVE) y X-Personas-Cuenta-Quien (la identidad de quien pide, no vacía). La llave se mira ANTES del cuerpo y de NocoDB:
sin ella, con otra (la de cualquier grupo incluida) o con la variable vacía: 401. Sin identidad: 400. Sin cálculos registrados, todo
nombre contesta 404 `sin cálculo para esa escritura` (el cliente de la App lo lee como `sin_calculo`). Un cuerpo que no es un objeto
JSON: 400 `pedido ilegible`. La ruta NUNCA escribe en NocoDB. Cada pedido a esta ruta deja UNA línea `[CALCULAR]` en el registro: el tiempo
(ms) y cómo terminó (`respuesta_escrita`, o `cliente_cerro` si el cliente cerró antes). Sin identidad, sin cuerpo y sin ids.

LAS PANTALLAS (pieza 1 de `disenos/personas-interfaz/NOTAS.md`, `personas_pagina.py` y `pagina/`): `GET /entrar-personas?c=<boleto>` (canjea el
boleto de Sesiones y pone la cookie `personas_sesion`), `GET /`, `/personas` y `/personas/<id>` (el armazón, con cookie), `/ui/personas.js`
y `/ui/personas.css` (sin cookie, sin datos) y `/ui/api/portal-personas…` (la lista y la ficha por GET y `…/<id>/editar` por POST: la
misma lógica del portal, detrás de la COOKIE y no de la llave del portal; las demás rutas del portal dan 404 ahí). Variables: CREDENCIALES_CANJE_URL,
CREDENCIALES_LLAVE_SERVICIO, PERSONAS_LLAVE_SESION y RAILWAY_SERVICE_CREDENCIALES_URL (los enlaces de la barra de arriba; «Salir» es
`GET /personas/salir`). Las escrituras piden la cabecera `X-Personas-Ui: 1` y firman con el `nombre` de la cookie.

Arranque: `python3 servidor.py`. Variables (solo sus nombres): PORT (3000), HOST (0.0.0.0), PERSONAS_CUENTA_LLAVE,
PERSONAS_LECTURA_LLAVE, PERSONAS_REGISTRO_LLAVE, PERSONAS_REGISTRO_ESCRITURA_LLAVE, PERSONAS_PORTAL_LLAVE, PERSONAS_MERCADEO_LLAVE, PERSONAS_NATALIA_LLAVE, PERSONAS_PROYECTOS_LLAVE, PERSONAS_LUCY_LLAVE, COMPRAS_LLAVE_SERVICIO, y para la ruta de
tipo «D»: GOOGLE_CONTACTOS_CLIENT_ID, GOOGLE_CONTACTOS_CLIENT_SECRET, GOOGLE_CONTACTOS_REFRESH_TOKEN (las mismas de la App). Para los pagos de una ficha (unir, deshacer, `borrar/revisar`): CAJA_URL y
PERSONAS_CAJA_LLAVE (`pagos_caja.py`); sin ellas no se une ni se borra, y se dice que no se pudo leer.
"""
import hmac
import json
import os
import re
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import base
import personas_cuenta
import personas_entrada
import personas_equipo
import personas_escritura_rutas
import personas_escrituras
import personas_lectura
import personas_memoria
import personas_mercadeo
import personas_natalia
import personas_pagina
import personas_portal_escritura
import personas_portal_lectura
import personas_por_resolver
import personas_proveedores
import personas_reconocimiento
import personas_servicio_rutas

LLAVE_PERSONAS_LECTURA = os.environ.get("PERSONAS_LECTURA_LLAVE", "").strip()
LLAVE_PERSONAS_REGISTRO = os.environ.get("PERSONAS_REGISTRO_LLAVE", "").strip()
LLAVE_PERSONAS_ESCRITURA_REGISTRO = os.environ.get("PERSONAS_REGISTRO_ESCRITURA_LLAVE", "").strip()
LLAVE_PERSONAS_PORTAL = os.environ.get("PERSONAS_PORTAL_LLAVE", "").strip()
# La búsqueda para Finanzas (10-dic-2026): llave PROPIA que abre SOLO `buscar` (`LLAVES_SOLO_BUSCAR`), por la misma cabecera de Registro
# (`X-Personas-Registro-Llave`). Las otras tres de Registro, `textos`, el equipo y toda escritura no la aceptan. Vacía, no abre nada.
LLAVE_PERSONAS_BUSCAR = os.environ.get("PERSONAS_BUSCAR_LLAVE", "").strip()
# Finanzas, solo leer (22-dic-2026, contrato del reporte mensual, sección 6): llave PROPIA, en cabecera propia, que abre SOLO
# `creditos-vivos`. La de Registro, que también escribe, no la recibe Finanzas. Vacía, no abre nada.
LLAVE_FINANZAS_PERSONAS = os.environ.get("FINANZAS_PERSONAS_LLAVE", "").strip()
CABECERA_FINANZAS_PERSONAS = "X-Finanzas-Personas-Llave"
# La entrada de Natalia (`personas_entrada.py`): llave propia del grupo. Vacía, la ruta nace cerrada (401).
LLAVE_PERSONAS_ENTRADA = os.environ.get("PERSONAS_ENTRADA_LLAVE", "").strip()
# Las escrituras de Natalia sobre la ficha y la bandeja (`personas_natalia.py`): llave propia, convive con la de `/memoria`.
LLAVE_PERSONAS_NATALIA_ESCRITURA = os.environ.get(personas_natalia.LLAVE_ENV, "").strip()
NATALIA_ESCRITURA_RUTAS = {
    personas_natalia.ACCIONES_SERVICIO["asegurar"]: personas_natalia.asegurar,
    personas_natalia.ACCIONES_SERVICIO["completar"]: personas_natalia.completar,
    personas_natalia.ACCIONES_SERVICIO["contacto"]: personas_natalia.contacto,
    personas_natalia.ACCIONES_SERVICIO["bandeja_buscar"]: personas_natalia.bandeja_buscar,
    personas_natalia.ACCIONES_SERVICIO["bandeja_crear"]: personas_natalia.bandeja_crear,
    personas_natalia.ACCIONES_SERVICIO["credito"]: personas_natalia.credito,
}
ENTRADA_RUTA = "/api/servicio/personas/entrada"
# Mercadeo hacia Personas (P7, `personas_mercadeo.py`): llave propia del grupo, NO la de la App (`MERCADEO_LLAVE_SERVICIO`). Vacía, la ruta nace cerrada.
LLAVE_PERSONAS_MERCADEO = os.environ.get("PERSONAS_MERCADEO_LLAVE", "").strip()
MERCADEO_RUTAS = {
    "/api/servicio/personas/mercadeo/baja": personas_mercadeo.baja,
    "/api/servicio/personas/mercadeo/foto": personas_mercadeo.foto,
}
# Lo que pide el programa Mercadeo desde su pantalla, por ficha. Su llave es `base.MERCADEO_ENVIOS_PERSONAS_LLAVE` (la que Mercadeo y Personas
# ya comparten), en la cabecera X-Personas-Mercadeo-Llave, NO `PERSONAS_MERCADEO_LLAVE` (la de las dos rutas de arriba); además, quién aprieta.
MERCADEO_FICHA_RUTAS = {
    "/api/servicio/personas/mercadeo/ficha/baja": personas_mercadeo.baja_de_ficha,
    "/api/servicio/personas/mercadeo/ficha/quitar-baja": personas_mercadeo.quitar_baja_de_ficha,
    "/api/servicio/personas/mercadeo/ficha/foto": personas_mercadeo.foto_de_ficha,
}
ERROR_QUIEN_MERCADEO = {"ok": False, "estado": "pedido_malo", "error": "Falta saber quién anota. No se anotó nada."}
# La memoria de Natalia (P8a-1, `personas_memoria.py`): llave propia, NO la del portal ni la de la entrada. Vacía, la ruta nace cerrada (401).
LLAVE_PERSONAS_NATALIA = os.environ.get("PERSONAS_NATALIA_LLAVE", "").strip()
MEMORIA_RUTA = "/api/servicio/personas/memoria"
ERROR_IDENTIDAD_NATALIA = {"error": "identidad de Natalia ausente (X-Personas-Natalia-Quien)"}
# El cálculo del modo que solo cuenta (P11-5, `personas_cuenta.py`): llave propia, NO la del portal ni la de ningún otro grupo. Vacía, la
# ruta nace cerrada (401). Es el cliente de la App (`panel_reenvio.calcular_personas`, App `3ffe870`) quien manda estas dos cabeceras.
LLAVE_PERSONAS_CUENTA = os.environ.get("PERSONAS_CUENTA_LLAVE", "").strip()
CALCULO_PREFIJO = "/calcular/"
CABECERA_CUENTA_LLAVE = "X-Personas-Cuenta-Llave"
CABECERA_CUENTA_QUIEN = "X-Personas-Cuenta-Quien"
ERROR_IDENTIDAD_CUENTA = {"error": "identidad de cálculo ausente (X-Personas-Cuenta-Quien)"}
# Salud del proceso para verificar despliegues: sin llave y sin NocoDB.
SALUD_RUTA = "/healthz"

ESCRITURA_RUTAS = {
    "/api/servicio/personas/cara": "cara",
    "/api/servicio/personas/nueva": "nueva",
    "/api/servicio/personas/editar": "editar",
}
ESCRITURA_FUNCIONES = {
    "cara": personas_escritura_rutas.cara, "nueva": personas_escritura_rutas.nueva,
    "editar": personas_escritura_rutas.editar,
}

LECTURA_POST = {
    "/api/servicio/personas/identidad": "identidad",
    "/api/servicio/personas/fichas": "fichas",
    "/api/servicio/personas/pagina": "pagina",
    "/api/servicio/personas/anotaciones": "anotaciones",
    "/api/servicio/personas/credito": "credito",
    "/api/servicio/personas/buscar": "buscar",
    "/api/servicio/personas/bandeja": "bandeja",
    "/api/servicio/personas/creditos-vivos": "creditos_vivos",
    "/api/servicio/personas/reglas": "reglas",
    "/api/servicio/personas/permisos": "permisos",
    "/api/servicio/personas/con-actividad": "con_actividad",
    "/api/servicio/mercadeo/personas": "mercadeo_personas",
}
# Las que la App contesta con `{}` cuando el pedido llega sin cuerpo (su `read_json`): aquí igual.
SIN_CUERPO_ES_VACIO = ("reglas", "permisos", "con_actividad", "mercadeo_personas")
# Compras (`personas_proveedores.py`): la llave que Compras ya usa con la App. Vacía, la ruta nace cerrada (401).
LLAVE_COMPRAS = os.environ.get("COMPRAS_LLAVE_SERVICIO", "").strip()
REGISTRO_NOMBRES = ("credito", "buscar", "bandeja", "creditos_vivos")
CONFIG_RUTA = "/api/servicio/personas/config"
# La búsqueda de la página de Proyectos (mudanza de Proyectos, 21-nov-2026): llave PROPIA, ni la de Registro ni la de Mercadeo. Va en su
# propia tabla, fuera de `LECTURA_POST`, para que las cuatro de Mercadeo y las cuatro de Registro sigan siendo las que son. Con la variable
# vacía contesta 503 (no hay nada que comparar); con la variable llena y sin la llave buena, 401. Nunca lee NocoDB sin llave.
LLAVE_PERSONAS_PROYECTOS = os.environ.get("PERSONAS_PROYECTOS_LLAVE", "").strip()
PROYECTOS_BUSCAR_RUTA = "/api/servicio/personas/proyectos/buscar"
PROYECTOS_NOMBRES_RUTA = "/api/servicio/personas/proyectos/nombres"
PROYECTOS_FICHAS_TELEFONO_RUTA = "/api/servicio/personas/proyectos/fichas-por-telefono"
CABECERA_PROYECTOS_LLAVE = "X-Personas-Proyectos-Llave"
ERROR_PROYECTOS_SIN_LLAVE = {"ok": False, "error": "llave de Proyectos sin configurar en Personas"}
# Nombre para mostrar (plan «nombre-del-cliente», pieza 1, 9-dic-2026): usa la llave del PORTAL (`PERSONAS_PORTAL_LLAVE`, cabecera
# `X-Personas-Portal-Llave`), que Lucy ya usa para leer Personas; no hay llave nueva. Sin identidad (quien/tipo): es una lectura
# de solo texto, sin escritura. La tabla `LECTURA_POST` no crece (Mercadeo cuenta cuatro rutas). Variable vacía: 503, sin leer.
TEXTOS_RUTA = "/api/servicio/personas/textos"
CABECERA_TEXTOS_LLAVE = "X-Personas-Portal-Llave"
ERROR_TEXTOS_SIN_LLAVE = {"ok": False, "error": "llave del portal sin configurar en Personas"}
# Las filas `por_resolver` para Lucy (pieza 1 de `disenos/fichas-por-resolver-lucy`, 10-dic-2026): llave PROPIA (`PERSONAS_LUCY_LLAVE`, cabecera
# `X-Personas-Lucy-Llave`) que abre SOLO estas cuatro rutas: `por-resolver/decisiones`, `por-resolver/cerrar` (`personas_por_resolver.py`) y `lucy/buscar` y `lucy/fichas-por-id`; ninguna otra llave las abre ni ella abre otras. Variable
# vacía: 503, y no se lee NocoDB. Llave mala o ausente: 401, y el cuerpo no se lee.
LLAVE_PERSONAS_LUCY = os.environ.get("PERSONAS_LUCY_LLAVE", "").strip()
POR_RESOLVER_RUTAS = (personas_por_resolver.RUTA_DECISIONES, personas_por_resolver.RUTA_CERRAR)
ERROR_LUCY_SIN_LLAVE = {"ok": False, "error": "llave de Lucy sin configurar en Personas"}
# Lo que Lucy pide a Personas (cierra NocoDB para Lucy): la búsqueda y la ficha por id. Las dos con `PERSONAS_LUCY_LLAVE`, nada más.
LUCY_BUSCAR_RUTA = "/api/servicio/personas/lucy/buscar"
LUCY_FICHAS_RUTA = "/api/servicio/personas/lucy/fichas-por-id"
LUCY_SERVICIO_RUTAS = (LUCY_BUSCAR_RUTA, LUCY_FICHAS_RUTA)
# La búsqueda de texto de la App de Natalia (`personas_natalia.buscar_texto`): llave de LECTURA, la misma de `identidad` y `fichas`.
# Es la regla de hoy de `natalia/app_fichas.buscar` (seis campos `like`), no la de `/buscar` (Registro, con puntuación). Va fuera de
# `LECTURA_POST` para no cambiar esa tabla ni sus llaves.
BUSCAR_TEXTO_RUTA = "/api/servicio/personas/buscar-texto"
# Las opciones de los campos de selección de la ficha (`personas_lectura.opciones`): llave de LECTURA. Fuera de `LECTURA_POST`, como buscar-texto.
OPCIONES_RUTA = "/api/servicio/personas/opciones"
# Todas las columnas de la ficha con su tipo (`personas_lectura.columnas`): la misma llave y el mismo lugar que opciones.
COLUMNAS_RUTA = "/api/servicio/personas/columnas"
FUNCIONES = {
    "identidad": personas_lectura.identidad, "fichas": personas_lectura.fichas,
    "pagina": personas_lectura.pagina, "anotaciones": personas_lectura.anotaciones,
    "credito": personas_servicio_rutas.credito, "buscar": personas_servicio_rutas.buscar,
    "bandeja": personas_servicio_rutas.bandeja, "creditos_vivos": personas_servicio_rutas.creditos_vivos,
    "reglas": personas_lectura.reglas, "permisos": personas_lectura.permisos,
    "con_actividad": personas_lectura.con_actividad, "mercadeo_personas": personas_lectura.mercadeo_personas,
}
ERROR_LLAVE = {"error": "llave de servicio inválida"}
# Pieza 1 del equipo en Personas (3-dic-2026): una llave por lector, leída una vez al arrancar. Ver `personas_equipo.py`.
LLAVES_EQUIPO = personas_equipo.llaves_de_entorno(os.environ)
# Las puertas del programa Reconocimiento (`personas_reconocimiento.py`): su llave propia, que no abre ninguna otra.
LLAVE_PERSONAS_RECONOCIMIENTO = os.environ.get(personas_reconocimiento.LLAVE_ENV, "").strip()
ERROR_EQUIPO_SIN_LLAVES = {"ok": False, "error": "llaves de lectura del equipo sin configurar en Personas"}
ERROR_IDENTIDAD = {"error": "identidad de portal ausente o no corresponde a la ruta"}
# Las pantallas (`personas_pagina.py`): textos de la puerta de la cookie, para quien ve la pantalla.
ERROR_UI_SIN_CONFIGURAR = {"error": "la entrada de Personas no está configurada"}
ERROR_UI_SIN_SESION = {"error": "Entra a Personas desde Sesiones."}
ERROR_UI_SIN_CABECERA = {"error": "El pedido no vino de la pantalla de Personas. No se guardó nada."}
ERROR_UI_SIN_NOMBRE = {"error": "Tu entrada no trae tu nombre, y sin él no se puede guardar. Vuelve a entrar desde Sesiones."}
ERROR_UI_SIN_BORRAR = {"error": "Tu acceso no incluye borrar fichas."}
ERROR_UI_SOLO_VER = {"error": "Tienes Personas en «Solo ver»: puedes mirar, pero no cambiar nada. No se guardó nada."}
UI_CUERPO_MAX = 1_000_000

# TABLA ÚNICA de las lecturas: patrón de ruta (el mismo texto que la App usa) -> (nombre de la lectura en `personas_portal_lectura`,
# tipo que la App pone en la identidad, ¿exige identidad?). Las claves salen de la App: CP3 las compara con `rutas_de_la_app` (las del
# portal, de `portal_personas_get`) y `rutas_de_sesion_de_la_app` (las de sesión, de `do_GET`, bajo `autorizado()`) de la foto. El tipo «A»
# es el de la puerta `entra_personas` del portal; el «C» es el de `autorizado()` (filas 9 y 10 de `CONTRATO-SESION.md`); el «D» es el de
# `veredicto().es_admin` (fila 12, parte 8). La puerta de cada tipo la mira la App antes de reenviar; aquí solo se mira el tipo que llega.
PORTAL_TIPO_A = "A"
PORTAL_TIPO_C = "C"
PORTAL_TIPO_D = "D"
PORTAL_LECTURA = {
    "/api/portal-personas": ("lista", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})": ("ficha", PORTAL_TIPO_A, True),
    "/api/portal-personas/nueva": ("nueva", PORTAL_TIPO_A, True),
    "/api/portal-personas/borradas": ("borradas", PORTAL_TIPO_A, True),
    "/api/portal-personas/por-resolver": ("por_resolver", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/unir/revisar": ("unir_revisar", PORTAL_TIPO_A, True),
    # Parte 5: revisar un borrado (no escribe). La App pide el permiso `puede_borrar_fichas` antes de reenviar; el programa no lo mira.
    r"/api/portal-personas/(\d{1,9})/borrar/revisar": ("borrar_revisar", PORTAL_TIPO_A, True),
    # Parte 6, tipo C (cualquier sesión válida en la App): el buscador del check-in y de los selectores, y las opciones de instrumento.
    "/api/personas": ("buscar", PORTAL_TIPO_C, True),
    "/api/persona-instrumentos": ("instrumentos", PORTAL_TIPO_C, True),
    # Parte 8, tipo D (solo administración en la App): contar los contactos de Google que casan con las fichas. Solo cifras.
    "/api/google/contactos/conteo": ("google_conteo", PORTAL_TIPO_D, True),
    # Pantallas, pieza 3c: «Qué habría hecho» (el cuadro de la entrada, calculado aquí con la bandeja de Personas: `personas_cuadro`).
    "/api/portal-personas/entrada/cuadro": ("cuadro", PORTAL_TIPO_A, True),
}
# Rutas que la App contesta y que el programa NO sirve, con el motivo. CP3 exige que tabla + esto = las rutas de la App.
PORTAL_FUERA_DEL_PROGRAMA = {}      # vacía desde la pieza 3c de las pantallas: `entrada/cuadro` la sirve `personas_cuadro`


# ESCRITURAS POST del portal y de sesión (partes 3 a 5 y 7): la tabla de las POST, mismo formato que `PORTAL_LECTURA`. K0 de
# `tests/test_portal_escrituras.py` las compara con las rutas que la App contesta (AST de `portal_personas_post`, de `do_POST` y de
# `do_PATCH`), con `PORTAL_ESCRITURA_PATCH` y con `PORTAL_ESCRITURA_FUERA_DEL_PROGRAMA` (las que el programa deja fuera, con su motivo).
PORTAL_ESCRITURA = {
    "/api/portal-personas": ("crear", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/editar": ("editar", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/permiso": ("permiso", PORTAL_TIPO_A, True),
    "/api/portal-personas/por-resolver/resolver": ("resolver", PORTAL_TIPO_A, True),
    "/api/portal-personas/por-resolver/reabrir": ("reabrir", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/unir": ("unir", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/unir/continuar": ("continuar", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/unir/deshacer": ("deshacer", PORTAL_TIPO_A, True),
    # Parte 5: borrar (guardar aparte, con su registro) y devolver. La App pide `puede_borrar_fichas` antes de reenviar: aquí no se mira.
    r"/api/portal-personas/(\d{1,9})/borrar": ("borrar", PORTAL_TIPO_A, True),
    r"/api/portal-personas/(\d{1,9})/devolver": ("devolver", PORTAL_TIPO_A, True),
    # Parte 7, tipo C (check-in): crear desde el check-in. La App la contesta en `do_POST` bajo `autorizado()`, con `una_vez("persona")`.
    "/api/personas": ("crear_checkin", PORTAL_TIPO_C, True),
}
# Parte 7: las escrituras PATCH tienen su tabla hermana, con el mismo formato (el verbo no cabe en las claves de `PORTAL_ESCRITURA`,
# que son POST). `escrituras_del_portal()` las junta para las pruebas. `(\d+)` como en la App (`re.fullmatch(r"/api/personas/(\d+)", path)`).
PORTAL_ESCRITURA_PATCH = {
    r"/api/personas/(\d+)": ("editar_checkin", PORTAL_TIPO_C, True),
}
# Rutas de escritura que la App contesta y que el programa NO sirve, con el motivo. K0 exige tabla + esto = las rutas de la App.
PORTAL_ESCRITURA_FUERA_DEL_PROGRAMA = {
    "/api/personas/parecidas": (
        "check-in, tipo C, «solo lee y propone» (`do_POST` de la App, línea 17087 en 594ec12). La respuesta sale de `parecidas_a`, que mira la "
        "MEMORIA DE CARAS de la App (`get_caras()`, su caché en `server.py`). El programa no tiene esa memoria ni `parecidas_a`: sin ella no hay "
        "propuestas que contestar. No escribe nada."),
    r"/api/personas/(\d+)/cara": (
        "check-in, tipo C, guardar la cara (📷; `do_POST` de la App, línea 17114 en 594ec12). Depende de la MEMORIA DE CARAS de la App en dos "
        "sitios: la línea `[CAMARA]` (`_constancia_de_camara`) recibe las propuestas que salen de `parecidas_a` sobre `get_caras()`, y "
        "`guardar_cara` de la App pone la cara también en esa memoria (`_caras_cache`). El programa no tiene ninguna de las dos. La escritura de la "
        "columna sí existe en el programa (`personas.escribir_cara`, la usa la ruta de Registro), pero la respuesta de la App no se puede dar sin "
        "la memoria."),
}

# P6, la ficha del Aprendizaje: `POST /api/aprendizaje/fichas/<id>/editar`. Tabla propia, FUERA de `PORTAL_ESCRITURA`, porque K0 compara
# esa tabla con las rutas que la App lee del portal y de sesión. Tipo «C» (sesión): la App mira `entra_aprendizaje()` antes de reenviar.
# Misma llave e identidad que el portal, y `quien` de la cabecera (la App lo calcula con `firma_escrita()`). La expresión es la de la App
# (`RE_IDENT_CONV`, escrita como literal en `do_POST`); la prueba de la foto la compara con ese literal.
APRENDIZAJE_ESCRITURA = {
    r"/api/aprendizaje/fichas/(\d+|[A-Za-z]{2}\.[A-Za-z0-9]{1,128})/editar": ("editar_aprendizaje", PORTAL_TIPO_C, True),
}


def escrituras_del_portal():
    """Todas las escrituras que el programa sirve, como `(verbo, patron, (nombre, tipo, exige_identidad))`: primero las POST de
    `PORTAL_ESCRITURA` y después las PATCH de `PORTAL_ESCRITURA_PATCH`. Las pruebas recorren ESTA lista, no una tecleada."""
    return ([("POST", patron, valor) for patron, valor in PORTAL_ESCRITURA.items()]
            + [("PATCH", patron, valor) for patron, valor in PORTAL_ESCRITURA_PATCH.items()])


def _portal_entrada(ruta, tabla=None):
    """La entrada de `tabla` (por defecto `PORTAL_LECTURA`) que casa con la ruta: `(patrón, valor, grupos)`, o `None` si ninguna casa."""
    for patron, valor in (PORTAL_LECTURA if tabla is None else tabla).items():
        m = re.fullmatch(patron, ruta)
        if m:
            return patron, valor, m.groups()
    return None


def quien_de_la_cabecera(valor):
    """El nombre de quien pide, de la cabecera X-Personas-Portal-Quien. `http.server` lee las cabeceras como latin-1; la App manda el
    nombre en UTF-8, así que se deshace esa lectura («PÃ©rez» -> «Pérez»). Si no es UTF-8 válido, queda tal cual, sin recortar más."""
    texto = str(valor or "")
    try:
        texto = texto.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return texto.strip()


def igual_seguro(a, b):
    """Comparación de tiempo constante (copiada de `server.py` de la App, `igual_seguro`)."""
    return hmac.compare_digest(
        str(a).encode("utf-8", "replace"), str(b).encode("utf-8", "replace"))


def lucy_llave_valida(pedida, esperada):
    """¿La cabecera trae la llave? Una variable vacía no acepta nada (copiada de `server.py`, `lucy_llave_valida`)."""
    if not str(esperada or "").strip():
        return False
    return igual_seguro(str(pedida or ""), str(esperada))


ERROR_FUERA = {"ok": False, "error": "fuera: el parámetro es 1 o 0 (sin él, la respuesta de siempre)."}


def fuera_de_la_consulta(ruta_completa):
    """El parámetro `fuera` de la consulta (`?fuera=1`): `(True|False, None)`, o `(None, ERROR_FUERA)` si trae otro valor o más de
    una vez. Sin él, `False`: lo de siempre (las fichas unidas y las quitadas no salen)."""
    valores = urllib.parse.parse_qs(urllib.parse.urlsplit(ruta_completa).query, keep_blank_values=True).get("fuera")
    if valores is None:
        return False, None
    if len(valores) == 1 and valores[0] in ("0", "1"):
        return valores[0] == "1", None
    return None, ERROR_FUERA


def _registrar_calculo(codigo, inicio, resultado):
    """UNA línea por cada `POST /calcular/`: cuánto tardó y cómo terminó. Forma fija: sin identidad, sin cuerpo, sin ids ni datos de la
    ficha; el nombre de la ruta va genérico (`<nombre>`). `codigo` es `-` si no hubo respuesta (el cálculo falló sin contestar)."""
    ms = int((time.monotonic() - inicio) * 1000)
    print("[CALCULAR] ruta=/calcular/<nombre> codigo=%s ms=%d resultado=%s"
          % (codigo if codigo is not None else "-", ms, resultado), flush=True)


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def parse_request(self):
        """EL PUNTO ÚNICO de «Solo ver»: un pedido que no sea GET, con una cookie de Personas que no puede cambiar, se contesta 403
        aquí, antes de escoger la ruta. Así una ruta o un verbo nuevos nacen cerrados sin anotarlos en ningún lado. Los pedidos sin
        cookie de Personas (los de las llaves de servicio) pasan como siempre. Una ruta GET que escriba no la cubre esta puerta."""
        if not super().parse_request():
            return False
        if self.command != "GET":
            yo = personas_pagina.persona_de_cookie(self.headers)
            if yo is not None and not personas_pagina.puede_cambiar(yo):
                base.estrenar_la_cuenta_de_escrituras()
                self._enviar(403, ERROR_UI_SOLO_VER)
                return False
        return True

    def _enviar(self, codigo, cuerpo):
        # La puerta única de las respuestas de error (como `send_json` de la App): si el pedido ya escribió, el error se marca.
        cuerpo = base.marcar_fallo_tras_escribir(codigo, cuerpo)
        datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def _pedido(self):
        """El cuerpo como JSON; si no es JSON válido, `None` (la función decide, como en la App)."""
        largo = int(self.headers.get("Content-Length") or 0)
        crudo = self.rfile.read(largo) if largo else b""
        try:
            return json.loads(crudo.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    def _enviar_pagina(self, r):
        """Una respuesta de `personas_pagina` (HTML, estático, redirección): sin JSON, con sus cabeceras."""
        self.send_response(r.codigo)
        self.send_header("Content-Type", r.tipo)
        self.send_header("Content-Length", str(len(r.cuerpo)))
        for k, v in r.cabeceras.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(r.cuerpo)

    def _ui(self, ruta, consulta, escribe):
        """Las rutas `/ui/api/…` de las pantallas: la MISMA lógica del portal, detrás de la cookie de Personas y no de la llave. Orden: la
        cookie (401), la ruta permitida (404), y en las escrituras la cabecera `X-Personas-Ui` (403) y el nombre de la cookie (403) ANTES de
        leer el cuerpo. `quien` sale de la cookie, nunca del cuerpo. Sin llave o sin cookie buena no se toca NocoDB."""
        if not os.environ.get(personas_pagina.VARIABLE_LLAVE, ""):
            return self._enviar(503, ERROR_UI_SIN_CONFIGURAR)
        yo = personas_pagina.persona_de_cookie(self.headers)
        if yo is None:
            return self._enviar(401, ERROR_UI_SIN_SESION)
        if ruta == personas_pagina.UI_YO and not escribe:
            return self._enviar(200, {"permisos": [p for p in personas_pagina.PERMISOS_CONOCIDOS if p in (yo.get("permisos") or [])]})
        interna = ruta[len(personas_pagina.UI_PREFIJO):]
        if escribe:
            entrada = _portal_entrada(interna, PORTAL_ESCRITURA)
            permitidas = personas_pagina.UI_ESCRITURAS
        else:
            entrada = _portal_entrada(interna)
            permitidas = personas_pagina.UI_LECTURAS
        if entrada is None or entrada[1][0] not in permitidas:
            return self._enviar(404, {"error": "ruta no existe"})
        patron, (nombre, tipo, exige_identidad), grupos = entrada
        if nombre in personas_pagina.UI_PIDEN_BORRAR and not personas_pagina.puede_borrar(yo):
            return self._enviar(403, ERROR_UI_SIN_BORRAR)
        if not escribe:
            codigo, cuerpo = personas_portal_lectura.responder(nombre, grupos, consulta)
            return self._enviar(codigo, cuerpo)
        if (self.headers.get(personas_pagina.CABECERA_UI) or "").strip() != "1":
            return self._enviar(403, ERROR_UI_SIN_CABECERA)
        quien = str(yo.get("nombre") or "").strip()
        if not quien:
            return self._enviar(403, ERROR_UI_SIN_NOMBRE)
        largo = int(self.headers.get("Content-Length") or 0)
        if largo > UI_CUERPO_MAX:
            return self._enviar(413, {"error": "el pedido es demasiado grande"})
        crudo = self.rfile.read(largo) if largo else b""
        codigo, cuerpo = personas_portal_escritura.responder(nombre, interna, grupos, crudo, quien)
        return self._enviar(codigo, cuerpo)

    def _calcular(self, ruta):
        """`POST /calcular/<nombre>`. Deja UNA línea `[CALCULAR]` por pedido, también cuando la llave o la identidad lo rechazan."""
        inicio = time.monotonic()
        codigo, resultado = None, "sin_respuesta"
        try:
            # La llave se mira ANTES del cuerpo y de NocoDB; luego la identidad (quien no vacío). Sin llave buena, el cuerpo no se lee.
            quien = quien_de_la_cabecera(self.headers.get(CABECERA_CUENTA_QUIEN))
            if not lucy_llave_valida(self.headers.get(CABECERA_CUENTA_LLAVE), LLAVE_PERSONAS_CUENTA):
                codigo, cuerpo = 401, ERROR_LLAVE
            elif not quien:
                codigo, cuerpo = 400, ERROR_IDENTIDAD_CUENTA
            else:
                codigo, cuerpo = personas_cuenta.calcular(ruta[len(CALCULO_PREFIJO):], self._pedido(), quien)
            self._enviar(codigo, cuerpo)
            resultado = "respuesta_escrita"
        except (BrokenPipeError, ConnectionResetError):
            resultado = "cliente_cerro"          # el cliente cerró antes de la respuesta: la escritura de la respuesta falló
        finally:
            _registrar_calculo(codigo, inicio, resultado)

    def _proyectos_buscar(self):
        """`POST /api/servicio/personas/proyectos/buscar`. La llave se mira ANTES del cuerpo y de NocoDB. Deja UNA línea
        `[PROYECTOS-BUSCAR]` por pedido, también cuando lo rechaza: sin búsqueda, sin cuerpo y sin datos de ninguna ficha."""
        inicio = time.monotonic()
        # La línea se escribe ANTES de contestar: si fuera después, el cliente podría leer la respuesta antes que la línea.
        if not str(LLAVE_PERSONAS_PROYECTOS).strip():
            codigo, cuerpo = 503, ERROR_PROYECTOS_SIN_LLAVE
        elif not lucy_llave_valida(self.headers.get(CABECERA_PROYECTOS_LLAVE), LLAVE_PERSONAS_PROYECTOS):
            codigo, cuerpo = 401, ERROR_LLAVE
        else:
            codigo, cuerpo = personas_servicio_rutas.buscar_para_proyectos(base, self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        print("[PROYECTOS-BUSCAR] codigo=%s ms=%d" % (codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _proyectos_nombres(self):
        """`POST /api/servicio/personas/proyectos/nombres`. Misma puerta que `_proyectos_buscar`: la llave se mira ANTES del cuerpo y de
        NocoDB. Deja UNA línea `[PROYECTOS-NOMBRES]` por pedido, también cuando lo rechaza: sin cuerpo y sin nombres en la línea."""
        inicio = time.monotonic()
        if not str(LLAVE_PERSONAS_PROYECTOS).strip():
            codigo, cuerpo = 503, ERROR_PROYECTOS_SIN_LLAVE
        elif not lucy_llave_valida(self.headers.get(CABECERA_PROYECTOS_LLAVE), LLAVE_PERSONAS_PROYECTOS):
            codigo, cuerpo = 401, ERROR_LLAVE
        else:
            codigo, cuerpo = personas_servicio_rutas.nombres_por_id(base, self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        print("[PROYECTOS-NOMBRES] codigo=%s ms=%d" % (codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _proyectos_fichas_telefono(self):
        """`POST /api/servicio/personas/proyectos/fichas-por-telefono`. Misma puerta que `_proyectos_nombres`: la llave se mira ANTES del
        cuerpo y de la base. Deja UNA línea `[PROYECTOS-FICHAS-TELEFONO]` por pedido, también cuando lo rechaza: sin el teléfono ni dígitos de ficha."""
        inicio = time.monotonic()
        if not str(LLAVE_PERSONAS_PROYECTOS).strip():
            codigo, cuerpo = 503, ERROR_PROYECTOS_SIN_LLAVE
        elif not lucy_llave_valida(self.headers.get(CABECERA_PROYECTOS_LLAVE), LLAVE_PERSONAS_PROYECTOS):
            codigo, cuerpo = 401, ERROR_LLAVE
        else:
            codigo, cuerpo = personas_servicio_rutas.fichas_por_telefono(base, self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        print("[PROYECTOS-FICHAS-TELEFONO] codigo=%s ms=%d" % (codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _textos(self):
        """`POST /api/servicio/personas/textos`. La llave se mira ANTES del cuerpo y de NocoDB (misma puerta que Proyectos, llave
        del portal). Deja UNA línea `[TEXTOS]` por pedido, también cuando lo rechaza: sin cuerpo y sin nombres ni teléfonos en la línea."""
        inicio = time.monotonic()
        if not LLAVE_PERSONAS_PORTAL:
            codigo, cuerpo = 503, ERROR_TEXTOS_SIN_LLAVE
        elif not lucy_llave_valida(self.headers.get(CABECERA_TEXTOS_LLAVE), LLAVE_PERSONAS_PORTAL):
            codigo, cuerpo = 401, ERROR_LLAVE
        else:
            fuera, error = fuera_de_la_consulta(self.path)
            if error:
                codigo, cuerpo = 400, error
            else:
                codigo, cuerpo = personas_servicio_rutas.texto_por_id(base, self._pedido(), fuera=fuera)
        ms = int((time.monotonic() - inicio) * 1000)
        print("[TEXTOS] codigo=%s ms=%d" % (codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _por_resolver(self, ruta):
        """`POST .../por-resolver/decisiones` y `.../cerrar`. La llave se mira ANTES del cuerpo y de NocoDB. Deja UNA línea `[POR-RESOLVER]` por
        pedido, también cuando lo rechaza: la ruta, el código y el tiempo; sin cuerpo, sin nombres, sin teléfonos y sin quién pidió."""
        inicio = time.monotonic()
        if not LLAVE_PERSONAS_LUCY:
            codigo, cuerpo = 503, ERROR_LUCY_SIN_LLAVE
        elif not lucy_llave_valida(self.headers.get(personas_por_resolver.CABECERA_LLAVE), LLAVE_PERSONAS_LUCY):
            codigo, cuerpo = 401, ERROR_LLAVE
        elif ruta == personas_por_resolver.RUTA_DECISIONES:
            codigo, cuerpo = personas_por_resolver.decisiones(self._pedido())
        else:
            codigo, cuerpo = personas_por_resolver.cerrar(self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        print("[POR-RESOLVER] ruta=%s codigo=%s ms=%d" % (ruta.rsplit("/", 1)[1], codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _lucy_servicio(self, ruta):
        """`POST .../lucy/buscar` y `POST .../lucy/fichas-por-id`. La llave de Lucy se mira ANTES del cuerpo y de NocoDB (misma puerta que
        `por-resolver`). Deja UNA línea `[LUCY-SERVICIO]` por pedido, también cuando lo rechaza: la ruta, el código y el tiempo; sin
        cuerpo, sin nombres, sin teléfonos y sin ids."""
        inicio = time.monotonic()
        if not LLAVE_PERSONAS_LUCY:
            codigo, cuerpo = 503, ERROR_LUCY_SIN_LLAVE
        elif not lucy_llave_valida(self.headers.get(personas_por_resolver.CABECERA_LLAVE), LLAVE_PERSONAS_LUCY):
            codigo, cuerpo = 401, ERROR_LLAVE
        elif ruta == LUCY_BUSCAR_RUTA:
            codigo, cuerpo = personas_servicio_rutas.buscar_para_lucy(base, self._pedido())
        else:
            codigo, cuerpo = personas_servicio_rutas.nombres_para_lucy(base, self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        print("[LUCY-SERVICIO] ruta=%s codigo=%s ms=%d" % (ruta.rsplit("/", 1)[1], codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _reconocimiento(self, ruta):
        """`POST .../reconocimiento/buscar`, `/fichas-por-id` y `/crear`. La llave se mira ANTES del cuerpo y de la base; vacía, 401.
        Deja UNA línea `[RECONOCIMIENTO]` por pedido, también cuando lo rechaza: la ruta, el código y el tiempo; sin datos."""
        inicio = time.monotonic()
        if not lucy_llave_valida(self.headers.get(personas_reconocimiento.CABECERA_LLAVE), LLAVE_PERSONAS_RECONOCIMIENTO):
            codigo, cuerpo = 401, ERROR_LLAVE
        else:
            codigo, cuerpo = personas_reconocimiento.RUTAS[ruta](self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        print("[RECONOCIMIENTO] ruta=%s codigo=%s ms=%d" % (ruta.rsplit("/", 1)[1], codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _equipo(self, ruta):
        """`POST .../equipo/miembros` y `POST .../equipo/chat`. La llave se mira ANTES del cuerpo y de NocoDB. Deja UNA línea
        `[EQUIPO]` por pedido, también cuando lo rechaza: el lector (su nombre, no la llave), la ruta, el código y el tiempo. Sin
        cuerpo, sin chat y sin datos de ninguna ficha."""
        inicio = time.monotonic()
        lector = None
        if not personas_equipo.hay_llaves(LLAVES_EQUIPO):
            codigo, cuerpo = 503, ERROR_EQUIPO_SIN_LLAVES
        else:
            lector = personas_equipo.lector_de_la_llave(self.headers.get(personas_equipo.CABECERA_EQUIPO_LLAVE), LLAVES_EQUIPO)
            if (lector is None or (ruta in personas_equipo.RUTAS_DE_CREDENCIALES and lector != personas_equipo.LECTOR_DE_CREDENCIALES)
                    or (lector in personas_equipo.LECTORES_SOLO_MIEMBROS and ruta != personas_equipo.EQUIPO_MIEMBROS_RUTA)):
                codigo, cuerpo = 401, ERROR_LLAVE
            elif ruta == personas_equipo.EQUIPO_MIEMBROS_RUTA:
                codigo, cuerpo = personas_equipo.miembros(base, self._pedido(), lector)
            elif ruta == personas_equipo.EQUIPO_CHAT_RUTA:
                codigo, cuerpo = personas_equipo.de_chat(base, self._pedido())
            elif ruta == personas_equipo.EQUIPO_BUSCAR_RUTA:
                codigo, cuerpo = personas_equipo.buscar(base, self._pedido())
            else:
                codigo, cuerpo = personas_equipo.acceso(base, self._pedido())
        ms = int((time.monotonic() - inicio) * 1000)
        # La línea se escribe ANTES de contestar, como las de Proyectos: si fuera después, el cliente podría leer la respuesta antes.
        print("[EQUIPO] ruta=%s lector=%s codigo=%s ms=%d" % (ruta, lector or "-", codigo, ms), flush=True)
        self._enviar(codigo, cuerpo)

    def _buscar_texto(self):
        """`POST /api/servicio/personas/buscar-texto`. La llave de LECTURA se mira ANTES del cuerpo y de la base; sin ella, 401."""
        if not lucy_llave_valida(self.headers.get("X-Personas-Lectura-Llave"), LLAVE_PERSONAS_LECTURA):
            return self._enviar(401, ERROR_LLAVE)
        codigo, cuerpo = personas_natalia.buscar_texto(self._pedido())
        return self._enviar(codigo, cuerpo)

    def _opciones(self):
        """`POST /api/servicio/personas/opciones`. La llave de LECTURA se mira ANTES del cuerpo; sin ella, 401."""
        if not lucy_llave_valida(self.headers.get("X-Personas-Lectura-Llave"), LLAVE_PERSONAS_LECTURA):
            return self._enviar(401, ERROR_LLAVE)
        codigo, cuerpo = personas_lectura.opciones(base, self._pedido())
        return self._enviar(codigo, cuerpo)

    def _columnas(self):
        """`POST /api/servicio/personas/columnas`. La llave de LECTURA se mira ANTES del cuerpo; sin ella, 401."""
        if not lucy_llave_valida(self.headers.get("X-Personas-Lectura-Llave"), LLAVE_PERSONAS_LECTURA):
            return self._enviar(401, ERROR_LLAVE)
        codigo, cuerpo = personas_lectura.columnas(base, self._pedido())
        return self._enviar(codigo, cuerpo)

    def _precio_referencia(self, ruta, persona_id):
        """El precio de referencia que guarda Compras (`personas_proveedores`): su llave y su identidad firmada."""
        largo, rechazo = personas_proveedores.largo_del_cuerpo(self.headers.get("Content-Length"))
        if rechazo:
            return self._enviar(*rechazo)
        crudo = self.rfile.read(largo) if largo else b""
        return self._enviar(*personas_proveedores.precio_de_referencia(ruta, persona_id, self.headers, crudo, LLAVE_COMPRAS))

    def do_POST(self):
        base.estrenar_la_cuenta_de_escrituras()     # cada pedido empieza sin escrituras mandadas (como `estrenar_el_pedido` de la App)
        ruta = urllib.parse.urlsplit(self.path).path
        if ruta.startswith(personas_pagina.UI_API):
            return self._ui(ruta, {}, True)
        precio = re.fullmatch(personas_proveedores.RUTA_PRECIO, ruta)
        if precio:
            return self._precio_referencia(ruta, int(precio.group(1)))
        if ruta == BUSCAR_TEXTO_RUTA:
            return self._buscar_texto()
        if ruta == OPCIONES_RUTA:
            return self._opciones()
        if ruta == COLUMNAS_RUTA:
            return self._columnas()
        if ruta == PROYECTOS_BUSCAR_RUTA:
            return self._proyectos_buscar()
        if ruta == PROYECTOS_NOMBRES_RUTA:
            return self._proyectos_nombres()
        if ruta == PROYECTOS_FICHAS_TELEFONO_RUTA:
            return self._proyectos_fichas_telefono()
        if ruta == TEXTOS_RUTA:
            return self._textos()
        if ruta in POR_RESOLVER_RUTAS:
            return self._por_resolver(ruta)
        if ruta in LUCY_SERVICIO_RUTAS:
            return self._lucy_servicio(ruta)
        if ruta in personas_reconocimiento.RUTAS:
            return self._reconocimiento(ruta)
        if ruta in (personas_equipo.EQUIPO_MIEMBROS_RUTA, personas_equipo.EQUIPO_CHAT_RUTA, personas_equipo.EQUIPO_BUSCAR_RUTA,
                    personas_equipo.EQUIPO_ACCESO_RUTA):
            return self._equipo(ruta)
        if ruta in NATALIA_ESCRITURA_RUTAS:
            # Las escrituras de Natalia sobre la ficha y la bandeja (`personas_natalia.py`). La llave se mira ANTES del cuerpo y de la base;
            # con la variable vacía la ruta nace cerrada (401). Ninguna otra llave las abre, ni esta abre las de Registro o Mercadeo.
            if not lucy_llave_valida(self.headers.get(personas_natalia.CABECERA_LLAVE), LLAVE_PERSONAS_NATALIA_ESCRITURA):
                return self._enviar(401, ERROR_LLAVE)
            codigo, cuerpo = NATALIA_ESCRITURA_RUTAS[ruta](self._pedido())
            return self._enviar(codigo, cuerpo)
        if ruta == ENTRADA_RUTA:
            # La llave de la entrada se mira ANTES de leer el cuerpo. Sin ella, con otra o con la variable vacía: 401 y no se escribe nada.
            if not lucy_llave_valida(self.headers.get("X-Personas-Entrada-Llave"), LLAVE_PERSONAS_ENTRADA):
                return self._enviar(401, ERROR_LLAVE)
            codigo, cuerpo = personas_entrada.entrada_de_natalia(self._pedido())
            return self._enviar(codigo, cuerpo)
        if ruta.startswith(CALCULO_PREFIJO):
            # P11-5: el cálculo del modo que solo cuenta. La llave se mira ANTES del cuerpo y de NocoDB; luego la identidad (quien no vacío).
            # Sin cálculos registrados (`personas_cuenta.CALCULOS`), cualquier nombre contesta 404. Nada aquí manda pedidos de escritura
            # a NocoDB (lo vigila `tests/test_calcular_cuenta.py`, que cuenta los pedidos HTTP al doble).
            return self._calcular(ruta)
        if ruta == MEMORIA_RUTA:
            # P8a-1: la llave de Natalia se mira ANTES del cuerpo y de NocoDB; luego la identidad (quien de la cabecera, no vacío).
            if not lucy_llave_valida(self.headers.get("X-Personas-Natalia-Llave"), LLAVE_PERSONAS_NATALIA):
                return self._enviar(401, ERROR_LLAVE)
            quien = quien_de_la_cabecera(self.headers.get("X-Personas-Natalia-Quien"))
            if not quien:
                return self._enviar(400, ERROR_IDENTIDAD_NATALIA)
            codigo, cuerpo = personas_memoria.editar(self._pedido(), quien)
            return self._enviar(codigo, cuerpo)
        if ruta in MERCADEO_RUTAS:
            # La llave de Mercadeo se mira ANTES de leer el cuerpo y antes de NocoDB. Sin ella, con otra (la de la entrada incluida) o con la variable vacía: 401.
            if not lucy_llave_valida(self.headers.get("X-Personas-Mercadeo-Llave"), LLAVE_PERSONAS_MERCADEO):
                return self._enviar(401, ERROR_LLAVE)
            codigo, cuerpo = MERCADEO_RUTAS[ruta](self._pedido())
            return self._enviar(codigo, cuerpo)
        if ruta in MERCADEO_FICHA_RUTAS:
            if not lucy_llave_valida(self.headers.get("X-Personas-Mercadeo-Llave"), base.MERCADEO_ENVIOS_PERSONAS_LLAVE):
                return self._enviar(401, ERROR_LLAVE)
            quien = quien_de_la_cabecera(self.headers.get("X-Personas-Mercadeo-Quien"))
            if not quien:
                return self._enviar(400, ERROR_QUIEN_MERCADEO)
            return self._enviar(*MERCADEO_FICHA_RUTAS[ruta](self._pedido(), quien))
        if ruta in ESCRITURA_RUTAS:
            # La llave de escrituras se mira ANTES de leer el cuerpo (como `personas_escritura_post` de la App).
            if not lucy_llave_valida(self.headers.get("X-Personas-Registro-Escritura-Llave"), LLAVE_PERSONAS_ESCRITURA_REGISTRO):
                return self._enviar(401, ERROR_LLAVE)
            codigo, cuerpo = ESCRITURA_FUNCIONES[ESCRITURA_RUTAS[ruta]](personas_escrituras, self._pedido())
            return self._enviar(codigo, cuerpo)
        entrada = _portal_entrada(ruta, PORTAL_ESCRITURA)
        if entrada is not None:
            patron, (nombre, tipo, exige_identidad), grupos = entrada
            return self._portal_escritura(ruta, nombre, tipo, exige_identidad, grupos)
        entrada = _portal_entrada(ruta, APRENDIZAJE_ESCRITURA)
        if entrada is not None:
            patron, (nombre, tipo, exige_identidad), grupos = entrada
            return self._portal_escritura(ruta, nombre, tipo, exige_identidad, grupos)
        if ruta not in LECTURA_POST:
            return self._enviar(404, {"error": "ruta no existe"})
        nombre = LECTURA_POST[ruta]
        if nombre in REGISTRO_NOMBRES:
            pedida = self.headers.get("X-Personas-Registro-Llave")
            if not (lucy_llave_valida(pedida, LLAVE_PERSONAS_REGISTRO)
                    or (nombre == "buscar" and lucy_llave_valida(pedida, LLAVE_PERSONAS_BUSCAR))
                    or (nombre == "creditos_vivos" and lucy_llave_valida(self.headers.get(CABECERA_FINANZAS_PERSONAS), LLAVE_FINANZAS_PERSONAS))):
                return self._enviar(401, ERROR_LLAVE)
        elif not lucy_llave_valida(self.headers.get("X-Personas-Lectura-Llave"), LLAVE_PERSONAS_LECTURA):
            return self._enviar(401, ERROR_LLAVE)
        if nombre == "buscar":
            fuera, error = fuera_de_la_consulta(self.path)
            if error:
                return self._enviar(400, error)
            codigo, cuerpo = personas_servicio_rutas.buscar(base, self._pedido(), fuera=fuera)
            return self._enviar(codigo, cuerpo)
        if nombre in SIN_CUERPO_ES_VACIO and not int(self.headers.get("Content-Length") or 0):
            pedido = {}
        else:
            pedido = self._pedido()
        codigo, cuerpo = FUNCIONES[nombre](base, pedido)
        return self._enviar(codigo, cuerpo)

    def do_PATCH(self):
        base.estrenar_la_cuenta_de_escrituras()
        ruta = urllib.parse.urlsplit(self.path).path
        entrada = _portal_entrada(ruta, PORTAL_ESCRITURA_PATCH)
        if entrada is None:
            return self._enviar(404, {"error": "ruta no existe"})
        patron, (nombre, tipo, exige_identidad), grupos = entrada
        return self._portal_escritura(ruta, nombre, tipo, exige_identidad, grupos)

    def _portal_escritura(self, ruta, nombre, tipo, exige_identidad, grupos):
        """Una escritura del portal. Mismo orden que las lecturas: la llave se mira ANTES de leer el cuerpo y antes de NocoDB; con la
        llave bien, la identidad debe venir (quien no vacío, tipo igual al de la ruta). Solo entonces se lee el cuerpo y se escribe.
        `quien` sale SIEMPRE de la cabecera: el `quien` del cuerpo no se mira (`personas_portal_escritura.responder`)."""
        if not lucy_llave_valida(self.headers.get("X-Personas-Portal-Llave"), LLAVE_PERSONAS_PORTAL):
            return self._enviar(401, ERROR_LLAVE)
        quien = quien_de_la_cabecera(self.headers.get("X-Personas-Portal-Quien"))
        if exige_identidad:
            if not quien or (self.headers.get("X-Personas-Portal-Tipo") or "").strip() != tipo:
                return self._enviar(400, ERROR_IDENTIDAD)
        largo = int(self.headers.get("Content-Length") or 0)
        crudo = self.rfile.read(largo) if largo else b""
        codigo, cuerpo = personas_portal_escritura.responder(nombre, ruta, grupos, crudo, quien)
        return self._enviar(codigo, cuerpo)

    def _portal_lectura(self, nombre, tipo, exige_identidad, grupos, consulta):
        """Una lectura del portal. La llave se mira ANTES que la identidad y que NocoDB. Con la llave bien, la identidad debe venir
        (quien no vacío y tipo igual al de la ruta). Después, `personas_portal_lectura.responder` (con los errores de la App)."""
        if not lucy_llave_valida(self.headers.get("X-Personas-Portal-Llave"), LLAVE_PERSONAS_PORTAL):
            return self._enviar(401, ERROR_LLAVE)
        if exige_identidad:
            quien = quien_de_la_cabecera(self.headers.get("X-Personas-Portal-Quien"))
            if not quien or (self.headers.get("X-Personas-Portal-Tipo") or "").strip() != tipo:
                return self._enviar(400, ERROR_IDENTIDAD)
        codigo, cuerpo = personas_portal_lectura.responder(nombre, grupos, consulta)
        return self._enviar(codigo, cuerpo)

    def do_GET(self):
        base.estrenar_la_cuenta_de_escrituras()
        url = urllib.parse.urlsplit(self.path)
        ruta = url.path
        if ruta == SALUD_RUTA:
            # Verifica que el proceso vive. Sin llave y sin NocoDB: no lee ni escribe nada.
            return self._enviar(200, {"ok": True})
        # La consulta se lee como la App (`Handler.parse`): `dict(parse_qsl(...))`, sin los valores vacíos.
        consulta = dict(urllib.parse.parse_qsl(url.query))
        if ruta == personas_proveedores.RUTA:
            # La llave y la identidad se miran ANTES de leer. La dirección cruda decide si trae parámetros (como la App).
            rechazo = personas_proveedores.puerta(self.headers, LLAVE_COMPRAS)
            if rechazo:
                return self._enviar(*rechazo)
            return self._enviar(*personas_proveedores.lista(base, "?" in self.path))
        # Las pantallas de Personas (pieza 1): la entrada por pase, el armazón, sus archivos y las rutas `/ui/api/…` (todo detrás de la cookie).
        if ruta == personas_pagina.RUTA_ENTRADA:
            return self._enviar_pagina(personas_pagina.entrar(consulta.get("c", "")))
        if ruta == personas_pagina.RUTA_SALIR:
            return self._enviar_pagina(personas_pagina.salir(consulta.get("t", ""), self.headers))
        if ruta.startswith(personas_pagina.UI_API):
            return self._ui(ruta, consulta, False)
        estatico = personas_pagina.estatico(ruta)
        if estatico is not None:
            return self._enviar_pagina(estatico)
        if personas_pagina.es_ruta_de_pagina(ruta):
            return self._enviar_pagina(personas_pagina.pagina(ruta, self.headers))
        entrada = _portal_entrada(ruta)
        if entrada is not None:
            patron, (nombre, tipo, exige_identidad), grupos = entrada
            return self._portal_lectura(nombre, tipo, exige_identidad, grupos, consulta)
        if ruta != CONFIG_RUTA:
            return self._enviar(404, {"error": "ruta no existe"})
        if not lucy_llave_valida(self.headers.get("X-Personas-Lectura-Llave"), LLAVE_PERSONAS_LECTURA):
            return self._enviar(401, ERROR_LLAVE)
        codigo, cuerpo = personas_lectura.config(base)
        return self._enviar(codigo, cuerpo)


def arrancar(host=None, puerto=None):
    host = host or os.environ.get("HOST", "0.0.0.0")
    puerto = int(puerto if puerto is not None else os.environ.get("PORT", "3000"))
    return ThreadingHTTPServer((host, puerto), Manejador)


if __name__ == "__main__":
    arrancar().serve_forever()
