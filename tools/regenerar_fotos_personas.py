# -*- coding: utf-8 -*-
"""Compara, o regenera, las dos fotos del portal con lo que contesta HOY el programa Personas (no la App, no Sesiones).

Uso:
  python3 -B tools/regenerar_fotos_personas.py comparar <salida.txt>  # escribe el .txt; no toca las fotos
  python3 -B tools/regenerar_fotos_personas.py escribir <salida.txt>  # escribe la foto de ESCRITURAS SOLO si no hay diferencias «otra» (fuera de igsid y de las lecturas de P7)

Fotos: `contrato_dorado/portal_escrituras.json` (prueba E2) y `contrato/portal_lectura.json` (pruebas P2 y P4; solo se compara, no se escribe). Corren con los MISMOS
helpers de las pruebas (`te._correr_escenario`, `tl._pedir`, `ctr._arrancar`), así que lo que se compara es lo que la prueba compara.

Qué se toca al escribir: `status`, `respuesta` y `pedidos` de cada paso de escritura de `portal_escrituras.json`. En `pedidos` se quitan
los GET a NocoDB de asistencias, sesiones y envíos de Mercadeo (lo que P7 quita: clase «lectura-p7» en el .txt); las demás entradas de
la foto (conversaciones y enlaces de sesión, que la prueba E2 ya filtra en los dos lados) quedan. El resto de la foto queda como está.
El SHA256 se reescribe. La foto de LECTURA (`contrato/portal_lectura.json`) no se escribe: solo se compara.

No lee la App de registro ni a Sesiones. Una diferencia que no sea `igsid` no se escribe: se lista en el .txt.
"""
import hashlib
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import escenarios_portal_escrituras as esc  # noqa: E402
import test_portal_escrituras as te  # noqa: E402  (`_sin_conversaciones` y `_sin_enlaces_de_sesiones`: las mismas reglas que compara la prueba E2)
import test_portal_lectura as tl  # noqa: E402
import test_contrato_rutas as ctr  # noqa: E402

FOTA_ESCRITURAS = RAIZ / "contrato_dorado" / "portal_escrituras.json"
FOTA_LECTURA = RAIZ / "contrato" / "portal_lectura.json"
FUENTE = ("Programa Personas, regenerada con tools/regenerar_fotos_personas.py tras P7 (Personas sin NocoDB: sin los GET a NocoDB de "
          "asistencias, sesiones y envíos de Mercadeo). Antes: versión c0840e4 del programa (la anterior a la "
          "lectura de Personas por Postgres), con el doble de NocoDB corregido (null en los campos vacíos, columnas de producción). "
          "Antes salía de la App de registro (commit 4e2ad20 o feb87a5): esa App ya no tiene las escrituras del portal ni la ruta de contactos de Google.")


# Las lecturas que P7 («Personas sin NocoDB») quita de Personas: GET a NocoDB de asistencias, sesiones y envíos de Mercadeo. La foto
# las guardaba como pedidos de la App; el programa ya no las pide. Cualquier OTRA diferencia de pedidos sigue bloqueando la escritura.
TABLAS_LECTURA_P7 = {"asistencias": "mt5snh0plx7z0ga", "sesiones": "mja78x7qcagta8z", "mercadeo_envios": "tabla-envios-prueba"}


def es_lectura_p7(pedido):
    """True si el pedido es un GET a NocoDB de una de las tres tablas que P7 quita (ruta `/api/v2/tables/<id>/…`)."""
    ruta = str(pedido.get("ruta", ""))
    return pedido.get("metodo") == "GET" and any("/tables/%s/" % t in ruta for t in TABLAS_LECTURA_P7.values())


def quitar_lecturas_p7(pedidos):
    return [q for q in pedidos if not es_lectura_p7(q)]


def sin_igsid(x):
    """El valor sin la columna `igsid`: se quita la clave, el elemento de lista, el token de una lista escrita con comas («a, igsid, b»)
    y se lee dentro de los cuerpos que son JSON escrito como texto (los `cuerpo` de los pedidos)."""
    if isinstance(x, dict):
        return {k: sin_igsid(v) for k, v in x.items() if k != "igsid"}
    if isinstance(x, list):
        return [sin_igsid(v) for v in x if v != "igsid"]
    if isinstance(x, str):
        if x[:1] in ("{", "["):
            try:
                return json.dumps(sin_igsid(json.loads(x)), sort_keys=True, ensure_ascii=False)
            except ValueError:
                pass
        if "igsid" in x:
            return ",".join(p for p in x.split(",") if p.strip() != "igsid")
    return x


def diferencias(viejo, nuevo, ruta=""):
    """Lista de (clase, ruta, detalle). Clase «igsid» si lo que cambia es solo la columna `igsid` (`sin_igsid` iguala los dos lados);
    «otra» en cualquier otro caso."""
    salida = []
    if viejo != nuevo and sin_igsid(viejo) == sin_igsid(nuevo):
        return [("igsid", ruta, "lo que cambia es solo igsid")]
    if isinstance(viejo, dict) and isinstance(nuevo, dict):
        for k in sorted(set(viejo) | set(nuevo), key=str):
            r = ruta + "/" + str(k)
            if k not in viejo:
                salida.append(("igsid" if k == "igsid" else "otra", r, "solo en nuevo: %s" % json.dumps(nuevo[k], ensure_ascii=False)[:120]))
            elif k not in nuevo:
                salida.append(("igsid" if k == "igsid" else "otra", r, "solo en viejo: %s" % json.dumps(viejo[k], ensure_ascii=False)[:120]))
            else:
                salida += diferencias(viejo[k], nuevo[k], r)
    elif isinstance(viejo, list) and isinstance(nuevo, list):
        if len(viejo) != len(nuevo):
            salida.append(("otra", ruta, "largo %d -> %d" % (len(viejo), len(nuevo))))
        for i, (x, y) in enumerate(zip(viejo, nuevo)):
            salida += diferencias(x, y, "%s[%d]" % (ruta, i))
    elif viejo != nuevo:
        clase = "igsid" if ruta.endswith("/igsid") else "otra"
        salida.append((clase, ruta, "%s -> %s" % (json.dumps(viejo, ensure_ascii=False)[:100], json.dumps(nuevo, ensure_ascii=False)[:100])))
    return salida


def correr_escrituras(foto):
    """Corre cada escenario de dorado contra el programa; devuelve {nombre: [pasos reales]} y los errores del doble."""
    reales, errores_totales = {}, []
    for escenario in esc.ESCENARIOS:
        pasos = [p for p in escenario["pasos"] if esc.es_dorado(p)]
        real, errores = te._correr_escenario(escenario, pasos)
        errores_totales += errores
        reales[escenario["nombre"]] = real
    return reales, errores_totales


def pasos_escrituras_normalizados(real):
    salida = []
    for r in real:
        salida.append({"status": r["status"], "respuesta": esc.normalizar(r["respuesta"]), "pedidos": esc.normalizar(r["pedidos"])})
    return salida


def correr_lectura(foto):
    """Corre cada pedido de lectura que no es tipo D contra el programa: uno a uno (con caídas, en su propio servidor, como P4)
    o todos en un servidor (como P2). Devuelve {índice: (código, cuerpo)} y los errores del doble."""
    salida, errores_totales = {}, []
    sin_caida = []
    for i, pedido in enumerate(foto["pedidos"]):
        if tl._tipo_del_pedido(pedido) == "D":
            continue
        if pedido["caidas"]:
            proceso, puerto, doble = ctr._arrancar(dict(tl._entorno_comun(), PERSONAS_PORTAL_LLAVE=tl.LLAVE_PORTAL),
                                                   caidas=tuple(pedido["caidas"]))
            try:
                salida[i] = tl._pedir(puerto, tl._url(pedido), tl._cabeceras(tipo=tl._tipo_del_pedido(pedido)))
            finally:
                ctr._parar(proceso, doble)
            errores_totales += doble.errores
        else:
            sin_caida.append((i, pedido))
    if sin_caida:
        proceso, puerto, doble = ctr._arrancar(dict(tl._entorno_comun(), PERSONAS_PORTAL_LLAVE=tl.LLAVE_PORTAL))
        try:
            for i, pedido in sin_caida:
                doble.instrumentos = pedido["ruta"] == "/api/persona-instrumentos"
                salida[i] = tl._pedir(puerto, tl._url(pedido), tl._cabeceras(tipo=tl._tipo_del_pedido(pedido)))
        finally:
            doble.instrumentos = False
            ctr._parar(proceso, doble)
        errores_totales += doble.errores
    return salida, errores_totales


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("comparar", "escribir"):
        raise SystemExit("uso: regenerar_fotos_personas.py comparar|escribir <salida.txt>")
    modo, salida_txt = sys.argv[1], pathlib.Path(sys.argv[2])
    foto_e = json.loads(FOTA_ESCRITURAS.read_text(encoding="utf-8"))
    foto_l = json.loads(FOTA_LECTURA.read_text(encoding="utf-8"))
    lineas, todas = [], []

    reales_e, err_e = correr_escrituras(foto_e)
    lineas.append("== ESCRITURAS (contrato_dorado/portal_escrituras.json), errores del doble: %d" % len(err_e))
    nuevo_e = json.loads(json.dumps(foto_e))
    filtro = lambda pedidos: te._sin_enlaces_de_sesiones(te._sin_conversaciones(pedidos))   # la misma regla que la prueba E2
    for esc_foto in nuevo_e["escenarios"]:
        nombre = esc_foto["nombre"]
        if nombre not in reales_e:
            continue
        pasos_nuevos = pasos_escrituras_normalizados(reales_e[nombre])
        viejos, comparables, respuestas = [], [], []
        for i, (p, n) in enumerate(zip(esc_foto["pasos"], pasos_nuevos)):
            for q in p["pedidos"]:
                if es_lectura_p7(q):
                    todas.append(("lectura-p7", "/%s/pasos[%d]/pedidos" % (nombre, i), "quitada %s %s" % (q["metodo"], q["ruta"])))
                    lineas.append("%-10s %s | quitada %s %s" % ("lectura-p7", "/%s/pasos[%d]/pedidos" % (nombre, i), q["metodo"], q["ruta"]))
            # «Detalle técnico» de una falla de la FICHA: la foto dice NocoDB y el programa Postgres (P4c). La prueba E2 lo acepta con
            # `_detalle_de_falla_de_postgres`; aquí también, y en ese caso la foto CONSERVA su texto (no cambia por eso).
            resp_real, resp_foto = te._detalle_de_falla_de_postgres(n["respuesta"], p["respuesta"])
            conservar_texto = resp_real is not n["respuesta"]
            viejos.append({"status": p["status"], "respuesta": resp_foto, "pedidos": filtro(quitar_lecturas_p7(p["pedidos"]))})
            comparables.append({"status": n["status"], "respuesta": resp_real, "pedidos": filtro(n["pedidos"])})
            respuestas.append(p["respuesta"] if conservar_texto else n["respuesta"])
        d = diferencias(viejos, comparables, "/" + nombre + "/pasos")
        todas += d
        for clase, ruta, det in d:
            lineas.append("%-6s %s | %s" % (clase, ruta, det))
        esc_foto["pasos"] = [dict(p, status=n["status"], respuesta=r, pedidos=quitar_lecturas_p7(p["pedidos"]))
                             for p, n, r in zip(esc_foto["pasos"], pasos_nuevos, respuestas)]

    # La foto de LECTURA (contrato/portal_lectura.json) no la escribe esta vuelta (P7 no cambia sus respuestas): sus diferencias
    # se listan y no cuentan para la escritura. Hoy hay una de texto (un 500 de caída que ahora dice «Postgres»), que P4 ya acepta.
    reales_l, err_l = correr_lectura(foto_l)
    lineas.append("== LECTURA (contrato/portal_lectura.json), solo informativo (no se escribe), errores del doble: %d" % len(err_l))
    for i, (codigo, cuerpo) in sorted(reales_l.items()):
        pedido = foto_l["pedidos"][i]
        d = diferencias({"status": pedido["status"], "respuesta": pedido["respuesta"]}, {"status": codigo, "respuesta": cuerpo},
                        "/pedidos[%d:%s]" % (i, pedido["nombre"]))
        for clase, ruta, det in d:
            lineas.append("%-6s %s | %s" % (clase, ruta, det))

    cuenta = {"igsid": sum(1 for d in todas if d[0] == "igsid"), "otra": sum(1 for d in todas if d[0] == "otra"),
              "lectura-p7": sum(1 for d in todas if d[0] == "lectura-p7")}
    lineas.append("TOTAL diferencias: %d (igsid %d, lectura-p7 %d, otra %d)" % (len(todas), cuenta["igsid"], cuenta["lectura-p7"], cuenta["otra"]))
    salida_txt.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas[-1:]))

    if modo == "escribir":
        if cuenta["otra"] or err_e or err_l:
            raise SystemExit("NO se escribe: hay %d diferencias fuera de igsid o errores del doble (ver %s)" % (cuenta["otra"], salida_txt))
        textos = []
        for ruta, foto in ((FOTA_ESCRITURAS, nuevo_e),):
            foto["fuente"] = FUENTE
            textos.append((ruta, json.dumps(foto, ensure_ascii=False, indent=2, sort_keys=True) + "\n"))
        cambiadas = [ruta.name for ruta, texto in textos if ruta.read_text(encoding="utf-8") != texto]
        campos = sorted({pieza.split("[")[0] for d in todas for pieza in d[1].split("/")[-1:]})
        print("fotos que cambian: %d de %d %s (la de lectura no se escribe en esta vuelta)" % (len(cambiadas), len(textos), cambiadas))
        print("campos que cambian (ultimo tramo de cada ruta): %s" % (", ".join(campos) or "ninguno"))
        print("REVISA el diff antes del commit: git diff -- contrato contrato_dorado (lista completa en %s)" % salida_txt)
        for ruta, texto in textos:
            ruta.write_text(texto, encoding="utf-8")
            sha = hashlib.sha256(ruta.read_bytes()).hexdigest()
            sha_archivo = ruta.parent / ("SHA256_portal_escrituras" if ruta == FOTA_ESCRITURAS else "SHA256_portal")
            sha_archivo.write_text("%s  %s\n" % (sha, ruta.name), encoding="utf-8")
            print("escrito %s sha256 %s" % (ruta.name, sha))


if __name__ == "__main__":
    main()
