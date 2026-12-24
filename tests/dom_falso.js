/* Un navegador mínimo para correr `pagina/personas.js` en `jsc` (`test_pantallas_unir_borrar.py`): solo lo que ese archivo usa.
   El servidor es `RUTAS`: "MÉTODO ruta-sin-consulta" -> [estado, cuerpo], "cuelga" (no contesta) o "caida" (sin conexión). */
var PEDIDOS = [], RUTAS = {}, NAVEGO = null;
function Texto(t) { this.data = String(t); this.parentNode = null; }
Object.defineProperty(Texto.prototype, "textContent", { get: function () { return this.data; } });
function El(tag) { this.tagName = tag; this.atr = {}; this.hijos = []; this.oyentes = {}; this.parentNode = null; this._v = ""; }
El.prototype.setAttribute = function (k, v) { this.atr[k] = String(v); };
El.prototype.getAttribute = function (k) { return Object.prototype.hasOwnProperty.call(this.atr, k) ? this.atr[k] : null; };
El.prototype.removeAttribute = function (k) { delete this.atr[k]; };
El.prototype.addEventListener = function (n, f) { (this.oyentes[n] = this.oyentes[n] || []).push(f); };
El.prototype.appendChild = function (c) { c.parentNode = this; this.hijos.push(c); return c; };
El.prototype.insertBefore = function (c, ref) { c.parentNode = this; this.hijos.splice(this.hijos.indexOf(ref), 0, c); return c; };
El.prototype.replaceChildren = function () { var yo = this; yo.hijos.forEach(function (h) { h.parentNode = null; }); yo.hijos = [];
  Array.prototype.slice.call(arguments).forEach(function (c) { yo.appendChild(typeof c === "string" ? new Texto(c) : c); }); };
El.prototype.remove = function () { if (this.parentNode) this.parentNode.hijos.splice(this.parentNode.hijos.indexOf(this), 1); this.parentNode = null; };
El.prototype.getBoundingClientRect = function () { return { top: 1e9 }; };
Object.defineProperty(El.prototype, "textContent", {
  get: function () { return this.hijos.map(function (h) { return h.textContent; }).join(""); },
  set: function (v) { this.hijos = []; this.appendChild(new Texto(v)); } });
["className", "id"].forEach(function (p) { var a = p === "className" ? "class" : p;
  Object.defineProperty(El.prototype, p, { get: function () { return this.atr[a] || ""; }, set: function (v) { this.atr[a] = String(v); } }); });
Object.defineProperty(El.prototype, "value", { get: function () { return this.atr.value !== undefined && this._v === "" ? this.atr.value : this._v; }, set: function (v) { this._v = String(v); } });
Object.defineProperty(El.prototype, "disabled", { get: function () { return "disabled" in this.atr; }, set: function (v) { if (v) this.atr.disabled = ""; else delete this.atr.disabled; } });
Object.defineProperty(El.prototype, "hidden", { get: function () { return "hidden" in this.atr; }, set: function (v) { if (v) this.atr.hidden = ""; else delete this.atr.hidden; } });
Object.defineProperty(El.prototype, "classList", { get: function () { var yo = this; return { toggle: function (c, si) {
  var l = yo.className.split(" ").filter(function (x) { return x && x !== c; }); if (si) l.push(c); yo.className = l.join(" "); } }; } });
function todos(n, salida) { (n.hijos || []).forEach(function (h) { if (h instanceof El) { salida.push(h); todos(h, salida); } }); return salida; }
function cumple(e, sel) {                       // "tag", ".clase", "#id", "tag[atr]" y «abuelo descendiente»
  var m = /^([a-z0-9]*)(?:\.([\w-]+))?(?:#([\w-]+))?(?:\[([\w-]+)\])?$/.exec(sel);
  return (!m[1] || e.tagName === m[1]) && (!m[2] || e.className.split(" ").indexOf(m[2]) !== -1) && (!m[3] || e.id === m[3]) && (!m[4] || m[4] in e.atr);
}
El.prototype.querySelectorAll = function (sel) {
  var partes = sel.split(" "), ultimo = partes.pop(), yo = this;
  return todos(yo, []).filter(function (e) {
    if (!cumple(e, ultimo)) return false;
    var p = e.parentNode;
    for (var i = partes.length - 1; i >= 0; i--) { while (p && !cumple(p, partes[i])) p = p.parentNode; if (!p) return false; p = p.parentNode; }
    return true;
  });
};
El.prototype.querySelector = function (sel) { return this.querySelectorAll(sel)[0] || null; };

var body = new El("body"), main = new El("main");
main.atr.id = "raiz"; body.appendChild(main);
var document = { body: body, title: "",
  createElement: function (t) { return new El(t); }, createTextNode: function (t) { return new Texto(t); },
  getElementById: function (id) { return todos(body, []).filter(function (e) { return e.id === id; })[0] || null; },
  querySelectorAll: function (s) { return body.querySelectorAll(s); } };
var location = { pathname: "/personas/2", search: "", replace: function (u) { NAVEGO = u; } };
var history = { replaceState: function () {} };
var _mem = {};
var window = { scrollTo: function () {}, addEventListener: function () {}, confirm: function () { return true; }, innerHeight: 800,
  sessionStorage: { getItem: function (k) { return _mem[k] || null; }, setItem: function (k, v) { _mem[k] = String(v); }, removeItem: function (k) { delete _mem[k]; } } };
function URLSearchParams(s) { this.p = {}; var yo = this; String(s || "").replace(/^\?/, "").split("&").filter(Boolean).forEach(function (x) {
  var i = x.indexOf("="); yo.p[decodeURIComponent(i < 0 ? x : x.slice(0, i))] = i < 0 ? "" : decodeURIComponent(x.slice(i + 1)); }); }
URLSearchParams.prototype.has = function (k) { return k in this.p; };
URLSearchParams.prototype.get = function (k) { return k in this.p ? this.p[k] : null; };
URLSearchParams.prototype.delete = function (k) { delete this.p[k]; };
URLSearchParams.prototype.toString = function () { var yo = this; return Object.keys(yo.p).map(function (k) { return k + "=" + yo.p[k]; }).join("&"); };
var _relojes = [];
function setTimeout(f) { _relojes.push(f); return _relojes.length; }
function clearTimeout(n) { if (n) _relojes[n - 1] = null; }
function fetch(ruta, op) {
  var clave = (op.method || "GET") + " " + ruta.split("?")[0];
  PEDIDOS.push({ clave: clave, ruta: ruta, cuerpo: op.body ? JSON.parse(op.body) : null });
  var r = RUTAS[clave];
  if (r === "cuelga") return new Promise(function () {});
  if (r === "caida") return Promise.reject(new Error("sin conexión"));
  if (!r) r = [404, { error: "ruta no existe en la prueba: " + clave }];
  return Promise.resolve({ status: r[0], ok: r[0] < 300, text: function () { return Promise.resolve(JSON.stringify(r[1])); } });
}

/* ── lo que usan los escenarios ── */
async function quieto() { for (var i = 0; i < 40; i++) { await null; var p = _relojes; _relojes = []; p.forEach(function (f) { if (f) f(); }); } }
function botones(t) { return body.querySelectorAll("button").concat(body.querySelectorAll("a")).filter(function (b) { return b.textContent === t && !b.hidden; }); }
async function tocar(t) {
  var b = botones(t)[0] || body.querySelectorAll("button").filter(function (x) { return x.textContent.indexOf(t) === 0; })[0];
  if (!b) throw new Error("no hay botón «" + t + "» en: " + body.textContent);
  if (b.disabled) throw new Error("el botón «" + t + "» está quieto");
  (b.oyentes.click || []).forEach(function (f) { f({ preventDefault: function () {} }); });
  await quieto();
}
async function escribir(sel, v) { var e = body.querySelector(sel); e.value = v; (e.oyentes.input || []).forEach(function (f) { f(); }); await quieto(); }
function estado() {
  return { texto: body.textContent, titulo: document.title, navego: NAVEGO,
    botones: body.querySelectorAll("button").concat(body.querySelectorAll("a")).filter(function (b) { return !b.hidden && b.textContent; })
      .map(function (b) { return [b.textContent, b.disabled]; }),
    avisos: body.querySelectorAll("div#sesion-cerrada").map(function (e) { return e.hijos.map(function (h) { return h.textContent; }); }),
    pedidos: PEDIDOS };
}
