// État de l'application, actions et démarrage.
(function (O) {
  'use strict';
  var RESCAN_AFTER_MS = 5 * 60 * 1000;
  var FRESH_UPDATES_MS = 30 * 60 * 1000;
  var $ = function (id) { return document.getElementById(id); };

  var s = {
    page: 'home', scan: null, scanning: false, scanError: null, scanAt: 0, busy: false,
    updates: null, updatesBusy: false, updatesError: null, windowsUpdateOpened: false,
    selected: new Set(), openRuns: new Set(), opened: new Set(), bigFiles: null, bigBusy: false, dialog: null, job: null, memory: null, memoryBusy: false, quiet: false, version: '', style: null, styleError: '',
  };

  // --- Affichage ---------------------------------------------------------------

  // Remplace le contenu en gardant le focus clavier et la position de défilement.
  function paint(el, html) {
    if (el.__html === html) return;
    var active = document.activeElement;
    var key = active && el.contains(active) ? active.getAttribute('data-k') : null;
    var pick = el.querySelector('.pick, .steps');
    var top = pick ? pick.scrollTop : 0;
    el.innerHTML = el.__html = html;
    var next = el.querySelector('.pick, .steps');
    if (next) next.scrollTop = top;
    if (key) {
      var again = Array.prototype.find.call(el.querySelectorAll('[data-k]'), function (n) { return n.getAttribute('data-k') === key; });
      if (again) again.focus({ preventScroll: true });
    }
  }

  function render() {
    paint($('nav'), O.renderNav(s));
    var html;
    if (s.scan && O.catalog) {
      html = (s.scanError ? '<p class="note warn">L\'analyse n\'a pas pu être actualisée : ' + O.esc(s.scanError) + '</p>' : '') + O.PAGES[s.page].render(s);
    } else if (s.scanError) {
      html = '<div class="empty"><strong>L\'analyse a échoué</strong><p>' + O.esc(s.scanError) + '</p>' + O.button('Réessayer', 'rescan', { cls: 'btn-primary' }) + '</div>';
    } else {
      html = '<div class="empty">' + O.icon('spin', 28, 'spin') + '<strong>Analyse de votre PC</strong><p>Cela prend quelques secondes.</p></div>';
    }
    paint($('view'), html);
    if (s.page === 'pc' && s.live) O.showLive(s.live);

    var wasOpen = !!$('dialog').firstChild;
    paint($('dialog'), O.renderDialog(s));
    $('body').inert = !!s.dialog;
    if (s.dialog && !wasOpen) $('dialog').querySelector('.modal').focus();
  }

  function toast(text, bad) {
    var el = document.createElement('div');
    el.className = 'toast' + (bad ? ' bad' : '');
    el.innerHTML = O.icon(bad ? 'warn' : 'ok', 18) + '<span>' + O.esc(text) + '</span>';
    $('toasts').replaceChildren(el);
    setTimeout(function () { el.remove(); }, bad ? 8000 : 5000);
  }

  function open(dialog) { s.dialog = dialog; render(); }
  function close() { s.dialog = null; render(); }
  function ask(opts) { opts.type = 'confirm'; open(opts); }

  function setScan(scan, resetSelection) {
    var first = !s.scan;
    s.scan = scan;
    if (first || resetSelection) {
      s.selected = new Set(O.categories(scan).filter(function (c) { return c.recommended; }).map(function (c) { return c.id; }));
    }
  }

  // --- Analyse et mises à jour -----------------------------------------------------

  // quiet : analyse de contrôle après un réglage, sans rien signaler à l'écran.
  function rescan(quiet) {
    if (s.scanning || s.busy) return Promise.resolve();
    clearTimeout(s.later);
    s.scanning = true;
    s.quiet = quiet === true;
    s.scanError = null;
    if (!s.quiet) render();
    // Si l'utilisateur n'a encore rien coché lui-même, la sélection suit l'analyse fraîche.
    return window.optipc.scan()
      .then(function (scan) {
        if (scan.stale) confirmLater();
        else if (!s.busy) setScan(scan, !s.touched);
      })
      .catch(function (e) { s.scanError = O.errorText(e); })
      .then(function () { s.scanning = s.quiet = false; s.scanAt = Date.now(); if (!s.busy || s.job) render(); });
  }

  // Le résultat s'affiche tout de suite ; Windows est relu un peu plus tard pour confirmer.
  function confirmLater() {
    clearTimeout(s.later);
    s.later = setTimeout(function () { if (s.busy || s.scanning) confirmLater(); else rescan(true); }, 6000);
  }

  function checkUpdates() {
    if (s.updatesBusy) return;
    s.updatesBusy = true;
    s.updatesError = null;
    render();
    window.optipc.checkUpdates()
      .then(function (u) { if (u.ok) s.updates = u; else s.updatesError = u.error; })
      .catch(function (e) { s.updatesError = O.errorText(e); })
      .then(function () { s.updatesBusy = false; render(); });
  }

  // --- Optimisations -----------------------------------------------------------------

  // Fait basculer l'interrupteur cliqué sans attendre la réponse de Windows.
  function flipSwitch(el) {
    if (!el || !el.classList.contains('switch')) return;
    var on = el.classList.contains('partial') || !el.classList.contains('on');
    el.classList.remove('partial');
    el.classList.toggle('on', on);
    el.setAttribute('aria-checked', String(on));
  }

  // Lance une opération. La fenêtre d'avancement ne s'ouvre que si ça dure.
  function start(steps, title, work) {
    s.busy = true;
    s.work = steps;
    var show = function () { s.job = steps; $('view').__html = null; open({ type: 'progress', steps: steps, title: title }); };
    var timer = s.dialog || steps.length > 1 ? show() : setTimeout(show, 450);
    return work.then(function (r) { return r; }, function (e) { return { failed: O.errorText(e) }; }).then(function (r) {
      clearTimeout(timer);
      s.busy = false;
      s.job = s.work = null;
      $('view').__html = null;
      return r;
    });
  }

  function run(plan) {
    start(O.newJob(plan, s.scan), '', window.optipc.runPlan(plan)).then(function (r) {
      if (r.failed) return open({ type: 'result', error: r.failed });
      s.touched = false;
      setScan(r.scan, true);
      confirmLater();
      var only = r.run.steps.length === 1 ? r.run.steps[0] : null;
      // Un seul réglage : un message discret suffit.
      if (only && only.kind === 'tweak') {
        close();
        toast(only.status === 'done' ? only.label + (only.on === false ? ' : désactivé.' : ' : activé.') + (only.reboot ? ' Redémarrez le PC pour finir.' : '')
          : only.status === 'cancelled' ? 'Rien n\'a changé : vous avez répondu « Non » à Windows.' : only.label + ' : ça n\'a pas marché. ' + only.message, only.status !== 'done');
      } else {
        open({ type: 'result', run: r.run });
      }
    });
  }

  function runTask(id) {
    var plan = O.emptyPlan();
    plan.adminTasks.push(id);
    var text = {
      'check-disk': ['Vérifier le disque ?', 'Ça prend quelques minutes. Rien n\'est supprimé et vous pouvez continuer à utiliser le PC.', 'Vérifier'],
      'uncompress-drive': ['Décompresser le disque ?', 'Ça peut durer plus d\'une heure : branchez le PC et laissez OptiPC ouvert. Vos fichiers ne changent pas, ils prennent juste plus de place.', 'Décompresser'],
      'compact-os-never': ['Décompresser Windows ?', 'Ça prend plusieurs minutes. Windows prendra plus de place sur le disque.', 'Décompresser'],
      'trim-enable': ['Activer TRIM ?', 'Le SSD reste rapide plus longtemps. Aucune donnée n\'est supprimée.', 'Activer'],
      'install-vcredist': ['Installer Visual C++ ?', 'OptiPC prend la dernière version sur le site de Microsoft. Il faut Internet.', 'Installer'],
    }[id];
    ask({ title: text[0], message: text[1], confirmLabel: text[2], admin: true, onConfirm: function () { run(plan); } });
  }

  function toggle(id) {
    if (id.indexOf('app:') === 0) return toggleApp(id);
    if (id.indexOf('style:') === 0) return setStyle([id.slice(6)], !s.style.parts[id.slice(6)]);
    // Le mode performance peut avoir été mis ailleurs que dans OptiPC : même bouton pour tout couper.
    if (id === 'acperf' && O.power(s.scan).on) return ACTIONS.fix('power');
    var t = O.tweaks(s.scan).find(function (x) { return x.id === id; });
    var plan = O.emptyPlan();
    plan.tweaks.push({ id: id, on: t.state !== 'on' });
    if (id === 'background' && t.state !== 'on') askBackground(plan);
    else run(plan);
  }

  // Montre ce qui sera bloqué avant de le faire.
  function askBackground(plan) {
    var d = {
      type: 'confirm', title: 'Fermer vraiment ces applis ?', admin: true, confirmLabel: 'Oui', names: null,
      message: 'Une fois fermées, elles n\'utiliseront plus de mémoire. En échange, leurs notifications n\'arriveront plus : messages, mails, alarmes.',
      onConfirm: function () { run(plan); },
    };
    window.optipc.getStoreApps().catch(function () { return []; }).then(function (names) { d.names = names; s.busy = false; open(d); });
    s.busy = true;
    render();
  }

  // --- Mon PC --------------------------------------------------------------------

  function startLive() {
    clearInterval(s.liveTimer);
    s.liveTimer = setInterval(liveTick, 2000);
    liveTick();
  }

  // Met à jour les jauges sans redessiner la page.
  function liveTick() {
    if (s.page !== 'pc') return clearInterval(s.liveTimer);
    if (document.hidden) return;
    window.optipc.getLive().then(function (v) {
      var first = !s.live;
      s.live = v;
      if (first) render();
      O.showLive(v);
    }).catch(function () { clearInterval(s.liveTimer); });
  }

  // Le matériel gardé s'affiche tout de suite, puis il est relu en arrière-plan.
  function openPc() {
    if (!s.hardwareBusy && !(s.hardware && Date.now() - new Date(s.hardware.readAt) < 10 * 60 * 1000)) loadHardware();
  }

  function loadHardware() {
    s.hardwareBusy = true;
    s.hardwareError = '';
    render();
    window.optipc.getHardware()
      .then(function (h) { s.hardware = O.tidyHardware(h); })
      .catch(function (e) { s.hardwareError = O.errorText(e); })
      .then(function () { s.hardwareBusy = false; render(); });
  }

  // --- Style Windows ------------------------------------------------------------------

  // OptiPC suit le style XP : couleurs, boutons et logo.
  function dress(xp) { document.documentElement.dataset.style = xp ? 'xp' : ''; }

  function loadStyle() {
    return window.optipc.getStyle()
      .then(function (st) { s.style = st; if (st) dress(st.parts.app); s.styleError = st ? '' : 'Réservé à Windows.'; })
      .catch(function (e) { s.styleError = O.errorText(e); })
      .then(render);
  }

  function setStyle(parts, on) {
    var go = function () {
      start(O.styleJob(parts, s.style.installed), on ? 'Activation du style…' : 'Retour au style d\'avant…', window.optipc.setStyle(parts, on)).then(function (r) {
        if (r.failed) return open({ type: 'result', error: r.failed });
        s.style = r.style;
        dress(r.style.parts.app);
        if (r.scan) setScan(r.scan);
        var only = r.run.steps.length === 1 ? r.run.steps[0] : null;
        if (only && only.status === 'done') {
          close();
          toast(only.label + (on ? ' : activé. ' : ' : désactivé. ') + (only.message || ''));
        } else {
          open({ type: 'result', run: r.run });
        }
      });
    };
    if (on && parts.indexOf('retrobar') >= 0 && !s.style.installed) {
      ask({ title: 'Télécharger RetroBar ?', message: 'Cette appli gratuite et libre fait la barre des tâches XP. Elle vient du catalogue de Microsoft (winget), avec le composant .NET si besoin. En continuant, vous acceptez sa licence (Apache 2.0). Une connexion Internet est nécessaire.', confirmLabel: 'Télécharger et activer', admin: true, onConfirm: go });
    } else {
      go();
    }
  }

  function toggleApp(id) {
    var app = O.startupApps(s.scan).find(function (a) { return a.id === id; });
    var on = !app.enabled;
    s.busy = true;
    window.optipc.setStartupApp(app.scope, app.key, on)
      .then(function (r) {
        if (r.ok) { setScan(r.scan); confirmLater(); }
        toast(r.ok ? app.name + (on ? ' se lancera avec Windows.' : ' ne se lancera plus avec Windows.') : r.message, !r.ok);
      })
      .catch(function (e) { toast(O.errorText(e), true); })
      .then(function () { s.busy = false; $('view').__html = null; render(); });
  }

  var rateTimer = null;

  function applyRate(hz) {
    return window.optipc.setRefreshRate(hz).then(function (r) {
      if (r.display) s.scan.display = r.display;
      if (!r.ok) throw new Error(r.message);
    });
  }

  function endRate(back) {
    var d = s.dialog;
    clearInterval(rateTimer);
    rateTimer = null;
    close();
    if (!back) return toast('Écran réglé sur ' + d.hz + ' Hz.');
    applyRate(d.before).then(function () { toast('Écran revenu à ' + d.before + ' Hz.'); }).catch(function (e) { toast(O.errorText(e), true); }).then(render);
  }

  function changeRate(hz) {
    var before = s.scan.display.current;
    if (hz === before || rateTimer) return;
    applyRate(hz).then(function () {
      open({ type: 'rate', hz: hz, before: before, left: 15 });
      var until = Date.now() + 15000;
      rateTimer = setInterval(function () {
        var left = Math.ceil((until - Date.now()) / 1000);
        if (left <= 0) return endRate(true);
        var el = $('rate-left');
        if (el) el.textContent = left;
      }, 250);
    }).catch(function (e) { toast(O.errorText(e), true); render(); });
  }

  function findBigFiles() {
    s.bigBusy = true;
    render();
    window.optipc.findBigFiles()
      .then(function (list) { s.bigFiles = list; })
      .catch(function (e) { toast(O.errorText(e), true); })
      .then(function () { s.bigBusy = false; render(); });
  }

  function cleanSelection() {
    var plan = O.emptyPlan();
    plan.categories = O.catalog.categories.map(function (c) { return c.id; }).filter(function (id) { return s.selected.has(id); });
    run(plan);
  }

  function restartNow() {
    window.optipc.restartPc()
      .then(function (r) { toast(r.ok ? 'Le PC redémarre dans quelques secondes.' : r.message, !r.ok); })
      .catch(function (e) { toast(O.errorText(e), true); });
  }

  function flip(set, id) { if (set.has(id)) set.delete(id); else set.add(id); }

  var ACTIONS = {
    go: function (id) {
      s.page = id;
      render();
      $('main').scrollTop = 0;
      if (id === 'look') loadStyle();
      if (id === 'pc') { startLive(); openPc(); }
      if (id === 'startup' && !s.memoryBusy && !(Date.now() - s.memoryAt < 60000)) ACTIONS.memory();
    },
    rescan: rescan,
    'check-updates': checkUpdates,
    optimize: function () {
      open({ type: 'optimize', keys: new Set(O.optimizeItems(s.scan).map(function (i) { return i.key; })) });
    },
    pick: function (id) { flip(s.dialog.keys, id); render(); },
    'run-picked': function () { run(O.planFromKeys(Array.from(s.dialog.keys))); },
    select: function (id) { s.touched = true; flip(s.selected, id); render(); },
    clean: cleanSelection,
    task: runTask,
    rate: function (id) { changeRate(Number(id)); },
    'rate-keep': function () { endRate(false); },
    'rate-back': function () { endRate(true); },
    'files-all': function () {
      var d = s.dialog;
      d.keys = d.keys.size === d.items.length ? new Set() : new Set(d.items.map(function (i) { return i.name; }));
      render();
    },
    'files-go': function () {
      var plan = O.emptyPlan();
      plan.categories.push('downloads');
      plan.files = Array.from(s.dialog.keys);
      run(plan);
    },
    'hide-job': close,
    'show-job': function () { open({ type: 'progress', steps: s.job }); },
    'pc-reload': loadHardware,
    'network-test': function () {
      s.networkBusy = true;
      render();
      window.optipc.testNetwork()
        .then(function (r) { r.at = new Date().toISOString(); s.network = r; })
        .catch(function (e) { toast(O.errorText(e), true); })
        .then(function () { s.networkBusy = false; render(); });
    },
    'pc-report': function () {
      window.optipc.saveReport(O.reportSections(s))
        .then(function (r) { if (!r.cancelled) toast('Rapport enregistré : ' + r.name); })
        .catch(function (e) { toast(O.errorText(e), true); });
    },
    'style-on': function () { setStyle(O.STYLE.map(function (p) { return p.id; }).filter(function (id) { return !s.style.parts[id]; }), true); },
    'style-off': function () { setStyle(O.STYLE.map(function (p) { return p.id; }).filter(function (id) { return s.style.parts[id] || s.style.redo.indexOf(id) >= 0 || (id === 'retrobar' && s.style.installed); }), false); },
    'arrows-repair': function () { setStyle(['arrows'], true); },
    'style-image': function () {
      window.optipc.chooseWallpaper()
        .then(function (r) { if (!r.cancelled) { s.style = r.style; toast('Fond d\'écran changé.'); render(); } })
        .catch(function (e) { toast(O.errorText(e), true); });
    },
    memory: function () {
      s.memoryBusy = true;
      render();
      window.optipc.getMemoryUse()
        .then(function (r) { s.memory = r; s.memoryAt = Date.now(); })
        .catch(function (e) { toast(O.errorText(e), true); })
        .then(function () { s.memoryBusy = false; render(); });
    },
    fix: function (id) {
      if (id === 'power') {
        var p = O.power(s.scan);
        var back = O.emptyPlan();
        if (p.plan) back.adminTasks.push('power-balanced');
        if (p.tweak) back.tweaks.push({ id: 'acperf', on: false });
        if (p.plan || p.tweak) return run(back);
        toast('Dans Windows, choisissez « Équilibré » pour le mode d\'alimentation.');
        return ACTIONS.open(O.catalog.powerUrl);
      }
      var x = O.practices(s.scan).find(function (p) { return p.id === id; });
      var plan = O.emptyPlan();
      if (x.fix === 'app') return toggleApp(x.target);
      if (x.fix === 'storage') plan.storageSense = false;
      else plan.adminTasks.push(x.target);
      run(plan);
    },
    manual: function (id) {
      var m = O.manual(s.scan).find(function (x) { return x.id === id; });
      var plan = O.emptyPlan();
      plan.categories.push(id);
      var go = function () { run(plan); };
      if (id === 'recycle-bin') {
        ask({ title: 'Vider la corbeille ?', message: O.plural(m.files, 'élément') + ', ' + O.bytes(m.bytes) + '. Ils seront supprimés définitivement, sans retour possible.', confirmLabel: 'Vider la corbeille', danger: true, onConfirm: go });
      } else {
        open({ type: 'files', items: m.items, keys: new Set() });
      }
    },
    toggle: function (id, el) { flipSwitch(el); toggle(id); if (s.dialog) $('view').__html = null; },
    'zip-check': function () {
      s.zipBusy = true;
      render();
      window.optipc.checkCompression()
        .then(function (scan) {
          setScan(scan, !s.touched);
          var zip = O.compression(scan);
          toast(zip.unknown ? 'Windows n\'a pas laissé lire le disque.' : zip.drive ? 'Oui, le disque est compressé.' : 'Non, le disque n\'est pas compressé.', zip.unknown || zip.drive);
        })
        .catch(function (e) { toast(O.errorText(e), true); })
        .then(function () { s.zipBusy = false; render(); });
    },
    'big-files': findBigFiles,
    reveal: function (i) {
      window.optipc.revealFile(s.bigFiles[Number(i)].path)
        .then(function (r) { if (!r.ok) toast(r.message, true); })
        .catch(function (e) { toast(O.errorText(e), true); });
    },
    run: function (id) { flip(s.openRuns, id); render(); },
    more: function (id) { flip(s.opened, id); render(); },
    open: function (url) {
      if (url === O.catalog.windowsUpdateUrl || url === O.catalog.optionalUpdatesUrl) s.windowsUpdateOpened = true;
      // Au retour d'une page de Windows, l'analyse est refaite.
      if (url.indexOf('http') !== 0) s.scanAt = 1;
      window.optipc.openUrl(url)
        .then(function (r) { if (!r.ok) toast(r.message, true); })
        .catch(function (e) { toast(O.errorText(e), true); });
    },
    restart: function () {
      ask({ title: 'Redémarrer le PC maintenant ?', message: 'Enregistrez votre travail dans les autres applications avant de continuer.', confirmLabel: 'Redémarrer', onConfirm: function () { close(); restartNow(); } });
    },
    'restart-now': function () { ACTIONS.restart(); },
    'clear-history': function () {
      ask({ title: 'Effacer l\'historique ?', message: 'La liste et le total libéré repartent de zéro. La date affichée à côté de chaque optimisation est conservée.', confirmLabel: 'Effacer', danger: true, onConfirm: function () {
        close();
        window.optipc.clearHistory().then(function (scan) { setScan(scan); render(); }).catch(function (e) { toast(O.errorText(e), true); });
      } });
    },
    confirm: function () { s.dialog.onConfirm(); },
    close: close,
  };

  // Actions refusées pendant qu'une opération tourne en arrière-plan.
  var BLOCKED = ['optimize', 'rate', 'run-picked', 'clean', 'task', 'fix', 'toggle', 'manual', 'style-on', 'style-off', 'style-image', 'arrows-repair', 'files-go', 'confirm', 'restart', 'restart-now', 'clear-history'];

  // Fermer la fenêtre pendant une opération demande confirmation.
  window.__optipcCanClose = function () {
    if (!s.busy) return true;
    ask({ title: 'Une opération est en cours', message: 'Si vous fermez OptiPC, elle peut s\'arrêter ou finir sans que vous voyiez le résultat.', confirmLabel: 'Fermer quand même', danger: true, whileBusy: true, onConfirm: function () { window.optipc.closeWindow(); } });
    return false;
  };

  document.addEventListener('click', function (ev) {
    var el = ev.target.closest && ev.target.closest('[data-act]');
    if (!el || el.disabled) return;
    var act = el.getAttribute('data-act');
    if (s.busy && BLOCKED.indexOf(act) >= 0 && !(s.dialog && s.dialog.whileBusy)) {
      toast('Attendez la fin de l\'opération en cours.', true);
      return;
    }
    if (ACTIONS[act]) ACTIONS[act](el.getAttribute('data-id'), el);
  });

  document.addEventListener('keydown', function (ev) {
    if (ev.key !== 'Escape' || !s.dialog) return;
    if (s.dialog.type === 'rate') endRate(true);
    else close();
  });

  // --- Progression -------------------------------------------------------------------

  window.optipc.onProgress(function (ev) {
    if (!s.work || !ev.id) return;
    O.updateJob(s.work, ev);
    if (s.job) render();
  });

  // La barre avance en continu, même quand Windows ne dit rien.
  setInterval(function () {
    if (!s.job) return;
    var pct = O.jobPercent(s.job);
    var text = O.jobText(s.job);
    document.querySelectorAll('.bar.live').forEach(function (bar) {
      bar.setAttribute('aria-valuenow', Math.round(pct));
      bar.firstChild.style.width = pct.toFixed(1) + '%';
    });
    document.querySelectorAll('.job-text').forEach(function (el) { el.textContent = text; });
  }, 500);

  // --- Démarrage -----------------------------------------------------------------------

  var dark = window.matchMedia('(prefers-color-scheme: dark)');
  function theme() { document.documentElement.dataset.theme = dark.matches ? 'dark' : 'light'; }
  dark.addEventListener('change', theme);
  theme();

  window.addEventListener('focus', function () {
    if (s.busy || s.dialog || !s.scanAt) return;
    if (s.windowsUpdateOpened) { s.windowsUpdateOpened = false; checkUpdates(); }
    if (Date.now() - s.scanAt > RESCAN_AFTER_MS) rescan(true);
  });

  render();
  window.optipc.getAppInfo().then(function (i) { s.version = i.version; dress(i.xp); $('view').__html = null; render(); }).catch(function () {});
  window.optipc.getCatalog()
    .then(function (c) { O.catalog = c; return Promise.all(['getCachedScan', 'getCachedUpdates', 'getCachedHardware'].map(function (name) { return window.optipc[name]().catch(function () {}); })); })
    .then(function (r) {
      if (r[0]) setScan(r[0]);
      if (r[1]) s.updates = r[1];
      if (r[2]) s.hardware = O.tidyHardware(r[2]);
      render();
      return rescan();
    })
    .then(function () { if (!s.updates || !s.updates.upToDate || Date.now() - new Date(s.updates.checkedAt) > FRESH_UPDATES_MS) checkUpdates(); })
    .catch(function (e) { s.scanError = O.errorText(e); render(); });
})(window.Opti);
