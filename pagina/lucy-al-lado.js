/* Lucy al lado (GAL System). Copiar TAL CUAL en cada programa y servirlo desde el propio programa. Contrato: ../CONTRATO.md.
   Uso: <script src="/lucy-al-lado.js" data-lucy="https://lucy.…" data-p="NÚMERO DE TÉCNICO"></script> como ÚLTIMA línea del <head>
   (después de todas las hojas de estilo), SOLO para quien tiene a Lucy. Sesiones: el <script> sin data-* y, al saber quién es,
   LucyAlLado.montar(url, p); al salir, LucyAlLado.quitar(). Un guion del programa que mire el ancho usa LucyAlLado.ancho().
   No pide nada a Lucy antes de que la página termine de cargar ni guarda datos de Lucy en el programa. */
(function () {
  'use strict';
  var d = document, raiz = d.documentElement, yo = d.currentScript;
  if (window.top !== window) return;                                   // una página metida en otra no lleva chat
  var ANCHOS = { s: 320, m: 380, l: 480 }, TOPE_MS = 8000, TEL = window.matchMedia('(max-width: 819px)');
  var url = '', p = '', abierta = false, ancho = 0, vista = { lado: 'd', ancho: 'm', ini: 'c' };
  var sabia = false, panel = null, marco = null, espera = null, boton = null, punto = null, reloj = null, lista = false, reintento = false, hay = false, avisado = false;
  var originales = new WeakMap(), arreglados = new WeakSet();

  var CSS =
    'html[data-lal=d]{padding-right:var(--lal-w)}html[data-lal=i]{padding-left:var(--lal-w)}' +
    'html[data-lal=d] .gsb{width:calc(100% + var(--lal-w));margin-right:calc(-1 * var(--lal-w))}' +
    'html[data-lal=i] .gsb{width:calc(100% + var(--lal-w));margin-left:calc(-1 * var(--lal-w))}' +
    '.lal-panel{position:fixed;top:var(--lal-top,0px);bottom:0;z-index:50;box-sizing:border-box;background:#fff;border:0 solid #dfe3de;visibility:hidden;pointer-events:none;width:380px;right:0;border-left-width:1px;font-family:"Figtree",system-ui,sans-serif;color:#16201c}' +
    '.lal-panel[data-lado=i]{right:auto;left:0;border-left-width:0;border-right-width:1px}' +
    '.lal-panel.lal-abierta{visibility:visible;pointer-events:auto}' +
    '.lal-panel.lal-tel{top:0;left:0;right:0;width:auto;border:0;z-index:1000;height:100vh;height:100dvh}' +
    '.lal-panel iframe{position:absolute;inset:0;width:100%;height:100%;border:0;visibility:hidden;background:#fff}' +
    '.lal-panel.lal-abierta.lal-lista iframe{visibility:visible}.lal-panel.lal-lista .lal-espera{display:none}' +
    '.lal-espera{position:absolute;inset:0;display:flex;flex-direction:column}' +
    '.lal-cab{display:flex;align-items:center;height:52px;padding:0 6px 0 14px;border-bottom:1px solid #dfe3de}' +
    '.lal-cab b{flex:1 1 auto;font:700 18px/1 "Bricolage Grotesque",sans-serif}' +
    '.lal-cab button{height:44px;min-width:44px;border:0;background:none;border-radius:9px;font:600 15px "Figtree",system-ui,sans-serif;color:#3f4a45;cursor:pointer}' +
    '.lal-msg{padding:16px 14px;font-size:14px;line-height:1.45;color:#3f4a45}' +
    '.lal-msg.lal-mal{background:#fbe9e7;color:#8a1f17}' +
    '.lal-msg button{display:block;margin-top:10px;height:34px;padding:0 12px;border-radius:9px;border:1px solid #cfd5cf;background:#fff;font:600 13px "Figtree",system-ui,sans-serif;color:#16201c;cursor:pointer}' +
    '.gsb .lal-boton{position:relative;display:inline-flex;align-items:center;gap:6px;height:36px;margin:0;padding:0 12px;border-radius:9px;border:1px solid #0f7c74;background:#fff;color:#0b6a63;font:700 14px/1 "Figtree",system-ui,sans-serif;white-space:nowrap;cursor:pointer;box-sizing:border-box}' +
    '.gsb .lal-boton[aria-expanded=true]{background:#0f7c74;color:#fff}' +
    '.gsb.gsb--roja .lal-boton{border-color:#fff}' +
    '.lal-punto{position:absolute;top:-5px;right:-5px;width:12px;height:12px;border-radius:50%;background:#c62b20;border:2px solid #fff}' +
    '.lal-punto[hidden]{display:none}' +
    '@media (max-width:819px){.gsb .lal-boton{height:44px;padding:0 11px}.gsb .lal-boton svg{display:none}}' +
    '@media (max-width:430px){.gsb .gsb-logo{height:11px}}' +
    'html.lal-fija,html.lal-fija body{overflow:hidden}';

  // ── Galletas (las comparten los programas: todos cuelgan de la misma dirección) ─────────────
  function dominio() {
    var casa = new URL(url).hostname.split('.').slice(1).join('.');
    return casa.indexOf('.') > 0 && ('.' + location.hostname).endsWith('.' + casa) ? '; Domain=' + casa : '';
  }
  function leer(nombre) {
    var m = d.cookie.match(new RegExp('(?:^|; )' + nombre + '=([^;]*)'));
    return m ? m[1].split('.') : [];
  }
  function guardarAbierta() {
    if (TEL.matches) return;                                           // en el teléfono siempre empieza cerrada
    d.cookie = 'lucy_abierta=' + p + '.' + (abierta ? 1 : 0) + '; Path=/; SameSite=Lax' + dominio() +
      (location.protocol === 'https:' ? '; Secure' : '');
  }
  function deGalletas() {
    var v = leer('lucy_vista'), a = leer('lucy_abierta');               // vista: persona.lado.ancho.inicio
    sabia = v[0] === p || a[0] === p;
    if (v[0] === p) vista = { lado: v[1] === 'i' ? 'i' : 'd', ancho: ANCHOS[v[2]] ? v[2] : 'm', ini: v[3] === 'a' ? 'a' : 'c' };
    abierta = !TEL.matches && (a[0] === p ? a[1] === '1' : v[0] === p && vista.ini === 'a');
  }

  // ── Que la página se acomode al espacio que le queda ─────────────────────────────────────────
  // Las reglas que miran el ancho de la ventana se corren lo que ocupa Lucy; las de la barra (.gsb) no, porque va a todo lo ancho.
  // Lo pegado a la ventana (fixed) y lo medido en vw se corren igual.
  function soloBarra(regla) {
    return Array.prototype.every.call(regla.cssRules, function (r) {
      return r.selectorText && r.selectorText.split(',').every(function (s) { return /^\s*\.gsb/.test(s); });
    });
  }
  function arreglar(regla) {
    if (arreglados.has(regla) || /\.(gsb|lal-)/.test(regla.selectorText || '')) return;
    arreglados.add(regla);
    var s = regla.style, i, prop, val;
    for (i = s.length - 1; i >= 0; i--) {
      prop = s[i]; val = s.getPropertyValue(prop);
      if (/\d(d|s|l)?vw\b/.test(val)) {
        s.setProperty(prop, val.replace(/(\d*\.?\d+)(?:d|s|l)?vw\b/g, function (_, n) {
          return 'calc((100vw - var(--lal-w, 0px)) * ' + (n / 100) + ')';
        }), s.getPropertyPriority(prop));
      }
    }
    if (s.position !== 'fixed') return;
    ['left', 'right'].forEach(function (lado) {
      var v = s.getPropertyValue(lado), hueco = 'var(--lal-' + (lado === 'left' ? 'izq' : 'der') + ', 0px)';
      if (!v || v === 'auto') return;
      if (lado === 'left' && v === '50%') v = 'calc(50% + (var(--lal-izq, 0px) - var(--lal-der, 0px)) / 2)';
      else v = 'calc(' + v + ' + ' + hueco + ')';
      s.setProperty(lado, v, s.getPropertyPriority(lado));
    });
  }
  function recorrer(reglas) {
    Array.prototype.forEach.call(reglas, function (r) {
      if (r.media && r.cssRules) {
        if (soloBarra(r)) return;
        if (!originales.has(r)) originales.set(r, r.media.mediaText);
        var nueva = originales.get(r).replace(/(min|max)-width\s*:\s*(\d*\.?\d+)px/g, function (_, m, n) {
          return m + '-width: ' + (parseFloat(n) + ancho) + 'px';
        });
        if (r.media.mediaText !== nueva) r.media.mediaText = nueva;
        recorrer(r.cssRules);
      } else if (r.style && r.selectorText !== undefined) arreglar(r);
      else if (r.styleSheet) hoja(r.styleSheet);
      else if (r.cssRules) recorrer(r.cssRules);
    });
  }
  function hoja(h) { try { recorrer(h.cssRules); } catch (e) { /* hoja de otra dirección (las letras): no se puede leer */ } }
  function acomodar() {
    var tel = TEL.matches;
    ancho = url && abierta && !tel ? ANCHOS[vista.ancho] : 0;
    raiz.setAttribute('data-lal', ancho ? vista.lado : '');
    raiz.style.setProperty('--lal-w', ancho + 'px');
    raiz.style.setProperty('--lal-der', (vista.lado === 'd' ? ancho : 0) + 'px');
    raiz.style.setProperty('--lal-izq', (vista.lado === 'i' ? ancho : 0) + 'px');
    raiz.classList.toggle('lal-fija', !!(url && abierta && tel));
    Array.prototype.forEach.call(d.styleSheets, hoja);
    if (panel) {
      panel.className = 'lal-panel' + (abierta ? ' lal-abierta' : '') + (tel ? ' lal-tel' : '') + (lista ? ' lal-lista' : '');
      panel.setAttribute('data-lado', vista.lado);
      panel.style.width = tel ? '' : ANCHOS[vista.ancho] + 'px';
    }
    if (boton) {
      boton.setAttribute('aria-expanded', String(abierta));
      boton.title = abierta ? 'Cerrar a Lucy' : 'Abrir a Lucy';
      punto.hidden = !hay || abierta;
    }
    arriba();
  }
  function arriba() {
    var b = d.querySelector('.gsb');
    raiz.style.setProperty('--lal-top', (b ? Math.max(0, b.getBoundingClientRect().bottom) : 0) + 'px');
  }

  // ── El panel, el botón y lo que dice la página de Lucy ───────────────────────────────────────
  function decir() {
    if (marco && lista) marco.contentWindow.postMessage({ lal: 'abierta', v: abierta, tel: TEL.matches }, new URL(url).origin);
  }
  function mensaje(texto, mal) {
    var c = espera.lastChild;
    c.className = 'lal-msg' + (mal ? ' lal-mal' : '');
    c.setAttribute('role', mal ? 'alert' : 'status');
    c.textContent = texto;
    if (mal) {
      var b = d.createElement('button');
      b.type = 'button'; b.textContent = 'Probar otra vez';
      b.onclick = function () { reintento = false; cargar(); };
      c.appendChild(b);
    }
  }
  function noResponde() { mensaje('Lucy no está respondiendo. El resto de la página sigue funcionando.', true); }
  function cargar() {
    lista = avisado = false; acomodar(); mensaje('Abriendo a Lucy…');
    clearTimeout(reloj); reloj = setTimeout(noResponde, TOPE_MS);
    if (!marco) {
      marco = d.createElement('iframe');
      marco.title = 'Lucy'; marco.allow = 'microphone';
      panel.appendChild(marco);
    }
    marco.src = url + '/al-lado?p=' + encodeURIComponent(p) + '&t=' + Date.now();
  }
  function oir(e) {
    var m = e.data;
    if (!marco || e.source !== marco.contentWindow || e.origin !== new URL(url).origin || !m || !m.lal) return;
    if (m.lal === 'listo') {
      clearTimeout(reloj);
      if (String(m.p) !== p) {                                          // la conversación de otra persona no se enseña
        if (!reintento) { reintento = true; return cargar(); }
        lista = false; acomodar();
        return mensaje('En este navegador entró otra persona. Sal y vuelve a entrar.', true);
      }
      lista = true; poner(m.vista); decir();
    } else if (m.lal === 'aviso') {                                     // un aviso de Lucy (sesión cerrada, sin permiso…)
      clearTimeout(reloj); lista = avisado = true; acomodar();
    } else if (m.lal === 'vista' && lista) poner(m.vista);
    else if (m.lal === 'nuevo' && lista) { hay = !!m.hay; acomodar(); }
    else if (m.lal === 'cerrar') alternar(false);
  }
  function poner(v) {
    if (v && ANCHOS[v.ancho]) {
      var primera = !sabia;                                             // primera vez en este aparato: no había galleta
      sabia = true;
      vista = { lado: v.lado === 'i' ? 'i' : 'd', ancho: v.ancho, ini: v.ini === 'a' ? 'a' : 'c' };
      if (primera && !TEL.matches) { abierta = vista.ini === 'a'; guardarAbierta(); decir(); }
    }
    acomodar();
  }
  function alternar(v) {
    abierta = v === undefined ? !abierta : v;
    sabia = true;                                                       // ya lo decidió la persona
    if (abierta) hay = false;
    guardarAbierta(); acomodar(); decir();
    if (abierta && avisado) otraVez();                                 // había un aviso: a lo mejor ya entró
  }
  function otraVez() { reintento = false; cargar(); }
  function armar() {
    if (!url || !d.body) return;
    var der = d.querySelector('.gsb .gsb-der');
    if (der && !boton) {
      boton = d.createElement('button');
      boton.type = 'button'; boton.className = 'lal-boton';
      boton.innerHTML = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M4 5h16v11.5H11L6.5 20v-3.5H4z"/></svg>Lucy<span class="lal-punto" role="status" aria-label="Lucy te contestó" hidden></span>';
      punto = boton.lastChild;
      boton.onclick = function () { alternar(); };
      der.insertBefore(boton, der.firstChild);
    }
    if (!panel) {
      panel = d.createElement('aside');
      panel.setAttribute('aria-label', 'Lucy');
      panel.innerHTML = '<div class="lal-espera"><div class="lal-cab"><b>Lucy</b><button type="button" aria-label="Cerrar a Lucy">Cerrar</button></div><div class="lal-msg"></div></div>';
      espera = panel.firstChild;
      espera.querySelector('button').onclick = function () { alternar(false); };
      d.body.appendChild(panel);
      // Lucy se pide cuando la página ya cargó: si está caída o lenta, la página no se entera.
      var pedir = function () { setTimeout(function () { if (panel && !marco) cargar(); }, 0); };
      if (d.readyState === 'complete') pedir(); else window.addEventListener('load', pedir);
    }
    acomodar();
  }
  function montar(u, persona) {
    if (!u || persona === undefined || persona === null || persona === '') return;
    if (panel && p !== String(persona)) quitar();
    url = String(u).replace(/\/+$/, ''); p = String(persona);
    deGalletas(); acomodar(); armar();
  }
  function quitar() {
    clearTimeout(reloj);
    if (panel) panel.remove();
    if (boton) boton.remove();
    panel = marco = espera = boton = punto = null;
    lista = hay = abierta = reintento = avisado = sabia = false; url = p = '';
    acomodar();
  }

  if (!d.adoptedStyleSheets) return;                                    // navegador muy viejo: la página queda como hoy
  var mia = new CSSStyleSheet();
  mia.replaceSync(CSS);
  d.adoptedStyleSheets = d.adoptedStyleSheets.concat(mia);
  window.LucyAlLado = { montar: montar, quitar: quitar, ancho: function () { return window.innerWidth - ancho; } };
  window.addEventListener('message', oir);
  // Vuelve de entrar en otra pestaña.
  window.addEventListener('focus', function () { if (avisado && abierta && d.activeElement !== marco) otraVez(); });
  window.addEventListener('scroll', arriba, { passive: true });
  window.addEventListener('resize', arriba);
  window.addEventListener('pageshow', function (e) { if (e.persisted && url) { deGalletas(); acomodar(); decir(); } });
  TEL.addEventListener('change', function () { if (url) { deGalletas(); acomodar(); decir(); } });
  d.addEventListener('DOMContentLoaded', function () {
    armar(); acomodar();
    new MutationObserver(function (cambios) {                           // estilos que la página agrega después
      if (cambios.some(function (c) { return Array.prototype.some.call(c.addedNodes, function (n) { return n.nodeName === 'STYLE' || n.nodeName === 'LINK'; }); })) acomodar();
    }).observe(raiz, { childList: true, subtree: true });
  });
  d.addEventListener('load', function (e) { if (e.target.nodeName === 'LINK') acomodar(); }, true);
  if (yo && yo.getAttribute('data-lucy')) montar(yo.getAttribute('data-lucy'), yo.getAttribute('data-p'));
})();
