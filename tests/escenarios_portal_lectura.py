# -*- coding: utf-8 -*-
"""Los pedidos de la foto de las lecturas del portal (`contrato/portal_lectura.json`) y lo que necesita su entorno. La foto se sacó de
la App de registro cuando todavía las servía; aquí queda lo que `test_portal_lectura.py` necesita para repetirlos."""
import doble_nocodb as doble_mod

# Escenario de Google de cada pedido de tipo D (lo que sale del doble de `tests/doble_google.py`). Los que no están, son «ok».
ESCENARIO_GOOGLE = {"google_conteo_sin_token": "sin_token", "google_conteo_sin_credencial": "sin_credencial"}
# (nombre, ruta, consulta, caidas, código esperado). La consulta va cruda, como en la URL; la App la lee con su `parse`. `caidas` son
# los métodos que el doble de ESE pedido contesta con 500 (la base no contesta). Un pedido con caídas va en su propio doble (lo lee la
# prueba P4); los demás comparten la forma del doble de siempre.
# Parte 5 (`borrar/revisar`): el primer pedido de cada ruta es el de ÉXITO (la prueba toma el primero de la foto para cada entrada).
# Parte 6 (tipo C): el primer pedido de cada ruta es el de ÉXITO. Con el doble, `sesion_buscar` da 2 fichas: la 3 sale por `quitada_el` y
# la 4 por `unida_a` (`personas.ficha_fuera`), así que la lista tiene dos y el orden de la foto se puede romper.
RUTAS = [
    ("portal_nueva", "/api/portal-personas/nueva", "", (), 200),
    ("portal_borradas", "/api/portal-personas/borradas", "", (), 200),
    ("portal_lista", "/api/portal-personas", "orden=asc&col=nombre&desde=0&limite=10", (), 200),
    ("portal_ficha", "/api/portal-personas/1", "", (), 200),
    ("portal_por_resolver", "/api/portal-personas/por-resolver", "", (), 200),
    ("portal_unir_revisar", "/api/portal-personas/1/unir/revisar", "otra=2", (), 200),
    ("portal_borrar_revisar", "/api/portal-personas/2/borrar/revisar", "", (), 200),
    ("portal_borrar_revisar_ficha_unida", "/api/portal-personas/4/borrar/revisar", "", (), 200),
    ("portal_borrar_revisar_quitada", "/api/portal-personas/3/borrar/revisar", "", (), 200),
    ("portal_borrar_revisar_sin_permiso", "/api/portal-personas/1/borrar/revisar", "", (), 200),
    ("portal_borrar_revisar_no_existe", "/api/portal-personas/99/borrar/revisar", "", (), 404),
    ("portal_borrar_revisar_caida", "/api/portal-personas/2/borrar/revisar", "", ("GET",), 502),
    # Parte 6, tipo C: el buscador (con q, sin q, q vacío, q de una letra sin leer, q con tilde y la caída) y las opciones de instrumento.
    ("sesion_buscar", "/api/personas", "q=Persona%20de%20prueba", (), 200),
    ("sesion_buscar_sin_q", "/api/personas", "", (), 200),
    ("sesion_buscar_q_vacia", "/api/personas", "q=", (), 200),
    ("sesion_buscar_q_corta", "/api/personas", "q=P", (), 200),
    ("sesion_buscar_con_tilde", "/api/personas", "q=P%C3%A9rsona%20de%20prueba%202", (), 200),
    ("sesion_buscar_caida", "/api/personas", "q=Persona%20de%20prueba", ("GET",), 500),
    ("sesion_instrumentos", "/api/persona-instrumentos", "", (), 200),
    ("sesion_instrumentos_caida", "/api/persona-instrumentos", "", ("GET",), 500),
    # Parte 8, tipo D: el conteo de Google. Éxito; token de Google que no llega (502, la etapa dice «token»); la base caída al leer las
    # fichas (503 genérico, después de Google); y sin las tres variables de Google (503 con sus nombres, sin tocar Google).
    ("google_conteo", "/api/google/contactos/conteo", "", (), 200),
    ("google_conteo_sin_token", "/api/google/contactos/conteo", "", (), 502),
    ("google_conteo_caida", "/api/google/contactos/conteo", "", ("GET",), 503),
    ("google_conteo_sin_credencial", "/api/google/contactos/conteo", "", (), 503),
    # Pantallas, pieza 3c, «Qué habría hecho»: el cuadro de la entrada (`entrada/cuadro`) sobre la bandeja del doble. Éxito, y la
    # bandeja caída (502 con el texto del cuadro, sin conteo parcial).
    ("portal_entrada_cuadro", "/api/portal-personas/entrada/cuadro", "", (), 200),
    ("portal_entrada_cuadro_caida", "/api/portal-personas/entrada/cuadro", "", ("GET",), 502),
]
# Las variables de entorno que el programa necesita para «revisar un borrado» (tablas de envíos y de uniones). Van en el entorno de
# AMBOS lados (la App y el programa), igual que las demás tablas de la foto: la foto y la prueba tienen la misma configuración.
ENTORNO_FOTO = {
    "NOCODB_T_MERCADEO_ENVIOS": doble_mod.T_MERCADEO_ENVIOS,
    "NOCODB_T_UNIONES_PERSONAS": doble_mod.T_UNIONES,
}
