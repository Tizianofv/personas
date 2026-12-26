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
  // «Solo ver»: lo dice la página que sirvió el servidor (el aviso de arriba). Aquí solo se dejan de pintar los botones y las casillas
  // de cambiar; quien niega el cambio es el servidor.
  var SOLO_VER = !!document.getElementById("solo-ver");

  // La marca con la que la entrada devuelve a la persona (`MARCA_DE_VUELTA`): con la sesión abierta ya no hace falta.
  (function () {
    var q = new URLSearchParams(location.search);
    if (!q.has("de_entrada")) return;
    q.delete("de_entrada");
    var resto = q.toString();
    history.replaceState(null, "", location.pathname + (resto ? "?" + resto : ""));
  })();

  // La sesión venció con la pantalla abierta: una caja arriba con el botón que entra y vuelve aquí. Lo escrito no se toca.
  // «No se guardó nada» solo si lo que se rechazó era una escritura y ninguna anterior quedó sin saberse. «Sigues donde estabas»
  // solo si la entrada sabe volver a esta página (la dirección lleva `a=`, o es la lista).
  var escrituraEnDuda = false;
  function sesionCerrada(escribia) {
    var vieja = document.getElementById("sesion-cerrada");
    if (vieja && !escribia) return;
    if (vieja) vieja.remove();
    var entrar = document.body.getAttribute("data-entrar");
    var vuelve = !!entrar && (entrar.indexOf("?a=") !== -1 || location.pathname === "/personas" || location.pathname === "/");
    var sinGuardar = escribia && !escrituraEnDuda;
    raiz.parentNode.insertBefore(h("div", { id: "sesion-cerrada", class: "caja aviso-caja", role: "alert" }, [
      h("h2", { texto: sinGuardar ? "Tu sesión se cerró y no se guardó nada" : "Tu sesión se cerró" }),
      sinGuardar ? null : h("p", { texto: vuelve ? "Entra otra vez y sigues donde estabas." : "Entra otra vez para seguir." }),
      entrar ? h("div", { class: "bot" }, [h("a", { class: "btn prim", href: entrar, texto: "Entrar otra vez" })]) : null]), raiz);
    window.scrollTo(0, 0);
  }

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
  // Lo que manda el servidor cuando no se pudo leer el saldo de Caja (`base.CREDITO_NO_SE_SABE`): se enseña tal cual, nunca vacío ni 0.
  var NO_SE_SABE = "no se sabe";
  function dinero(v) {
    if (v === NO_SE_SABE) return NO_SE_SABE;
    var n = Number(v);
    if (v == null || v === "" || !isFinite(n) || n === 0) return "";
    var partes = Math.abs(n).toFixed(2).replace(/\.00$/, "").split(".");
    partes[0] = partes[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return "RD$" + (n < 0 ? "-" : "") + partes.join(".");
  }

  // Una llamada al servidor. Si falla con respuesta, lanza {status, data}; sin respuesta, {status: 0, message}.
  function api(ruta, opciones) {
    var op = Object.assign({ credentials: "same-origin", headers: {} }, opciones || {});
    var escribe = op.method === "POST";
    if (escribe) { op.headers["Content-Type"] = "application/json"; op.headers["X-Personas-Ui"] = "1"; }
    return fetch(ruta, op).then(function (r) {
      return r.text().then(function (t) {
        var data = null;
        try { data = t ? JSON.parse(t) : null; } catch (e) { data = null; }
        if (r.status === 401) sesionCerrada(escribe);
        if (escribe && data && data.sin_confirmar === true) escrituraEnDuda = true;
        if (!r.ok) { var err = new Error("HTTP " + r.status); err.status = r.status; err.data = data; throw err; }
        return data;
      });
    }, function (e) { if (escribe) escrituraEnDuda = true; var err = new Error(e && e.message || "sin conexión"); err.status = 0; throw err; });
  }
  function textoDeError(err) {
    if (err && err.status === 401) return "Tu sesión se cerró.";
    if (err && err.status === 403) return (err.data && err.data.error) || "Tu acceso no incluye Personas.";
    var escrito = err && err.status && err.data && typeof err.data.error === "string" && err.data.error.trim() ? err.data.error : "";
    if (escrito) return escrito;
    if (err && err.status) return "El servidor no responde ahora. Inténtalo en un momento.";
    return "No hay conexión con el servidor. Revisa tu internet e inténtalo de nuevo.";
  }

  // Un fallo de escritura. El 502 `sin_confirmar` (el pedido ya salió y no se sabe si quedó) no trae `error`: se dice aparte.
  // Unir o deshacer puede dejar sin mover enlaces a sesiones que Sesiones dice que ya no existen: se dice cuántos.
  // Lo que se dice del crédito al unir y al quitar la unión. Los montos los manda el servidor (los que dice Caja).
  function montoCredito(n) { return dinero(n) || "RD$0"; }
  function avisoDeUnirCredito(junto, esta, otra) {
    return "Su crédito será " + montoCredito(junto) + ": " + montoCredito(esta) + " de esta y " + montoCredito(otra) + " de la otra.";
  }
  var CREDITO_AL_DESHACER = "Cada ficha vuelve con su crédito. Si la que quedó gastó más de lo que era suyo, esa parte se descuenta de la que vuelve; el total no cambia.";
  function notaCredito(r) {
    var c = r && r.credito;
    if (!c) return "";
    return " Crédito: la ficha " + r.queda + " queda con " + montoCredito(c.queda) + " y la ficha " + r.sobra + " con " + montoCredito(c.sobra) + "."
      + (c.movido > 0 ? " " + montoCredito(c.movido) + " del crédito junto ya se había gastado: se descontaron de la ficha " + r.sobra + "." : "");
  }
  // La nota del crédito pasa a la ficha que se vuelve a abrir sin ir en la dirección.
  var CLAVE_DE_NOTA = "personas-nota-de-credito";
  function guardarNota(nota) { try { window.sessionStorage.setItem(CLAVE_DE_NOTA, nota); } catch (e) { /* sin memoria: la ficha enseña su saldo */ } }
  function sacarNota() { try { var n = window.sessionStorage.getItem(CLAVE_DE_NOTA) || ""; window.sessionStorage.removeItem(CLAVE_DE_NOTA); return n; } catch (e) { return ""; } }
  function colaSinSesion(r) { var n = ((r && r.sesiones_que_no_existen) || []).length; return n ? "&sinsesion=" + n : ""; }
  function notaSinSesion(n) { return n > 0 ? " Ojo: " + n + " sesión(es) de estas fichas ya no existen: ese enlace no se pasó de ficha." : ""; }

  var NO_SE_SABE_SI_QUEDO = "No se sabe si quedó hecho. Abre la ficha otra vez y mira cómo está antes de repetirlo.";
  function quedaEnDuda(err) { return !!err && (err.status === 0 || !!(err.data && err.data.sin_confirmar === true)); }
  function textoDeEscritura(err) {
    if (quedaEnDuda(err)) return NO_SE_SABE_SI_QUEDO;
    return textoDeFallo(err);
  }

  /* ───────────────────────────── LA LISTA ───────────────────────────── */
  function lista() {
    document.title = "Personas · CDS";
    raiz.className = "raiz";
    var st = { q: "", col: "nombre", orden: "asc", filas: [], total: null, coincidencias: null, hayMas: false, cargando: false, ticket: 0, error: "", errorPagina: "", aviso: "" };
    var cuenta = h("span", { class: "cuenta", role: "status" });
    var prLink = h("a", { class: "btn", href: "/personas/por-resolver", texto: "Por resolver" });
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
      h("div", { class: "fila-cab" }, [h("h1", { texto: "Personas" }), prLink, h("a", { class: "btn", href: "/personas/que-habria-hecho", texto: "Qué habría hecho" }), h("a", { class: "btn", href: "/personas/borradas", texto: "Borradas" }), SOLO_VER ? null : h("a", { class: "btn prim", href: "/personas/nueva", texto: "+ Nueva persona" })]),
      h("div", { class: "fila-cab" }, [h("label", { class: "buscador" }, [entrada]), ordenBtn, cuenta]),
      avisos,
      h("div", { class: "tabla" }, [h("div", { class: "tabla-in" }, [cab, cuerpo, centinela])]));

    // El número de «Por resolver» (lo que falta decidir), como la pantalla de hoy: sin número si la bandeja no contestó.
    api(API + "/por-resolver").then(function (r) {
      if (!r || r.bandeja !== "ok" || !Array.isArray(r.abiertos) || !Array.isArray(r.avisos_puerta)) return;
      var n = r.abiertos.length + r.avisos_puerta.length;
      if (n > 0) prLink.replaceChildren("Por resolver", h("span", { class: "numero", texto: String(n) }));
    }, function () { /* sin número: la lista sigue */ });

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
        celda(f.Visitas == null ? "" : String(f.Visitas)), celda(fecha(f.Ultima_visita)), celda(cred, cred === NO_SE_SABE ? "vacio" : "verde")]);
    }
    function pintar() {
      pintarCab();
      avisos.replaceChildren();
      if (st.error) avisos.appendChild(h("div", { class: "error", role: "alert" }, [st.error, " ", h("button", { type: "button", class: "btn", texto: "Reintentar", onclick: function () { cargar(true); } })]));
      if (st.aviso) avisos.appendChild(h("div", { class: "aviso", role: "status", texto: st.aviso }));
      cuerpo.replaceChildren.apply(cuerpo, st.filas.map(fila));
      if (!st.filas.length && !st.cargando && !st.error && st.coincidencias !== null) {
        cuerpo.appendChild(h("p", { class: "mudo", style: "padding:20px 18px", texto: st.q.trim() ? "Nadie coincide con «" + st.q.trim() + "»." : "Todavía no hay personas." }));
      }
      cuenta.textContent = st.coincidencias === null ? "" : (st.q.trim() ? st.coincidencias + " de " + st.total + " personas" : st.total + " personas");
      centinela.replaceChildren();
      if (st.cargando) centinela.appendChild(h("span", { texto: "Cargando…" }));
      if (st.errorPagina) centinela.appendChild(h("span", { class: "estado error" }, [st.errorPagina, " ", h("button", { type: "button", class: "btn", texto: "Reintentar", onclick: function () { cargar(false); } })]));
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
    else if (a.credito > 0) lineas.push("· " + plata(a.credito) + " de crédito a favor (sigue en la ficha, pero no se podrá usar en las reservas hechas con el número de antes)");
    var medidas = lineas.filter(function (l) { return l.charAt(0) === "·"; });
    var cabeza = medidas.length ? "Lo que hoy está con el número de antes dejará de aparecerle a esta persona:" : "De lo que se pudo medir, nada está con el número de antes.";
    return "Vas a cambiar el teléfono de " + d.de + " a " + d.a + ".\n\n" + cabeza + "\n" + lineas.join("\n")
      + "\nEsta pantalla no mueve nada de eso.\n\n¿Cambiarlo de todos modos?";
  }
  function cuentaDe(n, uno, varios) { return typeof n === "number" ? n + " " + (n === 1 ? uno : varios) : "sin medir"; }
  function textoDeFallo(fallo, r) {
    var d = (fallo && fallo.data) || {};
    if (fallo && fallo.status) return d.error || "No se pudo guardar.";
    if (fallo) return "No se pudo confirmar si se guardó (" + (fallo.message || "sin respuesta") + "). Abre la ficha de nuevo y mira cómo quedó antes de repetirlo.";
    return "La respuesta del servidor no confirma que se guardó. Abre la ficha de nuevo y mira cómo quedó.";
  }

  function ficha(id) {
    raiz.className = "raiz ficha";
    var nueva = id === "nueva";      // «+ Nueva persona»: la misma ficha vacía, con su propia página (`/personas/nueva`)
    var st = { dato: null, ed: null, enviando: false, mensaje: null, creada: null };
    var mer = { elige: null, confirma: null, dudoso: false, repetir: null, mensaje: null, enviando: false };   // el cuadro Mercadeo (pieza 4a)
    var cerrar = h("a", { class: "btn", href: "/personas", texto: nueva ? "Cancelar" : "Cerrar" });
    raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("p", { class: "mudo", texto: "Cargando…" }));
    if (nueva && SOLO_VER) {
      return raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }),
        h("p", { class: "mudo", texto: "Con «Solo ver» no se crean personas." }));
    }

    function edDesde(dato) {
      var e = dato && dato.edicion;
      if (SOLO_VER || !e || e.disponible === false || !e.campos || typeof e.campos !== "object") return null;      // sin casillas: se lee
      var base = {}, actual = {};
      Object.keys(e.campos).forEach(function (k) {
        var t = norm(e.base && typeof e.base[k] === "string" ? e.base[k] : "");
        base[k] = t; actual[k] = t;
      });
      return { formas: e.campos, base: base, orig: Object.assign({}, base), actual: actual, envio: llaveDeEnvio() };
    }
    function cambiados() { return st.ed ? Object.keys(st.ed.actual).filter(function (k) { return st.ed.actual[k] !== st.ed.orig[k]; }) : []; }
    function textoDeEstado() {
      if (st.enviando && st.uniendo) return { clase: "", texto: "" };      // terminar o deshacer una unión no es «Guardando»: lo dice su botón
      if (st.enviando) return { clase: "", texto: mer.enviando ? "Anotando…" : "Guardando…" };
      if (st.mensaje) return { clase: st.mensaje.tipo === "guardado" ? " guardado" : st.mensaje.tipo === "error" ? " error" : "", texto: st.mensaje.texto };
      var n = cambiados().length;
      return { clase: n ? " cambios" : "", texto: n ? (n === 1 ? "1 cambio sin guardar" : n + " cambios sin guardar") : "" };
    }
    var estado = h("span", { class: "estado", role: "status", "aria-live": "polite" });
    var btnDeshacer = h("button", { type: "button", class: "btn", texto: "Deshacer", onclick: deshacer });
    var btnGuardar = h("button", { type: "button", class: "btn prim", texto: nueva ? "Crear" : "Guardar", onclick: guardar });
    function refrescarBarra() {
      var e = textoDeEstado(), n = cambiados().length;
      estado.className = "estado" + e.clase;
      estado.textContent = e.texto;
      btnDeshacer.hidden = n === 0 || st.enviando;
      btnGuardar.hidden = n === 0 || st.enviando;
      pidenLimpia.forEach(function (b) { b.disabled = n > 0 || st.enviando; });
    }
    // Los botones que solo sirven sin cambios pendientes: se encienden y apagan también al escribir, sin repintar la ficha.
    var pidenLimpia = [];
    function soloLimpia(b) { b.disabled = cambiados().length > 0 || st.enviando; pidenLimpia.push(b); return b; }
    function escribir(llave, valor, caja) {
      if (!st.ed || st.enviando || !Object.prototype.hasOwnProperty.call(st.ed.actual, llave)) return;
      st.ed.actual[llave] = norm(valor);
      st.mensaje = null; st.telefono = null;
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
      st.mensaje = null; st.telefono = null;
      pintar();
    }

    function control(c) {
      var ed = st.ed, llave = c.llave, forma = c.forma, valor = ed.actual[llave];
      var dis = st.enviando || modo !== "ficha";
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
    // Los renglones de la lista vieja se abren con un toque: son muchos y solo se consultan.
    function renglonesDeAntes(c) {
      var lineas = texto(c.valor).split("\n");
      return h("details", {}, [h("summary", { texto: "Ver (" + lineas.length + (lineas.length === 1 ? " dato)" : " datos)") }),
        h("span", { class: "valor", texto: lineas.join("\n") })]);
    }
    function campo(c) {
      if (c.llave === "antes_otros" && texto(c.valor)) return h("div", { class: "campo ancho" }, [h("span", { texto: c.etiqueta }), renglonesDeAntes(c)]);
      var editable = !!(st.ed && c.forma && Object.prototype.hasOwnProperty.call(st.ed.actual, c.llave));
      var ancho = c.tipo === "largo" || (editable && c.forma.tipo === "multiple");
      return h("div", { class: "campo" + (ancho ? " ancho" : "") }, [h("span", { texto: c.etiqueta }), editable ? control(c) : soloLeer(c)]);
    }
    function grupo(g) {
      return h("section", { class: "caja" }, [h("h2", { texto: g.titulo }), h("div", { class: "campos" }, g.campos.filter(function (c) { return !(/^antes_/.test(c.llave) && texto(c.valor) === ""); }).map(campo))]);
    }
    /* ── Mercadeo (pieza 4a): «¿Se le puede escribir?» y anotar «dijo que sí» / «dijo que no». La anotación es `POST …/<id>/permiso`
       (cookie y `X-Personas-Ui`); lo que se ve después sale de lo que el SERVIDOR contesta releído (`mercadeo`). «Anotado» solo con
       `estado` anotado o ya_estaba y un `mercadeo` que ya trae el permiso pedido. Mientras se anota, `st.enviando` frena lo demás
       (como la pantalla de hoy). Las listas de abajo son copias de las del servidor (`ANOTACIONES_PERMISOS`, `ANOTACIONES_CANALES`,
       `ANOTACIONES_NOTA_MAX`); test_pantallas_p5 exige que sigan iguales. ── */
    var MER_NOTA_MAX = 500;
    var MER_PEDIR_ANOTAR = { sin_preguntar: "Vuelve a sin preguntar", si: "Anotar: dijo que sí", no: "Anotar: dijo que no", baja: "Anotar baja" };
    function merSabido(m) {
      return !!m && typeof m === "object" && m.sabido === true && typeof MER_PERMISO_TEXTO[m.permiso] === "string"
        && (m.renglon_visto === null || typeof m.renglon_visto === "number");
    }
    function merEnviar(cuerpo) {
      if (st.enviando || !st.dato || !Number.isInteger(st.dato.id)) return;
      mer.enviando = true; st.enviando = true; mer.mensaje = null; mer.repetir = null; mer.dudoso = false; mer.confirma = null;
      pintar();
      api(API + "/" + encodeURIComponent(st.dato.id) + "/permiso", { method: "POST", body: JSON.stringify(cuerpo) }).then(function (r) {
        merFin(cuerpo, r, null);
      }, function (err) { merFin(cuerpo, null, err); });
    }
    // Lo que dijo el servidor, y solo eso. `dudoso` = no se sabe si quedó anotado: solo «Mirar cómo quedó» o, si el servidor lo dice, repetir.
    function merFin(cuerpo, r, fallo) {
      mer.enviando = false; st.enviando = false;
      var d = (fallo && fallo.data) || r || {};
      var est = typeof d.estado === "string" ? d.estado : "";
      var m = d.mercadeo;
      function quieto(texto) { mer.repetir = null; mer.dudoso = false; mer.mensaje = { tipo: "error", texto: texto }; }
      function dudoso(texto, repetible) { mer.dudoso = true; mer.elige = null; mer.confirma = null; mer.repetir = repetible ? cuerpo : null; mer.mensaje = { tipo: "error", texto: texto }; }
      if (!fallo && r && r.ok === true && (est === "anotado" || est === "ya_estaba") && merSabido(m) && m.permiso === cuerpo.valor) {
        st.dato.mercadeo = m; mer.elige = null; mer.confirma = null; mer.repetir = null; mer.dudoso = false;
        mer.mensaje = est === "ya_estaba" ? { tipo: "aviso", texto: "Ya estaba así: no se anotó nada nuevo." }
          : { tipo: "ok", texto: "Anotado: " + MER_PERMISO_TEXTO[m.permiso] + "." };
        return pintar();
      }
      if (!fallo) { dudoso("La respuesta del servidor no confirma que quedó anotado. Mira cómo quedó antes de repetirlo.", false); return pintar(); }
      var status = fallo.status;
      var texto = typeof d.error === "string" && d.error.trim() ? d.error : textoDeError(fallo);
      if (status === 409 && est === "pide_confirmar") {
        mer.confirma = { cuerpo: cuerpo, texto: texto }; mer.repetir = null; mer.dudoso = false; mer.mensaje = null; return pintar();
      }
      if (status === 409 && est === "cambio") {
        if (merSabido(m)) { st.dato.mercadeo = m; mer.elige = null; quieto(texto); } else dudoso(texto, false);
        return pintar();
      }
      if (status === 0) { dudoso("No se pudo confirmar si quedó anotado (sin respuesta del servidor). Mira cómo quedó antes de repetirlo.", true); return pintar(); }
      if (status >= 500) { dudoso(texto, est === "sin_confirmar"); return pintar(); }
      quieto(texto);
      pintar();
    }
    // «Mirar cómo quedó»: se lee la ficha del servidor y solo se cambia el cuadro Mercadeo (lo escrito en los campos se queda).
    function merMirar() {
      if (st.enviando || !st.dato) return;
      st.enviando = true; mer.enviando = true; pintar();
      api(API + "/" + encodeURIComponent(st.dato.id)).then(function (d) {
        mer.enviando = false; st.enviando = false;
        if (!d || !merSabido(d.mercadeo)) { mer.mensaje = { tipo: "error", texto: "No se pudo saber cómo está: no des por hecho nada." }; return pintar(); }
        st.dato.mercadeo = d.mercadeo; mer.dudoso = false; mer.repetir = null;
        mer.mensaje = { tipo: "aviso", texto: "Así está ahora: " + MER_PERMISO_TEXTO[d.mercadeo.permiso] + "." };
        pintar();
      }, function (err) {
        mer.enviando = false; st.enviando = false;
        mer.mensaje = { tipo: "error", texto: "No se pudo mirar cómo quedó (" + textoDeError(err) + ")." };
        pintar();
      });
    }
    function merAnotar() {
      var e = mer.elige;
      if (!e || st.enviando || !merSabido(st.dato.mercadeo)) return;
      var cuerpo = { valor: e.valor, visto: st.dato.mercadeo.renglon_visto };
      if (e.canal) cuerpo.canal = e.canal;
      if (e.dicho_el) cuerpo.dicho_el = e.dicho_el;
      if (e.nota.trim() !== "") cuerpo.nota = e.nota.trim();
      merEnviar(cuerpo);
    }
    function mercadeo(d) {
      var m = d.mercadeo;
      function fil(k, v, clase) { return h("div", { class: "mer-fila" }, [h("span", { class: "mer-k", texto: k }), h("span", { class: clase || "", texto: v })]); }
      var filas;
      if (m === undefined || m === null) filas = [fil("¿Se le puede escribir?", "Todavía no hay dónde guardar el permiso")];
      else if (!merSabido(m)) filas = [fil("¿Se le puede escribir?", "No se pudo saber cómo está")];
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
      var abajo = [];
      if (m !== undefined && m !== null && !merSabido(m)) abajo.push(h("div", { class: "fila-cab" }, [h("button", { type: "button", class: "btn", disabled: st.enviando, texto: "Mirar de nuevo", onclick: merMirar })]));
      if (mer.enviando) abajo.push(h("p", { class: "mudo", role: "status", texto: "Anotando…" }));
      if (mer.mensaje) abajo.push(h("div", { class: mer.mensaje.tipo === "ok" ? "aviso-ok" : mer.mensaje.tipo === "error" ? "error" : "aviso",
        role: mer.mensaje.tipo === "error" ? "alert" : "status", texto: mer.mensaje.texto }));
      if (mer.dudoso) {
        abajo.push(h("div", { class: "fila-cab" }, [
          mer.repetir ? h("button", { type: "button", class: "btn prim", disabled: st.enviando, texto: "Intentar de nuevo", onclick: function () { merEnviar(mer.repetir); } }) : null,
          h("button", { type: "button", class: "btn", disabled: st.enviando, texto: "Mirar cómo quedó", onclick: merMirar })]));
      } else if (mer.confirma) {
        abajo.push(h("div", { class: "aviso", role: "alert" }, [h("p", { texto: mer.confirma.texto + " ¿Quieres cambiarla de todos modos?" }),
          h("div", { class: "fila-cab" }, [
            h("button", { type: "button", class: "btn prim", disabled: st.enviando, texto: "Sí, cambiarla", onclick: function () { merEnviar(Object.assign({}, mer.confirma.cuerpo, { confirmo: true })); } }),
            h("button", { type: "button", class: "btn", disabled: st.enviando, texto: "No, dejarla como está", onclick: function () { mer.confirma = null; mer.mensaje = { tipo: "aviso", texto: "No se anotó nada: sigue como está." }; pintar(); } })])]));
      } else if (mer.elige) {
        var e = mer.elige, dis = st.enviando;
        var sel = h("select", { "aria-label": "¿Por dónde lo dijo?", disabled: dis }, [h("option", { value: "", texto: "—" })].concat(Object.keys(MER_CANALES).map(function (k) { return h("option", { value: k, texto: MER_CANALES[k] }); })));
        sel.value = e.canal;
        sel.addEventListener("change", function () { e.canal = sel.value; });
        var dia = h("input", { type: "date", "aria-label": "¿Qué día lo dijo?", disabled: dis });
        dia.value = e.dicho_el;
        dia.addEventListener("input", function () { e.dicho_el = dia.value; });
        var nota = h("textarea", { rows: 2, maxlength: MER_NOTA_MAX, "aria-label": "Nota", disabled: dis });
        nota.value = e.nota;
        nota.addEventListener("input", function () { e.nota = nota.value; });
        abajo.push(h("div", { class: "mer-form" }, [
          h("b", { texto: MER_PEDIR_ANOTAR[e.valor] }),
          h("label", { class: "campo" }, [h("span", { texto: "¿Por dónde lo dijo? (opcional)" }), sel]),
          h("label", { class: "campo" }, [h("span", { texto: "¿Qué día lo dijo? (opcional)" }), dia]),
          h("label", { class: "campo ancho" }, [h("span", { texto: "Nota (opcional)" }), nota]),
          h("div", { class: "fila-cab" }, [
            h("button", { type: "button", class: "btn prim", disabled: dis, texto: "Anotar", onclick: merAnotar }),
            h("button", { type: "button", class: "btn", disabled: dis, texto: "Cancelar", onclick: function () { mer.elige = null; mer.mensaje = null; pintar(); } })])]));
      } else if (merSabido(m) && !SOLO_VER) {
        var botones = ["sin_preguntar", "si", "no", "baja"].filter(function (v) { return m.permiso !== v; }).map(function (v) {
          return h("button", { type: "button", class: v === "baja" ? "btn per-mer-baja" : "btn", disabled: st.enviando, texto: MER_PEDIR_ANOTAR[v],
            onclick: function () { mer.elige = { valor: v, canal: "", dicho_el: "", nota: "" }; mer.mensaje = null; pintar(); } });
        });
        if (botones.length) abajo.push(h("div", { class: "fila-cab" }, botones));
      }
      return h("section", { class: "caja" }, [h("h2", { texto: "Mercadeo" })].concat(filas, abajo));
    }
    function pintar() {
      if (nueva) return pintarNueva();
      if (modo === "borrada") return pintarBorrada();
      var d = st.dato;
      var nombre = texto(d.nombre).trim();
      var hay = st.ed !== null;
      refrescarBarra();
      pidenLimpia = [];
      var avisos = [];
      if (!SOLO_VER && !hay && d.edicion && d.edicion.disponible === false && d.edicion.error) avisos.push(h("div", { class: "aviso", texto: d.edicion.error }));
      if (d.actividad_vieja === true) avisos.push(h("div", { class: "aviso", role: "status", texto: AVISO_ACTIVIDAD }));
      if (mensajeHecho) avisos.push(h("div", { class: "aviso-ok", role: "status", texto: mensajeHecho }));
      if (modo === "ficha") avisos = avisos.concat(bannerDeUnion(d));
      if (st.telefono) avisos.push(telefonoPendiente());
      var ocupada = !!((B && B.enviando) || (U && U.enviando));      // borrando o uniendo: no se toca nada más
      var botones = [];                                              // con una caja abierta, ni Borrar, ni Unir, ni Cerrar
      if (modo === "ficha") {
        if (puedeBorrar) botones.push(soloLimpia(h("button", { type: "button", class: "btn peligro", texto: "Borrar", onclick: irBorrar })));
        if (!SOLO_VER) botones.push(soloLimpia(h("button", { type: "button", class: "btn", texto: "Unir con otra…", onclick: irUnir })));
        botones.push(cerrar);
      }
      var izq = [], der = [];
      d.grupos.forEach(function (g) { (g.titulo === "Perfil" ? der : izq).push(grupo(g)); });
      // Lo de cada lado, como la maqueta: Contacto, Proveedor, Actividad a la izquierda; Perfil y Mercadeo a la derecha.
      var peso = { "Contacto": 0, "Proveedor": 1 };
      izq.sort(function (a, b) { var ta = a.querySelector("h2").textContent, tb = b.querySelector("h2").textContent; return (peso[ta] != null ? peso[ta] : 2) - (peso[tb] != null ? peso[tb] : 2); });
      der.push(mercadeo(d));
      document.title = (nombre || "Ficha") + " · Personas";
      raiz.replaceChildren.apply(raiz, [
        h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }),
        h("div", { class: "fila-cab cab" }, [nombre ? h("h1", { texto: nombre }) : h("h1", { class: "vacio", texto: "(sin nombre)" }), estado, btnDeshacer, btnGuardar].concat(botones))
      ].concat(avisos, modo === "borrar" || modo === "noSeBorra" ? [cajaBorrar()] : modo === "unir" ? [cajaUnir()] : [],
        [h("div", { class: "cols2" }, [h("div", { class: "col" }, izq), h("div", { class: "col" }, der)])]));
      if (modo === "unir" && !U.otra) pintarResultados();
      if (ocupada) raiz.querySelectorAll(".cols2 button").forEach(function (b) { b.disabled = true; });
    }

    /* ── Nueva persona: la ficha vacía (`GET /ui/api/portal-personas/nueva`) y «Crear» (`POST /ui/api/portal-personas`, con `cambios` y
       `clave_envio`). Sin Mercadeo ni Actividad. Lo que dice el servidor (avisos de la puerta, ya creada) sale tal cual. ── */
    // El texto de un fallo al crear. Un 502 `sin_confirmar` no dice «abre la ficha» (la ficha no existe todavía): dice que busquen a la persona.
    function textoDeCrear(err) {
      var d = (err && err.data) || {};
      var propio = typeof d.error === "string" && d.error.trim() ? d.error.trim() + " " : "";
      if (d.sin_confirmar === true) return propio + "No se pudo confirmar si quedó creada. Busca a la persona por su nombre antes de repetirlo.";
      // Sin respuesta (o un fallo del servidor sin frase): no se sabe si se creó.
      if (!propio && err && (!err.status || err.status >= 500)) return "No se pudo confirmar si quedó creada: el servidor no contestó. No toques «Crear» otra vez todavía: abre la lista de Personas en otra pestaña y busca a la persona por su nombre. Créala solo si no aparece.";
      return propio || textoDeFallo(err);
    }
    function avisosDe(r) {
      return (Array.isArray(r && r.avisos) ? r.avisos : []).map(function (a) { return a && a.texto; }).filter(function (x) { return typeof x === "string" && x; }).join(" ");
    }
    function pintarNueva() {
      var d = st.dato || { grupos: [] };
      document.title = "Nueva persona · Personas";
      refrescarBarra();                                      // el estado y Crear/Deshacer dependen de lo escrito (o de si ya se creó)
      var izq = [], der = [];
      // Sin Actividad (la llena el sistema) ni Mercadeo: la ficha nueva solo tiene lo que se escribe.
      (d.grupos || []).filter(function (g) { return g.titulo !== "Actividad (lo llena el sistema)"; }).forEach(function (g) { (g.titulo === "Perfil" ? der : izq).push(grupo(g)); });
      var peso = { "Contacto": 0, "Proveedor": 1 };
      izq.sort(function (a, b) { var ta = a.querySelector("h2").textContent, tb = b.querySelector("h2").textContent; return (peso[ta] != null ? peso[ta] : 2) - (peso[tb] != null ? peso[tb] : 2); });
      var nodos = [h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }),
        h("div", { class: "fila-cab" }, [h("h1", { texto: "Nueva persona" }), estado, btnDeshacer, btnGuardar, cerrar])];
      if (st.creada) {
        nodos.push(h("div", { class: "aviso-ok", role: "status", texto: st.creada.texto }));
        nodos.push(h("div", { class: "fila-cab" }, [h("a", { class: "btn prim", href: "/personas/" + encodeURIComponent(st.creada.id), texto: "Abrir la ficha" }),
          h("a", { class: "btn", href: "/personas", texto: "Volver a la lista" })]));
      }
      nodos.push(h("div", { class: "cols2" }, [h("div", { class: "col" }, izq), h("div", { class: "col" }, der)]));
      raiz.replaceChildren.apply(raiz, nodos);
    }
    async function crear() {
      var ed = st.ed;
      if (!ed || st.enviando || st.creada) return;
      var cambios = {};
      Object.keys(ed.actual).forEach(function (k) { if (ed.actual[k].trim() !== "") cambios[k] = ed.actual[k]; });
      if (!(cambios.nombre || "").trim()) { st.mensaje = { tipo: "error", texto: "Ponle al menos el nombre." }; return pintar(); }
      st.enviando = true; st.mensaje = null; pintar();
      var r = null, fallo = null;
      try { r = await api(API, { method: "POST", body: JSON.stringify({ cambios: cambios, clave_envio: ed.envio }) }); }
      catch (err) { fallo = err; }
      st.enviando = false;
      if (!fallo && r && r.estado === "creada" && Number.isInteger(r.id)) {
        var puerta = avisosDe(r);
        st.creada = { id: r.id, texto: (r.ya_creada ? "Creada (ya estaba creada: no se creó otra vez)." : "Creada. Ya sale en la lista.") + (puerta ? " " + puerta : "") };
        st.ed = null;
        if (r.ficha && Array.isArray(r.ficha.grupos)) st.dato = r.ficha;
        return pintar();
      }
      st.mensaje = { tipo: "error", texto: fallo ? textoDeCrear(fallo) : "La respuesta del servidor no confirma que se creó. Busca a la persona por su nombre antes de repetirlo." };
      pintar();
    }

    function guardar() {
      if (nueva) return crear();
      var ed = st.ed;
      if (!ed || st.enviando) return;
      var claves = cambiados();
      if (!claves.length) return;
      var cambios = {}, base = {};
      claves.forEach(function (k) { cambios[k] = ed.actual[k]; base[k] = ed.base[k]; });
      mandarCambios(claves, cambios, base, null);
    }
    // Un envío de cambios. Si el servidor pide confirmar el cambio de teléfono (409), no guarda nada: la página muestra la pregunta con
    // sus dos botones (no la ventana del navegador) y «Sí» repite el envío con esa confirmación exacta.
    function mandarCambios(claves, cambios, base, confirmo) {
      var ed = st.ed;
      st.enviando = true; st.mensaje = null; st.telefono = null; pintar();
      api(API + "/" + encodeURIComponent(st.dato.id) + "/editar", { method: "POST",
        body: JSON.stringify(Object.assign({ id: st.dato.id, cambios: cambios, base: base, clave_envio: ed.envio }, confirmo ? { confirmo_telefono: confirmo } : {})) }).then(function (r) {
        resultadoGuardar(claves, r, null);
      }, function (err) {
        var d = (err && err.data) || {};
        if (!confirmo && err && err.status === 409 && d.motivo === "confirmar_cambio_telefono") {
          st.enviando = false;
          st.telefono = { texto: cambioDeTelefono(d), claves: claves, cambios: cambios, base: base, de: d.de, a: d.a };
          return pintar();
        }
        resultadoGuardar(claves, null, err);
      });
    }
    // La pregunta del cambio de teléfono: «Sí» manda el mismo cambio con su confirmación; «No» no guarda nada.
    function telefonoPendiente() {
      var t = st.telefono;
      return h("div", { class: "aviso", role: "alert" }, t.texto.split("\n").map(function (l) { return h("p", { texto: l }); }).concat([
        h("div", { class: "fila-cab" }, [
          h("button", { type: "button", class: "btn prim", disabled: st.enviando, texto: "Sí, cambiarlo", onclick: function () {
            var x = st.telefono; st.telefono = null; mandarCambios(x.claves, x.cambios, x.base, { de: x.de, a: x.a }); } }),
          h("button", { type: "button", class: "btn", disabled: st.enviando, texto: "No, dejarlo como está", onclick: function () {
            st.telefono = null; st.mensaje = { tipo: "aviso", texto: "No se guardó nada: no confirmaste el cambio de teléfono." }; pintar(); } })])]));
    }
    function resultadoGuardar(claves, r, fallo) {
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

    /* ── Pieza 2: unir, borrar y devolver. Las mismas rutas del portal, detrás de la cookie. Lo que puede o no puede lo dice el
       servidor; `borrar_fichas` solo esconde o muestra el botón (y el servidor vuelve a decidir en cada pedido). ── */
    var modo = "ficha";            // "ficha" | "unir" | "borrar" | "noSeBorra" | "borrada"
    var mensajeHecho = "";         // aviso de la ficha tras unir, terminar, deshacer o devolver (viene en ?hecho=)
    var puedeBorrar = false;
    var etiquetas = {};            // columna -> etiqueta, de los grupos de la ficha
    var U = null, B = null;        // el paso de unir y el de borrar
    var preguntaDeshacer = false;  // «¿Deshacer la unión?»: como la pantalla de hoy, se pregunta antes de escribir
    var errorUnion = "";           // lo que no salió al terminar o deshacer, dentro de su caja
    var HECHOS = { unir: "Unidas: quedó una sola ficha.", continuar: "Unión terminada: quedó una sola ficha.",
                   deshacer: "Unión deshecha: cada ficha volvió a estar sola.", devolver: "Devuelta. Vuelve a salir en la lista, con su mismo número de ficha." };
    var hecho = new URLSearchParams(location.search).get("hecho");
    if (!SOLO_VER && hecho && Object.prototype.hasOwnProperty.call(HECHOS, hecho)) mensajeHecho = HECHOS[hecho] + notaSinSesion(Number(new URLSearchParams(location.search).get("sinsesion"))) + (hecho === "deshacer" ? sacarNota() : "");
    api("/ui/api/yo").then(function (r) {
      puedeBorrar = !!(r && Array.isArray(r.permisos) && r.permisos.indexOf("borrar_fichas") !== -1);
      if (st.dato && modo === "ficha") pintar();
    }, function () { puedeBorrar = false; });

    function etiquetar(d) {
      (d.grupos || []).forEach(function (g) { (g.campos || []).forEach(function (c) { if (c && c.llave) etiquetas[c.llave] = c.etiqueta; }); });
    }
    // Las casillas que la ficha no enseña (sin etiqueta en sus grupos). Lo que no esté en ninguna de las dos sale como «Otro dato»:
    // el nombre de una columna nunca se le enseña a nadie.
    var ETIQUETAS_SIN_GRUPO = { telefonos: "Teléfono", correos: "Email", bsuid: "ID de WhatsApp", igsid: "ID de Instagram", caras: "Reconocimiento de cara" };
    function etiquetaDe(casilla) { return ETIQUETAS_SIN_GRUPO[casilla] || etiquetas[casilla] || "Otro dato"; }
    function volverFicha() { modo = "ficha"; mensajeHecho = ""; pintar(); }
    function nombreDe(d) { return texto(d && d.nombre).trim() || "(sin nombre)"; }

    // Las razones de no borrar: las mismas frases de hoy (`PER_BORR_FRASES` de la App). Las que se arreglan uniendo: 1, 2 y 6.
    var BORR_FRASES = {
      credito_a_favor: "Tiene plata a su favor (crédito). No se borra mientras tenga saldo.",
      reserva_por_venir: "Tiene una reserva por venir. No se borra hasta que esa reserva pase o se cancele.",
      envio_por_salir: "Tiene un mensaje de promoción por salir. Hay que esperar a que salga o se cancele.",
      no_escribir: "Pidió que no le escribamos (o está dada de baja). No se borra desde aquí.",
      permiso_no_se_supo: "No se sabe si pidió que no le escribamos. No se borra hasta saberlo.",
      ficha_ya_fuera: "Esta ficha ya se unió a otra o ya fue borrada. No se borra desde aquí.",
      union_abierta: "Tiene una unión sin terminar. Primero hay que terminarla o deshacerla.",
      no_se_pudo_medir: "No se pudo medir todo lo que tiene esta persona. Por seguridad no se borra: inténtalo otra vez."
    };
    var PARADA_GENERAL = "No se pudo completar. No la des por hecha: abre la ficha y mira cómo quedó.";

    // La unión dicha en la ficha, en su caja: lo que hay, sus botones y, antes de deshacer, la pregunta.
    function cajaUnida(nodos) { return [h("section", { class: "caja paso caja-unida", role: "group", "aria-label": "Unión de la ficha" }, nodos)]; }
    function bannerDeUnion(d) {
      var u = d.union;
      if (!u || typeof u !== "object") return [];
      var yo = d.id, otra = u.queda === yo ? u.sobra : u.queda;
      var ruta = API + "/" + encodeURIComponent(yo);
      var error = errorUnion ? h("div", { class: "error", role: "alert", texto: errorUnion }) : null;
      function deshacer() { preguntaDeshacer = true; errorUnion = ""; pintar(); }
      if (preguntaDeshacer) {
        var aMedias = u.estado === "en_curso";
        // «Esta» es la que quedó solo si se mira desde ella: una unión a medias también se ve desde la otra.
        var credito = !aMedias && u.queda === yo ? "Cada ficha vuelve con su crédito. Si esta gastó más de lo suyo, esa parte se descuenta de la otra." : CREDITO_AL_DESHACER;
        var frasePreg = aMedias
          ? [h("b", { texto: "¿Deshacer la unión que quedó a medias?" }), " Las dos fichas vuelven a como estaban antes de empezar a unirlas. Lo que se haya escrito en esta ficha después se queda como está."]
          : [h("b", { texto: "¿Deshacer la unión?" }), " La otra ficha vuelve con sus teléfonos, correos, sesiones y asistencias de antes. Lo que se escribió después en esta se queda aquí."];
        return cajaUnida([h("p", {}, frasePreg), h("p", { texto: credito }), error,
          h("div", { class: "bot" }, [
            h("button", { type: "button", class: "btn prim", disabled: st.enviando, texto: st.enviando ? "Deshaciendo…" : "Sí, deshacer la unión", onclick: function () { accion(ruta + "/unir/deshacer", { union: u.id, sobra: u.sobra }, "deshacer", yo); } }),
            h("button", { type: "button", class: "btn", disabled: st.enviando, texto: "Cancelar", onclick: function () { preguntaDeshacer = false; errorUnion = ""; pintar(); } })])]);
      }
      var frase = u.estado === "en_curso" ? "La unión con la ficha " + otra + " quedó a medias."
        : u.estado === "unida" ? "Está unida con la ficha " + otra + "."
        : u.estado === "deshaciendo" ? "Se está deshaciendo la unión con la ficha " + otra + "." : "";
      if (!frase) return [];
      // «Solo ver»: lo mismo que se ve, sin botones ni la orden de hacer algo.
      if (SOLO_VER) return cajaUnida([h("span", { role: "status", texto: frase })]);
      var botones = [];
      if (u.estado === "en_curso") {
        frase += " Termínala o deshazla.";
        botones.push(soloLimpia(h("button", { type: "button", class: "btn prim", texto: st.enviando ? "Terminando…" : "Terminar la unión",
          onclick: function () { accion(ruta + "/unir/continuar", {}, "continuar", yo); } })));
      }
      if (u.estado === "deshaciendo") frase += " Repite «Deshacer la unión» para terminarla.";
      botones.push(soloLimpia(h("button", { type: "button", class: "btn", texto: "Deshacer la unión", onclick: deshacer })));
      return cajaUnida([h("div", { class: "bot" }, [h("span", { class: "frase", role: "status", texto: frase })].concat(botones)), error]);
    }

    // Una acción de unir/terminar/deshacer. Si sale bien, la ficha se vuelve a abrir (releída) con el aviso; si no, el error queda aquí.
    function accion(ruta, cuerpo, hecho_, destino) {
      if (st.enviando) return;
      st.enviando = true; st.uniendo = true; st.mensaje = null; errorUnion = ""; pintar();
      api(ruta, { method: "POST", body: JSON.stringify(cuerpo) }).then(function (r) {
        if (!r || r.ok !== true) { st.enviando = false; st.uniendo = false; errorUnion = "La respuesta del servidor no confirma que se hizo. Abre la ficha y mira cómo quedó."; return pintar(); }
        if (hecho_ === "deshacer") guardarNota(notaCredito(r));
        location.replace("/personas/" + encodeURIComponent(destino) + "?hecho=" + hecho_ + colaSinSesion(r));
      }, function (err) {
        st.enviando = false; st.uniendo = false; errorUnion = textoDeEscritura(err); pintar();
      });
    }

    function irUnir() {
      etiquetar(st.dato);
      U = { buscar: "", filas: null, errorBusqueda: "", otra: null, rev: null, revisando: false, errorRev: "", elige: {}, contactos: {}, clave: null, enviando: false, errorEnvio: "", espera: null, resEl: null, aviso: null };
      B = null; modo = "unir"; mensajeHecho = ""; pintar();
    }
    function girando(t) { return h("span", { class: "girando", role: "status" }, [h("span", { class: "gira" }), t]); }
    function cajaUnir() {
      function caja(nodos) { return h("section", { class: "caja paso caja-unir", role: "group", "aria-label": "Unir con otra ficha" }, [h("h2", { texto: "Unir con otra ficha" })].concat(nodos)); }
      function cancelar() { return h("button", { type: "button", class: "btn", disabled: U.enviando, texto: "Cancelar", onclick: volverFicha }); }
      if (!U.otra) {
        var entrada = h("input", { type: "search", class: "ent", "aria-label": "Buscar la otra ficha", placeholder: "Nombre, teléfono o correo", value: U.buscar });
        entrada.addEventListener("input", function () {
          clearTimeout(U.espera);
          U.espera = setTimeout(function () { U.buscar = entrada.value; buscarOtras(); }, 300);
        });
        U.resEl = h("div", { class: "otras", "aria-live": "polite" });
        return caja([h("span", { class: "mudo chico", texto: "Para cuando dos fichas son la misma persona." }), entrada, U.resEl,
          h("div", { class: "bot" }, [cancelar()])]);
      }
      var cuerpo = [h("div", {}, ["La otra: ", h("b", { texto: U.otra.nombre || "(sin nombre)" }), h("span", { class: "mudo", texto: " · " + (U.otra.t || "ficha " + U.otra.Id) }), " ",
        h("button", { type: "button", class: "enlace", disabled: U.enviando, texto: "Cambiar", onclick: function () { U.otra = null; U.rev = null; U.errorRev = ""; pintar(); } })])];
      if (U.revisando) cuerpo.push(girando("Revisando…"));
      else if (U.errorRev) cuerpo.push(h("div", { class: "error", role: "alert", texto: U.errorRev }));
      else if (U.rev) cuerpo = cuerpo.concat(vistaRevision(U.rev));
      if (!U.rev || !U.rev.unible) cuerpo.push(h("div", { class: "bot" }, [
        U.errorRev ? h("button", { type: "button", class: "btn prim", texto: "Volver a intentar", onclick: function () { elegirOtra({ Id: U.otra.Id, nombre: U.otra.nombre }, U.otra.t); } }) : null, cancelar()]));
      return caja(cuerpo);
    }
    function datosDeFila(f) {
      var v = f.Visitas;
      return [texto(f.telefono).trim() || "sin teléfono", v == null || v === "" ? "" : cuentaDe(Number(v), "visita", "visitas"), texto(f.email).trim(), "ficha " + f.Id]
        .filter(function (x) { return x !== ""; }).join(" · ");
    }
    function pintarResultados() {
      var el = U.resEl;
      if (!el || modo !== "unir") return;
      var q = U.buscar.trim(), nodos = [];
      if (!q) { /* sin nada escrito, nada que enseñar */ }
      else if (U.errorBusqueda) nodos.push(h("div", { class: "error", role: "alert", texto: "No se pudo buscar (" + U.errorBusqueda + ")." }));
      else if (U.filas === null) nodos.push(h("p", { class: "mudo chico", texto: "Buscando…" }));
      else if (!U.filas.length) nodos.push(h("p", { class: "mudo chico", texto: "Nadie con «" + q + "»." }));
      else U.filas.forEach(function (f) {
        var t = datosDeFila(f);
        nodos.push(h("button", { type: "button", class: "otra", onclick: function () { elegirOtra(f, t); } }, [
          h("span", { class: "quien" }, [h("b", { texto: texto(f.nombre).trim() || "(sin nombre)" }), h("span", { class: "mudo", texto: t })]),
          h("span", { class: "mudo", "aria-hidden": "true", texto: "›" })]));
      });
      el.replaceChildren.apply(el, nodos);
    }
    function buscarOtras() {
      if (modo !== "unir") return;
      var q = U.buscar.trim();
      if (!q) { U.filas = null; U.errorBusqueda = ""; return pintarResultados(); }
      U.filas = null; U.errorBusqueda = ""; pintarResultados();
      var buscado = q;
      api(API + "?q=" + encodeURIComponent(buscado) + "&orden=asc&col=nombre&desde=0&limite=20").then(function (r) {
        if (modo !== "unir" || U.buscar.trim() !== buscado) return;
        U.filas = (r && Array.isArray(r.filas) ? r.filas : []).filter(function (f) { return f.Id !== st.dato.id; });
        pintarResultados();
      }, function (err) {
        if (modo !== "unir" || U.buscar.trim() !== buscado) return;
        U.filas = []; U.errorBusqueda = textoDeError(err); pintarResultados();
      });
    }
    // Revisar no escribe: si el servidor no contesta, «No se cambió nada» es cierto.
    function textoDeRevisar(err, frase) { return !err.status || err.status >= 500 ? frase + " No se cambió nada." : textoDeFallo(err); }
    function elegirOtra(f, t) {
      U.otra = { Id: f.Id, nombre: texto(f.nombre).trim(), t: t || "" }; U.rev = null; U.errorRev = ""; U.elige = {}; U.contactos = {}; U.clave = null;
      U.revisando = true; U.errorEnvio = "";
      pintar();
      api(API + "/" + encodeURIComponent(st.dato.id) + "/unir/revisar?otra=" + encodeURIComponent(f.Id)).then(function (r) {
        if (modo !== "unir" || !U.otra || U.otra.Id !== f.Id) return;
        U.revisando = false;
        // Con motivos (no se puede unir) el servidor no manda `casillas`: basta con `unible`.
        if (!r || typeof r.unible !== "boolean") { U.errorRev = "La respuesta del servidor no se entendió."; return pintar(); }
        U.rev = r;
        // El nombre de la otra ficha sale de la revisión (desde «Por resolver» se llega con solo su número).
        var otraR = [r.queda, r.sobra].filter(function (x) { return x && x.id !== st.dato.id; })[0];
        if (otraR) U.otra.nombre = texto(otraR.nombre).trim();
        pintar();
      }, function (err) {
        if (modo !== "unir" || !U.otra || U.otra.Id !== f.Id) return;
        U.revisando = false; U.errorRev = textoDeRevisar(err, "No se pudieron revisar las fichas."); pintar();
      });
    }
    function esContacto(c) { return c.clase === "telefonos" || c.clase === "correos"; }
    function pendientesDeUnir(r) {
      return r.casillas.filter(function (c) { return c.estado === "choque"; }).filter(function (c) {
        if (esContacto(c)) return (U.contactos[c.casilla] || []).length !== (c.cabe || 0);
        return !(U.elige[c.casilla] != null);
      }).map(function (c) { return c.casilla; });
    }
    // Una casilla que «se suma»: ¿trae algo? Las que están vacías en las dos no se nombran.
    function sumaAlgo(c) {
      if (c.por_que === "vacias") return false;
      if (c.clase === "caras") return c.caras_que_quedan > 0;
      if (c.clase === "lista") return texto(c.resultado) !== "";
      if (esContacto(c)) return Object.keys(c.resultado || {}).some(function (k) { return texto(c.resultado[k]) !== ""; });
      return true;
    }
    function vistaRevision(r) {
      var nodos = [];
      if (!r.unible) {
        var frases = [];
        (r.motivos || []).forEach(function (m) {
          var f = m.motivo === "casilla_sin_clasificar" || m.motivo === "casilla_ausente" ? "Hay datos en las fichas que el programa todavía no sabe unir." : texto(m.texto);
          if (f && frases.indexOf(f) === -1) frases.push(f);
        });
        nodos.push(h("div", { class: "aviso", role: "status" }, [h("p", { texto: "Estas dos fichas no se pueden unir." })].concat(frases.map(function (f) { return h("p", { texto: f }); }))));
        return nodos;
      }
      var quedaEsEsta = r.queda.id === st.dato.id;
      var choques = r.casillas.filter(function (c) { return c.estado === "choque"; });
      // El nombre solo se anuncia si no está en juego y no es igual al de la otra: si no, se dice el número de la que queda.
      var nombreEnJuego = choques.some(function (c) { return c.casilla === "nombre"; });
      var quedaNombre = texto(r.queda.nombre).trim(), sobraNombre = texto(r.sobra.nombre).trim();
      var cual = !nombreEnJuego && quedaNombre && quedaNombre !== sobraNombre ? "«" + quedaNombre + "»" : "la " + r.queda.id;
      var frase = "Queda una sola ficha, " + cual + ", con las sesiones, asistencias y pagos de las dos.";
      if (r.credito) frase += " " + avisoDeUnirCredito(r.credito.junto, quedaEsEsta ? r.credito.queda : r.credito.sobra, quedaEsEsta ? r.credito.sobra : r.credito.queda);
      nodos.push(h("p", { texto: frase }));
      function deQuien(de) { return (de === "queda") === quedaEsEsta ? "de esta" : "de la otra"; }
      function opcion(rol, puesta, principal, detalle, alTocar) {
        return h("button", { type: "button", role: rol, "aria-checked": puesta ? "true" : "false", disabled: U.enviando, onclick: alTocar },
          [principal, detalle ? h("small", { texto: detalle }) : null]);
      }
      if (choques.length) {
        nodos.push(h("b", { texto: "¿Qué se queda en lo que no coincide?" }));
        choques.forEach(function (c) {
          var nombreCasilla = etiquetaDe(c.casilla), ops;
          if (esContacto(c)) {
            var marcados = U.contactos[c.casilla] || (U.contactos[c.casilla] = []);
            ops = c.opciones.map(function (o, i) {
              var de = (o.de || []).length > 1 ? "de las dos" : deQuien((o.de || [])[0]);
              return opcion("checkbox", marcados.indexOf(i) !== -1, texto(o.valor), de, function () {
                var k = marcados.indexOf(i);
                if (k !== -1) marcados.splice(k, 1); else if (marcados.length < c.cabe) marcados.push(i);
                U.clave = null; pintar();
              });
            });
            nombreCasilla += " (escoge " + c.cabe + ")";
          } else {
            ops = c.opciones.map(function (o) {
              var valor = o.valor != null ? texto(o.valor) : "";
              var principal = valor, detalle = "";
              if (o.de === "queda" || o.de === "sobra") {
                detalle = deQuien(o.de);
                if (!valor) { principal = "Lo " + detalle; detalle = ""; }      // un dato que no se enseña (un ID)
              } else if (o.id === "sumar") { principal = "Sumar los dos"; detalle = valor; }
              else { principal = "Juntar los dos"; detalle = "uno debajo del otro"; }
              return opcion("radio", U.elige[c.casilla] === o.id, principal, detalle, function () { U.elige[c.casilla] = o.id; U.clave = null; pintar(); });
            });
          }
          nodos.push(h("div", { class: "cho", role: esContacto(c) ? "group" : "radiogroup", "aria-label": nombreCasilla }, [h("span", { class: "lbl", texto: nombreCasilla }), h("div", { class: "ops" }, ops)]));
        });
      }
      var sumas = r.casillas.filter(function (c) { return c.estado === "suma" && sumaAlgo(c); }).map(function (c) { return etiquetaDe(c.casilla); });
      if (sumas.length) nodos.push(h("p", { class: "mudo chico", texto: "Se suma solo: " + (sumas.length > 1 ? sumas.slice(0, -1).join(", ") + " y " + sumas[sumas.length - 1] : sumas[0]) + "." }));
      if (r.nota_actividad && choques.some(function (c) { return c.casilla === "Visitas" || c.casilla === "Ultima_visita"; })) nodos.push(h("p", { class: "mudo chico", texto: r.nota_actividad }));
      if (U.errorEnvio) nodos.push(h("div", { class: "error", role: "alert", texto: U.errorEnvio }));
      var faltan = pendientesDeUnir(r);
      nodos.push(h("div", { class: "bot" }, [
        h("button", { type: "button", class: "btn prim", disabled: faltan.length > 0 || U.enviando, texto: U.enviando ? "Uniendo…" : "Sí, son la misma persona", onclick: function () { confirmarUnir(r); } }),
        h("button", { type: "button", class: "btn", disabled: U.enviando, texto: "Cancelar", onclick: volverFicha }),
        faltan.length ? h("span", { class: "mudo chico", texto: "Falta escoger: " + faltan.map(etiquetaDe).join(", ") + "." }) : null]));
      return nodos;
    }
    function confirmarUnir(r) {
      if (U.enviando || pendientesDeUnir(r).length) return;
      var resol = {};
      r.casillas.forEach(function (c) {
        if (c.estado !== "choque") return;
        resol[c.casilla] = esContacto(c) ? (U.contactos[c.casilla] || []).map(function (i) { return c.opciones[i].valor; }) : U.elige[c.casilla];
      });
      U.clave = U.clave || claveNueva();
      U.enviando = true; U.errorEnvio = ""; pintar();
      api(API + "/" + encodeURIComponent(st.dato.id) + "/unir", { method: "POST",
        body: JSON.stringify(Object.assign({ otra: U.otra.Id, queda: r.queda.id, resoluciones: resol, clave: U.clave }, U.aviso ? { aviso: U.aviso } : {})) }).then(function (res) {
        if (!res || res.estado !== "unida") { U.enviando = false; U.errorEnvio = "La respuesta del servidor no confirma que se unió. Abre la ficha y mira cómo quedó antes de repetirlo."; return pintar(); }
        location.replace("/personas/" + encodeURIComponent(r.queda.id) + "?hecho=unir" + colaSinSesion(res));
      }, function (err) {
        U.enviando = false; U.errorEnvio = textoDeEscritura(err); pintar();
      });
    }

    // La caja de «Borrar», dentro de la ficha: revisando, la pregunta (sin paradas), las razones (con paradas), borrando o un error.
    function cajaBorrar() {
      var nombre = B ? B.nombre : nombreDe(st.dato), nodos = [];
      function cerrarCaja(texto_) { return h("button", { type: "button", class: "btn", disabled: B.enviando, texto: texto_, onclick: volverFicha }); }
      if (modo === "noSeBorra") {
        var paradas = (B && B.rev && B.rev.paradas) || [];
        nodos.push(h("p", {}, [h("b", { texto: "Todavía no se puede borrar a «" + nombre + "»." })]));
        nodos.push(h("ul", { class: "razones" }, paradas.map(function (p) { return h("li", { texto: BORR_FRASES[p.motivo] || PARADA_GENERAL }); })));
        nodos.push(h("div", { class: "bot" }, [cerrarCaja("Entendido")]));
      } else {
        if (B.cargando) nodos.push(girando("Revisando…"));
        else if (B.rev && B.rev.puede) {
          var cu = B.rev.cuelga || {};
          var tiene = [cuentaDe(cu.visitas, "visita", "visitas"), cuentaDe(cu.reservas, "reserva", "reservas"), cuentaDe(cu.pagos, "pago", "pagos"), cuentaDe(cu.mensajes, "mensaje", "mensajes")];
          nodos.push(h("p", {}, [h("b", { texto: "¿Borrar a «" + nombre + "»?" }),
            " Va a desaparecer de la lista y de todos lados. Queda guardada y la puedes devolver. Sus sesiones y pagos viejos siguen como están."]));
          nodos.push(h("p", { class: "mudo", texto: "Tiene " + tiene.slice(0, 3).join(", ") + " y " + tiene[3] + "." }));
        }
        if (B.error) nodos.push(h("div", { class: "error", role: "alert", texto: B.error }));
        var botones = [];
        if (B.error && !B.rev && !B.cargando) botones.push(h("button", { type: "button", class: "btn prim", texto: "Volver a intentar", onclick: irBorrar }));
        if (B.rev && B.rev.puede) botones.push(h("button", { type: "button", class: "btn prim rojo", disabled: B.enviando, texto: B.enviando ? "Borrando…" : B.error && B.puedeReintentar ? "Volver a intentar" : "Sí, borrar", onclick: confirmarBorrar }));
        // «No, dejarla» solo mientras se sabe que sigue ahí.
        botones.push(cerrarCaja(!B.rev || !B.rev.puede ? "Cancelar" : B.dudoso ? "Cerrar" : "No, dejarla"));
        nodos.push(h("div", { class: "bot" }, botones));
      }
      return h("section", { class: "caja paso caja-borrar", role: "group", "aria-label": "Borrar la ficha" }, nodos);
    }
    // Ya borrada: la ficha no se muestra más; queda lo que pasó, con «Deshacer».
    function pintarBorrada() {
      var id = st.dato.id, nombre = B.nombre, nodos = [];
      if (B.devuelta) {
        nodos.push(h("span", { role: "status", texto: "Devuelta «" + nombre + "». Vuelve a salir en la lista, con su mismo número de ficha." }));
        nodos.push(h("div", { class: "bot" }, [h("a", { class: "btn prim", href: "/personas/" + encodeURIComponent(id), texto: "Abrir la ficha" }),
          h("a", { class: "btn", href: "/personas", texto: "Volver a la lista" })]));
      } else {
        nodos.push(h("span", { role: "status", texto: "«" + nombre + "» ya no sale en la lista." }));
        if (B.error) nodos.push(h("div", { class: "error", role: "alert", texto: B.error }));
        nodos.push(h("div", { class: "bot" }, [
          h("button", { type: "button", class: "btn prim", disabled: B.enviando, texto: B.enviando ? "Devolviendo…" : "Deshacer", onclick: devolverBorrado }),
          h("a", { class: "btn", href: "/personas", texto: "Volver a la lista" })]));
      }
      raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("section", { class: "caja paso" }, nodos));
    }
    function irBorrar() {
      B = { rev: null, cargando: true, error: "", clave: claveNueva(), enviando: false, borrada: false, devuelta: false, nombre: nombreDe(st.dato), puedeReintentar: false, dudoso: false };
      U = null;
      modo = "borrar"; mensajeHecho = ""; pintar();
      var esta = B;
      api(API + "/" + encodeURIComponent(st.dato.id) + "/borrar/revisar").then(function (r) {
        if (B !== esta || modo !== "borrar") return;            // ya se cerró la caja
        B.cargando = false;
        if (!r || typeof r.puede !== "boolean" || !Array.isArray(r.paradas)) { B.error = "La respuesta del servidor no se entendió."; return pintar(); }
        B.rev = r;
        modo = r.puede ? "borrar" : "noSeBorra";
        pintar();
      }, function (err) { if (B !== esta || modo !== "borrar") return; B.cargando = false; B.error = textoDeRevisar(err, "No se pudo revisar la ficha."); pintar(); });
    }
    function confirmarBorrar() {
      if (B.enviando) return;
      B.enviando = true; B.error = ""; B.puedeReintentar = false; pintar();
      // «Volver a intentar» repite el borrado con la MISMA clave: el servidor no lo hace dos veces.
      api(API + "/" + encodeURIComponent(st.dato.id) + "/borrar", { method: "POST", body: JSON.stringify({ clave: B.clave }) }).then(function (r) {
        B.enviando = false;
        if (r && r.estado === "quitada") { B.borrada = true; modo = "borrada"; return pintar(); }
        B.error = "La respuesta del servidor no confirma que se borró. Abre la ficha y mira cómo quedó antes de repetirlo.";
        B.puedeReintentar = true; B.dudoso = true;
        pintar();
      }, function (err) {
        B.enviando = false;
        var d = (err && err.data) || {};
        if (err && err.status === 409 && Array.isArray(d.paradas)) { B.rev = { puede: false, paradas: d.paradas, cuelga: B.rev && B.rev.cuelga }; modo = "noSeBorra"; return pintar(); }
        B.error = textoDeEscritura(err); B.puedeReintentar = err.status === 0 || d.puede_repetir === true; B.dudoso = B.dudoso || quedaEnDuda(err); pintar();
      });
    }
    function devolverBorrado() {
      if (B.enviando) return;
      B.enviando = true; B.error = ""; pintar();
      api(API + "/" + encodeURIComponent(st.dato.id) + "/devolver", { method: "POST", body: "{}" }).then(function (r) {
        B.enviando = false;
        if (r && r.estado === "devuelta") { B.devuelta = true; return pintar(); }
        B.error = "La respuesta del servidor no confirma que se devolvió. Abre la ficha y mira cómo quedó.";
        pintar();
      }, function (err) { B.enviando = false; B.error = textoDeEscritura(err); pintar(); });
    }

    // Las vistas de borrar (la ficha misma sigue en `pintar`).
    function claveNueva() { return "p" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12); }

    window.addEventListener("beforeunload", function (e) { if (cambiados().length || st.enviando || (mer.elige && (mer.elige.nota || mer.elige.canal || mer.elige.dicho_el))) { e.preventDefault(); e.returnValue = ""; } });
    cerrar.addEventListener("click", function (e) { if (cambiados().length && !window.confirm("Hay cambios sin guardar en esta ficha. ¿Descartarlos?")) e.preventDefault(); });
    document.querySelectorAll("a[href]").forEach(function (a) { if (a !== cerrar) a.addEventListener("click", function (e) { if (cambiados().length && !window.confirm("Hay cambios sin guardar en esta ficha. ¿Descartarlos?")) e.preventDefault(); }); });

    function cargarFicha() {
      preguntaDeshacer = false;
      api(API + "/" + (nueva ? "nueva" : encodeURIComponent(id))).then(function (d) {
        if (!d || !Array.isArray(d.grupos)) throw Object.assign(new Error("ilegible"), { status: 200, data: { error: "la respuesta del servidor no se entendió" } });
        st.dato = d; st.ed = edDesde(d); pintar();
        var qp = new URLSearchParams(location.search);
        if (!nueva && !SOLO_VER && qp.has("unir")) {                 // desde «Por resolver»: la unión empezada con la otra ficha y el aviso
          irUnir();
          if (/^\d{1,9}$/.test(qp.get("unir"))) elegirOtra({ Id: Number(qp.get("unir")), nombre: "" });
          if (qp.get("aviso")) U.aviso = qp.get("aviso");
        }
      }, function (err) { fallaCarga(err); }).catch(function (err) { fallaCarga(err); });
    }
    function fallaCarga(err) {
      if (err && err.status === 404) {
        document.title = "Esa ficha no existe · Personas";
        raiz.className = "raiz aviso-pag";
        return raiz.replaceChildren(h("div", { class: "caja aviso-caja", role: "alert" }, [h("h1", { texto: "Esa ficha no existe" }),
          h("div", { class: "bot" }, [h("a", { class: "btn prim", href: "/personas", texto: "Ver las personas" })])]));
      }
      raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("div", { class: "error", role: "alert", texto: "No se pudo abrir la ficha (" + textoDeError(err) + ")." }),
        h("div", { class: "fila-cab" }, [h("button", { type: "button", class: "btn", texto: "Reintentar", onclick: cargarFicha })]));
    }
    cargarFicha();
  }

  /* ───────────────────────────── BORRADAS ───────────────────────────── */
  // Las fichas que se quitaron (`GET …/borradas`). Devolver es `POST …/<id>/devolver` (con la cookie y `borrar_fichas`).
  function borradas() {
    document.title = "Borradas · Personas";
    raiz.className = "raiz";
    var avisos = h("div");
    var cuerpo = h("div", { class: "col" });
    var puedeDevolver = false;
    raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("div", { class: "fila-cab" }, [h("h1", { texto: "Borradas" })]),
      h("p", { class: "mudo", texto: "Personas que se quitaron de la lista. No se perdió nada: " + (SOLO_VER ? "quedan guardadas." : "cada una se puede devolver.") }), avisos, cuerpo);
    function devolver(f, caja) {
      api(API + "/" + encodeURIComponent(f.ficha) + "/devolver", { method: "POST", body: "{}" }).then(function (r) {
        if (!r || r.estado !== "devuelta") { avisos.replaceChildren(h("div", { class: "error", role: "alert", texto: "La respuesta del servidor no confirma que se devolvió. Recarga la lista antes de repetirlo." })); return; }
        caja.remove();
        avisos.replaceChildren(h("div", { class: "aviso-ok", role: "status", texto: "Devuelta «" + (texto(f.nombre).trim() || "(sin nombre)") + "». Vuelve a salir en la lista, con su mismo número de ficha." }));
      }, function (err) {
        avisos.replaceChildren(h("div", { class: "error", role: "alert", texto: "No se pudo devolver (" + textoDeError(err) + ")." }));
      });
    }
    function pintarFilas(filas) {
      if (!filas.length) { cuerpo.replaceChildren(h("p", { class: "mudo", texto: "No hay ninguna ficha borrada." })); return; }
      cuerpo.replaceChildren.apply(cuerpo, filas.map(function (f) {
        var quien = texto(f.quien).trim();
        var caja = h("section", { class: "caja" }, [
          h("b", { texto: texto(f.nombre).trim() || "(sin nombre)" }),
          h("span", { class: "mudo", texto: "Borrada el " + (fecha(f.cuando) || "fecha no disponible") + (quien ? " por " + quien : "") })]);
        if (puedeDevolver) caja.appendChild(h("div", { class: "fila-cab" }, [h("button", { type: "button", class: "btn", texto: "Devolver", onclick: function () { devolver(f, caja); } })]));
        return caja;
      }));
    }
    api("/ui/api/yo").catch(function () { return null; }).then(function (y) {
      puedeDevolver = !!(y && Array.isArray(y.permisos) && y.permisos.indexOf("borrar_fichas") !== -1);
      return api(API + "/borradas");
    }).then(function (r) {
      if (!r || !Array.isArray(r.filas)) throw Object.assign(new Error("ilegible"), { status: 200, data: {} });
      pintarFilas(r.filas);
    }).catch(function (err) {
      cuerpo.replaceChildren(h("div", { class: "error", role: "alert", texto: "No se pudo cargar la lista de borradas (" + textoDeError(err) + ")." }));
    });
  }

  /* ───────────────────────────── POR RESOLVER ───────────────────────────── */
  // Lo que falta decidir (`GET …/por-resolver`). Resolver y reabrir son `POST …/por-resolver/resolver|reabrir` con `{clave}`.
  // «Unir» de un grupo o de un aviso abre la ficha con la unión empezada (`?unir=<otra>&aviso=<clave>`, ver `ficha`).
  function porResolver() {
    document.title = "Por resolver · Personas";
    raiz.className = "raiz";
    var st = { datos: null, error: "", mensaje: "", enviando: false, pregunta: null };
    var cuerpo = h("div", { class: "col" });
    raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("div", { class: "fila-cab" }, [h("h1", { texto: "Por resolver" })]),
      h("p", { class: "mudo", texto: "Fichas que parecen ser de la misma persona." + (SOLO_VER ? "" : " Marcar un renglón como resuelto no cambia ninguna ficha: solo hace que deje de salir aquí.") }),
      cuerpo);
    function enlace(texto_, href, prim) { return h("a", { class: "btn" + (prim ? " prim" : ""), href: href, texto: texto_ }); }
    function boton(texto_, fn) { return h("button", { type: "button", class: "btn", disabled: st.enviando, texto: texto_, onclick: fn }); }
    function fichaDe(f) {
      var nombre = texto(f.nombre).trim();
      var lineas = [texto(f.telefono), texto(f.correo), f.visitas == null || f.visitas === "" ? "" : cuentaDe(Number(f.visitas), "visita", "visitas")].filter(function (x) { return x !== ""; });
      return h("div", { class: "mer-fila" }, [h("b", { texto: nombre || "(sin nombre)" }), h("span", { class: "mudo", texto: lineas.join(" · ") }),
        Number.isInteger(f.id) ? enlace("Abrir ficha", "/personas/" + encodeURIComponent(f.id)) : null]);
    }
    function renglonGrupo(g, resuelto) {
      var fs = Array.isArray(g.fichas) ? g.fichas : [];
      var acciones = [];
      if (resuelto) acciones.push(boton("Volver a poner en la lista", function () { marcar(g.clave, true); }));
      else {
        if (fs.length >= 2 && Number.isInteger(fs[0].id) && Number.isInteger(fs[1].id)) acciones.push(enlace("Unir", "/personas/" + fs[0].id + "?unir=" + fs[1].id));
        acciones.push(boton("Marcar como resuelto", function () { marcar(g.clave, false); }));
      }
      var pie = resuelto ? h("span", { class: "mudo", texto: "Resuelto" + (g.resuelto_por ? " por " + texto(g.resuelto_por) : "") }) : null;
      if (SOLO_VER) acciones = [];
      return h("section", { class: "caja" }, [h("h2", { texto: texto(g.titulo) + (g.valor ? " · " + texto(g.valor) : "") })]
        .concat(fs.map(fichaDe), [h("div", { class: "fila-cab" }, [pie].concat(acciones))]));
    }
    function renglonAviso(a) {
      var amarillo = a.color === "amarillo";
      var fs = Array.isArray(a.fichas) ? a.fichas : [];
      var acciones = [];
      if (!amarillo && a.unir === true && fs.length && Number.isInteger(fs[0].id)) {
        acciones.push(enlace("Unir", "/personas/" + fs[0].id + "?unir=" + (fs[1] && Number.isInteger(fs[1].id) ? fs[1].id : "") + "&aviso=" + encodeURIComponent(a.clave)));
      }
      if (amarillo && Number.isInteger(a.deshacer) && a.deshacer_union && Number.isInteger(a.deshacer_union.union)) {
        // Como la pantalla de hoy: primero la pregunta «¿Deshacer la unión?», y solo después se escribe.
        if (st.pregunta === a.clave) {
          acciones.push(h("span", { class: "mudo", texto: "¿Deshacer la unión? " + CREDITO_AL_DESHACER }));
          acciones.push(boton("Sí, deshacer la unión", function () { st.pregunta = null; deshacerAviso(a); }));
          acciones.push(boton("No", function () { st.pregunta = null; pintar(); }));
        } else acciones.push(boton("Deshacer la unión", function () { st.pregunta = a.clave; pintar(); }));
      }
      acciones.push(boton(amarillo ? "Visto" : "Resuelto", function () { marcar(a.clave, false); }));
      if (SOLO_VER) acciones = [];
      return h("section", { class: "caja" }, [h("h2", { texto: (amarillo ? "Lo hizo sola" : (SOLO_VER ? "Sin resolver" : "Espera por ti")) + " · " + texto(a.frase) })]
        .concat(fs.map(fichaDe), [h("div", { class: "fila-cab" }, acciones)]));
    }
    function pintar() {
      var d = st.datos, nodos = [];
      if (st.error) nodos.push(h("div", { class: "error", role: "alert", texto: st.error }));
      if (st.mensaje) nodos.push(h("div", { class: "aviso-ok", role: "status", texto: st.mensaje }));
      if (d) {
        if (d.aviso) nodos.push(h("div", { class: "aviso", role: "status", texto: d.aviso }));
        if (d.avisos_puerta_aviso) nodos.push(h("div", { class: "aviso", role: "status", texto: d.avisos_puerta_aviso }));
        (d.avisos_puerta || []).forEach(function (a) { nodos.push(renglonAviso(a)); });
        (d.abiertos || []).forEach(function (g) { nodos.push(renglonGrupo(g, false)); });
        if (!(d.abiertos || []).length && !(d.avisos_puerta || []).length) nodos.push(h("p", { class: "mudo", texto: "No hay nada por resolver." }));
        if ((d.resueltos || []).length) {
          nodos.push(h("h2", { texto: "Ya resueltos (" + d.resueltos.length + ")" }));
          d.resueltos.forEach(function (g) { nodos.push(renglonGrupo(g, true)); });
        }
      }
      cuerpo.replaceChildren.apply(cuerpo, nodos);
    }
    function cargar() {
      api(API + "/por-resolver").then(function (r) {
        if (!r || !Array.isArray(r.abiertos)) { st.error = "La respuesta del servidor no se entendió."; st.datos = null; }
        else { st.datos = r; st.error = ""; }
        pintar();
      }, function (err) { st.error = "No se pudo cargar «Por resolver» (" + textoDeError(err) + ")."; st.datos = null; pintar(); });
    }
    // «Deshacer la unión» de un aviso amarillo: `POST …/<la que quedó>/unir/deshacer` con la unión y la sobrante que dio la lista.
    // Lo que se dice es lo que contesta el servidor: «deshecha» es terminado; otra respuesta OK queda a medias.
    function deshacerAviso(a) {
      if (st.enviando) return;
      st.enviando = true; st.error = ""; st.mensaje = ""; pintar();
      api(API + "/" + encodeURIComponent(a.deshacer) + "/unir/deshacer", { method: "POST", body: JSON.stringify({ union: a.deshacer_union.union, sobra: a.deshacer_union.sobra, aviso: a.clave }) }).then(function (r) {
        st.enviando = false;
        if (r && r.ok === true && r.estado === "deshecha") st.mensaje = "Unión deshecha: cada ficha volvió a estar sola." + notaSinSesion((r.sesiones_que_no_existen || []).length) + notaCredito(r);
        else if (r && r.ok === true) st.error = "La unión quedó a medias. Abre la ficha y repite «Deshacer la unión» para terminarla.";
        else st.error = "La respuesta del servidor no confirma que se deshizo: no des por hecho que quedó así.";
        cargar();
      }, function (err) { st.enviando = false; st.error = textoDeEscritura(err); cargar(); });
    }
    // Resolver o reabrir un renglón. Lo que se dice es lo que contesta el servidor: si no confirma, no se da por hecho.
    function marcar(clave, reabrir) {
      if (st.enviando || !clave) return;
      st.enviando = true; st.error = ""; st.mensaje = ""; pintar();
      api(API + "/por-resolver/" + (reabrir ? "reabrir" : "resolver"), { method: "POST", body: JSON.stringify({ clave: clave }) }).then(function (r) {
        st.enviando = false;
        if (r && r.ok === true && r.estado === (reabrir ? "abierto" : "resuelto")) st.mensaje = reabrir ? "Volvió a la lista." : "Marcado como resuelto.";
        else st.error = "La respuesta del servidor no se entendió: no des por hecho que quedó marcado.";
        cargar();
      }, function (err) { st.enviando = false; st.error = textoDeEscritura(err); cargar(); });
    }
    pintar();
    cargar();
  }

  // ---------- «Qué habría hecho» (pieza 3c): el cuadro de la entrada. `GET …/entrada/cuadro`; «Volver a contar» lo pide otra vez.
  function queHabria() {
    document.title = "Qué habría hecho · Personas";
    raiz.className = "raiz";
    var st = { datos: null, error: "", cargando: false };
    var cuadro = h("div", { class: "col" });
    var contar = h("button", { type: "button", class: "btn", texto: "Volver a contar", onclick: function () { cargar(); } });
    raiz.replaceChildren(h("a", { class: "volver", href: "/personas", texto: "‹ Personas" }), h("div", { class: "fila-cab" }, [h("h1", { texto: "Qué habría hecho" })]),
      h("p", { class: "mudo", texto: "Esta cuenta mira cada dato que ha recibido la entrada de Natalia y dice qué haría con él hoy. No cambia ninguna ficha. Cada dato se cuenta por separado, contra las fichas que hay hoy: un dato que entra de verdad puede cambiar lo que pasa con el siguiente." }),
      cuadro, h("div", { class: "fila-cab" }, [contar]));
    function renglon(r, sub) {
      var frase = r && typeof r.frase === "string" ? r.frase : "";
      var n = r && r.n, p = r && r.personas;
      var cuenta = Number.isInteger(n) && Number.isInteger(p) && p > 0 && p < n ? n + " datos, de " + p + (p === 1 ? " persona" : " personas") : (Number.isInteger(n) && n >= 0 ? String(n) : "?");
      return h("div", { class: "mer-fila" + (sub ? " mudo" : "") }, [h("span", { texto: frase }), h("b", { texto: cuenta })]);
    }
    function pintar() {
      var d = st.datos, nodos = [];
      if (st.error) nodos.push(h("div", { class: "error", role: "alert", texto: st.error }));
      if (st.cargando && !d) nodos.push(h("p", { class: "mudo", texto: "Contando…" }));
      if (d && d.total === 0) nodos.push(h("p", { class: "mudo", texto: "Todavía no ha entrado ningún dato." }));
      if (d && d.total > 0) {
        var renglones = Array.isArray(d.renglones) ? d.renglones : [], motivos = Array.isArray(d.por_resolver) ? d.por_resolver : [];
        nodos.push(h("section", { class: "caja" }, [renglon({ frase: "Datos contados", n: d.total }), renglon({ frase: "Personas distintas (por ID de WhatsApp o número)", n: d.personas })]));
        if (d.completo === false) nodos.push(h("p", { class: "mudo", texto: "Contadas las primeras " + d.total + ": hay más datos sin contar." }));
        var filas = [];
        renglones.forEach(function (r) {
          filas.push(renglon(r, false));
          if (r && r.clave === "por_resolver") motivos.forEach(function (m) { filas.push(renglon(m, true)); });
        });
        nodos.push(h("section", { class: "caja" }, filas));
      }
      cuadro.replaceChildren.apply(cuadro, nodos);
      contar.disabled = st.cargando;
    }
    function cargar() {
      if (st.cargando) return;
      st.cargando = true; st.error = ""; pintar();
      api(API + "/entrada/cuadro").then(function (r) {
        st.cargando = false;
        if (!r || r.ok !== true || !Number.isInteger(r.total) || !Array.isArray(r.renglones)) { st.datos = null; st.error = "La respuesta del servidor no se entendió."; }
        else { st.datos = r; }
        pintar();
      }, function (err) { st.cargando = false; st.datos = null; st.error = "No se pudo contar (" + textoDeError(err) + ")."; pintar(); });
    }
    pintar();
    cargar();
  }

  var m = /^\/personas\/(\d{1,9})$/.exec(location.pathname);
  if (location.pathname === "/personas/por-resolver") porResolver();
  else if (location.pathname === "/personas/que-habria-hecho") queHabria();
  else if (location.pathname === "/personas/borradas") borradas();
  else if (location.pathname === "/personas/nueva") ficha("nueva");
  else if (m) ficha(m[1]); else lista();
})();
