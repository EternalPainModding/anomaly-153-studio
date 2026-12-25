/* Anomaly Studio — UI redesign DOM grouping (2026-12-20).
   Presentation only: moves existing nodes into groups/sections.
   No IDs, handlers or APIs are changed; nodes are never cloned. */
(function () {
  'use strict';

  function applyExperimentalLabsVisibility() {
    var on = window.studioStorageGet
      && window.studioStorageGet('anomaly_studio_show_experimental_labs', '0') === '1';
    document.body.classList.toggle('rd-show-experimental-labs', Boolean(on));
  }
  window.setShowExperimentalLabs = function (on) {
    if (window.studioStorageSet) {
      window.studioStorageSet('anomaly_studio_show_experimental_labs', on ? '1' : '0');
    }
    applyExperimentalLabsVisibility();
    window.studioSegmentNav?.syncCanonicalTabStrip?.(true);
  };
  applyExperimentalLabsVisibility();

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function groupToolbar() {
    var bar = document.querySelector('#tab-map .viewport-toolbar');
    if (!bar || bar.dataset.rdGrouped) return;
    // Wave 3: index.html already ships semantic tgroups (view/tools/snap/camera/more).
    if (bar.querySelector('.tgroup[data-group]')) {
      bar.dataset.rdGrouped = '1';
      return;
    }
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


  function questGroup(bar, key, label) {
    var wrap = bar.querySelector('[data-rd-qgroup="' + key + '"]');
    if (!wrap) {
      wrap = el('div', 'rd-tool-group rd-qgroup');
      wrap.dataset.rdQgroup = key;
      wrap.setAttribute('role', 'group');
      wrap.setAttribute('aria-label', label);
      wrap.appendChild(el('span', 'rd-tool-label', label));
      bar.appendChild(wrap);
    }
    return wrap;
  }

  function groupQuestToolbar() {
    var bar = document.querySelector('#tab-quests .toolbar');
    if (!bar) return;
    var byId = function (id) { return document.getElementById(id); };
    if (!byId('btnAddQuestNode')) return;
    bar.classList.add('rd-quest-toolbar');
    bar.setAttribute('role', 'toolbar');
    bar.setAttribute('aria-label', 'Quest graph tools');

    var badge = byId('qGraphBadge');
    if (badge && badge.parentNode !== bar) bar.insertBefore(badge, bar.firstChild);
    if (badge) badge.classList.add('rd-q-status');

    var groups = {
      nodes: questGroup(bar, 'nodes', 'Nodes'),
      check: questGroup(bar, 'check', 'Check'),
      layout: questGroup(bar, 'layout', 'Layout'),
      history: questGroup(bar, 'history', 'History'),
      export: questGroup(bar, 'export', 'Export')
    };
    groups.export.classList.add('rd-qgroup-export');

    var more = bar.querySelector('.rd-overflow');
    if (!more) {
      more = el('details', 'rd-overflow');
      var summary = el('summary', 'btn rd-overflow-btn', 'More');
      summary.setAttribute('aria-haspopup', 'menu');
      var menu = el('div', 'rd-overflow-menu');
      menu.setAttribute('role', 'menu');
      more.appendChild(summary);
      more.appendChild(menu);
      bar.appendChild(more);
      summary.addEventListener('click', function () {
        setTimeout(function () {
          if (!more.open) return;
          var r = summary.getBoundingClientRect();
          menu.style.top = (r.bottom + 6) + 'px';
          menu.style.left = Math.max(8, Math.min(r.left, window.innerWidth - 248)) + 'px';
        }, 0);
      });
      menu.addEventListener('click', function (ev) {
        if (ev.target.closest('button')) more.open = false;
      });
      document.addEventListener('click', function (ev) {
        if (more.open && !more.contains(ev.target)) more.open = false;
      });
      document.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape' && more.open) { more.open = false; summary.focus(); }
      });
    }
    var menuEl = more.querySelector('.rd-overflow-menu');

    function move(node, target) { if (node && node.parentNode !== target) target.appendChild(node); }
    move(byId('btnAddQuestNode'), groups.nodes);
    move(byId('btnAddConditionNode'), groups.nodes);
    move(byId('btnAddActionNode'), groups.nodes);
    move(byId('qValidationBadge'), groups.check);
    move(byId('btnRunXrayTypecheck'), groups.check);
    move(byId('btnAutoLayoutGraph'), groups.layout);
    var snap = byId('chkSnapGraphGrid');
    move(snap ? snap.closest('label') : null, menuEl);
    move(byId('btnSnapAllNodesToGrid'), menuEl);
    move(byId('btnGraphUndo'), groups.history);
    move(byId('btnGraphRedo'), groups.history);
    move(byId('btnExportSingleQuestMo2Zip'), groups.export);
    move(byId('btnExportModZip'), menuEl);
    move(byId('btnOpenQuestLogicGuide'), menuEl);
    move(byId('btnOpenItemCloner'), menuEl);
    var autoStart = byId('chkQuestAutoStart');
    move(autoStart ? autoStart.closest('label') : null, menuEl);
    move(byId('btnResetGraph'), menuEl);

    var short = {btnAutoLayoutGraph:'Auto-Layout', btnGraphUndo:'\u21b6', btnGraphRedo:'\u21b7',
      btnExportSingleQuestMo2Zip:'Export Quest (.zip)', btnRunXrayTypecheck:'Pre-Flight'};
    Object.keys(short).forEach(function (id) {
      var b = byId(id);
      if (b && !b.dataset.rdShort) { b.title = (b.title ? b.title + ' — ' : '') + b.textContent.trim(); b.textContent = short[id]; b.dataset.rdShort = '1'; }
    });

    // Late-injected controls land in the old clusters first; once every
    // known control has been moved, drop the empty clusters so the bar
    // stays one calm row. If a control is still missing, keep them.
    var known = ['btnRunXrayTypecheck', 'btnOpenItemCloner', 'chkQuestAutoStart'];
    if (known.every(function (id) { return byId(id); })) {
      ['qToolbarLeftCluster', 'qToolbarRightCluster'].forEach(function (id) {
        var c = byId(id);
        if (c && !c.children.length) c.remove();
      });
      bar.dataset.rdQuestGrouped = '1';
    }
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
      more.classList.add('studio-lab-stub', 'rd-landscape-section');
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
      if (typeof window.setStudioConsoleCollapsed === 'function') {
        var collapsed = !document.body.classList.contains('rd-console-collapsed');
        window.setStudioConsoleCollapsed(collapsed);
      }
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
    try { groupQuestToolbar(); } catch (e) { /* presentation only */ }
    try { groupInspector(); } catch (e) { /* presentation only */ }
    try { consoleToggle(); } catch (e) { /* presentation only */ }
    try {
      if (typeof window.setStudioConsoleCollapsed === 'function'
          && document.getElementById('studioConsolePanel')) {
        window.setStudioConsoleCollapsed(
          document.body.classList.contains('rd-console-collapsed'));
      }
    } catch (e) { /* presentation only */ }
  }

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
