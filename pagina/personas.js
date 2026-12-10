/* Pantallas de Personas, pieza 1: la lista y la ficha (ver y cambiar). Todo lo que viene del servidor se pinta con textContent: nada
   de lo escrito en una ficha se interpreta como HTML. Las rutas son `/ui/api/portal-personas…` (detrás de la cookie de Personas). */
(function () {
  "use strict";
  var API = "/ui/api/portal-personas";
  var MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  var MER_PERMISO_TEXTO = { sin_preguntar: "Sin preguntar", si: "Sí, se le puede escribir", no: "No (dijo que no)", baja: "BAJA: pidió que no se le escriba más" };
  var MER_CANALES = { whatsapp: "WhatsApp", instagram: "Instagram", correo: "Correo", telefono: "Teléfono", en_persona: "En persona", formulario: "Formulario", web: "Web", otro: "Otro" };
  var AVISO_ACTIVIDAD = "No se pudieron leer los check-ins recientes: «Visitas» y «Última visita» son las guardadas hace tiempo y pueden estar atrasadas.";
  // col (lo que viaja en ?col=) -> [titulo, texto asc, texto desc]. Las que no ordenan (teléfono, Instagram) llevan null.
  var COLUMNAS = [
    ["nombre", "Nombre", "A → Z", "Z → A"], [null, "Teléfono"], ["correo", "Correo", "A → Z", "Z → A"], [null, "Instagram"],
    ["cumple", "Cumpleaños", "ene → dic", "dic → ene"], ["visitas", "Visitas", "menos → más", "más → menos"],
    ["ultima_visita", "Última visita", "antigua → reciente", "reciente → antigua"], ["credito", "Crédito", "menos → más", "más → menos"]
  ];
  // El orden de las celdas de la fila de la lista sigue el de las columnas.

  var raiz = document.getElementById("raiz");

  function h(tag, attrs, hijos) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === false || v == null) return;
      if (k === "texto") e.textContent = v;
      else if (k.indexOf("on") === 0) e.addEventListener(k.slice(2), v);
      else if (k === "disabled" || k === "hidden") { if (v) e.setAttribute(k, ""); }
      else e.setAttribute(k, v === true ? "" : String(v));
    });
    (hijos || []).forEach(function (c) { if (c != null) e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return e;
  }

  function texto(v) {
    if (v == null) return "";
    if (typeof v === "string") return v.trim() === "" ? "" : v;
    if (typeof v === "number") return isFinite(v) ? String(v) : "(no se puede mostrar este dato)";
    if (typeof v === "boolean") return v ? "Sí" : "No";
    if (Array.isArray(v)) return v.map(function (x) { return x !== null && typeof x === "object" ? "(no se puede mostrar este dato)" : texto(x); }).filter(function (x) { return x !== ""; }).join(", ");
    return "(no se puede mostrar este dato)";
  }
  function fecha(v) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(typeof v === "string" ? v : "");
    if (!m) return texto(v);
    return Number(m[3]) + " " + (MESES[Number(m[2]) - 1] || m[2]) + " " + m[1];
  }
  function dinero(v) {
    var n = Number(v);
    if (v == null || v === "" || !isFinite(n) || n === 0) return "";
    var partes = Math.abs(n).toFixed(2).replace(/\.00$/, "").split(".");
    partes[0] = partes[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return "RD$" + (n < 0 ? "-" : "") + partes.join(".");
  }

  // Una llamada al servidor. Si falla con respuesta, lanza {status, data}; sin respuesta, {status: 0, message}.
  function api(ruta, opciones) {
    var op = Object.assign({ credentials: "same-origin", headers: {} }, opciones || {});
    if (op.method === "POST") { op.headers["Content-Type"] = "application/json"; op.headers["X-Personas-Ui"] = "1"; }
    return fetch(ruta, op).then(function (r) {
      return r.text().then(function (t) {
        var data = null;
        try { data = t ? JSON.parse(t) : null; } catch (e) { data = null; }
        if (!r.ok) { var err = new Error("HTTP " + r.status); err.status = r.status; err.data = data; throw err; }
        return data;
      });
    }, function (e) { var err = new Error(e && e.message || "sin conexión"); err.status = 0; throw err; });
  }
  function textoDeError(err) {
    if (err && err.status === 401) return "Tu entrada venció. Vuelve a entrar desde Sesiones.";
    if (err && err.status === 403) return (err.data && err.data.error) || "Tu acceso no incluye Personas.";
    var escrito = err && err.status && err.data && typeof err.data.error === "string" && err.data.error.trim() ? err.data.error : "";
    if (escrito) return escrito;
    if (err && err.status) return "El servidor no responde ahora. Inténtalo en un momento.";
    return "No hay conexión con el servidor. Revisa tu internet e inténtalo de nuevo.";
  }

  /* ───────────────────────────── LA LISTA ───────────────────────────── */
  function lista() {
    document.title = "Personas · CDS";
    raiz.className = "raiz";
    var st = { q: "", col: "nombre", orden: "asc", filas: [], total: null, coincidencias: null, hayMas: false, cargando: false, ticket: 0, error: "", errorPagina: "", aviso: "" };
    var cuenta = h("span", { class: "cuenta", role: "status" });
    var ordenBtn = h("button", { type: "button", class: "btn", onclick: function () { st.orden = st.orden === "asc" ? "desc" : "asc"; cargar(true); } });
    var entrada = h("input", { type: "search", placeholder: "Buscar por nombre, teléfono, correo o Instagram", "aria-label": "Buscar personas" });
    var cuerpo = h("div", { class: "tabla-in" });
    var cab = h("div", { class: "cols" });
    var avisos = h("div");
    var centinela = h("div", { class: "pie" });
    var espera = null;
    entrada.addEventListener("input", function () {
      clearTimeout(espera);
      espera = setTimeout(function () { st.q = entrada.value; cargar(true); }, 300);
    });
    raiz.replaceChildren(
      h("div", { class: "fila-cab" }, [h("h1", { texto: "Personas" })]),
      h("div", { class: "fila-cab" }, [h("label", { class: "buscador" }, [entrada]), ordenBtn, cuenta]),
      avisos,
      h("div", { class: "tabla" }, [h("div", { class: "tabla-in" }, [cab, cuerpo, centinela])]));

    function colActual() { return COLUMNAS.filter(function (c) { return c[0] === st.col; })[0]; }
    function pintarCab() {
      cab.replaceChildren.apply(cab, COLUMNAS.map(function (c) {
        var on = c[0] === st.col;
        return h("button", {
          type: "button", class: on ? "on" : "", disabled: c[0] === null,
          onclick: function () { if (on) st.orden = st.orden === "asc" ? "desc" : "asc"; else { st.col = c[0]; st.orden = "asc"; } cargar(true); },
          texto: c[1] + (on ? (st.orden === "asc" ? " ▲" : " ▼") : "")
        });
      }));
      var c = colActual();
      ordenBtn.textContent = c[1] + ": " + (st.orden === "asc" ? c[2] : c[3]);
    }
    function celda(t, clase) { return h("span", { class: t === "" ? "vacio" : clase || "", texto: t === "" ? "—" : t }); }
    function fila(f) {
      var nombre = texto(f.nombre).trim(), wa = texto(f.nombre_whatsapp).trim(), ig = texto(f.instagram).trim().replace(/^@/, "");
      var nom = nombre ? h("b", { texto: nombre }) : (wa ? h("b", { class: "vacio", title: "Nombre en WhatsApp", texto: wa + " (WhatsApp)" }) : h("b", { class: "vacio", texto: "(sin nombre)" }));
      var cred = dinero(f.credito);
      return h("a", { class: "fila", href: "/personas/" + encodeURIComponent(f.Id) }, [
        nom, celda(texto(f.telefono)), celda(texto(f.email)), celda(ig ? "@" + ig : ""), celda(texto(f.Cumpleanos)),
        celda(f.Visitas == null ? "" : String(f.Visitas)), celda(fecha(f.Ultima_visita)), celda(cred, "verde")]);
    }
    function pintar() {
      pintarCab();
      avisos.replaceChildren();
      if (st.error) avisos.appendChild(h("div", { class: "error", role: "alert", texto: st.error }));
      if (st.aviso) avisos.appendChild(h("div", { class: "aviso", role: "status", texto: st.aviso }));
      cuerpo.replaceChildren.apply(cuerpo, st.filas.map(fila));
      if (!st.filas.length && !st.cargando && !st.error && st.coincidencias !== null) {
        cuerpo.appendChild(h("p", { class: "mudo", style: "padding:20px 18px", texto: st.q.trim() ? "Nadie coincide con «" + st.q.trim() + "»." : "Todavía no hay personas." }));
      }
      cuenta.textContent = st.coincidencias === null ? "" : (st.q.trim() ? st.coincidencias + " de " + st.total + " personas" : st.total + " personas");
      centinela.replaceChildren();
      if (st.cargando) centinela.appendChild(h("span", { texto: "Cargando…" }));
      if (st.errorPagina) centinela.appendChild(h("span", { class: "estado error", texto: st.errorPagina }));
      if (st.hayMas && !st.cargando) centinela.appendChild(h("button", { type: "button", class: "btn", onclick: function () { cargar(false); }, texto: "Cargar más" }));
    }
    function cargar(desdeCero) {
      if (!desdeCero && (st.cargando || !st.hayMas)) return;
      var ticket = ++st.ticket;
      st.cargando = true; st.errorPagina = "";
      if (desdeCero) { st.filas = []; st.hayMas = false; st.error = ""; st.total = null; st.coincidencias = null; }
      pintar();
      api(API + "?q=" + encodeURIComponent(st.q) + "&orden=" + st.orden + "&col=" + encodeURIComponent(st.col) + "&desde=" + st.filas.length).then(function (r) {
        if (ticket !== st.ticket) return;
        st.cargando = false;
        if (!r || !Array.isArray(r.filas) || !Number.isInteger(r.total) || !Number.isInteger(r.coincidencias)) {
          if (!st.filas.length) st.error = "No se pudo cargar la lista de personas (la respuesta del servidor no se entendió)";
          else st.errorPagina = "No se pudieron cargar más (la respuesta del servidor no se entendió)";
          return pintar();
        }
        var ya = {}; st.filas.forEach(function (f) { ya[f.Id] = true; });
        st.filas = st.filas.concat(r.filas.filter(function (f) { return !ya[f.Id]; }));
        st.total = r.total; st.coincidencias = r.coincidencias;
        st.hayMas = r.hay_mas === true && r.filas.length > 0;
        st.aviso = r.actividad_vieja === true ? AVISO_ACTIVIDAD : "";
        pintar();
        setTimeout(siHayQueCargarMas, 0);
      }, function (err) {
        if (ticket !== st.ticket) return;
        st.cargando = false;
        if (!st.filas.length) st.error = "No se pudo cargar la lista de personas (" + textoDeError(err) + ")";
        else st.errorPagina = "No se pudieron cargar más (" + textoDeError(err) + ")";
        pintar();
      });
    }
    function siHayQueCargarMas() {
      if (st.hayMas && !st.cargando && centinela.getBoundingClientRect().top < window.innerHeight + 200) cargar(false);
    }
    window.addEventListener("scroll", siHayQueCargarMas, { passive: true });
    cargar(true);
  }

  /* ───────────────────────────── LA FICHA ───────────────────────────── */
  function norm(t) { return String(t == null ? "" : t).replace(/\r\n?/g, "\n"); }
  function llaveDeEnvio() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "e" + Date.now() + "-" + Math.random().toString(36).slice(2);
  }
  function cambioDeTelefono(d) {
    var a = d.atado || {};
    function n(v, uno, varios) { return v + " " + (v === 1 ? uno : varios); }
    function plata(v) { return "RD$" + v.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
    var lineas = [];
    if (a.reservas === null || a.reservas === undefined) lineas.push("No se pudo medir cuántas reservas están con ese número.");
    else if (a.reservas > 0) lineas.push("· " + n(a.reservas, "reserva", "reservas"));
    if (a.mensajes === null || a.mensajes === undefined) lineas.push("No se pudo medir cuántos mensajes del chat están con ese número.");
    else if (a.mensajes > 0) lineas.push("· " + n(a.mensajes, "mensaje del chat", "mensajes del chat"));
    if (a.credito === null || a.credito === undefined) lineas.push("No se pudo medir el crédito a favor de esta ficha.");
    else if (a.credito > 0) lineas.push("· " + plata(a.credito) + " de crédito a favor (el saldo se queda en la ficha, pero ya no se encuentra por el número de antes)");
    var medidas = lineas.filter(function (l) { return l.charAt(0) === "·"; });
    var cabeza = medidas.length ? "Lo que hoy está con el número de antes dejará de aparecerle a esta persona:" : "De lo que se pudo medir, nada está con el número de antes.";
    return "Vas a cambiar el teléfono de " + d.de + " a " + d.a + ".\n\n" + cabeza + "\n" + lineas.join("\n")
      + "\nEl libro de movimientos del crédito vive en Natalia y esta pantalla no puede medirlo."
      + "\nEsta pantalla no mueve nada de eso.\n\n¿Guardar el teléfono nuevo?";
  }
  function textoDeFallo(fallo, r) {
    var d = (fallo && fallo.data) || {};
    if (fallo && fallo.status) return d.error || "No se pudo guardar.";
    if (fallo) return "No se pudo confirmar si se guardó (" + (fallo.message || "sin respuesta") + "). Abre la ficha de nuevo y mira cómo quedó antes de repetirlo.";
    return "La respuesta del servidor no confirma que se guardó. Abre la ficha de nuevo y mira cómo quedó.";
  }

  function ficha(id) {
    raiz.className = "raiz ficha";
    var st = { dato: null, ed: null, enviando: false, mensaje: null };
    var cerrar = h("a", { class: "btn", href: "/personas", texto: "Cerrar" });
    raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("p", { class: "mudo", texto: "Cargando…" }));

    function edDesde(dato) {
      var e = dato && dato.edicion;
      if (!e || e.disponible === false || !e.campos || typeof e.campos !== "object") return null;
      var base = {}, actual = {};
      Object.keys(e.campos).forEach(function (k) {
        var t = norm(e.base && typeof e.base[k] === "string" ? e.base[k] : "");
        base[k] = t; actual[k] = t;
      });
      return { formas: e.campos, base: base, orig: Object.assign({}, base), actual: actual, envio: llaveDeEnvio() };
    }
    function cambiados() { return st.ed ? Object.keys(st.ed.actual).filter(function (k) { return st.ed.actual[k] !== st.ed.orig[k]; }) : []; }
    function textoDeEstado() {
      if (st.enviando) return { clase: "", texto: "Guardando…" };
      if (st.mensaje) return { clase: st.mensaje.tipo === "guardado" ? " guardado" : st.mensaje.tipo === "error" ? " error" : "", texto: st.mensaje.texto };
      var n = cambiados().length;
      return { clase: n ? " cambios" : "", texto: n ? (n === 1 ? "1 cambio sin guardar" : n + " cambios sin guardar") : "" };
    }
    var estado = h("span", { class: "estado", role: "status", "aria-live": "polite" });
    var btnDeshacer = h("button", { type: "button", class: "btn", texto: "Deshacer", onclick: deshacer });
    var btnGuardar = h("button", { type: "button", class: "btn prim", texto: "Guardar", onclick: guardar });
    function refrescarBarra() {
      var e = textoDeEstado(), n = cambiados().length;
      estado.className = "estado" + e.clase;
      estado.textContent = e.texto;
      btnDeshacer.hidden = n === 0 || st.enviando;
      btnGuardar.hidden = n === 0 || st.enviando;
    }
    function escribir(llave, valor, caja) {
      if (!st.ed || st.enviando || !Object.prototype.hasOwnProperty.call(st.ed.actual, llave)) return;
      st.ed.actual[llave] = norm(valor);
      st.mensaje = null;
      if (caja) caja.classList.toggle("cambiado", st.ed.actual[llave] !== st.ed.orig[llave]);
      refrescarBarra();
    }
    function marcar(llave, opcion) {
      var forma = st.ed.formas[llave];
      var hoy = {}; st.ed.actual[llave].split(",").map(function (x) { return x.trim(); }).filter(Boolean).forEach(function (x) { hoy[x] = true; });
      if (hoy[opcion]) delete hoy[opcion]; else hoy[opcion] = true;
      var opciones = forma.opciones || [];
      var orden = opciones.filter(function (o) { return hoy[o]; }).concat(Object.keys(hoy).filter(function (o) { return opciones.indexOf(o) === -1; }));
      escribir(llave, orden.join(","));
      pintar();
    }
    function deshacer() {
      if (!st.ed || st.enviando) return;
      st.ed.actual = Object.assign({}, st.ed.orig);
      st.mensaje = null;
      pintar();
    }

    function control(c) {
      var ed = st.ed, llave = c.llave, forma = c.forma, valor = ed.actual[llave];
      var dis = st.enviando;
      var cambiado = valor !== ed.orig[llave];
      if (forma.tipo === "seleccion") {
        var ops = (forma.opciones || []).slice();
        if (valor !== "" && ops.indexOf(valor) === -1) ops.unshift(valor);
        var sel = h("select", { "aria-label": c.etiqueta, disabled: dis, class: cambiado ? "cambiado" : "" },
          [h("option", { value: "", texto: "—" })].concat(ops.map(function (o) { return h("option", { value: o, texto: o + ((forma.opciones || []).indexOf(o) === -1 ? " (ya no está en la lista)" : "") }); })));
        sel.value = valor;
        sel.addEventListener("change", function () { escribir(llave, sel.value, sel); });
        return sel;
      }
      if (forma.tipo === "multiple") {
        var marcadas = {}; valor.split(",").map(function (x) { return x.trim(); }).filter(Boolean).forEach(function (x) { marcadas[x] = true; });
        var base = {}; ed.orig[llave].split(",").map(function (x) { return x.trim(); }).filter(Boolean).forEach(function (x) { base[x] = true; });
        var todas = (forma.opciones || []).concat(Object.keys(marcadas).filter(function (o) { return (forma.opciones || []).indexOf(o) === -1; }));
        return h("div", { class: "multi", role: "group", "aria-label": c.etiqueta }, todas.map(function (o) {
          return h("button", { type: "button", "aria-pressed": marcadas[o] ? "true" : "false", disabled: dis, class: !!marcadas[o] !== !!base[o] ? "cambiado" : "",
            onclick: function () { marcar(llave, o); }, texto: o + ((forma.opciones || []).indexOf(o) === -1 ? " (ya no está en la lista)" : "") });
        }));
      }
      var caja = c.tipo === "largo" ? h("textarea", { rows: 2, "aria-label": c.etiqueta, spellcheck: "false", disabled: dis, class: cambiado ? "cambiado" : "" })
        : h("input", { type: "text", "aria-label": c.etiqueta, spellcheck: "false", disabled: dis, class: cambiado ? "cambiado" : "" });
      caja.value = valor;
      caja.addEventListener("input", function () { escribir(llave, caja.value, caja); });
      return caja;
    }
    function soloLeer(c) {
      var t = c.tipo === "fecha" ? fecha(c.valor) : c.tipo === "dinero" ? dinero(c.valor) : texto(c.valor);
      return h("span", { class: "valor" + (t === "" ? " nada" : ""), texto: t === "" ? "—" : t });
    }
    function campo(c) {
      var editable = !!(st.ed && c.forma && Object.prototype.hasOwnProperty.call(st.ed.actual, c.llave));
      var ancho = c.tipo === "largo" || (editable && c.forma.tipo === "multiple");
      return h("div", { class: "campo" + (ancho ? " ancho" : "") }, [h("span", { texto: c.etiqueta }), editable ? control(c) : soloLeer(c)]);
    }
    function grupo(g) {
      return h("section", { class: "caja" }, [h("h2", { texto: g.titulo }), h("div", { class: "campos" }, g.campos.map(campo))]);
    }
    function mercadeo(d) {
      var m = d.mercadeo;
      function fil(k, v, clase) { return h("div", { class: "mer-fila" }, [h("span", { class: "mer-k", texto: k }), h("span", { class: clase || "", texto: v })]); }
      var filas;
      if (m === undefined || m === null) filas = [fil("¿Se le puede escribir?", "Todavía no hay dónde guardar el permiso")];
      else if (m.sabido !== true || !MER_PERMISO_TEXTO[m.permiso]) filas = [fil("¿Se le puede escribir?", "No se pudo saber cómo está")];
      else {
        var partes = [];
        if (typeof m.desde === "string" && m.desde.trim() !== "") partes.push("lo dijo el " + fecha(m.desde));
        if (typeof m.canal === "string" && m.canal.trim() !== "") partes.push("por " + (MER_CANALES[m.canal] || m.canal));
        if (typeof m.quien === "string" && m.quien.trim() !== "") partes.push("lo anotó " + m.quien);
        var o = typeof m.origen_etiqueta === "string" && m.origen_etiqueta.trim() !== "" ? m.origen_etiqueta : typeof m.origen === "string" && m.origen.trim() !== "" ? m.origen : "sin anotar";
        filas = [fil("¿Se le puede escribir?", MER_PERMISO_TEXTO[m.permiso], m.permiso === "baja" ? "mer-baja" : ""),
          fil("Desde cuándo y por dónde", m.renglon_visto === null ? "—" : (partes.length ? partes.join(" · ") : "sin fecha ni canal")),
          fil("Por dónde entró", o)];
      }
      return h("section", { class: "caja" }, [h("h2", { texto: "Mercadeo" })].concat(filas));
    }
    function pintar() {
      var d = st.dato;
      var nombre = texto(d.nombre).trim();
      var hay = st.ed !== null;
      refrescarBarra();
      var avisos = [];
      if (!hay && d.edicion && d.edicion.disponible === false && d.edicion.error) avisos.push(h("div", { class: "aviso", texto: d.edicion.error }));
      if (d.actividad_vieja === true) avisos.push(h("div", { class: "aviso", role: "status", texto: AVISO_ACTIVIDAD }));
      var izq = [], der = [];
      d.grupos.forEach(function (g) { (g.titulo === "Perfil" ? der : izq).push(grupo(g)); });
      // Lo de cada lado, como la maqueta: Contacto, Proveedor, Actividad a la izquierda; Perfil y Mercadeo a la derecha.
      var peso = { "Contacto": 0, "Proveedor": 1 };
      izq.sort(function (a, b) { var ta = a.querySelector("h2").textContent, tb = b.querySelector("h2").textContent; return (peso[ta] != null ? peso[ta] : 2) - (peso[tb] != null ? peso[tb] : 2); });
      der.push(mercadeo(d));
      document.title = (nombre || "Ficha") + " · Personas";
      raiz.replaceChildren.apply(raiz, [
        h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }),
        h("div", { class: "fila-cab" }, [nombre ? h("h1", { texto: nombre }) : h("h1", { class: "vacio", texto: "(sin nombre)" }), estado, btnDeshacer, btnGuardar, cerrar])
      ].concat(avisos, [h("div", { class: "cols2" }, [h("div", { class: "col" }, izq), h("div", { class: "col" }, der)])]));
    }

    async function guardar() {
      var ed = st.ed;
      if (!ed || st.enviando) return;
      var claves = cambiados();
      if (!claves.length) return;
      var cambios = {}, base = {};
      claves.forEach(function (k) { cambios[k] = ed.actual[k]; base[k] = ed.base[k]; });
      st.enviando = true; st.mensaje = null; pintar();
      function mandar(confirmo) {
        return api(API + "/" + encodeURIComponent(st.dato.id) + "/editar", { method: "POST",
          body: JSON.stringify(Object.assign({ id: st.dato.id, cambios: cambios, base: base, clave_envio: ed.envio }, confirmo ? { confirmo_telefono: confirmo } : {})) });
      }
      var r = null, fallo = null;
      try {
        try { r = await mandar(null); }
        catch (err) {
          var d = (err && err.data) || {};
          if (err && err.status === 409 && d.motivo === "confirmar_cambio_telefono") {
            if (!window.confirm(cambioDeTelefono(d))) {
              st.enviando = false;
              st.mensaje = { tipo: "aviso", texto: "No se guardó nada: no confirmaste el cambio de teléfono." };
              return pintar();
            }
            r = await mandar({ de: d.de, a: d.a });
          } else throw err;
        }
      } catch (err) { fallo = err; }
      st.enviando = false;
      if (!fallo && r && (r.estado === "guardado" || r.estado === "sin_cambios")) {
        var guardado = r.estado === "guardado";
        if (r.ficha && Array.isArray(r.ficha.grupos)) {
          if (r.ficha.union === undefined && st.dato && st.dato.union !== undefined) r.ficha.union = st.dato.union;
          st.dato = r.ficha;
          var nuevo = edDesde(r.ficha);
          if (nuevo) { nuevo.envio = llaveDeEnvio(); st.ed = nuevo; }
        }
        claves.forEach(function (k) {      // lo que quedó en la base (releído), no lo que se escribió
          var t = norm(r.base && typeof r.base[k] === "string" ? r.base[k] : st.ed.actual[k]);
          if (st.ed && k in st.ed.actual) { st.ed.base[k] = t; st.ed.orig[k] = t; st.ed.actual[k] = t; }
        });
        var avisosPuerta = (Array.isArray(r.avisos) ? r.avisos : []).map(function (a) { return a && a.texto; }).filter(function (x) { return typeof x === "string" && x; }).join(" ");
        st.mensaje = guardado
          ? { tipo: "guardado", texto: "Guardado ✓" + (r.ya_guardado ? " (ya estaba guardado: no se escribió otra vez)" : "") + (r.aviso ? ". " + r.aviso : "") + (avisosPuerta ? ". " + avisosPuerta : "") }
          : { tipo: "aviso", texto: "No había nada que guardar: la ficha ya estaba así." };
        return pintar();
      }
      st.mensaje = { tipo: "error", texto: textoDeFallo(fallo, r) };
      pintar();
    }

    window.addEventListener("beforeunload", function (e) { if (cambiados().length || st.enviando) { e.preventDefault(); e.returnValue = ""; } });
    cerrar.addEventListener("click", function (e) { if (cambiados().length && !window.confirm("Hay cambios sin guardar en esta ficha. ¿Descartarlos?")) e.preventDefault(); });
    document.querySelectorAll("a[href]").forEach(function (a) { if (a !== cerrar) a.addEventListener("click", function (e) { if (cambiados().length && !window.confirm("Hay cambios sin guardar en esta ficha. ¿Descartarlos?")) e.preventDefault(); }); });

    api(API + "/" + encodeURIComponent(id)).then(function (d) {
      if (!d || !Array.isArray(d.grupos)) throw Object.assign(new Error("ilegible"), { status: 200, data: { error: "la respuesta del servidor no se entendió" } });
      st.dato = d; st.ed = edDesde(d); pintar();
    }, function (err) {
      raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("div", { class: "error", role: "alert", texto: "No se pudo abrir la ficha (" + textoDeError(err) + ")." }));
    }).catch(function (err) {
      raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("div", { class: "error", role: "alert", texto: "No se pudo abrir la ficha (" + textoDeError(err) + ")." }));
    });
  }

  var m = /^\/personas\/(\d{1,9})$/.exec(location.pathname);
  if (m) ficha(m[1]); else lista();
})();
