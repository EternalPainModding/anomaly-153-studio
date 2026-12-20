/* Anomaly Studio — UI redesign DOM grouping (2026-12-20).
   Presentation only: moves existing nodes into groups/sections.
   No IDs, handlers or APIs are changed; nodes are never cloned. */
(function () {
  'use strict';

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function groupToolbar() {
    var bar = document.querySelector('#tab-map .viewport-toolbar');
    if (!bar || bar.dataset.rdGrouped) return;
    var byId = function (id) { return document.getElementById(id); };
    var layersWrap = bar.children[0];
    var rulerWrap = null;
    Array.prototype.forEach.call(bar.children, function (c) {
      if ((c.textContent || '').indexOf('Ruler:') === 0) rulerWrap = c;
    });
    var groups = [
      ['View', [layersWrap, byId('btnToggleRealGrassTex')]],
      ['Tools', [byId('btnModeSelect'), byId('btnModeRotate'),
                 byId('btnModeScale'), byId('btnModePlace')]],
      ['Snap', [byId('sdkAxisLockSelect'), byId('gizmoSpaceSelect'),
                byId('placePresetSelect'), byId('gridSnapSelect')]],
      ['Camera', [rulerWrap]],
      ['Play', [byId('btnPlayHere'), byId('btnPlayInEngine')]],
      ['More', [byId('btnToggleDirector'), byId('btnToggleLandscape')]]
    ];
    // checkbox labels (Normal-Snap / AI-Node Snap) and Ground/Reset buttons
    var labels = bar.querySelectorAll(':scope > label');
    var looseBtns = [];
    Array.prototype.forEach.call(bar.children, function (c) {
      if (c.tagName === 'BUTTON' && !c.id) looseBtns.push(c);
      if (c.tagName === 'SPAN') c.remove();
    });
    groups[2][1].push(labels[0], labels[1], looseBtns[0]);
    groups[3][1].push(looseBtns[1]);
    groups.forEach(function (g) {
      var wrap = el('div', 'rd-tool-group');
      wrap.appendChild(el('span', 'rd-tool-label', g[0]));
      g[1].forEach(function (n) { if (n) wrap.appendChild(n); });
      bar.appendChild(wrap);
    });
    bar.dataset.rdGrouped = '1';
  }

  function section(title, open) {
    var d = el('details', 'rd-section');
    if (open) d.open = true;
    var s = el('summary', '', title);
    s.setAttribute('aria-expanded', open ? 'true' : 'false');
    d.addEventListener('toggle', function () {
      s.setAttribute('aria-expanded', d.open ? 'true' : 'false');
    });
    d.appendChild(s);
    var body = el('div', 'rd-section-body');
    d.appendChild(body);
    d._body = body;
    return d;
  }

  function groupInspector() {
    var body = document.querySelector('#tab-map .sidebar-right .inspector-body');
    if (!body || body.dataset.rdGrouped) return;
    var placement = document.getElementById('v010PlacementBar');
    if (!placement) return; // injected later; retry via observer
    var history = document.getElementById('historyPanel');
    var pick = document.getElementById('universalPickCard');
    var landscape = document.getElementById('landscapeCraterCard');
    var cards = body.querySelectorAll(':scope > .stat-card');
    var activeLevel = null;
    cards.forEach(function (c) {
      if (c !== placement && c !== pick && c !== landscape) activeLevel = c;
    });
    var fields = Array.prototype.slice.call(
      body.querySelectorAll(':scope > .field-group'));
    var tail = [];
    Array.prototype.forEach.call(body.children, function (c) {
      if (c !== history && c !== placement && c !== pick && c !== landscape &&
          c !== activeLevel && fields.indexOf(c) === -1) tail.push(c);
    });

    var sel = section('Selection', true);
    if (activeLevel) sel._body.appendChild(activeLevel);
    if (pick) sel._body.appendChild(pick);
    var place = section('Placement', true);
    place._body.appendChild(placement);
    var trans = section('Transform & Details', true);
    fields.forEach(function (f) { trans._body.appendChild(f); });
    tail.forEach(function (t) { trans._body.appendChild(t); });
    var hist = section('History', false);
    if (history) hist._body.appendChild(history);
    body.appendChild(sel);
    body.appendChild(place);
    body.appendChild(trans);
    body.appendChild(hist);
    if (landscape) {
      var more = section('Landscape', false);
      more._body.appendChild(landscape);
      body.appendChild(more);
    }
    body.dataset.rdGrouped = '1';
  }

  function consoleToggle() {
    var bar = document.getElementById('studioConsoleDragBar');
    if (!bar || bar.dataset.rdToggle) return;
    var btn = el('button', 'rd-console-toggle', '▸');
    btn.title = 'Collapse / expand console';
    btn.setAttribute('aria-label', 'Collapse or expand console');
    btn.addEventListener('click', function () {
      var collapsed = document.body.classList.toggle('rd-console-collapsed');
      btn.textContent = collapsed ? '▸' : '▾';
      window.dispatchEvent(new Event('resize'));
    });
    bar.appendChild(btn);
    bar.dataset.rdToggle = '1';
  }

  function shortenHeader() {
    var brand = document.querySelector('.brand span');
    if (brand && !brand.dataset.rdShort) {
      brand.title = brand.textContent.trim();
      brand.textContent = 'ANOMALY STUDIO';
      brand.dataset.rdShort = '1';
    }
    var seg = { segBtnCore: 'Core', segBtnLab: 'Lab', segBtnAll: 'All' };
    Object.keys(seg).forEach(function (id) {
      var b = document.getElementById(id);
      if (b && !b.dataset.rdShort) { b.title = b.textContent.trim(); b.textContent = seg[id]; b.dataset.rdShort = '1'; }
    });
    [['btnV010Undo', '↶'], ['btnV010Redo', '↷']].forEach(function (pair) {
      var b = document.getElementById(pair[0]);
      if (b && !b.dataset.rdShort) { b.title = b.textContent.trim(); b.textContent = pair[1]; b.dataset.rdShort = '1'; }
    });
  }

  function apply() {
    try { shortenHeader(); } catch (e) { /* presentation only */ }
    try { groupToolbar(); } catch (e) { /* presentation only */ }
    try { groupInspector(); } catch (e) { /* presentation only */ }
    try { consoleToggle(); } catch (e) { /* presentation only */ }
  }

  document.body.classList.add('rd-console-collapsed');
  apply();
  setTimeout(function(){window.dispatchEvent(new Event('resize'));},600);
  var tries = 0;
  var timer = setInterval(function () {
    apply();
    if (++tries > 40) clearInterval(timer);
  }, 500);
  if (window.MutationObserver) {
    var pending = false;
    new MutationObserver(function () {
      if (pending) return;
      pending = true;
      setTimeout(function () { pending = false; apply(); }, 300);
    }).observe(document.body, { childList: true, subtree: true });
  }
})();
